"""U0-R1 offline admission checks for a complete NetworkFrames JPEG."""
from dataclasses import dataclass

from jpeg_markers import parse, require, type_without_restart

JPEG_CAPACITY = 61440
H4_SCAN_START = 623
H4_SUFFIX_BYTES = 2
H4_MAX_SCAN = JPEG_CAPACITY - H4_SCAN_START - H4_SUFFIX_BYTES
ALLOWED_MARKERS = {0xD8, 0xD9, 0xC0, 0xC4, 0xDA, 0xDB, 0xFE, *range(0xE0, 0xF0)}


@dataclass(frozen=True)
class Extent:
    jpeg_bytes: int
    start: int
    end: int

    def __post_init__(self):
        require(2 <= self.start < self.end <= self.jpeg_bytes - 2
                and self.jpeg_bytes <= JPEG_CAPACITY, "invalid JPEG scan extent")

    @property
    def scan_bytes(self):
        return self.end - self.start

    @property
    def max_scan_bytes(self):
        return JPEG_CAPACITY - self.start - (self.jpeg_bytes - self.end)


def admit_jpeg(data, *, h4=False):
    """Return the single scan extent after full-size and Type 0 validation."""
    require(4 <= len(data) <= JPEG_CAPACITY, "complete JPEG exceeds admission bounds")
    frame = parse(data)
    require(type_without_restart(frame) == (0, []), "unsupported RTP/JPEG profile")
    require(all(marker.code in ALLOWED_MARKERS for marker in frame.markers),
            "unsupported JPEG marker")
    scan, = frame.scans
    eoi = frame.markers[-1]
    require(eoi.code == 0xD9 and eoi.offset == scan.end and eoi.end == len(data),
            "JPEG scan must end at terminal EOI")
    extent = Extent(len(data), scan.start, scan.end)
    if h4:
        require((frame.width, frame.height, extent.start, len(data) - extent.end)
                == (320, 240, H4_SCAN_START, H4_SUFFIX_BYTES), "unexpected H4 layout")
    return extent
