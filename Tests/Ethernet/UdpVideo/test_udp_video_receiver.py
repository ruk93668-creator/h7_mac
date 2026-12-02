"""Offline H7 wire and reassembly coverage, including receiver CLI output."""

import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import udp_video_receiver as video


PEER = ("192.168.137.8", 51000)
ANOTHER_PORT = (PEER[0], 51001)
ANOTHER_IP = ("192.168.137.9", PEER[1])
WIRE_HEADER = struct.Struct("!HBBIIIHHII")


def jpeg_bytes(size):
    return bytes((index * 79 + 13) & 0xFF for index in range(size))


def packet(frame_id, full_frame, offset=0, timestamp=0xF1234567):
    payload = full_frame[offset:offset + 1364]
    flags = int(offset == 0) | (2 * int(offset + len(payload) == len(full_frame)))
    return WIRE_HEADER.pack(
        0x4837, 1, flags, frame_id, offset, len(full_frame), len(payload), 0, timestamp,
        zlib.crc32(full_frame),
    ) + payload


def changed(data, offset, replacement):
    return data[:offset] + replacement + data[offset + len(replacement):]


class ReceiverTests(unittest.TestCase):
    assertions = {}

    def _count(self):
        test = self._testMethodName
        self.assertions[test] = self.assertions.get(test, 0) + 1

    def check(self, actual, expected):
        self._count()
        self.assertEqual(actual, expected)

    def invalid(self, data):
        self._count()
        with self.assertRaises(ValueError):
            video.parse_datagram(data)

    def test_exact_header_byte_order_and_crc_vector(self):
        data = b"123456789"
        datagram = packet(0x01020304, data)
        self.check(
            datagram.hex(),
            "4837010301020304000000000000000900090000f1234567cbf43926313233343536373839",
        )
        fragment = video.parse_datagram(datagram)
        self.check(fragment.info, video.FrameInfo(0x01020304, 9, 0xF1234567, 0xCBF43926))
        self.check(fragment.offset, 0)

    def test_single_fragment(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(1)
        complete = receiver.feed(packet(7, jpeg), PEER, 0)
        self.check(complete.jpeg, jpeg)
        self.check(complete.info.timestamp_ms, 0xF1234567)
        self.check(receiver.pending_count, 0)
        self.check(receiver.stats.completed_bytes, 1)

    def test_single_fragment_at_boundary(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(1364)
        datagram = packet(12, jpeg)
        self.check(len(datagram), 1392)
        self.check(datagram[3], 3)
        self.check(receiver.feed(datagram, PEER, 0).jpeg, jpeg)

    def test_two_fragments_one_byte_tail(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(1365)
        first, last = packet(2, jpeg), packet(2, jpeg, 1364)
        self.check((len(first), first[3]), (1392, 1))
        self.check((len(last), last[3]), (29, 2))
        self.check(last[8:12].hex(), "00000554")
        self.check(receiver.feed(first, PEER, 0), None)
        self.check(receiver.feed(last, PEER, 0.01).jpeg, jpeg)

    def test_reverse_maximum_frame_reassembles_all_46_fragments(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(61440)
        offsets = list(range(0, len(jpeg), 1364))
        self.check(len(offsets), 46)
        self.check(len(packet(20, jpeg, offsets[-1])), 28 + 60)
        for offset in reversed(offsets[1:]):
            self.check(receiver.feed(packet(20, jpeg, offset), PEER, 0), None)
            self.check(receiver.pending_count, 1)
        complete = receiver.feed(packet(20, jpeg), PEER, 0.025)
        self.check(complete.jpeg, jpeg)
        self.check(receiver.pending_count, 0)

    def test_identical_fragment_and_completed_replay(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(2000)
        first, tail = packet(18, jpeg), packet(18, jpeg, 1364)
        self.check(receiver.feed(first, PEER, 0), None)
        self.check(receiver.feed(first, PEER, 0.01), None)
        self.check(receiver.stats.duplicate_fragments, 1)
        self.check(receiver.feed(tail, PEER, 0.02).jpeg, jpeg)
        self.check(receiver.feed(tail, PEER, 0.03), None)
        self.check(receiver.stats.retired_fragments, 1)
        self.check(receiver.stats.completed_frames, 1)

    def test_conflicting_duplicate_discards_entire_frame(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(2000)
        first = packet(3, jpeg)
        receiver.feed(first, PEER, 0)
        wrong = changed(first, 28, bytes([first[28] ^ 1]))
        self.check(receiver.feed(wrong, PEER, 0.1), None)
        self.check(receiver.pending_count, 0)
        self.check(receiver.stats.conflicting_frames, 1)
        self.check(receiver.feed(first, PEER, 0.2), None)
        self.check(receiver.feed(packet(3, jpeg, 1364), PEER, 0.3), None)
        self.check(receiver.stats.completed_frames, 0)

    def test_metadata_including_frame_length_conflict(self):
        for datagram in (
            packet(4, jpeg_bytes(2001), 1364),
            packet(4, jpeg_bytes(2000), 1364, timestamp=99),
            changed(packet(4, jpeg_bytes(2000), 1364), 24, b"\0\0\0\0"),
        ):
            with self.subTest(datagram=datagram[:28].hex()):
                receiver = video.Receiver()
                receiver.feed(packet(4, jpeg_bytes(2000)), PEER, 0)
                self.check(receiver.feed(datagram, PEER, 0.05), None)
                self.check(receiver.stats.conflicting_frames, 1)
                self.check(receiver.pending_count, 0)

    def test_crc_mismatch_never_yields_jpeg(self):
        receiver = video.Receiver()
        frame = packet(5, b"123456789")
        self.check(receiver.feed(changed(frame, 28, b"X"), PEER, 0), None)
        self.check(receiver.stats.crc_errors, 1)
        self.check(receiver.stats.completed_frames, 0)
        self.check(receiver.pending_count, 0)

    def test_missing_fragment_times_out_even_with_duplicates(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(3000)
        first = packet(6, jpeg)
        receiver.feed(first, PEER, 0.0)
        receiver.feed(packet(6, jpeg, 2728), PEER, 0.1)
        receiver.feed(first, PEER, 0.499)
        self.check(receiver.pending_count, 1)
        self.check(receiver.stats.duplicate_fragments, 1)
        receiver.expire(0.5)
        self.check(receiver.pending_count, 0)
        self.check(receiver.stats.timed_out_frames, 1)
        self.check(receiver.feed(packet(6, jpeg, 1364), PEER, 0.51), None)
        self.check(receiver.stats.retired_fragments, 1)

    def test_two_incomplete_frames_can_finish_in_either_order(self):
        receiver = video.Receiver()
        a, b = jpeg_bytes(2000), jpeg_bytes(2200)
        receiver.feed(packet(10, a, 1364), PEER, 0.1)
        receiver.feed(packet(11, b), PEER, 0.12)
        self.check(receiver.pending_count, 2)
        self.check(receiver.feed(packet(11, b, 1364), PEER, 0.15).jpeg, b)
        self.check(receiver.feed(packet(10, a), PEER, 0.18).jpeg, a)
        self.check(receiver.pending_count, 0)

    def test_third_frame_evicts_oldest_unfinished_slot(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(2000)
        for index in range(3):
            receiver.feed(packet(index, jpeg), PEER, index / 10)
        self.check(receiver.pending_count, 2)
        self.check(receiver.stats.evicted_frames, 1)
        self.check(receiver.feed(packet(0, jpeg, 1364), PEER, 0.21), None)
        self.check(receiver.stats.retired_fragments, 1)
        self.check(receiver.feed(packet(1, jpeg, 1364), PEER, 0.3).jpeg, jpeg)
        self.check(receiver.feed(packet(2, jpeg, 1364), PEER, 0.31).jpeg, jpeg)

    def test_frame_id_wrap_with_interleaved_fragments(self):
        receiver = video.Receiver()
        jpeg = jpeg_bytes(2000)
        receiver.feed(packet(0xFFFFFFFF, jpeg), PEER, 0)
        receiver.feed(packet(0, jpeg, 1364), PEER, 0.1)
        self.check(receiver.feed(packet(0, jpeg), PEER, 0.2).info.frame_id, 0)
        self.check(receiver.feed(packet(0xFFFFFFFF, jpeg, 1364), PEER, 0.3).info.frame_id, 0xFFFFFFFF)
        self.check(receiver.feed(packet(1, b"x"), PEER, 0.4).info.frame_id, 1)

    def test_replays_stay_rejected_while_one_source_remains_active(self):
        receiver = video.Receiver()
        for frame_id in range(66):
            receiver.feed(packet(frame_id, b"x"), PEER, frame_id * 0.02)
        self.check(receiver.stats.completed_frames, 66)
        self.check(receiver.feed(packet(0, b"x"), PEER, 1.34), None)
        self.check(receiver.feed(packet(10, b"x"), PEER, 1.35), None)
        self.check(receiver.stats.retired_fragments, 2)

    def test_invalid_envelope_offsets_lengths_and_flags(self):
        good = packet(8, jpeg_bytes(1365))
        invalid = {
            "short": good[:28],
            "too_long": good + b"x",
            "magic": changed(good, 0, b"X"),
            "version": changed(good, 2, b"\2"),
            "reserved": changed(good, 19, b"\1"),
            "unknown_flag": changed(good, 3, b"\x81"),
            "missing_first": changed(good, 3, b"\0"),
            "early_last": changed(good, 3, b"\3"),
            "zero_frame": changed(good, 12, b"\0" * 4),
            "oversize_frame": changed(good, 12, (61441).to_bytes(4, "big")),
            "unaligned_offset": changed(good, 8, (1).to_bytes(4, "big")),
            "offset_past_frame": changed(good, 8, (2728).to_bytes(4, "big")),
            "size_mismatch": changed(good, 16, (1363).to_bytes(2, "big")),
            "extra_byte": packet(9, b"x") + b"y",
            "truncated": good[:-1],
            "missing_last": changed(packet(9, b"x"), 3, b"\1"),
        }
        receiver = video.Receiver()
        for name, data in invalid.items():
            with self.subTest(name=name):
                self.invalid(data)
                self.check(receiver.feed(data, PEER, 0), None)
        self.check(receiver.stats.invalid_datagrams, len(invalid))
        self.check(receiver.pending_count, 0)

    def test_one_source_only_and_relock_after_idle(self):
        receiver = video.Receiver(peer_ip=PEER[0])
        a, b = jpeg_bytes(2000), jpeg_bytes(2001)
        self.check(receiver.feed(packet(1, a), ANOTHER_IP, 0), None)
        receiver.feed(packet(1, a), PEER, 0.1)
        self.check(receiver.active_peer, PEER)
        self.check(receiver.feed(packet(1, b, 1364), ANOTHER_PORT, 0.2), None)
        self.check(receiver.feed(packet(1, a, 1364), PEER, 0.3).jpeg, a)
        self.check(receiver.stats.foreign_datagrams, 2)
        self.check(receiver.feed(packet(1, b), ANOTHER_PORT, 1.4), None)
        self.check(receiver.active_peer, ANOTHER_PORT)
        self.check(receiver.feed(packet(1, b, 1364), ANOTHER_PORT, 1.45).jpeg, b)

    def test_cli_saves_exact_bytes_when_fake_socket_yields_one_frame(self):
        jpeg = b"\xff\xd8test output\xff\xd9"
        with tempfile.TemporaryDirectory() as path:
            with (
                patch("sys.argv", ["receiver", "--port", "6000", "--output-dir", path, "--limit", "1"]),
                patch.object(video.socket, "socket") as factory,
                patch("sys.stdout", new_callable=io.StringIO) as stdout,
            ):
                sock = factory.return_value.__enter__.return_value
                sock.recvfrom.return_value = (packet(8, jpeg), PEER)
                self.check(video.main(), 0)
                self.check(sock.bind.call_args.args, (("0.0.0.0", 6000),))
                self.check(json.loads(stdout.getvalue())["completed_frames"], 1)
            self.check((Path(path) / "frame_00000001_00000008.jpg").read_bytes(), jpeg)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ReceiverTests)
    result = unittest.TextTestRunner().run(suite)
    print(json.dumps({
        "tests": result.testsRun,
        "checks": sum(ReceiverTests.assertions.values()),
        "checks_by_test": ReceiverTests.assertions,
        "pass": result.wasSuccessful(),
    }))
    raise SystemExit(not result.wasSuccessful())
