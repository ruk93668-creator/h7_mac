"""Offline NetworkFrames ownership and OFFER-to-RTP timestamp path."""
from dataclasses import dataclass

from control_contract import H4_PROFILE, Mode, UINT32, require
from jpeg_capacity import admit_jpeg
from rtp_model import timestamp_for_offer

MAX_OFFER_GAP_MS = 30000


@dataclass(frozen=True)
class PrivateFrame:
    jpeg: bytes
    offer_ms: int


class FrameSource:
    def __init__(self):
        self.state = "STOPPED"
        self.command = 0
        self.outstanding = None
        self.withdrawn = False
        self.cancel_sent = False
        self.copied = None
        self.ready = None
        self.pinned = None
        self.lease = 0

    @property
    def retired(self):
        return self.outstanding is None and self.pinned is None

    def begin(self):
        if self.state != "STOPPED" or not self.retired:
            return False
        self.state = "PAUSED"
        return True

    def resume(self):
        if self.state != "PAUSED" or not self.retired:
            return False
        self.state = "ACTIVE"
        return True

    def pause(self):
        if self.state == "ACTIVE":
            self.state = "PAUSED"
            self._withdraw()

    def stop(self):
        self.state = "STOPPED"
        self._withdraw()

    def _withdraw(self):
        self.ready = self.copied = None
        self.withdrawn = self.outstanding is not None

    def request(self):
        if (self.state != "ACTIVE" or not self.retired or self.ready is not None
                or self.command == UINT32):
            return None
        self.command += 1
        self.outstanding = (self.command, None, "WAIT_OFFER")
        self.withdrawn = False
        self.cancel_sent = False
        return self.command

    def cancel_request(self):
        if (self.outstanding is None or self.outstanding[2] != "WAIT_OFFER"
                or not self.withdrawn or self.cancel_sent):
            return None
        self.cancel_sent = True
        return self.command

    def offer(self, command, identity, jpeg, offer_ms):
        if self.outstanding != (command, None, "WAIT_OFFER"):
            return False
        if identity is None:
            self.outstanding = (command, identity, "CONSUMED_PENDING")
        else:
            self.outstanding = (command, identity, "RETURN_PENDING")
            if self.state == "ACTIVE" and not self.withdrawn:
                require(0 <= offer_ms <= UINT32, "invalid OFFER tick")
                self.copied = PrivateFrame(bytes(jpeg), offer_ms)
        return True

    def return_sent(self, identity):
        if self.outstanding != (self.command, identity, "RETURN_PENDING"):
            return False
        self.outstanding = (self.command, identity, "WAIT_RETURN")
        return True

    def return_ack(self, identity):
        if self.outstanding != (self.command, identity, "WAIT_RETURN"):
            return False
        self.outstanding = (self.command, identity, "CONSUMED_PENDING")
        return True

    def consumed_sent(self, identity):
        if self.outstanding != (self.command, identity, "CONSUMED_PENDING"):
            return False
        self.outstanding = None
        self.ready = self.copied if self.state == "ACTIVE" and not self.withdrawn else None
        self.copied = None
        return True

    def acquire(self):
        if self.state != "ACTIVE" or self.ready is None or not self.retired or self.lease == UINT32:
            return None
        self.lease += 1
        self.pinned, self.ready = self.ready, None
        return self.pinned, self.lease

    def release(self, lease):
        if self.pinned is None or lease != self.lease:
            return False
        self.pinned = None
        return True


class OfferDiscontinuity(ValueError):
    pass


class RtpOfferClock:
    def __init__(self, initial_timestamp):
        require(0 <= initial_timestamp <= UINT32, "invalid RTP clock seed")
        self.timestamp = initial_timestamp
        self.previous_offer = None

    def admit(self, config, frame):
        require(config.mode == Mode.RTP and config.profile == H4_PROFILE, "unsupported profile")
        extent = admit_jpeg(frame.jpeg, h4=True)
        if self.previous_offer is not None:
            elapsed = (frame.offer_ms - self.previous_offer) & UINT32
            if elapsed == 0:
                return None
            if elapsed > MAX_OFFER_GAP_MS:
                raise OfferDiscontinuity("OFFER clock discontinuity")
            self.timestamp = timestamp_for_offer(self.timestamp, self.previous_offer, frame.offer_ms)
        self.previous_offer = frame.offer_ms
        return extent, self.timestamp
