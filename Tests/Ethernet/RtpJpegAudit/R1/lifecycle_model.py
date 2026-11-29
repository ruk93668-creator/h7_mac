"""Ownership and ordering model. No sockets, packetizer or production PCB."""
from dataclasses import dataclass

from control_contract import Address, Mode, SERVICES, validate_peer

UDP_SLOTS = 2
IP_TIMEOUT_MS = 45000
ARP_TIMEOUT_MS = 3000
RETIRE_TIMEOUT_MS = 130000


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
    def __init__(self, resources):
        self.r = resources
        self.state = "READY"
        self.config = None
        self.successor = None
        self.interface = None
        self.services = None
        self.epoch = 0
        self.error = None
        self.deadline = 0
        self.arp_probes = 0
        self.recovery_available = False
        self.retry_pending = False
        self.rtp_owned = False
        self.echo_owned = False
        self.dhcp_owned = False

    def start(self, config, now, *, automatic=False):
        if self.state != "READY":
            return False
        config.pack()
        self.config = config
        self.services = SERVICES[config.mode]
        if not automatic:
            self.error = None
            self.recovery_available = True
        self.deadline = now + IP_TIMEOUT_MS
        self.arp_probes = 0
        if config.address != Address.STATIC:
            if not self.r.open_udp("dhcp"):
                self.fail("dhcp-slot", now)
                return False
            self.dhcp_owned = True
        self.state = "WAIT_IP"
        return True

    def advance(self, now, interface=None, *, arp_ready=None):
        if self.state in ("WAIT_IP", "WAIT_ARP") and now >= self.deadline:
            self.fail("ip-timeout" if self.state == "WAIT_IP" else "arp-timeout", now)
            return
        session_invalid = interface != self.interface or (self.state == "RUNNING" and
                                                          self.rtp_owned and arp_ready is False)
        if self.state in ("WAIT_ARP", "RUNNING") and session_invalid:
            if self.recovery_available:
                self.successor = (self.config, True)
                self.recovery_available = False
            self.fail("epoch-invalid", now)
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
            elapsed = ARP_TIMEOUT_MS - (self.deadline - now)
            if self.arp_probes <= elapsed // 1000:
                self.arp_probes += 1
            return
        if self.state in ("WAIT_IP", "WAIT_ARP") and self.interface is not None:
            self.state = "RUNNING"
            self.epoch += 1

    def acquire(self, jpeg):
        if self.state != "RUNNING" or not self.rtp_owned or self.r.pinned is not None:
            return False
        self.r.pinned = jpeg
        return True

    def frame_completed(self):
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
        if restart is not None:
            restart.pack()  # Structural validation before disrupting the old mode.
            if self.state in ("STOPPING", "STOP_FAULT"):
                return False
        self.successor = None if restart is None else (restart, False)
        if self.state == "READY":
            return restart is None or self.start(restart, now)
        self._begin_stop(now)
        return True

    def _begin_stop(self, now):
        if self.state == "STOPPING":
            return
        self.state = "STOPPING"
        self.deadline = now + RETIRE_TIMEOUT_MS
        self.frame_completed()
        if self.rtp_owned:
            self.r.close_udp("rtp")
            self.rtp_owned = False
        if self.echo_owned:
            self.r.close_udp("echo")
            self.echo_owned = False

    def finish_stop(self, now):
        if self.state != "STOPPING":
            return False
        if not self.r.borrowed:
            self.r.arp_refs.clear()
            if self.dhcp_owned:
                self.r.close_udp("dhcp")
                self.dhcp_owned = False
            if self.r.dma_can_stop and not self.r.dma_error:
                self.r.dma.clear()
                self.interface = self.services = None
                self.state = "READY"
                successor, self.successor = self.successor, None
                if successor is not None:
                    config, automatic = successor
                    self.start(config, now, automatic=automatic)
                return True
        if (not self.r.borrowed and self.r.dma_error) or now >= self.deadline:
            self.state = "STOP_FAULT"
            self.successor = None
            self.error = self.error or ("dma-stop" if self.r.dma_error else "retire-timeout")
        return False
