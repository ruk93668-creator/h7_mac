"""Recheck one live-received JPEG against its unchanged original PCAPNG."""
from pathlib import Path
from dataclasses import asdict
import argparse, csv, hashlib, json, shutil, subprocess, sys
p=argparse.ArgumentParser()
p.add_argument("--repo",type=Path,required=True)
p.add_argument("--run",type=Path,required=True)
p.add_argument("--output",type=Path,required=True)
p.add_argument("--tshark",default=shutil.which("tshark") or r"C:\Program Files\Wireshark\tshark.exe")
a=p.parse_args()
repo=a.repo.resolve()
sys.path.insert(0,str(repo/"Tests/Ethernet/UdpVideo"))
sys.path.insert(0,str(repo/"Tests/Ethernet/UdpVideo/Acceptance"))
from udp_video_receiver import Receiver, parse_datagram
from acceptance_peer import validate_first_frame
pcap=a.run/"H1_FIRST_FRAME_04.pcapng"
live_json=a.run/"H1_FIRST_FRAME_04.json"
live_jpg=a.run/"H1_FIRST_FRAME_04.jpg"
for path in (a.output,a.output.with_suffix(".jpg"),a.output.with_suffix(".tsv")):
    if path.exists(): raise FileExistsError(path)
sha=lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
before=sha(pcap)
live=json.loads(live_json.read_text("utf-8-sig"))
assert live["status"]=="PASS"
fields=["frame.number","frame.time_relative","ip.src","udp.srcport","ip.dst",
        "udp.dstport","udp.length","ip.flags.mf","ip.frag_offset","udp.payload"]
cmd=[a.tshark,"-r",str(pcap),"-Y",
     "ip.src == 192.168.50.2 && ip.dst == 192.168.50.10 && udp.dstport == 5600","-T","fields"]
for field in fields: cmd+=["-e",field]
result=subprocess.run(cmd,capture_output=True,text=True,check=True)
assert not result.stderr.strip(),result.stderr
receiver=Receiver(peer_ip="192.168.50.2")
target=[]
found=None
for line in result.stdout.splitlines():
    row=line.split("\t")
    if len(row)!=len(fields): continue
    data=bytes.fromhex(row[9].replace(":",""))
    fragment=parse_datagram(data)
    if fragment.info.frame_id==live["frame_id"]:
        assert row[7].lower() in ("false","0") and int(row[8])==0
        assert int(row[6])<=1400
        target.append({"packet":int(row[0]),"time_relative":float(row[1]),
                       "offset":fragment.offset,"payload_bytes":len(fragment.payload),
                       "udp_length":int(row[6]),"ip_more_fragments":False,
                       "ip_fragment_offset":0})
    frame=receiver.feed(data,(row[2],int(row[3])),float(row[1]))
    if frame is not None and frame.info.frame_id==live["frame_id"]:
        found=frame
        break
assert found is not None
validation=validate_first_frame(found)
assert found.jpeg==live_jpg.read_bytes()
for key in ("frame_id","timestamp_ms","length","crc32","sha256","decoded_width","decoded_height"):
    assert validation[key]==live[key],key
assert len(target)==live["receiver"]["datagrams_received"]==7
assert before==sha(pcap)
a.output.with_suffix(".jpg").write_bytes(found.jpeg)
with a.output.with_suffix(".tsv").open("x",encoding="utf-8",newline="") as output:
    writer=csv.DictWriter(output,fieldnames=list(target[0]),delimiter="\t")
    writer.writeheader()
    writer.writerows(target)
report={"status":"PASS","scope":"SAME_LIVE_FRAME_VS_ORIGINAL_PCAP",
        "pcap_bytes":pcap.stat().st_size,"pcap_sha256":before,
        "live_json_sha256":sha(live_json),"live_jpeg_sha256":sha(live_jpg),
        "validation":validation,"target_fragments":target,
        "replay_prefix_stats":asdict(receiver.stats),
        "receiver_source_sha256":sha(repo/"Tests/Ethernet/UdpVideo/udp_video_receiver.py"),
        "validator_source_sha256":sha(repo/"Tests/Ethernet/UdpVideo/Acceptance/acceptance_peer.py"),
        "raw_pcap_unchanged":True,"extract_command":cmd,
        "limits":"Replay prefix locates the same frame; it is not H2 or a stability test."}
a.output.write_text(json.dumps(report,indent=2)+"\n","utf-8")
print(json.dumps(report,indent=2))
