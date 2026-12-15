"""协议层单元测试 (无硬件依赖)。"""

import unittest

from kb1hub.device import protocol as p


class TestChecksum(unittest.TestCase):
    def test_all_zero(self):
        self.assertEqual(p.checksum16(b"\x00" * 64), 0)

    def test_known_vector(self):
        # [0x21 0x03 0x00 0x00] + len/cmd/index 等: 手工校验和=0x1C1E
        buf = bytearray(64)
        buf[0] = 0x21
        buf[1] = 0x03
        buf[4] = 0x04
        buf[6] = 0x00
        # sum (0x0321 + 0x0000 + 0x0004 + 0x0000 + 0x0000...) = 0x0325
        total = sum(
            buf[i] | (buf[i + 1] << 8) for i in range(0, 8, 2)
        )
        self.assertEqual(p.checksum16(bytes(buf)), total & 0xFFFF)


class TestBuildPacket(unittest.TestCase):
    def test_layout(self):
        pkt = p.build_v2_packet(p.Cmd.LIGHT, index=3, data=b"\x01\x02\x03")
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[0], 0x21)
        self.assertEqual(pkt[1], 0x03)
        self.assertEqual(pkt[4], 7)      # len = 4 + data
        self.assertEqual(pkt[5], 0)
        self.assertEqual(pkt[6], 0x11)   # LIGHT
        self.assertEqual(pkt[7], 3)
        self.assertEqual(pkt[8:11], b"\x01\x02\x03")
        # 校验和与“字段清零后的全包累加”一致
        zeroed = bytearray(pkt)
        zeroed[2] = zeroed[3] = 0
        self.assertEqual(pkt[2] | (pkt[3] << 8), p.checksum16(bytes(zeroed)))

    def test_56_byte_payload_fits_64(self):
        pkt = p.build_v2_packet(p.Cmd.LIGHT, index=2, data=b"\xAB" * 56)
        self.assertEqual(len(pkt), 64)
        self.assertEqual(pkt[4] | (pkt[5] << 8), 60)
        self.assertEqual(pkt[8:64], b"\xAB" * 56)
        zeroed = bytearray(pkt)
        zeroed[2] = zeroed[3] = 0
        self.assertEqual(pkt[2] | (pkt[3] << 8), p.checksum16(bytes(zeroed)))

    def test_too_large(self):
        with self.assertRaises(p.ProtocolError):
            p.build_v2_packet(0, data=b"\x00" * 57)


class TestParsePacket(unittest.TestCase):
    def test_roundtrip(self):
        pkt = p.build_v2_packet(0x1E, index=1, data=b"\xaa\xbb")
        resp = p.parse_v2_packet(pkt)
        self.assertEqual(resp.report_id, 0x21)
        zeroed = bytearray(pkt)
        zeroed[2] = zeroed[3] = 0
        self.assertEqual(resp.checksum, p.checksum16(bytes(zeroed)))
        self.assertEqual(resp.cmds, ((0x1E, 1, b"\xaa\xbb"),))

    def test_zeros_tail_ignored(self):
        resp = p.parse_v2_packet(b"\x21\x03\x00\x00\x08\x00\x10\x00\x01\x00\x00\x00" + b"\x00" * 52)
        self.assertEqual(resp.cmds[0][0], 0x10)


class TestParseInfoFn(unittest.TestCase):
    def test_real_info_payload_fn0(self):
        data = bytes.fromhex(
            "58 00 03 09 03 32 00 16 00 00 10 10 01 02 03 05 0d 0e 10 11 12 16 17 18 19 1a 1e 1f"
        )
        self.assertEqual(p.parse_info_fn(data), 0)

    def test_valid_fn4_and_invalid_values(self):
        buf4 = bytearray(12)
        buf4[9] = 4
        self.assertEqual(p.parse_info_fn(bytes(buf4)), 4)

        buf9 = bytearray(12)
        buf9[9] = 9
        self.assertIsNone(p.parse_info_fn(bytes(buf9)))
        self.assertIsNone(p.parse_info_fn(b"\x00" * 9))


if __name__ == "__main__":
    unittest.main()
