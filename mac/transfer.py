"""Authenticated by the bridge. Only advertise deltas against the peer's acknowledged CRC."""
import struct
import zlib
import numpy as np


def split(data):
    buf = bytearray(data)
    views = [np.frombuffer(buf, np.uint8, 96000, offset).reshape(-1, stride)[top:top+432,6:114]
             for offset,stride,top in ((0,120,68),(96000,200,24))]
    if not np.array_equal(*views):
        return None
    art = views[0].tobytes()
    for view in views:
        view.fill(255)
    return art, bytes(buf)


class Stream:
    def __init__(self):
        self.ids = []
        self.base = None
        self.crc = None

    def upload(self, art):
        key = zlib.crc32(art)
        self.ids = self.ids[-3:] + [key]
        return b'A' + struct.pack('<I',key) + art

    def reply(self, current, crc, upcoming):
        if crc == current['crc']:
            for art in upcoming:
                if zlib.crc32(art) not in self.ids:
                    return self.upload(art)
            return b'-'
        layers = current['layers']
        if not layers or not zlib.crc32(layers[0]):
            return b'G'+current['data']
        art, base = layers
        key = zlib.crc32(art)
        if key not in self.ids:
            return self.upload(art)
        kind = b'Z'
        body = zlib.compress(base, 2)
        if self.crc == crc:
            delta = np.bitwise_xor(np.frombuffer(self.base,np.uint8), np.frombuffer(base,np.uint8))
            patch = zlib.compress(delta,2)
            if len(patch) < len(body):
                kind, body = b'X', patch
        self.crc, self.base = current['crc'], base
        song = current['song']
        return kind + struct.pack('<IIIIB',key,self.crc,int(song['position']),
                                  round(song['duration']),song['state']=='playing') + body
