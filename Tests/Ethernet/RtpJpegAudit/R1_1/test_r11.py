"""Supplementary U0-R1.1 tests. The separate R1 gate remains frozen."""
from control_contract import Address, Config, H4_PROFILE, Mailbox, Mode, Operation, startup_config
from frame_source import FrameSource
from lifecycle_model import Network, Resources
from test_r1 import ASSERTIONS, CountedCase, ECHO, HTTP, LOCAL, PEER, RTP, ip, make_jpeg


def handoff(source, tick, data, epoch=7):
    command = source.request()
    if command is None:
        raise RuntimeError("expected one eligible frame request")
    identity = (epoch, command)
    if not (source.offer(command, identity, data, tick)
            and source.return_sent(identity) and source.return_ack(identity)
            and source.consumed_sent(identity)):
        raise RuntimeError("frame return did not complete")


class FramePathTests(CountedCase):
    def test_wait_then_activate_without_stop_latch(self):
        net = Network(Resources())
        self.check(net.start(RTP, 0), True)
        self.check((net.frames.state, net.frames.request()), ("PAUSED", None))
        net.advance(100, LOCAL)
        net.advance(200, LOCAL)
        self.check((net.state, net.frames.state, net.frames.request()), ("WAIT_ARP", "PAUSED", None))
        net.advance(250, LOCAL, arp_ready=True)
        self.check((net.state, net.frames.state, net.frames.request()), ("RUNNING", "ACTIVE", 1))

    def test_pause_late_offer_must_return_before_resume(self):
        source = FrameSource()
        self.check(source.begin(), True)
        self.check(source.resume(), True)
        command = source.request()
        source.pause()
        self.check(source.cancel_request(), command)
        self.check(source.cancel_request(), None)
        self.check((source.resume(), source.request()), (False, None))
        self.check(source.offer(command, (1, 1), b"late", 42), True)
        self.check(source.return_sent((1, 1)), True)
        self.check(source.return_ack((2, 1)), False)
        self.check(source.return_ack((1, 1)), True)
        self.check(source.consumed_sent((1, 1)), True)
        self.check(source.resume(), True)
        self.check((source.acquire(), source.request()), (None, command + 1))

    def test_pause_after_copy_discards_candidate_and_drains_cancellation(self):
        source = FrameSource()
        source.begin()
        source.resume()
        command = source.request()
        self.check(source.offer(command, (1, 2), b"copy", 10), True)
        source.pause()
        self.check(source.copied, None)
        self.check(source.return_sent((1, 2)), True)
        self.check(source.return_ack((1, 2)), True)
        self.check(source.consumed_sent((1, 2)), True)
        self.check(source.resume(), True)
        self.check(source.acquire(), None)
        command = source.request()
        source.pause()
        self.check(source.offer(command, None, b"", 0), True)
        self.check(source.consumed_sent(None), True)
        self.check((source.resume(), source.request()), (True, command + 1))

    def test_pause_preserves_pin_until_release_and_stop_has_no_implicit_resume(self):
        source = FrameSource()
        source.begin()
        source.resume()
        handoff(source, 0, b"first")
        (frame, lease) = source.acquire()
        source.pause()
        self.check((frame.jpeg, frame.offer_ms, source.retired), (b"first", 0, False))
        self.check(source.resume(), False)
        self.check(source.release(lease + 1), False)
        source.stop()
        self.check((source.resume(), source.begin(), source.request()), (False, False, None))
        self.check(source.release(lease), True)
        self.check(source.release(lease), False)
        self.check((source.begin(), source.state, source.request()), (True, "PAUSED", None))
        source.resume()
        handoff(source, 12, b"second")
        self.check(source.acquire()[1], lease + 1)
        self.check(source.release(lease), False)

    def test_offer_timestamp_reaches_rtp_after_copy_and_return(self):
        net = Network(Resources(), seed_timestamp=lambda: 0xFFFFFFF0)
        net.start(RTP, 0)
        net.advance(1, LOCAL, arp_ready=True)
        source = net.frames
        jpeg = bytearray(make_jpeg(20))
        command = source.request()
        self.check(source.offer(command, (2, 3), jpeg, 0xFFFFFFFE), True)
        jpeg[:] = b"\0" * len(jpeg)
        self.check(net.consume_offer(50), None)
        self.check(source.return_sent((2, 3)), True)
        self.check(source.return_ack((2, 3)), True)
        self.check(net.consume_offer(100), None)
        self.check(source.consumed_sent((2, 3)), True)
        extent, stamp = net.consume_offer(200)
        self.check((extent.scan_bytes, stamp, net.r.pinned), (20, 0xFFFFFFF0, make_jpeg(20)))
        net.frame_completed()
        handoff(source, 1, make_jpeg(30))
        self.check(net.consume_offer(2100)[1], 254)
        net.frame_completed()
        handoff(source, 1, make_jpeg(40))
        self.check((net.consume_offer(3200), source.retired), (None, True))
        handoff(source, 0, make_jpeg(50))
        self.check(net.consume_offer(3210), None)
        self.check((net.error, net.state, source.retired), ("offer-clock", "STOPPING", True))

    def test_profile_rejects_matching_size_and_offsets_with_wrong_markers(self):
        net = Network(Resources())
        net.start(RTP, 0)
        net.advance(1, LOCAL, arp_ready=True)
        h4 = make_jpeg(20)
        same_size_wrong_app = h4[:3] + b"\xe1" + h4[4:]
        wrong_identifier = h4[:6] + b"ABCD" + h4[10:]
        different_overhead = make_jpeg(20, b"")
        for tick, bad in enumerate((same_size_wrong_app, wrong_identifier, different_overhead)):
            handoff(net.frames, tick, bad)
            self.check((net.consume_offer(100 + tick), net.frames.retired, net.r.pinned), (None, True, None))
        handoff(net.frames, 3, h4)
        self.check(net.consume_offer(104)[0].max_scan_bytes, 60815)


class TransportTests(CountedCase):
    def test_poll_and_scheduler_gap_never_create_arp_retries(self):
        net = Network(Resources())
        net.start(RTP, 0)
        net.advance(1, LOCAL)
        for now in (2, 2, 1999, 2000, 2001, 2999):
            net.advance(now, LOCAL)
        self.check((net.arp.begin_attempts, net.arp.requests), (1, 1))
        net.arp.timer()
        net.advance(3000, LOCAL)
        self.check((net.arp.begin_attempts, net.arp.requests), (1, 2))
        net.advance(3001, LOCAL)
        self.check((net.error, net.frames.state), ("arp-timeout", "STOPPED"))
        self.check(net.finish_stop(3002), True)
        net.arp.timer()
        self.check(net.arp.requests, 2)

    def test_existing_pending_arp_is_joined_then_lwip_retries(self):
        net = Network(Resources())
        net.start(RTP, 0)
        net.arp.observe_pending(age=2)
        net.advance(100, LOCAL)
        self.check((net.arp.begin_attempts, net.arp.requests, net.arp.age), (0, 0, 2))
        net.arp.timer()
        net.advance(1200, LOCAL)
        self.check((net.arp.begin_attempts, net.arp.requests, net.arp.age), (0, 1, 3))
        net.advance(1201, LOCAL, arp_ready=True)
        net.arp.timer()
        self.check((net.state, net.arp.requests), ("RUNNING", 1))

    def test_tcp_5004_connect_and_close_only_in_ready_echo(self):
        for config in (HTTP, RTP, ECHO):
            net = Network(Resources())
            self.check(net.start(config, 0), True)
            self.check(net.tcp_command(Operation.CONNECT, PEER), False)
            net.advance(1, LOCAL, arp_ready=True)
            is_echo = config.mode == Mode.ECHO
            self.check(net.tcp_command(Operation.CONNECT, PEER), is_echo)
            self.check(net.tcp_client, (PEER, 5004) if is_echo else None)
            self.check(net.tcp_command(Operation.CONNECT, PEER), False)
            self.check(net.tcp_command(Operation.CLOSE_CLIENT), is_echo)
            self.check(net.tcp_client, None)
            self.check(net.tcp_command(Operation.CONNECT, PEER), is_echo)
            self.check(net.stop(2), True)
            self.check(net.tcp_command(Operation.CLOSE_CLIENT), False)
            self.check(net.tcp_client, None)

    def test_recovery_snapshot_survives_retire_and_new_epoch_uses_new_seed(self):
        config = Config(Address.FALLBACK, Mode.RTP, ip("192.168.50.19"), 60000)
        sender_payload = bytearray(config.pack())
        mailbox = Mailbox()
        mailbox.put(19, Operation.START, 0, 2, sender_payload)
        sender_payload[:] = bytes(len(sender_payload))
        header, copied = mailbox.get()
        original = startup_config(header[1], header[2], copied)
        net = Network(Resources(), seed_timestamp=iter((5, 90000)).__next__)
        net.start(original, 0)
        net.advance(2, LOCAL, arp_ready=True)
        handoff(net.frames, 100, make_jpeg(15))
        self.check(net.consume_offer(3)[1], 5)
        net.advance(4)
        self.check((net.state, net.successor, net.rtp_clock), ("STOPPING", (config.pack(), True), None))
        self.check(net.stop(5, HTTP), False)
        self.check(net.finish_stop(10), True)
        net.advance(509, LOCAL, arp_ready=True)
        self.check((net.state, net.config, net.r.udp), ("RECOVERY_WAIT", None, set()))
        net.advance(510, LOCAL, arp_ready=True)
        self.check((net.state, net.epoch, net.config, net.config.profile), ("RUNNING", 2, config, H4_PROFILE))
        self.check((net.r.udp, net.active_snapshot), ({"dhcp", "rtp"}, config.pack()))
        handoff(net.frames, 110, make_jpeg(15))
        self.check(net.consume_offer(512)[1], 90000)

    def test_explicit_stop_cancels_snapshot_after_retirement(self):
        net = Network(Resources())
        net.start(RTP, 0)
        net.advance(2, LOCAL, arp_ready=True)
        net.advance(3)
        self.check(net.finish_stop(10), True)
        self.check(net.stop(11), True)
        net.advance(600, LOCAL, arp_ready=True)
        self.check((net.state, net.successor, net.r.udp), ("READY", None, set()))


def setUpModule():
    ASSERTIONS.clear()
