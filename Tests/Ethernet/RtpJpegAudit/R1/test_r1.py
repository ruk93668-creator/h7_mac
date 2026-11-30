"""Counted design checks, separate from the frozen 21 U0 tests."""
from ipaddress import IPv4Address
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from control_contract import (Address, CONFIG, ENVELOPE_BYTES, HEADER, LEGACY, Mailbox, Mode,
                              Operation, SERVICES, Config, session_seed, startup_config, validate_peer)
from jpeg_markers import parse
from jpeg_capacity import JPEG_CAPACITY, H4_MAX_SCAN, Extent, admit_jpeg
from lifecycle_model import Interface, Network, Resources
from rtp_model import jpeg_segment, rebuild_jpeg


def ip(text):
    return int(IPv4Address(text))


LOCAL = Interface(ip("192.168.50.2"), ip("255.255.255.0"))
PEER = ip("192.168.50.1")
RTP = Config(Address.DHCP, Mode.RTP, PEER, 5006)
HTTP = Config(Address.STATIC, Mode.HTTP)
ECHO = Config(Address.DHCP, Mode.ECHO)
TABLES = bytes([8, 12] * 64)
JFIF = jpeg_segment(0xE0, bytes.fromhex("4a46494600010100000100010000"))
ASSERTIONS = {}


def make_jpeg(scan_bytes, app=JFIF, kind=0):
    # Marker boundary vectors, intentionally without a pixel decoding claim.
    canonical = rebuild_jpeg(SimpleNamespace(dimensions=(320, 240), kind=kind, tables=TABLES),
                             b"\x11" * scan_bytes)
    if app == JFIF and scan_bytes and kind == 0:
        markers = parse(canonical).markers
        head = b"".join(canonical[item.offset:item.end] for code in (0xDB, 0xC4, 0xC0, 0xDA)
                        for item in markers if item.code == code)
        return canonical[:2] + app + head + canonical[-scan_bytes-2:]
    return canonical[:2] + app + canonical[2:]


class CountedCase(unittest.TestCase):
    def counted(self):
        name = self.id()
        ASSERTIONS[name] = ASSERTIONS.get(name, 0) + 1

    def check(self, actual, expected):
        self.counted()
        self.assertEqual(actual, expected)

    def rejects(self, error, call, *args, **kwargs):
        self.counted()
        with self.assertRaises(error):
            call(*args, **kwargs)


class CapacityTests(CountedCase):
    def test_complete_frame_at_capacity(self):
        for prefix_bytes in (0, 8, 18, 100, 2000):
            application = b"" if prefix_bytes == 0 else jpeg_segment(0xFE, b"\x12" * (prefix_bytes-4))
            small = admit_jpeg(make_jpeg(1, application))
            exact = make_jpeg(small.max_scan_bytes, application)
            extent = admit_jpeg(exact)
            self.check(len(exact), JPEG_CAPACITY)
            self.check(extent.scan_bytes, JPEG_CAPACITY - 607 - prefix_bytes)
            self.check(extent.max_scan_bytes, extent.scan_bytes)
            self.rejects(ValueError, admit_jpeg, make_jpeg(extent.scan_bytes + 1, application))

    def test_h4_60815_accepted_and_60816_rejected(self):
        data = make_jpeg(60815)
        self.check(len(data), 61440)
        self.check(H4_MAX_SCAN, 60815)
        self.check(admit_jpeg(data, h4=True), Extent(61440, 623, 61438))
        over = make_jpeg(60816)
        self.check(len(over), 61441)
        self.rejects(ValueError, admit_jpeg, over, h4=True)
        self.rejects(ValueError, admit_jpeg, make_jpeg(60815, b""), h4=True)

    def test_invalid_marker_eoi_and_truncation(self):
        data = make_jpeg(5)
        markup = admit_jpeg(data)
        for bad in (data[:-1], data[:-2], data + b"\0", data[:4] + b"\xff\xff" + data[6:],
                    data[:2]+b"\xff\x01"+data[2:], data[:2]+b"\xff\xe1\x00\x01"+data[2:],
                    data[:markup.start]+b"\xff\xd1"+data[markup.start:],
                    data[:-2]+jpeg_segment(0xFE, b"trailing")+data[-2:],
                    data[:markup.start]+b"\xff\xff\x00"+data[markup.start:], make_jpeg(0), make_jpeg(2, kind=1)):
            self.rejects(ValueError, admit_jpeg, bad)

    def test_size_arithmetic_cannot_wrap_or_accept_empty_extent(self):
        for bad in ((0, 2, 3), (61441, 623, 61439), (2**32 + 8, 2, 4), (61440, -1, 61438),
                    (61440, 623, 623), (61440, 623, 2**32), (61440, 623, 61439)):
            self.rejects(ValueError, Extent, *bad)

    def test_frozen_h4_extents(self):
        audit = Path(__file__).resolve().parents[1] / "h4_100_frames.json"
        records = json.loads(audit.read_bytes())["frame_records"]
        self.check(len(records), 100)
        for frame in records:
            eoi = frame["markers"][-1]
            start = next(marker["end"] for marker in frame["markers"] if marker["marker"] == "SOS")
            extent = Extent(frame["jpeg_bytes"], start, eoi["offset"])
            self.check((frame["type"], frame["size"]), (0, [320, 240]))
            self.check((eoi["marker"], eoi["end"]), ("EOI", frame["jpeg_bytes"]))
            self.check((extent.start, extent.max_scan_bytes), (623, 60815))


class ControlTests(CountedCase):
    def test_fixed_value_copy_and_command_identity(self):
        mailbox = Mailbox()
        original = bytearray(RTP.pack())
        self.check(original.hex(), "011001020132a8c08e13010000000000")
        self.check((HEADER.size, CONFIG.size, ENVELOPE_BYTES), (16, 16, 32))
        mailbox.put(29, Operation.START, 0, 2, original)
        original[:] = bytes(CONFIG.size)
        del original
        header, payload = mailbox.get()
        self.check(header, (29, Operation.START, 0, 2))
        self.check(startup_config(header[1], header[2], payload), RTP)

    def test_legacy_argument_and_queue_order(self):
        mailbox = Mailbox()
        for command, arg in enumerate((0, 0x101, 2, PEER), 1):
            operation = Operation.CONNECT if command == 4 else Operation.START
            mailbox.put(command, operation, arg, 2)
        self.rejects(BufferError, mailbox.put, 5, Operation.STOP, 0, 2)
        for request in (Config(Address.STATIC, Mode.ECHO), Config(Address.DHCP, Mode.HTTP), Config(Address.FALLBACK, Mode.ECHO)):
            (_, operation, arg, _), payload = mailbox.get()
            self.check(startup_config(operation, arg, payload), request)
        self.check(mailbox.get(), ((4, Operation.CONNECT, PEER, 2), LEGACY))
        self.rejects(ValueError, mailbox.put, 0, Operation.STOP, 0, 2)
        for requester in (5, 6):
            self.rejects(ValueError, mailbox.put, 5, Operation.STOP, 0, requester)

    def test_reject_payload_version_size_flags_and_conflicts(self):
        for offset, value in ((0, 2), (1, 15), (2, 4), (3, 7), (10, 2), (11, 1), (15, 1)):
            bad = bytearray(RTP.pack())
            bad[offset] = value
            self.rejects(ValueError, Config.unpack, bad)
        self.rejects(ValueError, Config.unpack, RTP.pack()[:-1])
        self.rejects(ValueError, startup_config, Operation.STOP, 0, RTP.pack())
        self.rejects(ValueError, startup_config, Operation.RESTART, 0x100, RTP.pack())
        self.rejects(ValueError, startup_config, Operation.START, 0x104, LEGACY)
        self.rejects(ValueError, startup_config, Operation.START, 0x103, LEGACY)
        for config in (Config(Address.DHCP, Mode.RTP, PEER, 0), Config(Address.DHCP, Mode.RTP, PEER, 65536),
                       Config(Address.DHCP, Mode.RTP, 0, 5006), Config(Address.DHCP, Mode.HTTP, PEER, 1)):
            self.rejects(ValueError, config.pack)

    def test_ipv4_and_mask_policy_before_arp(self):
        for target in ("0.0.0.0", "0.5.1.1", "224.0.0.1", "239.1.1.1", "127.0.0.1",
                       "192.168.50.2", "192.168.50.0", "192.168.50.255", "192.168.51.1",
                       "240.1.1.1", "255.255.255.255"):
            self.rejects(ValueError, validate_peer, LOCAL.ip, LOCAL.mask, ip(target))
        for mask in ("0.0.0.0", "255.0.255.0", "255.255.255.254", "255.255.255.255"):
            self.rejects(ValueError, validate_peer, LOCAL.ip, ip(mask), PEER)
        self.rejects(ValueError, validate_peer, ip("192.168.50.0"), LOCAL.mask, PEER)
        self.check(validate_peer(LOCAL.ip, LOCAL.mask, PEER), None)
        self.check(validate_peer(LOCAL.ip, ip("255.255.255.252"), PEER), None)

    def test_session_entropy_and_new_ssrc(self):
        words = iter([0, 1, 2, 0xDEADBEEF, 0x12345678])
        self.check(session_seed(words.__next__, 1), (2, 0xBEEF, 0x12345678))
        self.rejects(ValueError, session_seed, lambda: 9, 9)
        self.rejects(ValueError, session_seed, lambda: 0)
        self.rejects(StopIteration, session_seed, iter([233]).__next__)
        self.rejects(ValueError, session_seed, iter([233, 1, 2**32]).__next__)


class LifecycleTests(CountedCase):
    def setUp(self):
        self.r = Resources()
        self.net = Network(self.r)

    def running(self, config=RTP):
        self.check(self.net.start(config, 0), True)
        self.net.advance(1, LOCAL, arp_ready=True)
        self.check(self.net.state, "RUNNING")

    def test_mode_matrix_and_tcp_control(self):
        expected = {Mode.HTTP: (80, 0, 0, False, set()), Mode.RTP: (0, 0, 0, True, {"rtp"}),
                    Mode.ECHO: (0, 5003, 5005, False, {"echo"})}
        for mode, row in expected.items():
            cfg = Config(Address.STATIC, mode, PEER, 5006) if mode == Mode.RTP else Config(Address.STATIC, mode)
            self.running(cfg)
            service = SERVICES[mode]
            self.check((service.http_port, service.control_port, service.echo_port, service.rtp, self.r.udp), row)
            self.check(self.net.start(HTTP, 3), False)
            self.check(self.net.stop(4), True)
            self.check(self.net.finish_stop(5), True)
            self.check(self.r.udp, set())
        self.check(self.r.created, ["rtp", "echo"])
        self.check(self.r.retired, ["rtp", "echo"])

    def test_dhcp_plus_rtp_consumes_two_slots(self):
        self.running()
        self.check(self.r.udp, {"dhcp", "rtp"})
        self.check(self.r.open_udp("other"), False)
        self.rejects(RuntimeError, self.r.open_udp, "rtp")
        self.net.stop(2)
        self.check(self.r.udp, {"dhcp"})
        self.check(self.net.finish_stop(3), True)
        self.check(self.r.retired, ["rtp", "dhcp"])

    def test_udp_allocation_failure_rolls_back_only_owned_resources(self):
        self.check(self.r.open_udp("foreign"), True)
        self.check(self.net.start(RTP, 0), True)
        self.net.advance(1, LOCAL, arp_ready=True)
        self.check((self.net.error, self.net.state), ("rtp-slot", "STOPPING"))
        self.check(self.net.acquire(b"jpeg"), False)
        self.check(self.net.finish_stop(2), True)
        self.check(self.r.udp, {"foreign"})
        self.check(self.r.retired, ["dhcp"])

    def test_static_pcb_failure_followed_by_explicit_retry(self):
        static = Config(Address.STATIC, Mode.RTP, PEER, 5006)
        self.r.fail_rtp = True
        self.check(self.net.start(static, 0), True)
        self.net.advance(1, LOCAL)
        self.check(self.net.error, "rtp-slot")
        self.check(self.net.finish_stop(2), True)
        self.check(self.r.created, [])
        self.r.fail_rtp = False
        self.running(static)

    def test_arp_wait_no_frames_then_success(self):
        self.check(self.net.start(RTP, 0), True)
        self.net.advance(15)
        self.check(self.r.udp, {"dhcp"})
        self.net.advance(100, LOCAL)
        self.check(self.net.state, "WAIT_ARP")
        self.check(self.net.acquire(b"jpeg"), False)
        for now in (1100, 2100):
            self.net.arp.timer()
            self.net.advance(now, LOCAL)
        self.net.advance(3099, LOCAL)
        self.check((self.net.arp.begin_attempts, self.net.arp.requests), (1, 3))
        self.net.advance(3099, LOCAL, arp_ready=True)
        self.check(self.net.state, "RUNNING")
        self.check(self.net.acquire(b"jpeg"), True)

    def test_timeout_and_arp_cancellation(self):
        self.check(self.net.start(RTP, 0), True)
        self.net.advance(45000)
        self.check(self.net.error, "ip-timeout")
        self.check(self.net.finish_stop(45001), True)
        self.check(self.net.start(RTP, 45002), True)
        self.net.advance(45100, LOCAL)
        self.net.advance(48100, LOCAL, arp_ready=True)
        self.check(self.net.error, "arp-timeout")
        self.check(self.net.finish_stop(48101), True)
        self.check(self.net.start(RTP, 48102), True)
        self.net.advance(48103, LOCAL)
        self.check(self.net.stop(48104), True)
        self.check(self.net.finish_stop(48105), True)
        self.check(self.r.udp, set())
        self.check(self.r.created.count("rtp"), 2)
        self.check(self.r.retired.count("rtp"), 2)

    def test_link_loss_then_new_session_only_after_retirement(self):
        self.running()
        self.check(self.net.acquire(b"jpeg"), True)
        self.net.advance(10)
        self.check((self.net.state, self.net.error), ("STOPPING", "epoch-invalid"))
        self.check(self.r.released, 1)
        self.check(self.net.start(RTP, 10), False)
        self.check(self.net.finish_stop(11), True)
        self.check(self.net.state, "RECOVERY_WAIT")
        self.net.advance(511, LOCAL, arp_ready=True)
        self.check(self.net.epoch, 2)
        self.net.advance(512)
        self.check(self.net.finish_stop(513), True)
        self.check(self.net.state, "READY")

    def test_address_or_mask_change_revalidates_subnet(self):
        self.running()
        off_subnet = Interface(ip("192.168.51.2"), LOCAL.mask)
        self.net.advance(2, off_subnet, arp_ready=True)
        self.check(self.net.finish_stop(3), True)
        self.net.advance(503, off_subnet)
        self.check(self.net.error, "invalid-subnet")
        self.check(self.net.finish_stop(504), True)
        self.check(self.r.created.count("rtp"), 1)
        self.check(self.r.udp, set())
        self.running()
        narrower = Interface(LOCAL.ip, ip("255.255.255.252"))
        self.net.advance(2, narrower, arp_ready=True)
        self.check(self.net.state, "STOPPING")
        self.check(self.net.finish_stop(3), True)
        self.net.advance(503, narrower, arp_ready=True)
        self.check(self.net.epoch, 3)

    def test_value_copy_netif_ownership_and_ordered_restart(self):
        self.running()
        frame = bytearray(b"jpeg-data")
        self.check(self.net.acquire(frame), True)
        self.check(self.net.acquire(b"another"), False)
        self.check(self.net.send(memoryview(frame), destination="arp"), True)
        self.check(self.net.send(memoryview(frame)), True)
        self.r.borrowed = True
        self.r.dma_can_stop = False
        self.check(self.net.stop(3, HTTP), True)
        frame[:] = b"over-write"  # safe immediately after releasing the private pin
        self.check(self.r.arp_refs, [b"jpeg-data"])
        self.check(self.r.dma, [b"jpeg-data"])
        self.check(self.net.stop(4, ECHO), False)
        self.check(self.net.send(b"no"), False)
        self.check(self.net.finish_stop(5), False)
        self.check(self.r.arp_refs, [b"jpeg-data"])
        self.r.borrowed = False
        self.check(self.net.finish_stop(6), False)
        self.check((self.r.arp_refs, self.r.udp, self.r.dma), ([], set(), [b"jpeg-data"]))
        self.check(self.net.start(HTTP, 6), False)
        self.r.dma_can_stop = True
        self.check(self.net.finish_stop(7), True)
        self.net.advance(8, LOCAL)
        self.check((self.net.state, self.net.config, self.r.released, self.r.dma), ("RUNNING", HTTP, 1, []))

    def test_fault_holds_uncertain_resources_and_explicit_stop_retries(self):
        self.running()
        self.check(self.net.acquire(b"frame"), True)
        self.check(self.net.send(b"sent"), True)
        self.r.dma_can_stop = False
        self.check(self.net.stop(2, HTTP), True)
        self.check(self.net.finish_stop(130002), False)
        self.check((self.net.state, self.net.error), ("STOP_FAULT", "retire-timeout"))
        self.check(self.r.dma, [b"sent"])
        self.check(self.net.start(ECHO, 130003), False)
        self.check(self.net.stop(130003), True)
        self.r.dma_can_stop = True
        self.check(self.net.finish_stop(130004), True)
        self.check(self.net.state, "READY")
        self.check((self.r.retired, self.r.released, self.r.dma), (["rtp", "dhcp"], 1, []))

    def test_mac_hard_stop_error_blocks_restart_until_retry(self):
        self.running()
        self.check(self.net.acquire(b"frame"), True)
        self.check(self.net.send(b"old epoch"), True)
        self.r.dma_error = True
        self.check(self.net.stop(2, HTTP), True)
        self.check(self.net.finish_stop(3), False)
        self.check((self.net.state, self.net.error), ("STOP_FAULT", "dma-stop"))
        self.check((self.r.udp, self.r.dma), (set(), [b"old epoch"]))
        self.check(self.net.start(HTTP, 4), False)
        self.r.dma_error = False
        self.check(self.net.stop(5), True)
        self.check(self.net.finish_stop(6), True)
        self.check((self.net.state, self.r.dma, self.r.released), ("READY", [], 1))

    def test_stop_cancels_deferred_recovery_and_repeated_stop_is_safe(self):
        self.running()
        self.net.advance(3)
        self.check(self.net.stop(4), True)
        self.check(self.net.stop(5), True)
        self.check(self.net.deadline, 130003)
        self.check(self.net.finish_stop(6), True)
        self.check(self.net.state, "READY")
        self.check(self.net.stop(7), True)
        self.check(self.r.retired, ["rtp", "dhcp"])

    def test_local_send_failure_and_release_once(self):
        self.running()
        self.check(self.net.acquire(b"jpeg"), True)
        self.check(self.net.send(b"prefix"), True)
        self.check(self.net.send(b"not sent", destination="error"), False)
        self.check(self.net.send(b"no-more"), False)
        self.check(self.r.released, 1)
        self.net.stop(2)
        self.check(self.net.finish_stop(3), True)
        self.check(self.r.released, 1)

    def test_completed_frame_releases_pin_and_keeps_owning_datagram(self):
        self.running()
        first = bytearray(b"first")
        self.check(self.net.acquire(first), True)
        self.check(self.net.send(memoryview(first)), True)
        self.net.frame_completed()
        first[:] = b"again"
        self.check((self.r.released, self.r.pinned, self.r.dma), (1, None, [b"first"]))
        self.check(self.net.acquire(first), True)
        self.check(self.net.stop(2), True)
        self.check(self.net.finish_stop(3), True)
        self.check((self.r.released, self.r.udp, self.r.dma), (2, set(), []))

    def test_resolved_cache_loss_and_busy_retry(self):
        self.running()
        self.check(self.net.acquire(b"frame"), True)
        self.check(self.net.send(b"part", destination="busy"), False)
        self.check((self.r.released, self.r.dma), (0, []))
        self.check(self.net.send(b"part"), True)
        self.check(self.net.send(b"next", destination="busy"), False)
        self.check(self.net.send(b"next", destination="busy"), False)
        self.check((self.r.released, self.r.dma), (1, [b"part"]))
        self.net.advance(20, LOCAL, arp_ready=False)
        self.check(self.net.state, "STOPPING")
        self.check(self.net.acquire(b"next frame"), False)
        self.check(self.net.finish_stop(21), True)
        self.check(self.net.state, "RECOVERY_WAIT")
        self.net.advance(521, LOCAL, arp_ready=True)
        self.check(self.net.epoch, 2)

    def test_invalid_restart_does_not_stop_running_mode(self):
        self.running()
        self.rejects(ValueError, self.net.stop, 2, Config(Address.DHCP, Mode.RTP, PEER, 0))
        self.check((self.net.state, self.r.udp), ("RUNNING", {"rtp", "dhcp"}))
