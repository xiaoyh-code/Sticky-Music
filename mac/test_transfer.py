import unittest
import struct
import zlib
import transfer


class TransferTest(unittest.TestCase):
    @staticmethod
    def frame(pixel, marker):
        data = bytearray(192000)
        data[0]=marker
        for offset,stride,top in [(0,120,68),(96000,200,24)]:
            for i in range(432):
                start=offset+(i+top)*stride+6
                data[start:start+108]=bytes([pixel])*108
        return dict(layers=transfer.split(data),data=data,crc=zlib.crc32(data),
                    song=dict(position=21,duration=200,state='playing'))

    def test_pair(self):
        stream=transfer.Stream()
        old=self.frame(32,1)
        new=self.frame(36,2)
        self.assertEqual(stream.reply(old,0,())[:1],b'A')
        base=stream.reply(old,0,())
        self.assertEqual(base[:1],b'Z')
        upcoming=[new['layers'][0]]
        self.assertEqual(stream.reply(old,old['crc'],upcoming)[5:],upcoming[0])
        self.assertEqual(stream.reply(old,old['crc'],upcoming),b'-')
        patch=stream.reply(new,old['crc'],upcoming)
        self.assertIn(patch[:1],(b'X',b'Z'))
        art_id,crc,pos,duration,playing=struct.unpack('<IIIIB',patch[1:18])
        self.assertEqual((art_id,crc,pos,duration,playing),(zlib.crc32(upcoming[0]),new['crc'],21,200,1))
        decoded=zlib.decompress(patch[18:])
        if patch[:1]==b'X':
            decoded=bytes(x^y for x,y in zip(decoded,zlib.decompress(base[18:])))
        self.assertEqual(decoded,new['layers'][1])
        self.assertEqual(stream.reply(new,0,())[:1],b'Z')

    def test_disagreeing_covers(self):
        f=self.frame(32,0)
        f['data'][68*120+6]=9
        self.assertIsNone(transfer.split(f['data']))

    def test_eviction(self):
        stream=transfer.Stream()
        for i in range(5):
            self.assertEqual(stream.reply(self.frame(i,0),0,())[:1],b'A')
        self.assertEqual(len(stream.ids),4)
        self.assertEqual(stream.reply(self.frame(0,0),0,())[:1],b'A')
