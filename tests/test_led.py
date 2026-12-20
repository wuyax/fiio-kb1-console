"""LED 载荷构建与灯控单元测试 (无硬件依赖)。"""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kb1hub.device import hid as kb_hid, led_profile, protocol
from kb1hub.device.lights import (
    LAYER_GAUGE_COLOR,
    LAYER_GAUGE_DURATION_MS,
    LAYER_GAUGE_LED_ORDER,
    LAYER_GAUGE_OFF,
    LedController,
)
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

    def test_build_per_led_payloads_sets_individual_colors_on_56b_templates(self):
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        payloads = led_profile.build_per_led_payloads(
            prof,
            {2: (0, 191, 255), 1: (0, 191, 255)},
            default_rgb=(0, 0, 0),
        )
        self.assertEqual([idx for idx, _ in payloads], [0, 1, 2, 3])
        expected_by_idx = {
            0: (0, 0, 0),
            1: (0, 191, 255),
            2: (0, 191, 255),
            3: (0, 0, 0),
        }
        headers = set()
        for idx, data in payloads:
            self.assertEqual(len(data), 56)
            r, g, b = expected_by_idx[idx]
            for slot in range(5):
                start = 0x10 + slot * 8
                self.assertEqual(
                    data[start : start + 8],
                    bytes([0x00, 0x00, 0x64, 0x64, r, g, b, 0x00]),
                )
            headers.add(data[:16])
        self.assertEqual(len(headers), 4)

    def test_build_per_led_payloads_uncalibrated_raises(self):
        with self.assertRaises(led_profile.LedCalibrationRequired):
            led_profile.build_per_led_payloads(
                led_profile.LedPayloadProfile(), {2: (0, 191, 255)}
            )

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

    def test_layer_gauge_constants_and_per_led_0_to_4_frames(self):
        self.assertEqual(LAYER_GAUGE_LED_ORDER, (2, 1, 0, 3))
        self.assertEqual(LAYER_GAUGE_COLOR, (0, 191, 255))
        self.assertEqual(LAYER_GAUGE_OFF, (0, 0, 0))
        self.assertEqual(LAYER_GAUGE_DURATION_MS, 1200)

        fake = FakeKb1()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(fake, profile=prof)
        ctrl.set_status((255, 0, 0))
        fake.drain()

        expected_lit_sets = {
            0: set(),
            1: {2},
            2: {2, 1},
            3: {2, 1, 0},
            4: {2, 1, 0, 3},
        }
        for fn in range(5):
            ctrl.show_layer_gauge(fn, duration_ms=500)
            pkts = fake.drain()
            self.assertEqual(len(pkts), 4)
            for expected_idx, pkt in enumerate(pkts):
                resp = protocol.parse_v2_packet(pkt)
                cmd, idx, data = resp.cmds[0]
                self.assertEqual(cmd, int(protocol.Cmd.LIGHT))
                self.assertEqual(idx, expected_idx)
                self.assertEqual(len(data), 56)
                expected_rgb = (
                    b"\x00\xbf\xff" if expected_idx in expected_lit_sets[fn] else b"\x00\x00\x00"
                )
                self.assertEqual(data[0x14:0x17], expected_rgb)
        ctrl._cancel_flash()

    def test_layer_gauge_defers_status_updates_until_restore(self):
        fake = FakeKb1()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(fake, profile=prof)
        ctrl.set_status((255, 0, 0))
        fake.drain()

        ctrl.show_layer_gauge(2, duration_ms=50)
        self.assertEqual(len(fake.drain()), 4)

        # 激活期内收到新的常驻灯色更新：只记 status_color，不覆盖硬件上的 Gauge
        ctrl.set_status((0, 255, 0))
        self.assertEqual(ctrl.status_color, (0, 255, 0))
        self.assertEqual(fake.drain(), [])

        time.sleep(0.12)
        restored = fake.drain()
        self.assertEqual(len(restored), 4)
        for pkt in restored:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\xff\x00")

    def test_layer_gauge_hold_release_and_retrigger_refresh(self):
        fake = FakeKb1()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(fake, profile=prof)
        ctrl.set_status((255, 255, 0))
        fake.drain()

        # 按住保持期间不会自动恢复
        ctrl.show_layer_gauge(3, hold=True)
        self.assertEqual(len(fake.drain()), 4)
        ctrl.set_status((0, 0, 255))
        time.sleep(0.08)
        self.assertEqual(fake.drain(), [])

        # 松手后启动恢复计时，连续再次触发刷新计时器
        ctrl.release_layer_gauge(duration_ms=60)
        time.sleep(0.03)
        ctrl.show_layer_gauge(4, duration_ms=90)
        self.assertEqual(len(fake.drain()), 4)
        time.sleep(0.05)
        # 距第一次 release 已超过 80ms，但第二次刷新了 90ms 计时，此时仍未恢复
        self.assertEqual(fake.drain(), [])

        time.sleep(0.09)
        restored = fake.drain()
        self.assertEqual(len(restored), 4)
        for pkt in restored:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\x00\xff")

    def test_flash_defers_status_updates_until_restore(self):
        fake = FakeKb1()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(fake, profile=prof)
        ctrl.set_status((255, 0, 0))
        fake.drain()

        ctrl.flash((0, 0, 255), duration_ms=60)
        flashed = fake.drain()
        self.assertEqual(len(flashed), 4)
        for pkt in flashed:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\x00\xff")

        # 闪灯覆盖期内更新 status_color 不得截断闪灯，到期后恢复为新 status_color
        ctrl.set_status((0, 255, 0))
        self.assertEqual(ctrl.status_color, (0, 255, 0))
        self.assertEqual(fake.drain(), [])

        time.sleep(0.12)
        restored = fake.drain()
        self.assertEqual(len(restored), 4)
        for pkt in restored:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\xff\x00")

    def test_set_status_deduplicates_unchanged_rgb_and_retries_after_error(self):
        class _FlakyTransport:
            def __init__(self) -> None:
                self.fail = False
                self.writes = 0

            def query_cmd(self, *a, **kw):
                if self.fail:
                    raise kb_hid.Kb1Disconnected("disconnected")
                self.writes += 1

            def write_cmd(self, *a, **kw):
                self.query_cmd(*a, **kw)

            def close(self):
                pass

        tport = _FlakyTransport()
        prof = led_profile.LedPayloadProfile.load("config/led_payload.yaml")
        ctrl = LedController(tport, profile=prof)

        ctrl.set_status((10, 20, 30))
        self.assertEqual(tport.writes, 4)

        # 同色重复下发去重跳过；force=True 强制重发
        ctrl.set_status((10, 20, 30))
        self.assertEqual(tport.writes, 4)
        ctrl.set_status((10, 20, 30), force=True)
        self.assertEqual(tport.writes, 8)

        # 写入失败后清空缓存，下次同色可重试补发
        tport.fail = True
        ctrl.set_status((40, 50, 60))
        self.assertEqual(tport.writes, 8)
        tport.fail = False
        ctrl.set_status((40, 50, 60))
        self.assertEqual(tport.writes, 12)

        # 覆盖期内 force=True 即使提前 return 也必须失效缓存，cancel_overlay 后同色可重新下发
        gen1 = ctrl.flash((0, 0, 255), duration_ms=100)
        self.assertEqual(tport.writes, 16)
        ctrl.set_status((40, 50, 60), force=True)
        self.assertEqual(tport.writes, 16)
        # cancel_overlay(if_gen=mismatch) 不得取消当前覆盖；匹配才取消
        ctrl.cancel_overlay(if_gen=gen1 + 99)
        self.assertTrue(ctrl._flash_active)
        ctrl.cancel_overlay(if_gen=gen1)
        self.assertFalse(ctrl._flash_active)
        ctrl.set_status((40, 50, 60))
        self.assertEqual(tport.writes, 20)


    def test_load_resolves_default_from_other_cwd_and_env_override(self):
        orig_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp_cwd:
            try:
                os.chdir(tmp_cwd)
                prof = led_profile.LedPayloadProfile.load()
                self.assertEqual(prof.kind.get("mode"), "template")
                payloads = led_profile.build_light_payloads(prof, (0x01, 0x02, 0x03))
                self.assertEqual(len(payloads), 4)
            finally:
                os.chdir(orig_cwd)

        with tempfile.TemporaryDirectory() as cfg_dir:
            custom_file = Path(cfg_dir) / "led_payload.yaml"
            custom_file.write_text(
                "light_payload:\n  mode: direct\n  index: 2\n  order: bgr\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"KB1HUB_CONFIG": cfg_dir}):
                prof = led_profile.LedPayloadProfile.load()
                idx, data = led_profile.build_light_payload(prof, (10, 20, 30))
                self.assertEqual(idx, 2)
                self.assertEqual(data, bytes([30, 20, 10]))


if __name__ == "__main__":
    unittest.main()
