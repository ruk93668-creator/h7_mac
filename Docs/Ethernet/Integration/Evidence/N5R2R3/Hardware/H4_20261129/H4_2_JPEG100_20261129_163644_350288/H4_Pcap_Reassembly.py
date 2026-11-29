import csv
from datetime import datetime
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import runpy
from sys import argv
import subprocess
import zlib

root = Path(argv[1])
pcap = root / 'H4_JPEG100_original.pcapng'
tshark = Path('C:/Program Files/Wireshark/tshark.exe')
digest = sha256(pcap.read_bytes()).hexdigest()

def read_capture(*options):
    result = subprocess.run([tshark, '-n', '-r', pcap, *options], check=True, capture_output=True)
    return result.stdout.decode('ascii')

def require(condition, message):
    if not condition:
        raise ValueError(message)

columns = ('frame.number','tcp.stream','ip.src','tcp.flags','frame.cap_len','frame.len')
args = [value for column in columns for value in ('-e', column)]
packets = list(csv.DictReader(io.StringIO(read_capture('-T','fields','-E','header=y',*args)), delimiter='\t'))
require(packets and {pkt['tcp.stream'] for pkt in packets} == {'0'}, 'expected a single TCP stream')
require(all(pkt['frame.cap_len'] == pkt['frame.len'] for pkt in packets), 'packet truncation')
client, board = '192.168.137.1', '192.168.137.163'
require({pkt['ip.src'] for pkt in packets} == {client, board}, 'unexpected peer addresses')
syn = [pkt for pkt in packets if int(pkt['tcp.flags'], 16) & 2]
fin = [pkt for pkt in packets if int(pkt['tcp.flags'], 16) & 1]
resets = [pkt for pkt in packets if int(pkt['tcp.flags'], 16) & 4]
require([pkt['ip.src'] for pkt in syn] == [client, board], 'missing TCP handshake')
streams = (bytearray(), bytearray())
follow = read_capture('-q','-z','follow,tcp,raw,0').splitlines()
require(any(line.startswith(f'Node 0: {client}:') for line in follow) and f'Node 1: {board}:80' in follow,
        'unexpected stream direction')
for line in follow:
    if re.fullmatch(r'\t?[0-9a-fA-F]+', line):
        streams[line.startswith('\t')].extend(bytes.fromhex(line.strip()))
request, response = map(bytes, streams)
require(request.startswith(b'GET /stream.mjpg HTTP/1.1\r\n') and request.count(b'\r\n\r\n') == 1,
        'expected one MJPEG request')
http_head, separator, body = response.partition(b'\r\n\r\n')
require(separator and http_head.startswith(b'HTTP/1.1 200 ') and
        b'\r\nContent-Type: multipart/x-mixed-replace; boundary=h7frame' in http_head, 'invalid capture HTTP header')
jpeg_size = runpy.run_path(str(root.parent / 'e6_peer.py'))['jpeg_size']
results, errors = [], []
cursor = 0
for seq in range(1, 101):
    payload = None
    try:
        header_end = body.index(b'\r\n\r\n', cursor)
        boundary, *lines = body[cursor:header_end].split(b'\r\n')
        require(boundary == b'--h7frame', 'invalid part boundary')
        fields = {name.lower(): value.strip() for name, value in (line.split(b':', 1) for line in lines)}
        require(len(fields) == len(lines) and fields[b'content-type'] == b'image/jpeg', 'invalid part headers')
        observed_seq = int(fields[b'x-frame-sequence'])
        length = int(fields[b'content-length'])
        require(4 <= length <= 65535, 'JPEG length outside contract')
        wire_crc = fields[b'x-frame-crc32'].decode('ascii').upper()
        require(re.fullmatch(r'[0-9A-F]{8}', wire_crc), 'invalid wire CRC field')
        start = header_end + 4
        end = start + length
        payload = body[start:end]
        require(len(payload) == length and body[end:end+2] == b'\r\n', 'truncated JPEG or trailer')
        received_crc = f'{zlib.crc32(payload):08X}'
        require(received_crc == wire_crc, f'CRC mismatch {wire_crc} != {received_crc}')
        require(observed_seq == seq, 'sequence gap, duplicate or reordering')
        width, height = jpeg_size(payload)
        require((width, height) == (320, 240), 'unexpected JPEG SOF size')
        results.append(dict(sequence=seq, bytes=length, width=width, height=height,
                            board_crc32=wire_crc, peer_crc32=received_crc, sha256=sha256(payload).hexdigest(),
                            tcp_payload_offset=len(http_head)+4+start))
        cursor = end + 2
    except (KeyError, ValueError) as error:
        errors.append({'expected_sequence': seq, 'error': str(error), 'multipart_offset': cursor})
        if payload is not None:
            with (root / f'H4_failed_frame_{seq:03}.jpg').open('xb') as file:
                file.write(payload)
        break
peer = json.loads((root / 'H4_JPEG100.json').read_bytes())
total = sum(frame['bytes'] for frame in results)
same_peer_total = peer['status'] == 'PASS' and len(peer['sessions']) == 1 and peer['sessions'][0]['jpeg_bytes'] == total
expected_fin = [pkt['ip.src'] for pkt in fin] == [client, board]
status = 'PASS' if len(results) == 100 and expected_fin and not resets and not errors and same_peer_total else 'NEEDS_FIX'
require(sha256(pcap.read_bytes()).hexdigest() == digest, 'Original capture changed during analysis')
analysis = dict(status=status, generated_at=datetime.now().astimezone().isoformat(), tcp_stream=0,
                packets=len(packets), pcapng_sha256=digest, client=client, board=board, http_gets=1, frames=results,
                errors=errors, frame_checks=len(results), jpeg_bytes=total, peer_byte_totals_match=same_peer_total,
                finish_packet_numbers=[int(pkt['frame.number']) for pkt in fin], tcp_resets=len(resets),
                additional_multipart_bytes_after_target=None if errors else len(body)-cursor,
                tcp_retransmission_packet_numbers=[int(n) for n in read_capture('-Y','tcp.analysis.retransmission || tcp.analysis.fast_retransmission','-T','fields','-e','frame.number').split()],
                evidence_boundary='CRC in multipart header versus JPEG bytes reconstructed from original TCP capture')
with (root / 'H4_PCAP_Reassembly.json').open('x', encoding='utf-8') as output:
    json.dump(analysis, output, indent=2)
    output.write('\n')
print(json.dumps({key: val for key, val in analysis.items() if key != 'frames'}, indent=2))
raise SystemExit(status != 'PASS')
