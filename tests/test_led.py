"""LED 载荷构建与灯控单元测试 (无硬件依赖)。"""

import unittest

from kb1hub.device import hid as kb_hid, led_profile, protocol
from kb1hub.device.lights import LedController
from kb1hub.device.mock import FakeKb1


class TestLedProfile(unittest.TestCase):
    def test_calibrated_yaml_builds_four_56b_payloads(self):
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        payloads = led_profile.build_light_payloads(prof, (0x12, 0x34, 0x56))
        self.assertEqual([idx for idx, _ in payloads], [0, 1, 2, 3])
        headers = set()
        for idx, data in payloads:
            self.assertEqual(len(data), 56)
            self.assertEqual(data[0x14], 0x12)
            self.assertEqual(data[0x15], 0x34)
            self.assertEqual(data[0x16], 0x56)
            self.assertEqual(data[0x10:0x14], b"\x00\x00\x64\x64")
            self.assertEqual(data[0x17], 0x00)
            for slot in range(5):
                start = 0x10 + slot * 8
                self.assertEqual(data[start : start + 8], bytes([0x00, 0x00, 0x64, 0x64, 0x12, 0x34, 0x56, 0x00]))
            headers.add(data[:16])
        self.assertEqual(len(headers), 4)

    def test_palette_mode_does_not_unbound_error(self):
        prof = led_profile.LedPayloadProfile(
            {
                "light_payload": {
                    "mode": "palette",
                    "palette": {"index": 2, "entry_order": "bgr"},
                }
            }
        )
        idx, data = led_profile.build_light_payload(prof, (10, 20, 30))
        self.assertEqual(idx, 2)
        self.assertEqual(data, bytes([30, 20, 10]))

    def test_led_controller_sends_four_packets_to_fake_kb1(self):
        fake = FakeKb1()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(fake, profile=prof)
        ctrl.set_status((0, 255, 0))
        pkts = fake.drain()
        self.assertEqual(len(pkts), 4)
        for expected_idx, pkt in enumerate(pkts):
            resp = protocol.parse_v2_packet(pkt)
            self.assertEqual(len(resp.cmds), 1)
            cmd, idx, data = resp.cmds[0]
            self.assertEqual(cmd, int(protocol.Cmd.LIGHT))
            self.assertEqual(idx, expected_idx)
            self.assertEqual(len(data), 56)
            self.assertEqual(data[0x14:0x17], b"\x00\xff\x00")

    def test_led_controller_ignores_disconnect_errors(self):
        class _FailingTransport:
            def query_cmd(self, *a, **kw):
                raise kb_hid.Kb1Disconnected("read error")

            def write_cmd(self, *a, **kw):
                raise OSError("write error")

            def close(self):
                pass

        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(_FailingTransport(), profile=prof)
        ctrl.set_status((255, 0, 0))
        self.assertEqual(ctrl.status_color, (255, 0, 0))


if __name__ == "__main__":
    unittest.main()
