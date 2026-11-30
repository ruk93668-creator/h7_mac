"""U0-R1 value command and IPv4 checks, isolated from production Mailbox."""
from collections import deque
from dataclasses import dataclass
from enum import IntEnum
from struct import Struct


class Mode(IntEnum):
    ECHO = 0
    HTTP = 1
    RTP = 2


class Address(IntEnum):
    STATIC = 0
    DHCP = 1
    FALLBACK = 2


class Operation(IntEnum):
    START = 16
    STOP = 17
    RESTART = 18
    QUERY = 19
    CONNECT = 20
    CLOSE_CLIENT = 21


@dataclass(frozen=True)
class Services:
    http_port: int = 0
    control_port: int = 0
    echo_port: int = 0
    rtp: bool = False
    tcp_client_port: int = 0


SERVICES = {Mode.HTTP: Services(http_port=80),
            Mode.RTP: Services(rtp=True),
            Mode.ECHO: Services(control_port=5003, echo_port=5005, tcp_client_port=5004)}

UINT32 = 0xFFFFFFFF
CONFIG = Struct("<BBBBIH6s")
HEADER = Struct("<IIII")
ENVELOPE_BYTES = HEADER.size + CONFIG.size
MAILBOX_DEPTH = 4
LEGACY = bytes(CONFIG.size)
VERSION = 1
H4_PROFILE = 1
NETWORK_REQUESTER = 5


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unicast(ip):
    return 0 <= ip <= UINT32 and 0 < ip >> 24 < 224 and ip >> 24 != 127


def validate_peer(local, mask, peer):
    """Use canonical host-order arithmetic after converting lwIP values."""
    require(0 < mask <= UINT32, "invalid subnet mask")
    host = UINT32 ^ mask
    require(host >= 3 and host & (host + 1) == 0, "expected /1 through /30")
    require(unicast(local) and unicast(peer) and local != peer, "invalid host address")
    require(local & mask == peer & mask, "peer outside local subnet")
    require(all((address & host) not in (0, host) for address in (local, peer)),
            "network or directed broadcast address")


@dataclass(frozen=True)
class Config:
    address: Address
    mode: Mode
    peer: int = 0
    port: int = 0

    @property
    def profile(self):
        return H4_PROFILE if self.mode == Mode.RTP else 0

    def pack(self):
        address, mode = Address(self.address), Mode(self.mode)
        if mode == Mode.RTP:
            require(unicast(self.peer) and 1 <= self.port <= 65535, "invalid RTP endpoint")
        else:
            require(self.peer == self.port == 0, "mode does not accept RTP parameters")
        return CONFIG.pack(VERSION, CONFIG.size, address, mode, self.peer, self.port,
                           bytes((self.profile,)) + bytes(5))

    @classmethod
    def unpack(cls, payload):
        require(len(payload) == CONFIG.size, "invalid config byte count")
        version, length, address, mode, peer, port, settings = CONFIG.unpack(payload)
        require(version == VERSION and length == CONFIG.size, "unknown config version or size")
        result = cls(Address(address), Mode(mode), peer, port)
        require(payload == result.pack(), "unsupported profile or reserved bytes")
        return result


def startup_config(operation, argument, payload):
    """Decode a START/RESTART configuration. Ordinary operations keep argument."""
    require(operation in (Operation.START, Operation.RESTART), "unexpected config operation")
    if payload != LEGACY:
        require(argument == 0, "typed command cannot have a legacy argument")
        return Config.unpack(payload)
    require(0 <= argument <= UINT32 and argument & ~0x103 == 0, "invalid legacy mode bits")
    return Config(Address(argument & 3), Mode.HTTP if argument & 0x100 else Mode.ECHO)


class Mailbox:
    """Model only Network mailbox slot width and synchronous value copy."""
    def __init__(self):
        self.slots = deque()

    def put(self, command, operation, argument, requester, payload=LEGACY):
        require(command != 0, "zero command ID")
        require(0 <= requester < NETWORK_REQUESTER, "invalid Network mailbox requester")
        require(len(payload) == CONFIG.size, "invalid payload extent")
        if len(self.slots) == MAILBOX_DEPTH:
            raise BufferError("mailbox full")
        self.slots.append(HEADER.pack(command, operation, argument, requester) + bytes(payload))

    def get(self):
        slot = self.slots.popleft()
        return HEADER.unpack_from(slot), slot[HEADER.size:]


def session_seed(random32, previous_ssrc=None):
    """An injected bounded word source. Errors propagate without fallback."""
    for _ in range(4):
        ssrc = random32()
        require(0 <= ssrc <= UINT32, "invalid entropy word")
        if ssrc and ssrc != previous_ssrc:
            sequence, timestamp = random32(), random32()
            require(0 <= sequence <= UINT32 and 0 <= timestamp <= UINT32, "invalid entropy word")
            return ssrc, sequence & 0xFFFF, timestamp
    raise ValueError("no usable SSRC")
