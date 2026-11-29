import json
from pathlib import Path
import unittest

from audit_h4 import ZIGZAG, parts
from jpeg_markers import REFERENCE, huffman_comparison, parse, type_without_restart
from rtp_model import (CONTINUATION_SCAN_BYTES, FIRST_SCAN_BYTES, MAX_FRAGMENTS, MAX_SCAN_BYTES,
                       UDP_DATAGRAM_LIMIT, UDP_HEADER_BYTES, jpeg_segment, packetize, parse_packet,
                       reassemble, rebuild_jpeg, timestamp_for_offer)

TABLES = bytes([8, 12] * 64)
THREE_PACKET_SCAN_BYTES = FIRST_SCAN_BYTES + CONTINUATION_SCAN_BYTES + 23
SAMPLE_SCAN = b"\x10\xff\x00\x40\x80"


def fragments(size, sequence=65534, timestamp=0xffffffff):
    return packetize(bytes((i % 251 for i in range(size))), TABLES, 0, 320, 240,
                     sequence, timestamp, 0x11223344)


def jpeg(kind=0):
    first = parse_packet(packetize(SAMPLE_SCAN, TABLES, kind, 320, 240, 0, 0, 1)[0])
    return rebuild_jpeg(first, SAMPLE_SCAN)


def modify(data, offset, value):
    return data[:offset] + bytes((value,)) + data[offset+1:]


class JpegMarkerTests(unittest.TestCase):
    def test_rfc_vectors_are_complete(self):
        expected_lengths = {"00": 29, "01": 29, "10": 179, "11": 179}
        for selector, length in expected_lengths.items():
            table = REFERENCE["huffman"][selector]
            raw = bytes.fromhex(table["complete_dht_table_hex"])
            self.assertEqual(raw, bytes.fromhex(selector + table["counts_hex"] + table["symbols_hex"]))
            self.assertEqual(len(raw), length)
            self.assertEqual(sum(raw[1:17]), len(raw)-17)

    def test_profile_recognizes_sampling_and_byte_stuffing(self):
        for kind in (0, 1):
            original = jpeg(kind)
            frame = parse(original)
            self.assertEqual(type_without_restart(frame), (kind, []))
            scan, = frame.scans
            self.assertEqual(scan.stuffed_bytes, 1)
            self.assertEqual(original[scan.start:scan.end], SAMPLE_SCAN)
            self.assertEqual(frame.markers[0].record()["marker"], "SOI")
            self.assertEqual(frame.markers[-1].record()["marker"], "EOI")

    def test_mutated_huffman_symbol_same_counts_and_length_fails(self):
        data = jpeg()
        table = next(m for m in parse(data).markers if m.code == 0xc4)
        index = table.offset + 4 + 17
        frame = parse(modify(data,index,data[index] ^ 1))
        result = huffman_comparison(frame)["00"]
        self.assertFalse(result["matches"])
        self.assertEqual(result["actual_bytes"],result["expected_bytes"])
        self.assertEqual(result["mismatching_offsets"][0]["offset"],17)
        self.assertIn("standard_huffman",type_without_restart(frame)[1])

    def test_quantizer_precision_16_is_recorded_but_rejected(self):
        data = jpeg()
        first = next(m for m in parse(data).markers if m.code == 0xdb)
        replacement = jpeg_segment(0xdb,b"\x10" + b"\x00\x01"*64)
        frame = parse(data[:first.offset] + replacement + data[first.end:])
        self.assertEqual(frame.quantizers[0][0],1)
        self.assertIn("quantizers",type_without_restart(frame)[1])

    def test_dri_and_rst_are_detected_independently(self):
        data = jpeg()
        sos = next(m for m in parse(data).markers if m.code == 0xda)
        interval = jpeg_segment(0xdd,b"\x00\x20")
        cases = (data[:sos.offset] + interval + data[sos.offset:],
                 data[:-2] + b"\xff\xd0" + data[-2:],
                 data[:sos.offset] + interval + data[sos.offset:-2] + b"\xff\xd0" + data[-2:])
        for value in cases:
            self.assertIn("no_restart",type_without_restart(parse(value))[1])
        both = parse(cases[2])
        self.assertEqual(both.intervals,[32])
        self.assertEqual(both.scans[0].restarts[0].record()["marker"],"RST0")

    def test_sos_selector_order_and_progressive_mode_rejected(self):
        data = jpeg()
        markers = parse(data).markers
        sos = next(m for m in markers if m.code == 0xda)
        sof = next(m for m in markers if m.code == 0xc0)
        self.assertIn("single_scan",type_without_restart(parse(modify(data,sos.offset+5,3)))[1])
        self.assertIn("baseline_8_bit",type_without_restart(parse(modify(data,sof.offset+1,0xc2)))[1])

    def test_second_scan_rejected(self):
        data = jpeg()
        sos = next(m for m in parse(data).markers if m.code == 0xda)
        double = data[:-2] + jpeg_segment(0xda,sos.payload) + SAMPLE_SCAN + data[-2:]
        self.assertEqual(len(parse(double).scans),2)
        self.assertIn("single_scan",type_without_restart(parse(double))[1])

    def test_missing_eoi_and_oversized_segment_rejected(self):
        data = jpeg()
        for invalid in (data[:-1], data[:-2], data + b"\0", data[:4] + b"\xff\xff" + data[6:]):
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_misplaced_restart_and_duplicate_table_rejected(self):
        data = jpeg()
        first = next(m for m in parse(data).markers if m.code == 0xdb)
        for invalid in (data[:2] + b"\xff\xd0" + data[2:], data[:first.end] + data[first.offset:]):
            with self.assertRaises(ValueError):
                parse(invalid)

    def test_zigzag_has_correct_endpoints_and_all_coefficients(self):
        self.assertEqual(ZIGZAG[:10], (0,1,8,16,9,2,3,10,17,24))
        self.assertEqual(ZIGZAG[-1], 63)
        self.assertEqual(set(ZIGZAG), set(range(64)))


class RtpEnvelopeTests(unittest.TestCase):
    def test_datagram_limit_and_split_boundaries(self):
        shapes = ((1,1), (FIRST_SCAN_BYTES,1), (FIRST_SCAN_BYTES+1,2),
                  (FIRST_SCAN_BYTES+CONTINUATION_SCAN_BYTES,2),
                  (FIRST_SCAN_BYTES+CONTINUATION_SCAN_BYTES+1,3), (MAX_SCAN_BYTES,MAX_FRAGMENTS))
        for size,count in shapes:
            with self.subTest(size=size):
                datagrams = fragments(size)
                self.assertEqual(len(datagrams),count)
                self.assertTrue(all(len(item)+UDP_HEADER_BYTES <= UDP_DATAGRAM_LIMIT for item in datagrams))
                self.assertEqual(len(reassemble(datagrams)[1]),size)
        self.assertEqual(len(fragments(FIRST_SCAN_BYTES)[0])+UDP_HEADER_BYTES,1400)

    def test_header_network_byte_order_marker_and_wrap(self):
        raw = fragments(THREE_PACKET_SCAN_BYTES,sequence=65535,timestamp=0x10203040)
        first, second, last = map(parse_packet, raw)
        self.assertEqual(raw[0][:12],bytes.fromhex("801affff1020304011223344"))
        self.assertEqual(raw[0][12:24],bytes.fromhex("0000000000ff281e00000080"))
        self.assertEqual([first.sequence,second.sequence,last.sequence],[65535,0,1])
        self.assertEqual([first.marker,second.marker,last.marker],[False,False,True])
        self.assertEqual([first.offset,second.offset,last.offset],[0,1240,2612])
        self.assertTrue(all(p.timestamp==0x10203040 for p in (first,second,last)))
        self.assertEqual(second.tables,b"")
        self.assertEqual(len(reassemble(raw)[1]),THREE_PACKET_SCAN_BYTES)

    def test_reordered_and_exact_duplicate_are_accepted(self):
        first, second, last = fragments(THREE_PACKET_SCAN_BYTES)
        a = reassemble((first,second,last))
        b = reassemble((last,second,second,first))
        self.assertEqual(a,b)

    def test_missing_first_middle_final_and_duplicate_conflict_drop_frame(self):
        first, second, last = fragments(THREE_PACKET_SCAN_BYTES)
        invalid = ((second,last), (first,last), (first,second),
                   (first,second,modify(second,len(second)-1,252),last))
        for packets in invalid:
            with self.assertRaises(ValueError):
                reassemble(packets)

    def test_overlap_mixed_source_marker_early_and_sequence_gap(self):
        first, second, last = fragments(THREE_PACKET_SCAN_BYTES)
        overlap = second[:13] + (1239).to_bytes(3,"big") + second[16:]
        early = modify(second,1,0x9a)
        mixed = modify(second,11,0xfe)
        gap = modify(second,3,8)
        for value in (overlap,early,mixed,gap):
            with self.assertRaises(ValueError):
                reassemble((first,value,last))

    def test_invalid_q_mbz_precision_length_and_offset(self):
        first = fragments(1)[0]
        bad = (modify(first,17,128), modify(first,20,1), modify(first,21,1),
               first[:22] + b"\0\0" + first[24:], first[:-1],
               first[:13] + b"\xff\xff\xff" + first[16:])
        for raw in bad:
            with self.assertRaises(ValueError):
                parse_packet(raw)

    def test_zero_or_excessive_size_and_bad_type_rejected(self):
        for size in (0,MAX_SCAN_BYTES+1):
            with self.assertRaises(ValueError):
                fragments(size)
        for kind,w,h in ((64,320,240),(0,319,240),(0,2048,240)):
            with self.assertRaises(ValueError):
                packetize(b"x",TABLES,kind,w,h,0,0,1)

    def test_clock_at_90khz_with_wrapping_source_and_rtp(self):
        self.assertEqual(timestamp_for_offer(5,50,51),95)
        self.assertEqual(timestamp_for_offer(5,0xfffffff0,0x10),2885)
        self.assertEqual(timestamp_for_offer(0xffffffff,5,6),89)

    def test_reconstructed_jpeg_markers_are_canonical(self):
        original = jpeg()
        frame = parse(original)
        self.assertEqual(frame.components,((1,2,1,0),(2,1,1,1),(3,1,1,1)))
        self.assertEqual(frame.scans[0].components,((1,0,0),(2,1,1),(3,1,1)))

    def test_audit_parser_checks_multipart_not_bare_jpeg(self):
        with self.assertRaises(ValueError):
            tuple(parts(jpeg()))

    def test_committed_h4_analysis_has_all_frames_and_full_tables(self):
        path = Path(__file__).with_name("h4_100_frames.json")
        data = json.loads(path.read_bytes())
        frames = data["frame_records"]
        self.assertEqual([f["sequence"] for f in frames],list(range(1,101)))
        self.assertEqual(len({f["sha256"] for f in frames}),100)
        self.assertTrue(all(len(f["sha256"])==64 and f["type"]==0 for f in frames))
        self.assertEqual(data["pixel_roundtrip_matches"],100)
        self.assertEqual(data["dri_frames"]+data["rst_frames"],0)
        self.assertEqual(len(data["dqt_sets"]),1)
        observed, = data["dht_sets"].values()
        self.assertEqual(observed["tables"],{
            selector:table["complete_dht_table_hex"] for selector,table in REFERENCE["huffman"].items()})
        self.assertTrue(all(item["matches"] and not item["mismatching_offsets"]
                            for item in observed["comparison"].values()))


if __name__ == "__main__":
    unittest.main()
