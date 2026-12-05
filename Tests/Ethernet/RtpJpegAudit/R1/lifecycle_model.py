"""Ownership and ordering model. No sockets, packetizer or production PCB."""
from dataclasses import dataclass

from arp_resolution import ArpResolution
from control_contract import Address, Config, Mode, Operation, SERVICES, unicast, validate_peer
from frame_source import FrameSource, OfferDiscontinuity, RtpOfferClock

UDP_SLOTS = 2
IP_TIMEOUT_MS = 45000
ARP_TIMEOUT_MS = 3000
RETIRE_TIMEOUT_MS = 130000
RECOVERY_COOLDOWN_MS = 500


@dataclass(frozen=True)
class Interface:
    ip: int
    mask: int


class Resources:
    def __init__(self):
        self.udp = set()
        self.created = []
        self.retired = []
        self.arp_refs = []
        self.dma = []
        self.pinned = None
        self.borrowed = False
        self.released = 0
        self.fail_rtp = False
        self.dma_can_stop = True
        self.dma_error = False

    def open_udp(self, name):
        if name in self.udp:
            raise RuntimeError("duplicate PCB")
        if len(self.udp) == UDP_SLOTS or (name == "rtp" and self.fail_rtp):
            return False
        self.udp.add(name)
        self.created.append(name)
        return True

    def close_udp(self, name):
        self.udp.remove(name)
        self.retired.append(name)

    def release(self):
        if self.pinned is not None:
            self.pinned = None
            self.released += 1


class Network:
    def __init__(self, resources, seed_timestamp=lambda: 0):
        self.r = resources
        self.seed_timestamp = seed_timestamp  # Deterministic injection for offline tests.
        self.rtp_clock = None
        self.state = "READY"
        self.config = None
        self.active_snapshot = None
        self.frames = FrameSource()
        self.frame_lease = None
        self.tcp_client = None
        self.successor = None
        self.interface = None
        self.services = None
        self.epoch = 0
        self.error = None
        self.deadline = 0
        self.arp = ArpResolution()
        self.recovery_available = False
        self.retry_pending = False
        self.rtp_owned = False
        self.echo_owned = False
        self.dhcp_owned = False

    def start(self, config, now, *, automatic=False):
        if self.state != "READY":
            return False
        self.active_snapshot = config.pack()
        self.config = Config.unpack(self.active_snapshot)
        self.services = SERVICES[self.config.mode]
        if self.config.mode != Mode.ECHO and not self.frames.begin():
            raise RuntimeError("previous frame source was not retired")
        if not automatic:
            self.error = None
            self.recovery_available = True
        self.deadline = now + IP_TIMEOUT_MS
        self.arp = ArpResolution()
        if config.address != Address.STATIC:
            if not self.r.open_udp("dhcp"):
                self.fail("dhcp-slot", now)
                return False
            self.dhcp_owned = True
        self.state = "WAIT_IP"
        return True

    def advance(self, now, interface=None, *, arp_ready=None):
        if self.state == "RECOVERY_WAIT":
            if now < self.deadline:
                return
            snapshot, _ = self.successor
            self.successor = None
            self.state = "READY"
            self.start(Config.unpack(snapshot), now, automatic=True)
        if self.state in ("WAIT_IP", "WAIT_ARP") and now >= self.deadline:
            self.fail("ip-timeout" if self.state == "WAIT_IP" else "arp-timeout", now)
            return
        session_invalid = interface != self.interface or (self.state == "RUNNING" and
                                                          self.rtp_owned and arp_ready is False)
        if self.state in ("WAIT_ARP", "RUNNING") and session_invalid:
            self.invalidate("epoch-invalid", now)
            return
        if self.state == "WAIT_IP" and interface is not None:
            self.interface = interface
            if self.config.mode == Mode.RTP:
                try:
                    validate_peer(interface.ip, interface.mask, self.config.peer)
                except ValueError:
                    self.fail("invalid-subnet", now)
                    return
                if not self.r.open_udp("rtp"):
                    self.fail("rtp-slot", now)
                    return
                self.rtp_owned = True
                self.state = "WAIT_ARP"
                self.deadline = now + ARP_TIMEOUT_MS
            elif self.services.echo_port:
                if not self.r.open_udp("echo"):
                    self.fail("echo-slot", now)
                    return
                self.echo_owned = True
        if self.state == "WAIT_ARP" and not arp_ready:
            self.arp.begin()
            return
        if self.state in ("WAIT_IP", "WAIT_ARP") and self.interface is not None:
            self.arp.resolved()
            if self.rtp_owned:
                try:
                    self.rtp_clock = RtpOfferClock(self.seed_timestamp())
                except (ValueError, StopIteration):
                    self.fail("rtp-seed", now)
                    return
                if not self.frames.resume():
                    self.fail("frame-source", now)
                    return
            self.state = "RUNNING"
            self.epoch += 1

    def invalidate(self, reason, now):
        if self.recovery_available:
            self.successor = (self.active_snapshot, True)
            self.recovery_available = False
        self.fail(reason, now)

    def tcp_command(self, operation, peer=None):
        if self.state != "RUNNING" or not self.services.tcp_client_port:
            return False
        if operation == Operation.CONNECT:
            if peer is None or not unicast(peer) or self.tcp_client is not None:
                return False
            self.tcp_client = (peer, self.services.tcp_client_port)
            return True
        if operation == Operation.CLOSE_CLIENT:
            self.tcp_client = None
            return True
        return False

    def consume_offer(self, now):
        if self.state != "RUNNING" or self.rtp_clock is None or self.r.pinned is not None:
            return None
        offer = self.frames.acquire()
        if offer is None:
            return None
        frame, lease = offer
        try:
            admitted = self.rtp_clock.admit(self.config, frame)
        except OfferDiscontinuity:
            self.frames.release(lease)
            self.invalidate("offer-clock", now)
            return None
        except ValueError:
            self.frames.release(lease)
            return None
        if admitted is None:
            self.frames.release(lease)
            return None
        self.frame_lease = lease
        self.r.pinned = frame.jpeg
        return admitted

    def acquire(self, jpeg):
        """Inject pre-owned bytes in the transport-only R1 tests."""
        if self.state != "RUNNING" or not self.rtp_owned or self.r.pinned is not None:
            return False
        self.r.pinned = jpeg
        return True

    def frame_completed(self):
        if self.frame_lease is not None:
            self.frames.release(self.frame_lease)
            self.frame_lease = None
        self.retry_pending = False
        self.r.release()

    def send(self, fragment, *, destination="dma"):
        if self.state != "RUNNING" or not self.rtp_owned or self.r.pinned is None:
            return False
        if destination == "arp":
            self.r.arp_refs[:] = [bytes(fragment)]  # Race after ARP readiness check.
        elif destination == "dma":
            self.r.dma.append(bytes(fragment))
        elif destination == "busy" and not self.retry_pending:
            self.retry_pending = True
            return False
        else:
            self.frame_completed()  # Failure abandons the remaining fragments.
            return False
        self.retry_pending = False
        return True

    def fail(self, reason, now):
        self.error = reason
        self._begin_stop(now)

    def stop(self, now, restart=None):
        # Structural validation before disrupting the old mode.
        snapshot = None if restart is None else restart.pack()
        if snapshot is not None and self.state in ("STOPPING", "STOP_FAULT"):
            return False
        self.successor = None if snapshot is None else (snapshot, False)
        if self.state in ("READY", "RECOVERY_WAIT"):
            self.state = "READY"
            self.successor = None
            return snapshot is None or self.start(Config.unpack(snapshot), now)
        self._begin_stop(now)
        return True

    def _begin_stop(self, now):
        if self.state == "STOPPING":
            return
        self.state = "STOPPING"
        self.deadline = now + RETIRE_TIMEOUT_MS
        self.frames.stop()
        self.frame_completed()
        self.rtp_clock = None
        self.tcp_client = None
        if self.rtp_owned:
            self.r.close_udp("rtp")
            self.rtp_owned = False
        if self.echo_owned:
            self.r.close_udp("echo")
            self.echo_owned = False

    def finish_stop(self, now):
        if self.state != "STOPPING":
            return False
        frames_retired = not self.r.borrowed and self.frames.retired
        if frames_retired:
            self.arp.resolved()
            self.r.arp_refs.clear()
            if self.dhcp_owned:
                self.r.close_udp("dhcp")
                self.dhcp_owned = False
            if self.r.dma_can_stop and not self.r.dma_error:
                self.r.dma.clear()
                self.interface = self.services = self.config = None
                self.active_snapshot = None
                self.state = "READY"
                successor, self.successor = self.successor, None
                if successor is not None:
                    snapshot, automatic = successor
                    if automatic:
                        self.state = "RECOVERY_WAIT"
                        self.deadline = now + RECOVERY_COOLDOWN_MS
                        self.successor = successor
                    else:
                        self.start(Config.unpack(snapshot), now)
                return True
        if (frames_retired and self.r.dma_error) or now >= self.deadline:
            self.state = "STOP_FAULT"
            self.successor = None
            self.error = self.error or ("dma-stop" if self.r.dma_error else "retire-timeout")
        return False
