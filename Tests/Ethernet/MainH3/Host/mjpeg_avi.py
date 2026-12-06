"""Small MJPEG AVI archive. Companion JSONL is the actual timing authority."""
from __future__ import annotations
import pathlib
import struct


def chunk(kind, payload):
    return kind + struct.pack('<I', len(payload)) + payload + (b'\0' if len(payload) & 1 else b'')


class MjpegAvi:
    def __init__(self, path, width, height, fps=25):
        self.path = pathlib.Path(path)
        self.width, self.height, self.fps = width, height, fps
        self.file = self.path.open('xb+')
        self.index = []
        self.maximum = 0
        self.file.write(b'RIFF\0\0\0\0AVI ')
        self.header_offset = self.file.tell()
        self.file.write(self._header(0))
        self.movi_offset = self.file.tell()
        self.file.write(b'LIST\0\0\0\0movi')
        self.closed = False

    def _header(self, frames):
        avih = struct.pack('<14I', int(1_000_000 / self.fps), 0, 0, 0x10, frames, 0, 1,
                           self.maximum, self.width, self.height, 0, 0, 0, 0)
        strh = struct.pack('<4s4sIHH8I4h', b'vids', b'MJPG', 0, 0, 0, 0, 1, self.fps, 0,
                           frames, self.maximum, 0xFFFFFFFF, 0, 0, 0, self.width, self.height)
        strf = struct.pack('<IiiHH4sIiiII', 40, self.width, self.height, 1, 24, b'MJPG',
                           self.width * self.height * 3, 0, 0, 0, 0)
        stream = chunk(b'LIST', b'strl' + chunk(b'strh', strh) + chunk(b'strf', strf))
        return chunk(b'LIST', b'hdrl' + chunk(b'avih', avih) + stream)

    def append(self, jpeg):
        if self.closed:
            raise ValueError('AVI already finalized')
        offset = self.file.tell() - (self.movi_offset + 8)
        self.file.write(chunk(b'00dc', jpeg))
        self.index.append((offset, len(jpeg)))
        self.maximum = max(self.maximum, len(jpeg))

    def close(self):
        if self.closed:
            return
        movi_end = self.file.tell()
        self.file.write(chunk(b'idx1', b''.join(struct.pack('<4sIII', b'00dc', 0x10, offset, length)
                                               for offset, length in self.index)))
        end = self.file.tell()
        self.file.seek(self.header_offset)
        self.file.write(self._header(len(self.index)))
        self.file.seek(self.movi_offset + 4)
        self.file.write(struct.pack('<I', movi_end - self.movi_offset - 8))
        self.file.seek(4)
        self.file.write(struct.pack('<I', end - 8))
        self.file.flush()
        self.file.close()
        self.closed = True
