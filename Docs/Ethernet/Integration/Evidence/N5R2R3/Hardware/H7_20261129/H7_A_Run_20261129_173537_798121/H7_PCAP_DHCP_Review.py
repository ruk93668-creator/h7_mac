from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from sys import argv

root = Path(argv[1])
tshark = Path('C:/Program Files/Wireshark/tshark.exe')
captures = sorted(root.glob('H7_original*.pcapng')) + sorted(root.glob('H7_continuation_original*.pcapng'))
if len(captures) < 2:
    raise ValueError('Missing H7 original capture segments')
fields = ('frame.number','frame.time_epoch','eth.src','dhcp.id','dhcp.option.dhcp','dhcp.ip.your')
metadata = []
packets = {}
tcp_packets = 0
duplicates = 0

def tshark_read(path, *args):
    proc = subprocess.run([tshark,'-n','-r',path,*args], check=True,capture_output=True)
    return proc.stdout.decode('ascii').splitlines()

for capture in captures:
    digest = sha256(capture.read_bytes()).hexdigest()
    frame_times = tshark_read(capture,'-T','fields','-e','frame.time_epoch')
    tcp_packets += len(tshark_read(capture,'-Y','tcp.port == 80','-T','fields','-e','frame.number'))
    rows = tshark_read(capture,'-Y','dhcp.hw.mac_addr == 02:47:47:00:00:01','-T','fields',
                       *[part for field in fields for part in ('-e',field)])
    for row in rows:
        number, epoch, source, xid, kind, yiaddr = row.split('\t')
        key = (epoch, source, xid, kind, yiaddr)
        if key in packets:
            duplicates += 1
            continue
        packets[key] = dict(capture=capture.name,frame=int(number),epoch=epoch,eth_source=source,
                            xid=xid,kind=int(kind),your_ip=yiaddr)
    if sha256(capture.read_bytes()).hexdigest() != digest:
        raise ValueError('Original capture changed while inspecting')
    metadata.append(dict(name=capture.name,bytes=capture.stat().st_size,sha256=digest,total_packets=len(frame_times),
                         first_epoch=frame_times[0] if frame_times else None,last_epoch=frame_times[-1] if frame_times else None,
                         dhcp_rows=len(rows)))

groups = defaultdict(list)
for packet in sorted(packets.values(),key=lambda p: Decimal(p['epoch'])):
    groups[packet['xid']].append(packet)
complete = []
incomplete = []
for xid, group in groups.items():
    kinds = [pkt['kind'] for pkt in group]
    expected = iter([1,2,3,5])
    next_kind = next(expected,None)
    for kind in kinds:
        if kind == next_kind:
            next_kind = next(expected,None)
    item = dict(xid=xid,kinds=kinds,packets=group)
    (complete if next_kind is None else incomplete).append(item)
names = {1:'discover',2:'offer',3:'request',4:'decline',5:'ack',6:'nak',7:'release',8:'inform'}
counts = Counter(names.get(p['kind'],str(p['kind'])) for p in packets.values())
last = sorted((p for p in packets.values() if p['kind']==5), key=lambda p: Decimal(p['epoch']))
analysis = dict(generated_at=datetime.now().astimezone().isoformat(),captures=metadata,
                dhcp_message_counts=dict(counts),overlap_exact_duplicate_dhcp_rows=duplicates,
                complete_dora_transactions=len(complete),incomplete_dhcp_transactions=len(incomplete),
                complete_transactions=complete,incomplete_transactions=incomplete,
                observed_acked_ips=sorted({p['your_ip'] for p in last}),http_port80_packets=tcp_packets,
                first_ack_epoch=last[0]['epoch'] if last else None, last_ack_epoch=last[-1]['epoch'] if last else None,
                dhcp_ack_span_seconds=float(Decimal(last[-1]['epoch'])-Decimal(last[0]['epoch'])) if last else None,
                evidence_boundary='DHCP complete exchanges are independent network evidence. Board completed count is the lifecycle measure.')
with (root/'H7_PCAP_DHCP_Review.json').open('x',encoding='utf-8') as out:
    json.dump(analysis,out,indent=2)
    out.write('\n')
print(json.dumps({key: val for key,val in analysis.items() if key not in ('complete_transactions','incomplete_transactions')},indent=2))
