"""引擎测试: 键→动作分发 与 媒体→灯色规则 (全部用 FakeKb1)。"""

import os
import tempfile
import threading
import time
import unittest

from kb1hub.actions import Action, ActionContext, ActionResult, register_action
from kb1hub.config import (
    KeyBinding,
    KeyAction,
    KeymapConfig,
    LedRule,
    Profile,
    Settings,
)
from kb1hub.device import protocol
from kb1hub.device.mock import FakeKb1
from kb1hub.device.protocol import Cmd, build_v2_packet
from kb1hub.engine import Engine
from kb1hub.events import Event
from kb1hub.events.sources.keyboard import KeyboardSource
from kb1hub.host_system import ACCESSIBILITY_ERROR_MSG, FakeHostSystem


@register_action
class RecorderAction(Action):
    name = "test.record"

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        ctx.engine.recorded.append(params)
        return ActionResult()


def make_engine() -> Engine:
    settings = Settings()
    keymap = KeymapConfig(
        version=1,
        profiles={
            "default": Profile(
                keys={
                    "K01": KeyBinding(
                        on_press=[KeyAction(action="test.record", params={"k": 1})]
                    ),
                    "media.play_pause": KeyBinding(
                        on_press=[KeyAction(action="test.record", params={"k": 2})]
                    ),
                }
            )
        },
        led=[
            LedRule(when={"media": "playing"}, color="#00FF00"),
            LedRule(when={"media": "paused"}, color="#FFFF00"),
            LedRule(when={"media": "stopped"}, color="#FF0000"),
        ],
    )
    eng = Engine(settings, keymap, transport=FakeKb1())
    eng.recorded = []
    return eng


class TestKeyDispatch(unittest.TestCase):
    def test_mapped_key_runs_action(self):
        eng = make_engine()
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.recorded, [{"k": 1}])
        finally:
            eng.stop()

    def test_unknown_key_ignored(self):
        eng = make_engine()
        try:
            eng.dispatch_key(Event("key", key="NOPE"))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.recorded, [])
        finally:
            eng.stop()

    def test_media_key_also_dispatches(self):
        eng = make_engine()
        try:
            eng.dispatch_key(Event("key", key="media.play_pause"))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.recorded, [{"k": 2}])
        finally:
            eng.stop()


class TestMediaLed(unittest.TestCase):
    def test_playing_green(self):
        eng = make_engine()
        eng.apply_media("playing")
        self.assertEqual(eng.led.status_color, (0, 255, 0))
        self.assertEqual(len(eng.led.transport.drain()), 4)

    def test_paused_yellow(self):
        eng = make_engine()
        eng.apply_media("paused")
        self.assertEqual(eng.led.status_color, (255, 255, 0))

    def test_stopped_red(self):
        eng = make_engine()
        eng.apply_media("stopped")
        self.assertEqual(eng.led.status_color, (255, 0, 0))

    def test_no_rule_falls_back_to_idle(self):
        eng = make_engine()
        eng.keymap.led = []
        eng.apply_media("whatever")
        self.assertEqual(eng.led.status_color, (0, 0, 0))  # idle_color 默认黑


class TestLifecycle(unittest.TestCase):
    def test_start_stop_mock(self):
        eng = make_engine()
        eng.start()
        self.assertTrue(eng._started)
        self.assertEqual(eng.device_mode, "mock")
        eng.stop()
        self.assertFalse(eng._started)


class TestMultiLayerEngine(unittest.TestCase):
    def test_layer_dispatch_led_specificity_and_persist(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"layer": "default"})]
                        )
                    }
                ),
                "fn1": Profile(
                    keys={
                        "K02": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"layer": "fn1"})]
                        )
                    }
                ),
            },
            led=[
                LedRule(when={"media": "stopped"}, color="#FF0000"),
                LedRule(when={"media": "stopped", "layer": "fn1"}, color="#0000FF"),
            ],
        )
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "keymap.yaml")
            eng = Engine(Settings(), keymap, transport=FakeKb1(), keymap_path=path)
            eng.recorded = []

            eng.set_layer(1)
            self.assertEqual(eng.snapshot()["active_fn"], 1)
            self.assertEqual(eng.snapshot()["active_profile"], "fn1")
            self.assertEqual(eng.led.status_color, (0, 0, 255))

            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            self.assertTrue(eng.wait_for_actions())
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.recorded, [{"layer": "fn1"}, {"layer": "default"}])

            eng.reload_keymap(keymap, persist=True)
            self.assertTrue(os.path.exists(path))
            eng.stop()


class TestLayerCycleAndGauge(unittest.TestCase):
    def _make_layer_engine(self) -> tuple[Engine, FakeKb1]:
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})]
                        ),
                        "K02": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "prev"})]
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})]
                        ),
                    }
                )
            },
            led=[
                LedRule(when={"media": "stopped", "layer": "fn0"}, color="#FF0000"),
                LedRule(when={"media": "stopped", "layer": "fn1"}, color="#00FF00"),
                LedRule(when={"media": "stopped", "layer": "fn2"}, color="#0000FF"),
                LedRule(when={"media": "stopped", "layer": "fn3"}, color="#FFFF00"),
                LedRule(when={"media": "stopped", "layer": "fn4"}, color="#FF00FF"),
            ],
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.apply_media("stopped")
        fake.drain()
        return eng, fake

    def test_cycle_layer_wraps_0_to_4_and_sends_exact_4_gauge_frames(self):
        eng, fake = self._make_layer_engine()
        self.assertEqual(eng.snapshot()["active_fn"], 0)

        expected_lit = {
            1: {2},
            2: {2, 1},
            3: {2, 1, 0},
            4: {2, 1, 0, 3},
            0: set(),
        }
        seq_next = []
        for _ in range(5):
            fn = eng.cycle_layer("next")
            seq_next.append(fn)
            pkts = fake.drain()
            self.assertEqual(len(pkts), 4)
            for expected_idx, pkt in enumerate(pkts):
                cmd, idx, data = protocol.parse_v2_packet(pkt).cmds[0]
                self.assertEqual(cmd, int(protocol.Cmd.LIGHT))
                self.assertEqual(idx, expected_idx)
                self.assertEqual(len(data), 56)
                want_rgb = b"\x00\xbf\xff" if expected_idx in expected_lit[fn] else b"\x00\x00\x00"
                self.assertEqual(data[0x14:0x17], want_rgb)
        self.assertEqual(seq_next, [1, 2, 3, 4, 0])

        seq_prev = [eng.cycle_layer("prev") for _ in range(5)]
        self.assertEqual(seq_prev, [4, 3, 2, 1, 0])
        eng.led._cancel_flash()

    def test_layer_cycle_action_standalone_restores_after_1200ms_and_chord_holds(self):
        eng, fake = self._make_layer_engine()
        ui_states: list[dict] = []
        eng.subscribe_ui(lambda ev, payload: ui_states.append(payload) if ev == "state" else None)

        # 单独触发 layer.cycle -> 切到 Fn1, 显示 Gauge 并在 1.2s 后恢复 Fn0->Fn1 规则色 (#00FF00)
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.snapshot()["active_fn"], 1)
        self.assertEqual(eng.snapshot()["active_profile"], "fn1")
        self.assertEqual(eng.led.status_color, (0, 255, 0))
        self.assertEqual(ui_states[-1]["active_fn"], 1)

        gauge_pkts = fake.drain()
        self.assertEqual(len(gauge_pkts), 4)

        time.sleep(1.35)
        restored_pkts = fake.drain()
        self.assertEqual(len(restored_pkts), 4)
        for pkt in restored_pkts:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\xff\x00")

        # 带 chord_key 触发 -> hold_gauge=True 保持常亮不自动恢复
        eng.dispatch_key(Event("key", key="K01+knob.cw", state={"down": True, "chord_key": "K01"}))
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.snapshot()["active_fn"], 2)
        self.assertEqual(len(fake.drain()), 4)
        time.sleep(0.15)
        self.assertEqual(fake.drain(), [])

        eng.led.release_layer_gauge(duration_ms=40)
        time.sleep(0.09)
        final_pkts = fake.drain()
        self.assertEqual(len(final_pkts), 4)
        for pkt in final_pkts:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\x00\xff")
        eng.stop()


class TestGesturesAndPressRotate(unittest.TestCase):
    def _make_gesture_engine(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"g": "short"})],
                            on_long_press=[KeyAction(action="test.record", params={"g": "long"})],
                            on_double_press=[KeyAction(action="test.record", params={"g": "double"})],
                        ),
                        "knob.press": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"g": "knob_short"})],
                            on_long_press=[KeyAction(action="test.record", params={"g": "knob_long"})],
                        ),
                        "knob.press_cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"g": "knob_press_cw"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(
            Settings(),
            keymap,
            transport=FakeKb1(),
            long_press_ms=40,
            double_press_ms=60,
        )
        eng.recorded = []
        return eng

    def test_short_press_waits_past_double_window_then_fires(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        self.assertEqual(eng.recorded, [])
        time.sleep(0.1)
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"g": "short"}])
        eng.stop()

    def test_long_press_fires_and_suppresses_short(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        time.sleep(0.08)
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        time.sleep(0.08)
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"g": "long"}])
        eng.stop()

    def test_double_press_fires_and_cancels_short(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        time.sleep(0.1)
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"g": "double"}])
        eng.stop()

    def test_knob_press_cw_suppresses_knob_press_short_and_long(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="knob.press", state={"down": True}))
        eng.dispatch_key(Event("key", key="knob.press_cw", state={"down": True}))
        time.sleep(0.08)
        eng.dispatch_key(Event("key", key="knob.press", state={"down": False, "suppressed": True}))
        time.sleep(0.08)
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"g": "knob_press_cw"}])
        eng.stop()


class TestChordControls(unittest.TestCase):
    def _poll_masks(self, src: KeyboardSource, masks: list[int]) -> None:
        for mask in masks:
            src.vendor_dev.push_response(
                protocol.build_v2_packet(
                    protocol.Cmd.KEY_STATUS,
                    index=0,
                    data=bytes([mask, 0, 0, 0]),
                )
            )
            src._poll_vendor()

    def test_chord_hold_rotate_multiple_ticks_suppresses_key_long_and_knob(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01.short"})],
                            on_long_press=[KeyAction(action="test.record", params={"k": "K01.long"})],
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "knob.cw"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01+cw"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=fake, long_press_ms=40, double_press_ms=60)
        eng.recorded = []
        activities: list[tuple[str, bool]] = []
        eng.subscribe_ui(
            lambda ev, p: activities.append((p["key"], p["down"])) if ev == "key_activity" else None
        )

        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        # K01 down, rotate cw twice while holding K01, wait past long_press_ms, then release K01
        self._poll_masks(src, [0x3B, 0x2B, 0x3B, 0x2B, 0x3B])
        time.sleep(0.07)
        self._poll_masks(src, [0x3F])
        self.assertTrue(eng.wait_for_actions())

        self.assertEqual(eng.recorded, [{"k": "K01+cw"}, {"k": "K01+cw"}])
        self.assertEqual(activities.count(("K01+knob.cw", True)), 2)
        self.assertNotIn(("knob.cw", True), activities)
        eng.stop()

    def test_unbound_chord_falls_through_to_standalone_knob_without_suppressing_key(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01.short"})],
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "knob.cw"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        self._poll_masks(src, [0x3B, 0x2B, 0x3B, 0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K01.short"}, {"k": "knob.cw"}])
        eng.stop()

    def test_multi_key_hold_deterministic_order_and_layer_override(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01"})],
                        ),
                        "K02": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K02"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01+cw.default"})],
                        ),
                        "K02+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K02+cw.default"})],
                        ),
                        "K02+knob.ccw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K02+ccw.default"})],
                        ),
                    }
                ),
                "fn1": Profile(
                    keys={
                        # fn1 显式清空 K02+knob.cw，回退命中同组按住的 K01+knob.cw；
                        # 因 K02 仍有 K02+knob.ccw 有效绑定，K02 单按仍延迟并在组合后被抑制
                        "K02+knob.cw": KeyBinding(),
                    }
                ),
            },
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        # fn0 继承 default: K01 down -> K02 down -> knob.cw -> release all => 最近按下的 K02+cw 命中且双键被抑制
        self._poll_masks(src, [0x3B, 0x39, 0x29, 0x39, 0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K02+cw.default"}])

        # 切到 fn1: K02+knob.cw 被覆盖为空，回退命中 K01+knob.cw，且 K01/K02 均被抑制
        eng.recorded.clear()
        eng.set_layer(1)
        self._poll_masks(src, [0x3B, 0x39, 0x29, 0x39, 0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K01+cw.default"}])
        eng.stop()

    def test_smart_release_deferral_only_when_chord_bound(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01"})],
                        ),
                        "K02": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K02"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01+cw"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        # K01 存在有效组合绑定 -> 按下时不触发，松手才触发
        self._poll_masks(src, [0x3B])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [])
        self._poll_masks(src, [0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K01"}])

        # K02 无有效组合绑定 -> 按下即零延迟触发，松手不重复触发
        eng.recorded.clear()
        self._poll_masks(src, [0x3D])  # bit1=0 -> K02 down
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K02"}])
        self._poll_masks(src, [0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K02"}])
        eng.stop()

    def test_chord_bound_key_still_supports_long_press_when_knob_not_rotated(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "short"})],
                            on_long_press=[KeyAction(action="test.record", params={"k": "long"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "chord"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=fake, long_press_ms=40)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        self._poll_masks(src, [0x3B])
        time.sleep(0.08)
        self._poll_masks(src, [0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "long"}])
        eng.stop()

    def test_chord_layer_cycle_holds_gauge_until_key_release_then_restores_after_1200ms(self):
        led_fake = FakeKb1()
        vendor_fake = FakeKb1()
        # K01 无独立绑定，仅配置 K01+knob.cw/ccw 切层
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})],
                        ),
                        "K01+knob.ccw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "prev"})],
                        ),
                    }
                )
            },
            led=[
                LedRule(when={"media": "stopped", "layer": "fn0"}, color="#FF0000"),
                LedRule(when={"media": "stopped", "layer": "fn1"}, color="#00FF00"),
                LedRule(when={"media": "stopped", "layer": "fn2"}, color="#0000FF"),
            ],
        )
        eng = Engine(Settings(), keymap, transport=led_fake)
        eng.apply_media("stopped")
        led_fake.drain()

        src = KeyboardSource(eng.bus, vendor_dev=vendor_fake)
        src._next_fn_poll = float("inf")

        # 按住 K01 并连续右旋两格: Fn0 -> Fn1 -> Fn2，期间 Layer Gauge 实时更新并保持常亮
        self._poll_masks(src, [0x3B, 0x2B, 0x3B, 0x2B, 0x3B])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.snapshot()["active_fn"], 2)
        pkts = led_fake.drain()
        self.assertEqual(len(pkts), 8)  # 两次切层 * 4 帧 per-LED

        # 按住期间超过普通 150ms 也不应被 status_color 覆盖或恢复
        time.sleep(0.15)
        self.assertEqual(led_fake.drain(), [])

        # 松开 K01 后启动 1.2s 恢复计时器：1.0s 时仍在保持，1.35s 后恢复到 Fn2 的 #0000FF
        self._poll_masks(src, [0x3F])
        time.sleep(0.95)
        self.assertEqual(led_fake.drain(), [])
        time.sleep(0.4)
        restored = led_fake.drain()
        self.assertEqual(len(restored), 4)
        for pkt in restored:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            self.assertEqual(data[0x14:0x17], b"\x00\x00\xff")
        eng.stop()

    def test_same_frame_k01_and_knob_cw_triggers_chord_and_suppresses_k01(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01"})],
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "knob.cw"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "K01+cw"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        self._poll_masks(src, [0x2B, 0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.recorded, [{"k": "K01+cw"}])
        eng.stop()

    def test_cross_layer_chord_release_clears_suppressed_state_when_new_layer_does_not_defer(self):
        fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "fn0.K01"})],
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})],
                        ),
                    }
                ),
                "fn1": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="test.record", params={"k": "fn1.K01"})],
                        ),
                    }
                ),
            },
        )
        eng = Engine(Settings(), keymap, transport=fake)
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")

        # 在 fn0 按住 K01 并右旋触发 layer.cycle 切到 fn1
        self._poll_masks(src, [0x3B, 0x2B])
        self.assertTrue(eng.wait_for_actions())
        self.assertEqual(eng.snapshot()["active_profile"], "fn1")
        self.assertIn("K01", eng._chord_suppressed)

        # 在 fn1 松开 K01 (fn1 的 K01 无延迟手势或组合绑定) -> 不应残留 _chord_suppressed
        self._poll_masks(src, [0x3F])
        self.assertTrue(eng.wait_for_actions())
        self.assertNotIn("K01", eng._chord_suppressed)
        self.assertEqual(eng.recorded, [])
        eng.stop()


class TestAsyncActionExecution(unittest.TestCase):
    def test_delay_step_runs_sequentially_without_blocking_other_keys(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "step1"}),
                                KeyAction(action="delay", params={"ms": 80}),
                                KeyAction(action="test.record", params={"k": "step2"}),
                            ]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "other"}),
                            ]
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1())
        eng.recorded = []
        try:
            t0 = time.monotonic()
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            dispatch_elapsed = time.monotonic() - t0
            self.assertLess(dispatch_elapsed, 0.04)

            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))

            self.assertEqual(len(eng.recorded), 3)
            self.assertLess(
                eng.recorded.index({"k": "step1"}),
                eng.recorded.index({"k": "step2"}),
            )
            self.assertLess(
                eng.recorded.index({"k": "other"}),
                eng.recorded.index({"k": "step2"}),
            )
        finally:
            eng.stop()

    def test_stop_aborts_pending_delay_promptly_and_start_recreates_executor(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "before"}),
                                KeyAction(action="delay", params={"ms": 5000}),
                                KeyAction(action="test.record", params={"k": "after"}),
                            ]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "restarted"}),
                            ]
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1())
        eng.recorded = []
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            time.sleep(0.03)
            t0 = time.monotonic()
            eng.stop()
            stop_elapsed = time.monotonic() - t0
            self.assertLess(stop_elapsed, 0.5)
            self.assertEqual(eng.recorded, [{"k": "before"}])

            eng.start()
            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(eng.recorded, [{"k": "before"}, {"k": "restarted"}])
        finally:
            eng.stop()

    def test_hid_key_status_delay_does_not_block_other_key_or_knob(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "a"}),
                                KeyAction(action="delay", params={"ms": 100}),
                                KeyAction(action="test.record", params={"k": "b"}),
                            ]
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[
                                KeyAction(action="test.record", params={"k": "cw"}),
                            ]
                        ),
                    }
                )
            },
        )
        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),  # K01 down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2f\x00\x00\x00"),  # knob.cw down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
            ]
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1())
        eng.recorded = []
        src = KeyboardSource(eng.bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        try:
            t0 = time.monotonic()
            for _ in range(4):
                src._poll_vendor()
            poll_elapsed = time.monotonic() - t0
            self.assertLess(poll_elapsed, 0.05)

            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(len(eng.recorded), 3)
            self.assertLess(
                eng.recorded.index({"k": "a"}),
                eng.recorded.index({"k": "b"}),
            )
            self.assertLess(
                eng.recorded.index({"k": "cw"}),
                eng.recorded.index({"k": "b"}),
            )
        finally:
            eng.stop()

    def test_delay_and_type_text_use_engine_wait_interruptible_whitelist(self):
        from kb1hub.actions import get_action

        class _WaitStubEngine:
            def __init__(self, *, cancel: bool = False):
                self.waits: list[float] = []
                self.cancel = cancel
                self.host_system = FakeHostSystem(accessibility_trusted=True)

            def wait_interruptible(self, seconds: float) -> bool:
                self.waits.append(seconds)
                return self.cancel

        delay_cls = get_action("delay")
        self.assertIsNotNone(delay_cls)
        stub_ok = _WaitStubEngine(cancel=False)
        res_ok = delay_cls().run(ActionContext(event=Event("key"), engine=stub_ok), {"ms": 120})
        self.assertTrue(res_ok.ok)
        self.assertEqual(stub_ok.waits, [0.12])

        stub_cancel = _WaitStubEngine(cancel=True)
        res_cancel = delay_cls().run(ActionContext(event=Event("key"), engine=stub_cancel), {"ms": 120})
        self.assertFalse(res_cancel.ok)
        self.assertEqual(stub_cancel.waits, [0.12])

        type_cls = get_action("type_text")
        self.assertIsNotNone(type_cls)
        stub_paste = _WaitStubEngine(cancel=False)
        res_paste = type_cls().run(
            ActionContext(event=Event("key"), engine=stub_paste),
            {"text": "hi", "mode": "paste", "paste_delay_s": 5.0},
        )
        self.assertTrue(res_paste.ok)
        self.assertEqual(stub_paste.waits, [type_cls.DEFAULT_PASTE_DELAY_S])


class TestKeyboardHotkeyAndHostSystem(unittest.TestCase):
    def test_physical_key_dispatches_normalized_keyboard_hotkey(self):
        host = FakeHostSystem(accessibility_trusted=True)
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="keyboard.hotkey",
                                    params={"keys": "Shift+Command+4"},
                                )
                            ]
                        )
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host)
        try:
            self.assertTrue(eng.snapshot()["accessibility_trusted"])

            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(host.hotkeys, ["cmd+shift+4"])
            self.assertEqual(eng.snapshot()["last_actions"][-1]["action"], "keyboard.hotkey")
            self.assertTrue(eng.snapshot()["last_actions"][-1]["ok"])
        finally:
            eng.stop()

    def test_untrusted_accessibility_returns_chinese_guidance(self):
        host = FakeHostSystem(accessibility_trusted=False)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            self.assertFalse(eng.snapshot()["accessibility_trusted"])

            res = eng.test_action("keyboard.hotkey", {"keys": "cmd+c"})
            self.assertFalse(res["ok"])
            self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res["message"])
            self.assertEqual(res["message"], ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(host.hotkeys, [])
        finally:
            eng.stop()

    def test_invalid_hotkey_returns_failure_without_sending(self):
        host = FakeHostSystem(accessibility_trusted=True)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            for bad_params in ({}, {"keys": ""}, {"keys": "cmd+bogus"}, {"keys": "cmd+shift"}):
                with self.subTest(bad_params=bad_params):
                    res = eng.test_action("keyboard.hotkey", bad_params)
                    self.assertFalse(res["ok"])
            self.assertEqual(host.hotkeys, [])
        finally:
            eng.stop()


class TestOpenUrlAndTypeText(unittest.TestCase):
    def test_open_url_default_and_specified_browser_and_rejects_illegal_schemes(self):
        host = FakeHostSystem(accessibility_trusted=False)
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="open_url",
                                    params={"url": "https://example.com/docs"},
                                )
                            ]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="open_url",
                                    params={
                                        "url": "http://localhost:8765",
                                        "browser": "Google Chrome",
                                    },
                                )
                            ]
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host)
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(
                host.opened_urls,
                [
                    ("https://example.com/docs", None),
                    ("http://localhost:8765", "Google Chrome"),
                ],
            )

            for bad_url in ("", "file:///etc/passwd", "javascript:alert(1)", "ftp://example.com"):
                with self.subTest(bad_url=bad_url):
                    res = eng.test_action("open_url", {"url": bad_url})
                    self.assertFalse(res["ok"])
            self.assertEqual(len(host.opened_urls), 2)
        finally:
            eng.stop()

    def test_type_text_paste_mode_saves_pastes_waits_and_restores_clipboard(self):
        host = FakeHostSystem(accessibility_trusted=True, clipboard_text="原始剪贴板")
        snippet = "你好世界 🌍\n第二行"
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="type_text",
                                    params={"text": snippet},
                                )
                            ]
                        )
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host)
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(host.clipboard_text, "原始剪贴板")
            self.assertEqual(
                host.ops,
                [
                    ("get_clipboard", "原始剪贴板"),
                    ("set_clipboard", snippet),
                    ("send_hotkey", "cmd+v"),
                    ("set_clipboard", "原始剪贴板"),
                ],
            )
            self.assertEqual(host.typed_texts, [])
        finally:
            eng.stop()

    def test_type_text_paste_mode_restores_clipboard_even_on_error(self):
        class FailingPasteHost(FakeHostSystem):
            def send_hotkey(self, keys: str) -> None:
                raise RuntimeError("boom")

        host = FailingPasteHost(accessibility_trusted=True, clipboard_text="keep-me")
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            res = eng.test_action("type_text", {"text": "new-text", "mode": "paste"})
            self.assertFalse(res["ok"])
            self.assertIn("boom", res["message"])
            self.assertEqual(host.clipboard_text, "keep-me")
            self.assertEqual(
                host.ops,
                [
                    ("get_clipboard", "keep-me"),
                    ("set_clipboard", "new-text"),
                    ("set_clipboard", "keep-me"),
                ],
            )
        finally:
            eng.stop()

    def test_type_text_type_mode_does_not_touch_clipboard(self):
        host = FakeHostSystem(accessibility_trusted=True, clipboard_text="untouched")
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            res = eng.test_action("type_text", {"text": "abc123", "mode": "type"})
            self.assertTrue(res["ok"])
            self.assertEqual(host.typed_texts, ["abc123"])
            self.assertEqual(host.clipboard_text, "untouched")
            self.assertEqual(host.clipboard_history, [])
            self.assertEqual(host.hotkeys, [])
            self.assertEqual(host.ops, [("type_text", "abc123")])
        finally:
            eng.stop()

    def test_type_text_checks_accessibility_and_validates_inputs(self):
        host = FakeHostSystem(accessibility_trusted=False, clipboard_text="stay")
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            for mode in ("paste", "type"):
                with self.subTest(mode=mode):
                    res = eng.test_action("type_text", {"text": "hi", "mode": mode})
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["message"], ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(host.ops, [])
            self.assertEqual(host.clipboard_text, "stay")

            host.accessibility_trusted = True
            for bad_params in (
                {},
                {"text": ""},
                {"text": "   "},
                {"text": "ok", "mode": "invalid"},
            ):
                with self.subTest(bad_params=bad_params):
                    res = eng.test_action("type_text", bad_params)
                    self.assertFalse(res["ok"])
            self.assertEqual(host.ops, [])
        finally:
            eng.stop()


class TestMouseActions(unittest.TestCase):
    def test_mouse_click_and_scroll_dispatch_through_engine(self):
        host = FakeHostSystem(accessibility_trusted=True)
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[KeyAction(action="mouse.click", params={})]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="mouse.click",
                                    params={"button": "right", "clicks": 2},
                                )
                            ]
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="mouse.scroll",
                                    params={"direction": "down", "amount": 5},
                                )
                            ]
                        ),
                        "knob.ccw": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="mouse.scroll",
                                    params={"direction": "left", "amount": 12},
                                )
                            ]
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host)
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            eng.dispatch_key(Event("key", key="knob.cw", state={"down": True}))
            eng.dispatch_key(Event("key", key="knob.ccw", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))

            self.assertEqual(host.mouse_clicks, [("left", 1), ("right", 2)])
            self.assertEqual(host.mouse_scrolls, [("down", 5), ("left", 12)])
        finally:
            eng.stop()

    def test_mouse_actions_require_accessibility_trust(self):
        host = FakeHostSystem(accessibility_trusted=False)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            res_click = eng.test_action("mouse.click", {"button": "left", "clicks": 1})
            self.assertFalse(res_click["ok"])
            self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res_click["message"])

            res_scroll = eng.test_action("mouse.scroll", {"direction": "up", "amount": 3})
            self.assertFalse(res_scroll["ok"])
            self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res_scroll["message"])

            self.assertEqual(host.mouse_clicks, [])
            self.assertEqual(host.mouse_scrolls, [])
        finally:
            eng.stop()

    def test_mouse_actions_reject_invalid_params(self):
        host = FakeHostSystem(accessibility_trusted=True)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            for bad_click in (
                {"button": "side", "clicks": 1},
                {"button": "left", "clicks": 0},
                {"button": "left", "clicks": 3},
                {"button": "left", "clicks": True},
                {"button": "left", "clicks": None},
            ):
                with self.subTest(bad_click=bad_click):
                    res = eng.test_action("mouse.click", bad_click)
                    self.assertFalse(res["ok"])

            for bad_scroll in (
                {"direction": "diagonal", "amount": 3},
                {"direction": "down", "amount": 0},
                {"direction": "down", "amount": 51},
                {"direction": "down", "amount": True},
                {"direction": "down", "amount": None},
            ):
                with self.subTest(bad_scroll=bad_scroll):
                    res = eng.test_action("mouse.scroll", bad_scroll)
                    self.assertFalse(res["ok"])

            self.assertEqual(host.mouse_clicks, [])
            self.assertEqual(host.mouse_scrolls, [])
        finally:
            eng.stop()

    def test_chord_quadrature_cw_detent_cycles_only_one_layer(self):
        led_fake = FakeKb1()
        vendor_fake = FakeKb1()
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "prev"})],
                        ),
                        "K01+knob.ccw": KeyBinding(
                            on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})],
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=led_fake)
        try:
            src = KeyboardSource(eng.bus, vendor_dev=vendor_fake)
            src._next_fn_poll = float("inf")
            # K01 按下 + 右旋一格完整正交序列: 3B -> 2B -> 0B -> 1B -> 3B -> 3F
            for mask in (0x3B, 0x2B, 0x0B, 0x1B, 0x3B, 0x3F):
                vendor_fake.push_response(
                    build_v2_packet(Cmd.KEY_STATUS, index=0, data=bytes([mask, 0, 0, 0]))
                )
                src._poll_vendor()
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            # Fn0 prev -> Fn4 (仅切换 1 次, 绝不会因 bit5 被触发再 next 回 Fn0)
            self.assertEqual(eng.snapshot()["active_fn"], 4)
            layer_actions = [a for a in eng.snapshot()["last_actions"] if a["action"] == "layer.cycle"]
            self.assertEqual(len(layer_actions), 1)
        finally:
            eng.stop()


class TestMediaActions(unittest.TestCase):
    def test_volume_actions_dispatch_through_host_system_and_propagate_errors(self):
        host = FakeHostSystem(accessibility_trusted=True, muted=False)
        keymap = KeymapConfig.from_yaml("config/keymap.yaml")
        eng = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host)
        try:
            for vaction in (
                "media.volume_mute",
                "media.volume_mute",
                "media.volume_up",
                "media.volume_unmute",
                "media.volume_mute_toggle",
                "media.volume_unmute",
                "media.volume_down",
            ):
                res = eng.test_action(vaction, {})
                self.assertTrue(res["ok"], (vaction, res))
                self.assertEqual(res["message"], vaction)

            self.assertEqual(
                host.volume_ops,
                ["mute", "mute", "up", "unmute", "toggle", "unmute", "down"],
            )
            self.assertEqual(
                host.media_keys,
                ["mute", "sound_up", "mute", "mute", "sound_down"],
            )

            # 真实 config/keymap.yaml 的旋钮映射 (fn0) 也经 HostSystem 分派
            host.volume_ops.clear()
            host.media_keys.clear()
            eng.dispatch_key(Event("key", key="knob.cw", state={"down": True}))
            eng.dispatch_key(Event("key", key="knob.ccw", state={"down": True}))
            eng.dispatch_key(Event("key", key="knob.press", state={"down": True}))
            self.assertTrue(eng.wait_for_actions(timeout=2.0))
            self.assertEqual(host.volume_ops, ["up", "down", "toggle"])
            self.assertEqual(host.media_keys, ["sound_up", "sound_down", "mute"])

            # 未授权辅助功能时返回中文指引且不触发操作
            host.accessibility_trusted = False
            host.volume_ops.clear()
            res_untrusted = eng.test_action("media.volume_up", {})
            self.assertFalse(res_untrusted["ok"])
            self.assertEqual(res_untrusted["message"], ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(host.volume_ops, [])

            # 宿主系统抛出 RuntimeError 时透传失败信息
            class FailingVolumeHost(FakeHostSystem):
                def control_volume(self, kind: str) -> None:
                    raise RuntimeError("NSEvent failed")

            eng_fail = Engine(
                Settings(),
                KeymapConfig(version=1),
                transport=FakeKb1(),
                host_system=FailingVolumeHost(accessibility_trusted=True),
            )
            try:
                res_fail = eng_fail.test_action("media.volume_up", {})
                self.assertFalse(res_fail["ok"])
                self.assertIn("NSEvent failed", res_fail["message"])
            finally:
                eng_fail.stop()
        finally:
            eng.stop()

    def test_playback_actions_target_default_app_or_explicit_app(self):
        host = FakeHostSystem(accessibility_trusted=True)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        try:
            verbs = {
                "media.play": "play",
                "media.pause": "pause",
                "media.play_pause": "play_pause",
                "media.next": "next",
                "media.previous": "previous",
                "media.stop": "stop",
            }
            for action, verb in verbs.items():
                res = eng.test_action(action, {})
                self.assertTrue(res["ok"], (action, res))
                self.assertEqual(host.media_commands[-1], (verb, "Music"))

            res = eng.test_action("media.next", {"app": "Safari"})
            self.assertTrue(res["ok"])
            self.assertEqual(host.media_commands[-1], ("next", "Safari"))

            res = eng.test_action("media.stop", {"app": ""})
            self.assertTrue(res["ok"])
            self.assertEqual(host.media_commands[-1], ("stop", "Music"))
            res = eng.test_action("media.stop", {"app": 123})
            self.assertFalse(res["ok"])
        finally:
            eng.stop()

    def test_cross_platform_mod_hotkey_paste_launch_app_and_snapshot_host(self):
        from kb1hub.events.sources.media import MediaSource

        # macOS: mod -> cmd, snapshot 包含 host 元数据
        mac_host = FakeHostSystem(
            accessibility_trusted=True,
            clipboard_text="keep",
            platform="darwin",
            media_state=("playing", "Music"),
        )
        eng_mac = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=mac_host)
        try:
            snap = eng_mac.snapshot()
            self.assertEqual(snap["host"]["platform"], "darwin")
            self.assertEqual(snap["host"]["display_name"], "macOS")
            self.assertTrue(snap["host"]["input_permission_required"])
            self.assertTrue(snap["host"]["input_permission_granted"])
            self.assertTrue(snap["accessibility_trusted"])

            self.assertTrue(eng_mac.test_action("keyboard.hotkey", {"keys": "mod+c"})["ok"])
            self.assertTrue(eng_mac.test_action("type_text", {"text": "hi", "mode": "paste"})["ok"])
            self.assertTrue(eng_mac.test_action("launch_app", {"app": "Safari"})["ok"])
            self.assertEqual(mac_host.hotkeys, ["cmd+c", "cmd+v"])
            self.assertEqual(mac_host.launched_apps, ["Safari"])
            self.assertFalse(eng_mac.test_action("launch_app", {"app": ""})["ok"])

            src = MediaSource(eng_mac.bus, ["Music", "Spotify"], host_system=mac_host)
            self.assertEqual(src._scan(), ("playing", "Music"))
        finally:
            eng_mac.stop()

        # Windows/Linux: mod -> ctrl, 不再硬编码 cmd+v 或 macOS 辅助功能阻断
        for plat, expected_name in (("win32", "Windows"), ("linux", "Linux")):
            with self.subTest(platform=plat):
                host = FakeHostSystem(
                    accessibility_trusted=False,
                    clipboard_text="orig",
                    platform=plat,  # type: ignore[arg-type]
                )
                eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
                try:
                    snap = eng.snapshot()
                    self.assertEqual(snap["host"]["platform"], plat)
                    self.assertEqual(snap["host"]["display_name"], expected_name)
                    self.assertFalse(snap["host"]["input_permission_required"])
                    self.assertTrue(snap["host"]["input_permission_granted"])
                    self.assertTrue(snap["accessibility_trusted"])

                    self.assertTrue(eng.test_action("keyboard.hotkey", {"keys": "mod+c"})["ok"])
                    self.assertTrue(eng.test_action("type_text", {"text": "hi", "mode": "paste"})["ok"])
                    self.assertEqual(host.hotkeys, ["ctrl+c", "ctrl+v"])
                finally:
                    eng.stop()

    def test_launch_app_and_open_url_runtime_errors_and_media_source_reuse(self):
        from unittest import mock

        from kb1hub.events.sources.media import MediaSource

        class _TimeoutHost(FakeHostSystem):
            def launch_app(self, app: str) -> None:
                raise RuntimeError("打开应用失败: timed out")

            def open_url(self, url: str, browser: str | None = None) -> None:
                raise RuntimeError("打开网址失败: timed out")

        eng = Engine(
            Settings(),
            KeymapConfig(version=1),
            transport=FakeKb1(),
            host_system=_TimeoutHost(accessibility_trusted=True),
        )
        try:
            res_app = eng.test_action("launch_app", {"app": "Safari"})
            self.assertFalse(res_app["ok"])
            self.assertIn("timed out", res_app["message"])

            res_url = eng.test_action("open_url", {"url": "https://example.com"})
            self.assertFalse(res_url["ok"])
            self.assertIn("timed out", res_url["message"])

            # 未显式传入 host_system 时，MediaSource 只创建并复用单个适配器实例
            fake_host = FakeHostSystem(media_state=("paused", "Spotify"))
            with mock.patch(
                "kb1hub.events.sources.media.create_host_system",
                return_value=fake_host,
            ) as mock_factory:
                src = MediaSource(eng.bus, ["Music", "Spotify"])
                self.assertEqual(src._scan(), ("paused", "Spotify"))
                self.assertEqual(src._scan(), ("paused", "Spotify"))
                self.assertEqual(mock_factory.call_count, 1)
        finally:
            eng.stop()


class TestPlatformScopedAndMacBrightnessActions(unittest.TestCase):
    def test_action_schemas_platform_metadata_and_macos_group_order(self):
        from kb1hub.actions import action_schemas

        mac_list = action_schemas(platform="darwin")
        win_list = action_schemas(platform="win32")
        self.assertEqual([a["name"] for a in mac_list], [a["name"] for a in win_list])

        mac_map = {a["name"]: a for a in mac_list}
        win_map = {a["name"]: a for a in win_list}

        for name in ("macos.brightness_down", "macos.brightness_up"):
            self.assertIn(name, mac_map)
            self.assertEqual(mac_map[name]["group"], "macOS 系统")
            self.assertEqual(mac_map[name]["params"], {})
            self.assertEqual(mac_map[name]["platforms"], ["darwin"])
            self.assertTrue(mac_map[name]["supported"])
            self.assertEqual(win_map[name]["platforms"], ["darwin"])
            self.assertFalse(win_map[name]["supported"])

        self.assertEqual(mac_map["media.volume_up"]["platforms"], [])
        self.assertTrue(mac_map["media.volume_up"]["supported"])
        self.assertTrue(win_map["media.volume_up"]["supported"])

        mac_idx = {a["name"]: i for i, a in enumerate(mac_list)}
        self.assertLess(mac_idx["set_led"], mac_idx["macos.brightness_down"])
        self.assertLess(mac_idx["macos.brightness_down"], mac_idx["macos.brightness_up"])

    def test_brightness_actions_dispatch_on_darwin_and_guard_on_non_darwin(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="macos.brightness_down"),
                                KeyAction(action="set_led", params={"color": "#00FF00"}),
                            ]
                        ),
                        "knob.cw": KeyBinding(
                            on_press=[KeyAction(action="macos.brightness_up")]
                        ),
                        "K01+knob.cw": KeyBinding(
                            on_press=[KeyAction(action="macos.brightness_up")]
                        ),
                    }
                )
            },
        )

        # darwin: binds to keys/knob/chords and dispatches via HostSystem
        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac = Engine(Settings(), keymap, transport=FakeKb1(), host_system=mac_host)
        try:
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": False}))
            eng_mac.dispatch_key(Event("key", key="knob.cw", state={"down": True}))
            eng_mac.dispatch_key(Event("key", key="K01+knob.cw", state={"down": True}))
            self.assertTrue(eng_mac.wait_for_actions(timeout=2.0))
            self.assertEqual(mac_host.brightness_ops, ["down", "up", "up"])

            res_down = eng_mac.test_action("macos.brightness_down", {})
            res_up = eng_mac.test_action("macos.brightness_up", {})
            self.assertTrue(res_down["ok"])
            self.assertTrue(res_up["ok"])
            self.assertEqual(mac_host.brightness_ops[-2:], ["down", "up"])

            mac_host.accessibility_trusted = False
            mac_host.brightness_ops.clear()
            res_untrusted = eng_mac.test_action("macos.brightness_up", {})
            self.assertFalse(res_untrusted["ok"])
            self.assertEqual(res_untrusted["message"], ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(mac_host.brightness_ops, [])
        finally:
            eng_mac.stop()

        # win32: permissive YAML save/load, guard blocks macos.* cleanly without breaking subsequent steps
        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            keymap.save_yaml(km_path)
            loaded = KeymapConfig.from_yaml(km_path)

        win_host = FakeHostSystem(platform="win32")
        fake_hw = FakeKb1()
        eng_win = Engine(Settings(), loaded, transport=fake_hw, host_system=win_host)
        try:
            fake_hw.drain()
            eng_win.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_win.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_win.wait_for_actions(timeout=2.0))
            self.assertEqual(win_host.brightness_ops, [])
            self.assertEqual(eng_win.led.status_color, (0, 255, 0))
            recent = eng_win.snapshot()["last_actions"]
            self.assertEqual(recent[-2]["action"], "macos.brightness_down")
            self.assertFalse(recent[-2]["ok"])
            self.assertEqual(recent[-1]["action"], "set_led")
            self.assertTrue(recent[-1]["ok"])

            res_test = eng_win.test_action("macos.brightness_up", {})
            self.assertFalse(res_test["ok"])
            self.assertEqual(res_test["message"], "该动作仅支持 macOS 系统")
        finally:
            eng_win.stop()

    def test_dictation_action_schema_dispatch_guidance_and_non_darwin_guard(self):
        from kb1hub.actions import action_schemas

        mac_map = {a["name"]: a for a in action_schemas(platform="darwin")}
        win_map = {a["name"]: a for a in action_schemas(platform="win32")}
        self.assertIn("macos.dictation", mac_map)
        self.assertEqual(mac_map["macos.dictation"]["group"], "macOS 系统")
        self.assertEqual(mac_map["macos.dictation"]["params"], {})
        self.assertEqual(mac_map["macos.dictation"]["platforms"], ["darwin"])
        self.assertTrue(mac_map["macos.dictation"]["supported"])
        self.assertFalse(win_map["macos.dictation"]["supported"])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="macos.dictation"),
                                KeyAction(action="set_led", params={"color": "#00FF00"}),
                            ]
                        ),
                        "knob.press": KeyBinding(
                            on_double_press=[KeyAction(action="macos.dictation")]
                        ),
                    }
                )
            },
        )

        # darwin: dispatches trigger_dictation(), fires optional engine hook on success only
        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac = Engine(Settings(), keymap, transport=FakeKb1(), host_system=mac_host)
        hook_calls: list[str] = []
        try:
            eng_mac.notify_dictation_triggered = lambda **_kw: hook_calls.append("triggered")
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_mac.wait_for_actions(timeout=2.0))
            self.assertEqual(mac_host.dictation_triggers, 1)
            self.assertEqual(hook_calls, ["triggered"])
            self.assertEqual(eng_mac.led.status_color, (0, 255, 0))

            res_ok = eng_mac.test_action("macos.dictation", {})
            self.assertTrue(res_ok["ok"])
            self.assertEqual(mac_host.dictation_triggers, 2)
            self.assertEqual(hook_calls, ["triggered", "triggered"])

            # Disabled dictation -> structured ActionResult(False) with System Settings guidance, no hook
            mac_host.dictation_enabled = False
            res_dis = eng_mac.test_action("macos.dictation", {})
            self.assertFalse(res_dis["ok"])
            self.assertIn("系统设置 → 键盘 → 听写", res_dis["message"])
            self.assertEqual(mac_host.dictation_triggers, 2)
            self.assertEqual(hook_calls, ["triggered", "triggered"])

            # Untrusted Accessibility -> structured ActionResult(False) with Accessibility guidance, no hook
            mac_host.dictation_enabled = True
            mac_host.accessibility_trusted = False
            res_perm = eng_mac.test_action("macos.dictation", {})
            self.assertFalse(res_perm["ok"])
            self.assertEqual(res_perm["message"], ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(mac_host.dictation_triggers, 2)
            self.assertEqual(hook_calls, ["triggered", "triggered"])
        finally:
            eng_mac.stop()

        # win32: permissive YAML load/save + safe degradation without breaking subsequent steps
        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            keymap.save_yaml(km_path)
            loaded = KeymapConfig.from_yaml(km_path)

        win_host = FakeHostSystem(platform="win32")
        eng_win = Engine(Settings(), loaded, transport=FakeKb1(), host_system=win_host)
        try:
            eng_win.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_win.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_win.wait_for_actions(timeout=2.0))
            self.assertEqual(win_host.dictation_triggers, 0)
            self.assertEqual(eng_win.led.status_color, (0, 255, 0))
            recent = eng_win.snapshot()["last_actions"]
            self.assertEqual(recent[-2]["action"], "macos.dictation")
            self.assertFalse(recent[-2]["ok"])
            self.assertEqual(recent[-1]["action"], "set_led")
            self.assertTrue(recent[-1]["ok"])

            res_win = eng_win.test_action("macos.dictation", {})
            self.assertFalse(res_win["ok"])
            self.assertEqual(res_win["message"], "该动作仅支持 macOS 系统")
        finally:
            eng_win.stop()

    def test_dictation_lighting_lifecycle_sampling_order_and_grace_revert(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")])
                    }
                )
            },
            led=[LedRule(when={"media": "playing"}, color="#00FF00")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=True,
                end_flash_color="#34C759",
                end_flash_ms=100,
            ),
        )
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_poll_interval_s=0.015,
            dictation_start_grace_s=0.07,
            dictation_preoccupied_timeout_s=0.25,
        )
        ui_events: list[dict] = []
        eng.subscribe_ui(lambda ev, p: ui_events.append(p) if ev == "state" else None)

        try:
            eng.apply_media("playing")
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
            fake.drain()

            # 1) Starting -> mic stays False past grace -> NEVER lights LED, silent revert, NO end flash
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
            self.assertEqual(fake.drain(), [])

            time.sleep(0.13)
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            self.assertEqual(fake.drain(), [])

            # 2) Starting -> mic activates within grace -> lights active_color -> mic drops -> end flash -> restore
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            # Not confirmed yet -> still green
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
            time.sleep(0.025)
            host.mic_active = True
            time.sleep(0.09)
            self.assertEqual(eng.snapshot()["dictation"], {"active": True})
            self.assertEqual(eng.led.status_color, (255, 59, 48))
            self.assertTrue(ui_events[-1]["dictation"]["active"])
            self.assertEqual(ui_events[-1]["led_status_color"], (255, 59, 48))
            fake.drain()

            host.mic_active = False
            time.sleep(0.18)
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            rgbs_active = [pkt_rgb(p) for p in fake.drain()]
            self.assertIn((52, 199, 89), rgbs_active)
            self.assertEqual(rgbs_active[-1], (0, 255, 0))

            # 3) Fast-activating mic inside trigger_dictation(): sampled BEFORE trigger -> active immediately (not preoccupied)
            orig_trigger = host.trigger_dictation

            def fast_mic_trigger() -> None:
                orig_trigger()
                host.mic_active = True

            host.trigger_dictation = fast_mic_trigger  # type: ignore[method-assign]
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.snapshot()["dictation"], {"active": True})
            self.assertEqual(eng.led.status_color, (255, 59, 48))
            time.sleep(0.04)
            fake.drain()

            # Mic drops -> exits within debounce window (far shorter than 0.25s preoccupied timeout)
            host.mic_active = False
            time.sleep(0.08)
            self.assertEqual(eng.snapshot()["dictation"], {"active": False})
        finally:
            eng.stop()

    def test_dictation_lighting_preoccupied_retrigger_and_timeout(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        keymap = KeymapConfig(
            version=1,
            profiles={"fn0": Profile(keys={"K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")])})},
            led=[LedRule(when={"media": "stopped"}, color="#FF0000")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=True,
                end_flash_color="#34C759",
                end_flash_ms=100,
            ),
        )
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=True)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.08,
            dictation_preoccupied_timeout_s=0.10,
        )
        try:
            eng.apply_media("stopped")
            self.assertEqual(eng.led.status_color, (255, 0, 0))
            fake.drain()

            # 1) Pre-occupied -> re-trigger exits with end flash
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.led.status_color, (255, 59, 48))
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            fake.drain()

            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (255, 0, 0))
            time.sleep(0.16)
            rgbs_retrigger = [pkt_rgb(p) for p in fake.drain()]
            self.assertIn((52, 199, 89), rgbs_retrigger)
            self.assertEqual(rgbs_retrigger[-1], (255, 0, 0))

            # 2) Pre-occupied -> 60s (short 0.10s) fallback timeout exits with end flash
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            fake.drain()
            time.sleep(0.25)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            rgbs_timeout = [pkt_rgb(p) for p in fake.drain()]
            self.assertIn((52, 199, 89), rgbs_timeout)
            self.assertEqual(rgbs_timeout[-1], (255, 0, 0))

            # 3) Re-trigger while in `starting` -> cancels silently, LED never lights, NO end flash
            host.mic_active = False
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng._dictation_state, "starting")
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(fake.drain(), [])

            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng._dictation_state, "idle")
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            time.sleep(0.06)
            self.assertEqual(fake.drain(), [])
        finally:
            eng.stop()

    def test_dictation_lighting_arbitration_overlay_restore_non_darwin_and_cleanup(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")]),
                        "K02": KeyBinding(on_press=[KeyAction(action="layer.cycle", params={"direction": "next"})]),
                        "K03": KeyBinding(on_press=[KeyAction(action="flash_led", params={"color": "#0000FF", "duration_ms": 40})]),
                    }
                )
            },
            led=[
                LedRule(when={"media": "playing", "layer": "fn0"}, color="#00FF00"),
                LedRule(when={"media": "playing", "layer": "fn1"}, color="#FFFF00"),
            ],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=False,
            ),
        )
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
        )
        try:
            eng.apply_media("playing")
            self.assertEqual(eng.led.status_color, (0, 255, 0))

            # Activate dictation and transition to active
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            host.mic_active = True
            time.sleep(0.03)
            self.assertEqual(eng.led.status_color, (255, 59, 48))

            # Flash LED during dictation -> flashes blue then restores to dictation active_color
            fake.drain()
            eng.dispatch_key(Event("key", key="K03", state={"down": True}))
            eng.dispatch_key(Event("key", key="K03", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            time.sleep(0.08)
            flash_rgbs = [pkt_rgb(p) for p in fake.drain()]
            self.assertIn((0, 0, 255), flash_rgbs)
            self.assertEqual(flash_rgbs[-1], (255, 59, 48))

            # Layer switch during dictation -> Layer Gauge holds, on release restores to dictation active_color
            eng.led.show_layer_gauge(1, duration_ms=40)
            eng.set_layer(1)
            self.assertEqual(eng.snapshot()["active_fn"], 1)
            self.assertEqual(eng.led.status_color, (255, 59, 48))
            time.sleep(0.08)
            gauge_restore_rgbs = [pkt_rgb(p) for p in fake.drain()]
            self.assertEqual(gauge_restore_rgbs[-1], (255, 59, 48))

            # Mic drops -> restores to fn1 rule color (#FFFF00)
            host.mic_active = False
            time.sleep(0.08)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (255, 255, 0))

            # Reload keymap during active dictation cancels tracking and applies new LED
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            host.mic_active = True
            time.sleep(0.04)
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            new_km = KeymapConfig(
                version=1,
                profiles=keymap.profiles,
                led=[LedRule(when={"media": "playing"}, color="#112233")],
                dictation_led=DictationLedConfig(enabled=True, active_color="#FF3B30"),
            )
            eng.reload_keymap(new_km)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (0x11, 0x22, 0x33))
        finally:
            eng.stop()

        # Non-darwin host ignores dictation_led completely
        win_host = FakeHostSystem(platform="win32", mic_active=True)
        eng_win = Engine(Settings(), keymap, transport=FakeKb1(), host_system=win_host)
        try:
            eng_win.apply_media("playing")
            self.assertEqual(eng_win.led.status_color, (0, 255, 0))
            eng_win.notify_dictation_triggered(was_mic_active=False)
            self.assertFalse(eng_win.snapshot()["dictation"]["active"])
            self.assertEqual(eng_win.led.status_color, (0, 255, 0))
        finally:
            eng_win.stop()

    def test_mission_control_spotlight_and_dnd_actions_engine_and_non_darwin_guard(self):
        from kb1hub.actions import action_schemas
        from kb1hub.platform.base import DEFAULT_DND_SHORTCUT_NAME, DND_SETUP_GUIDANCE

        mac_list = action_schemas(platform="darwin")
        win_list = action_schemas(platform="win32")
        mac_map = {a["name"]: a for a in mac_list}
        win_map = {a["name"]: a for a in win_list}

        for name, expected_order in (
            ("macos.mission_control", 20),
            ("macos.spotlight", 30),
            ("macos.do_not_disturb", 50),
        ):
            self.assertIn(name, mac_map)
            self.assertEqual(mac_map[name]["group"], "macOS 系统")
            self.assertEqual(mac_map[name]["order"], expected_order)
            self.assertEqual(mac_map[name]["platforms"], ["darwin"])
            self.assertTrue(mac_map[name]["supported"])
            self.assertEqual(win_map[name]["platforms"], ["darwin"])
            self.assertFalse(win_map[name]["supported"])

        self.assertEqual(mac_map["macos.mission_control"]["params"], {})
        self.assertEqual(mac_map["macos.spotlight"]["params"], {})
        dnd_params = mac_map["macos.do_not_disturb"]["params"]
        self.assertIn("shortcut_name", dnd_params)
        self.assertEqual(dnd_params["shortcut_name"]["type"], "string")
        self.assertTrue(dnd_params["shortcut_name"]["optional"])
        self.assertEqual(dnd_params["shortcut_name"]["default"], DEFAULT_DND_SHORTCUT_NAME)

        # Ordering inside "macOS 系统" group
        mac_idx = {a["name"]: i for i, a in enumerate(mac_list)}
        self.assertLess(mac_idx["macos.brightness_up"], mac_idx["macos.mission_control"])
        self.assertLess(mac_idx["macos.mission_control"], mac_idx["macos.spotlight"])
        self.assertLess(mac_idx["macos.spotlight"], mac_idx["macos.dictation"])
        self.assertLess(mac_idx["macos.dictation"], mac_idx["macos.do_not_disturb"])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="macos.mission_control"),
                                KeyAction(action="macos.spotlight"),
                                KeyAction(action="macos.do_not_disturb"),
                                KeyAction(action="set_led", params={"color": "#00FF00"}),
                            ]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(
                                    action="macos.do_not_disturb",
                                    params={"shortcut_name": "Focus Work"},
                                )
                            ]
                        ),
                    }
                )
            },
        )

        # darwin: dispatches all 3 actions + custom/empty shortcut_name + error guidance
        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac = Engine(Settings(), keymap, transport=FakeKb1(), host_system=mac_host)
        try:
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_mac.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_mac.wait_for_actions(timeout=2.0))
            eng_mac.dispatch_key(Event("key", key="K02", state={"down": True}))
            eng_mac.dispatch_key(Event("key", key="K02", state={"down": False}))
            self.assertTrue(eng_mac.wait_for_actions(timeout=2.0))
            self.assertEqual(mac_host.mission_control_triggers, 1)
            self.assertEqual(mac_host.spotlight_triggers, 1)
            self.assertEqual(mac_host.dnd_toggles, ["Toggle Do Not Disturb", "Focus Work"])
            self.assertEqual(eng_mac.led.status_color, (0, 255, 0))

            # Explicit empty string clears shortcut_name fallback -> None
            res_empty = eng_mac.test_action("macos.do_not_disturb", {"shortcut_name": ""})
            self.assertTrue(res_empty["ok"])
            self.assertEqual(mac_host.dnd_toggles[-1], None)

            # Invalid shortcut_name type -> structured ActionResult(False)
            res_bad = eng_mac.test_action("macos.do_not_disturb", {"shortcut_name": 123})
            self.assertFalse(res_bad["ok"])
            self.assertIn("字符串", res_bad["message"])

            # Untrusted Accessibility -> Spotlight fails with ACCESSIBILITY_ERROR_MSG; Mission Control still works
            mac_host.accessibility_trusted = False
            res_mc_untrusted = eng_mac.test_action("macos.mission_control", {})
            self.assertTrue(res_mc_untrusted["ok"])
            res_spot_untrusted = eng_mac.test_action("macos.spotlight", {})
            self.assertFalse(res_spot_untrusted["ok"])
            self.assertEqual(res_spot_untrusted["message"], ACCESSIBILITY_ERROR_MSG)

            # Unconfigured DND -> returns one-step Chinese setup guidance
            mac_host.accessibility_trusted = True
            mac_host.dnd_configured = False
            res_dnd_unconfigured = eng_mac.test_action("macos.do_not_disturb", {})
            self.assertFalse(res_dnd_unconfigured["ok"])
            self.assertEqual(res_dnd_unconfigured["message"], DND_SETUP_GUIDANCE)
        finally:
            eng_mac.stop()

        # win32: permissive YAML save/load, triggers fail safely without breaking set_led
        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            keymap.save_yaml(km_path)
            loaded = KeymapConfig.from_yaml(km_path)

        win_host = FakeHostSystem(platform="win32")
        eng_win = Engine(Settings(), loaded, transport=FakeKb1(), host_system=win_host)
        try:
            eng_win.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_win.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_win.wait_for_actions(timeout=2.0))
            self.assertEqual(win_host.mission_control_triggers, 0)
            self.assertEqual(win_host.spotlight_triggers, 0)
            self.assertEqual(win_host.dnd_toggles, [])
            self.assertEqual(eng_win.led.status_color, (0, 255, 0))
            recent = eng_win.snapshot()["last_actions"]
            self.assertEqual(
                [(a["action"], a["ok"]) for a in recent[-4:]],
                [
                    ("macos.mission_control", False),
                    ("macos.spotlight", False),
                    ("macos.do_not_disturb", False),
                    ("set_led", True),
                ],
            )
            for name in ("macos.mission_control", "macos.spotlight", "macos.do_not_disturb"):
                res_win = eng_win.test_action(name, {})
                self.assertFalse(res_win["ok"])
                self.assertEqual(res_win["message"], "该动作仅支持 macOS 系统")
        finally:
            eng_win.stop()

    def test_dictation_end_flash_packet_order_grace_clamp_stop_and_lock_discipline(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        def distinct_rgbs(pkts: list[bytes]) -> list[tuple[int, int, int]]:
            seq: list[tuple[int, int, int]] = []
            for pkt in pkts:
                rgb = pkt_rgb(pkt)
                if not seq or seq[-1] != rgb:
                    seq.append(rgb)
            return seq

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={"K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")])}
                )
            },
            led=[LedRule(when={"media": "playing"}, color="#00FF00")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=True,
                end_flash_color="#34C759",
                end_flash_ms=100,
            ),
        )

        # 1) Exact hardware frame sequence on end_flash: ONLY [end_flash_color, restored_color]
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.12,
        )
        try:
            eng.apply_media("playing")
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            host.mic_active = True
            time.sleep(0.035)
            fake.drain()

            host.mic_active = False
            time.sleep(0.18)
            self.assertEqual(
                distinct_rgbs(fake.drain()),
                [(52, 199, 89), (0, 255, 0)],
            )
        finally:
            eng.stop()

        # 2) First starting poll delay clamped by dictation_start_grace_s (< poll_interval_s)
        host_clamp = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        eng_clamp = Engine(
            Settings(),
            keymap,
            transport=FakeKb1(),
            host_system=host_clamp,
            dictation_poll_interval_s=0.5,
            dictation_start_poll_interval_s=0.5,
            dictation_start_grace_s=0.04,
        )
        try:
            eng_clamp.apply_media("playing")
            eng_clamp.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_clamp.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_clamp.wait_for_actions())
            self.assertEqual(eng_clamp._dictation_state, "starting")
            self.assertFalse(eng_clamp.snapshot()["dictation"]["active"])
            time.sleep(0.12)
            self.assertEqual(eng_clamp._dictation_state, "idle")
            self.assertFalse(eng_clamp.snapshot()["dictation"]["active"])
        finally:
            eng_clamp.stop()

        # 3) Engine.stop() cancels active dictation & LedController flash timers cleanly
        in_mic_probe = threading.Event()
        allow_mic_return = threading.Event()

        def blocking_mic() -> bool:
            in_mic_probe.set()
            allow_mic_return.wait(timeout=1.0)
            return False

        host_stop = FakeHostSystem(
            accessibility_trusted=True, platform="darwin", mic_active=blocking_mic
        )
        fake_stop = FakeKb1()
        eng_stop = Engine(
            Settings(),
            keymap,
            transport=fake_stop,
            host_system=host_stop,
            dictation_poll_interval_s=0.01,
            dictation_start_grace_s=0.015,
        )
        try:
            eng_stop.apply_media("playing")
            eng_stop.notify_dictation_triggered(was_mic_active=False)
            self.assertTrue(in_mic_probe.wait(timeout=1.0))
            eng_stop.stop()
            fake_stop.drain()
            allow_mic_return.set()
            time.sleep(0.1)
            self.assertEqual(fake_stop.drain(), [])
        finally:
            allow_mic_return.set()
            eng_stop.stop()

        # Also check stop() cancels an in-flight LedController flash timer
        fake_flash_stop = FakeKb1()
        eng_flash_stop = Engine(Settings(), keymap, transport=fake_flash_stop)
        try:
            eng_flash_stop.apply_media("playing")
            fake_flash_stop.drain()
            eng_flash_stop.led.flash((10, 20, 30), duration_ms=80)
            fake_flash_stop.drain()
            eng_flash_stop.stop()
            time.sleep(0.14)
            self.assertEqual(fake_flash_stop.drain(), [])
        finally:
            eng_flash_stop.stop()

        # 4) cycle_layer must not hold Engine._lock across external host_system queries
        class _ReenteringHost(FakeHostSystem):
            def __init__(self) -> None:
                super().__init__(platform="darwin")
                self.engine_ref: Engine | None = None
                self.snap_err: BaseException | None = None
                self._probing = False

            def platform_info(self):
                if self.engine_ref is not None and not self._probing:
                    self._probing = True
                    done = threading.Event()

                    def _probe() -> None:
                        try:
                            self.engine_ref.snapshot()
                        except BaseException as exc:  # pragma: no cover
                            self.snap_err = exc
                        finally:
                            done.set()

                    t = threading.Thread(target=_probe, daemon=True)
                    t.start()
                    try:
                        if not done.wait(timeout=0.5):
                            raise TimeoutError("deadlock: Engine._lock held across platform_info")
                    finally:
                        self._probing = False
                return super().platform_info()

        re_host = _ReenteringHost()
        eng_lock = Engine(Settings(), keymap, transport=FakeKb1(), host_system=re_host)
        try:
            re_host.engine_ref = eng_lock
            eng_lock.cycle_layer("next")
            self.assertIsNone(re_host.snap_err)
        finally:
            re_host.engine_ref = None
            eng_lock.stop()

    def test_dictation_stop_race_and_failed_stop_recovery(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        def distinct_rgbs(pkts: list[bytes]) -> list[tuple[int, int, int]]:
            seq: list[tuple[int, int, int]] = []
            for pkt in pkts:
                rgb = pkt_rgb(pkt)
                if not seq or seq[-1] != rgb:
                    seq.append(rgb)
            return seq

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={"K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")])}
                )
            },
            led=[LedRule(when={"media": "playing"}, color="#00FF00")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=True,
                end_flash_color="#34C759",
                end_flash_ms=100,
            ),
        )

        # 1) Slow stop trigger where mic drops mid-trigger: must exit cleanly once, never bounce to preoccupied
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_preoccupied_timeout_s=0.50,
            dictation_release_debounce_polls=1,
        )
        try:
            eng.apply_media("playing")
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            host.mic_active = True
            time.sleep(0.035)
            fake.drain()

            orig_trigger = host.trigger_dictation
            in_slow_stop = threading.Event()

            def slow_stop_trigger() -> None:
                orig_trigger()
                host.mic_active = False
                in_slow_stop.set()
                time.sleep(0.08)

            host.trigger_dictation = slow_stop_trigger  # type: ignore[method-assign]
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(in_slow_stop.wait(timeout=1.0))
            time.sleep(0.04)
            # While trigger_dictation is still running, background poll must NOT have exited early
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            self.assertTrue(eng.wait_for_actions())
            self.assertFalse(eng.snapshot()["dictation"]["active"])

            time.sleep(0.18)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            self.assertEqual(
                distinct_rgbs(fake.drain()),
                [(52, 199, 89), (0, 255, 0)],
            )
        finally:
            eng.stop()

        # 2) Failed stop trigger: abort_dictation_trigger restores polling so subsequent mic drop exits
        host2 = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake2 = FakeKb1()
        eng2 = Engine(
            Settings(),
            keymap,
            transport=fake2,
            host_system=host2,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=2,
        )
        try:
            eng2.apply_media("playing")
            eng2.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            host2.mic_active = True
            time.sleep(0.035)
            fake2.drain()

            def failing_stop_trigger() -> None:
                raise RuntimeError("menu click failed")

            host2.trigger_dictation = failing_stop_trigger  # type: ignore[method-assign]
            eng2.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            self.assertTrue(eng2.snapshot()["dictation"]["active"])
            self.assertEqual(fake2.drain(), [])

            host2.mic_active = False
            time.sleep(0.16)
            self.assertFalse(eng2.snapshot()["dictation"]["active"])
            self.assertEqual(eng2.led.status_color, (0, 255, 0))
        finally:
            eng2.stop()

    def test_dictation_debounce_media_dedup_and_set_led_priority(self):
        from kb1hub.config import DictationLedConfig

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")]),
                        "K02": KeyBinding(on_press=[KeyAction(action="set_led", params={"color": "#AA00BB"})]),
                        "K03": KeyBinding(on_press=[KeyAction(action="set_led", params={"color": "#112233"})]),
                    }
                )
            },
            led=[
                LedRule(when={"media": "playing"}, color="#00FF00"),
                LedRule(when={"media": "paused"}, color="#FFFF00"),
                LedRule(when={"media": "stopped"}, color="#FF0000"),
            ],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=False,
            ),
        )

        # 1) Single False poll does NOT drop dictation; media transitions emit 0 HID packets during dictation
        mic_state = {"mode": "idle", "glitched": False}

        def scripted_mic() -> bool:
            mode = mic_state["mode"]
            if mode == "idle":
                return False
            if mode == "glitch_once":
                if not mic_state["glitched"]:
                    mic_state["glitched"] = True
                    return False
                return True
            return mode == "active"

        host = FakeHostSystem(
            accessibility_trusted=True,
            platform="darwin",
            mic_active=scripted_mic,
        )
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=2,
        )
        try:
            eng.apply_media("playing")
            self.assertEqual(eng.led.status_color, (0, 255, 0))
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            mic_state["mode"] = "active"
            time.sleep(0.035)
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            fake.drain()

            # Media fluctuates during active dictation + single False mic poll -> 0 packets, stays active
            mic_state["mode"] = "glitch_once"
            eng.apply_media("paused")
            eng.apply_media("stopped")
            eng.apply_media("playing")
            time.sleep(0.06)
            self.assertTrue(mic_state["glitched"])
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (255, 59, 48))
            self.assertEqual(fake.drain(), [])

            # 2 consecutive False polls -> exits and restores latest media rule (#00FF00)
            mic_state["mode"] = "idle"
            time.sleep(0.08)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertEqual(eng.led.status_color, (0, 255, 0))
        finally:
            eng.stop()

        # 2) set_led before dictation restores manual color; set_led during dictation is deferred until exit
        host2 = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake2 = FakeKb1()
        eng2 = Engine(
            Settings(),
            keymap,
            transport=fake2,
            host_system=host2,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=2,
        )
        try:
            eng2.apply_media("playing")
            eng2.dispatch_key(Event("key", key="K02", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K02", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            self.assertEqual(eng2.led.status_color, (0xAA, 0x00, 0xBB))

            # Start dictation -> active, then mic drops -> restores #AA00BB
            eng2.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            host2.mic_active = True
            time.sleep(0.03)
            self.assertEqual(eng2.led.status_color, (255, 59, 48))
            host2.mic_active = False
            time.sleep(0.07)
            self.assertFalse(eng2.snapshot()["dictation"]["active"])
            self.assertEqual(eng2.led.status_color, (0xAA, 0x00, 0xBB))

            # Trigger dictation again, then press K03 (set_led #112233) mid-dictation:
            # Must NOT overwrite dictation LED while active; applies #112233 after exit
            eng2.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            host2.mic_active = True
            time.sleep(0.03)
            fake2.drain()

            eng2.dispatch_key(Event("key", key="K03", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K03", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            self.assertEqual(eng2.led.status_color, (255, 59, 48))
            self.assertEqual(fake2.drain(), [])

            host2.mic_active = False
            time.sleep(0.07)
            self.assertFalse(eng2.snapshot()["dictation"]["active"])
            self.assertEqual(eng2.led.status_color, (0x11, 0x22, 0x33))

            # 3) Pre-dictation set_led survives media pause/play events occurring DURING dictation
            eng2.dispatch_key(Event("key", key="K02", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K02", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            self.assertEqual(eng2.led.status_color, (0xAA, 0x00, 0xBB))

            eng2.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng2.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng2.wait_for_actions())
            host2.mic_active = True
            time.sleep(0.03)
            self.assertTrue(eng2.snapshot()["dictation"]["active"])

            eng2.apply_media("paused")
            eng2.apply_media("playing")
            self.assertEqual(eng2.led.status_color, (255, 59, 48))

            host2.mic_active = False
            time.sleep(0.07)
            self.assertFalse(eng2.snapshot()["dictation"]["active"])
            self.assertEqual(eng2.led.status_color, (0xAA, 0x00, 0xBB))

            # Outside dictation, apply_media clears manual LED color back to LED Rule
            eng2.apply_media("paused")
            self.assertEqual(eng2.led.status_color, (255, 255, 0))
        finally:
            eng2.stop()

    def test_dictation_restart_cancels_stale_end_flash_and_shutdown_skips_queued_trigger(self):
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")]),
                        "K02": KeyBinding(on_press=[KeyAction(action="flash_led", params={"color": "#0000FF", "duration_ms": 200})]),
                    }
                )
            },
            led=[LedRule(when={"media": "playing"}, color="#00FF00")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#FF3B30",
                end_flash_enabled=True,
                end_flash_color="#34C759",
                end_flash_ms=500,
            ),
        )

        # 1) Restarting dictation during long end_flash immediately cancels stale end_flash and lights active_color
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        fake = FakeKb1()
        eng = Engine(
            Settings(),
            keymap,
            transport=fake,
            host_system=host,
            dictation_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=1,
        )
        try:
            eng.apply_media("playing")
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            host.mic_active = True
            time.sleep(0.03)
            fake.drain()

            # Exit via mic release -> starts 500ms end_flash (#34C759)
            host.mic_active = False
            time.sleep(0.04)
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            self.assertIn((52, 199, 89), [pkt_rgb(p) for p in fake.drain()])

            # Immediately restart dictation while 500ms end_flash is still active:
            # stays idle/flash until confirmed, then cancels stale end_flash and lights active_color
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertFalse(eng.snapshot()["dictation"]["active"])
            host.mic_active = True
            time.sleep(0.04)
            self.assertTrue(eng.snapshot()["dictation"]["active"])
            restarted_rgbs = [pkt_rgb(p) for p in fake.drain()]
            self.assertIn((255, 59, 48), restarted_rgbs)

            # Stop active dictation; then user flash_led must NOT be cancelled by next dictation start
            host.mic_active = False
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            fake.drain()

            eng.dispatch_key(Event("key", key="K02", state={"down": True}))
            eng.dispatch_key(Event("key", key="K02", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertTrue(eng.led._flash_active)
            fake.drain()

            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertTrue(eng.led._flash_active)
            self.assertEqual(fake.drain(), [])
        finally:
            eng.stop()

        # 2) Queued dictation trigger skips host.trigger_dictation() if Engine.stop() runs first
        in_first = threading.Event()
        release_first = threading.Event()
        host_q = FakeHostSystem(accessibility_trusted=True, platform="darwin", mic_active=False)
        orig_trigger = host_q.trigger_dictation

        def blocking_first_trigger() -> None:
            in_first.set()
            release_first.wait(timeout=1.0)
            orig_trigger()

        host_q.trigger_dictation = blocking_first_trigger  # type: ignore[method-assign]
        eng_q = Engine(Settings(), keymap, transport=FakeKb1(), host_system=host_q)
        try:
            eng_q.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_q.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(in_first.wait(timeout=1.0))

            eng_q.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_q.dispatch_key(Event("key", key="K01", state={"down": False}))
            time.sleep(0.02)

            stop_done = threading.Event()
            t_stop = threading.Thread(target=lambda: (eng_q.stop(), stop_done.set()), daemon=True)
            t_stop.start()
            release_first.set()
            self.assertTrue(stop_done.wait(timeout=2.0))
            self.assertEqual(host_q.dictation_triggers, 1)
        finally:
            release_first.set()
            eng_q.stop()

    def test_dictation_exact_mode_no_false_flash_and_passive_monitor(self):
        from unittest import mock
        from kb1hub.config import DictationLedConfig

        def pkt_rgb(pkt: bytes) -> tuple[int, int, int]:
            _, _, data = protocol.parse_v2_packet(pkt).cmds[0]
            return (data[0x14], data[0x15], data[0x16])

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={"K01": KeyBinding(on_press=[KeyAction(action="macos.dictation")])}
                )
            },
            led=[LedRule(when={"media": "stopped"}, color="#FF0000")],
            dictation_led=DictationLedConfig(
                enabled=True,
                active_color="#001DAD",
                end_flash_enabled=False,
            ),
        )

        # 1) Exact mode with another app holding mic (mic_active=True) and NO text input focus:
        #    Must NEVER light blue across the entire grace window.
        host_nofocus = FakeHostSystem(
            accessibility_trusted=True,
            platform="darwin",
            mic_active=True,
            dictation_active=False,
        )
        fake_nofocus = FakeKb1()
        eng_nf = Engine(
            Settings(),
            keymap,
            transport=fake_nofocus,
            host_system=host_nofocus,
            dictation_poll_interval_s=0.015,
            dictation_start_poll_interval_s=0.015,
            dictation_start_grace_s=0.08,
        )
        try:
            eng_nf.apply_media("stopped")
            fake_nofocus.drain()
            eng_nf.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_nf.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_nf.wait_for_actions())
            time.sleep(0.14)
            self.assertFalse(eng_nf.snapshot()["dictation"]["active"])
            self.assertEqual(eng_nf.led.status_color, (255, 0, 0))
            self.assertEqual(fake_nofocus.drain(), [])
        finally:
            eng_nf.stop()

        # 2) Exact mode with another app holding mic: enters starting -> active (NOT preoccupied),
        #    stays blue across long dictation, exits cleanly on stop press (no blue re-flash) and on app switch.
        host_ex = FakeHostSystem(
            accessibility_trusted=True,
            platform="darwin",
            mic_active=True,
            dictation_active=False,
        )
        fake_ex = FakeKb1()
        eng_ex = Engine(
            Settings(),
            keymap,
            transport=fake_ex,
            host_system=host_ex,
            dictation_poll_interval_s=0.015,
            dictation_start_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=1,
        )
        try:
            eng_ex.apply_media("stopped")
            fake_ex.drain()
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_ex.wait_for_actions())
            self.assertEqual(eng_ex._dictation_state, "starting")
            self.assertFalse(eng_ex.snapshot()["dictation"]["active"])

            host_ex.dictation_active = True
            time.sleep(0.05)
            self.assertEqual(eng_ex._dictation_state, "active")
            self.assertTrue(eng_ex.snapshot()["dictation"]["active"])
            self.assertEqual(eng_ex.led.status_color, (0, 0x1D, 0xAD))

            # Stays blue while dictating well past grace window
            time.sleep(0.12)
            self.assertTrue(eng_ex.snapshot()["dictation"]["active"])
            fake_ex.drain()

            # Stop press -> immediately restores red, NO blue re-flash
            host_ex.dictation_active = False
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_ex.wait_for_actions())
            self.assertFalse(eng_ex.snapshot()["dictation"]["active"])
            self.assertEqual(eng_ex.led.status_color, (255, 0, 0))
            self.assertEqual([pkt_rgb(p) for p in fake_ex.drain()], [(255, 0, 0)] * 4)

            # Start again, then simulate app switch (dictation_active flips False externally)
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_ex.wait_for_actions())
            host_ex.dictation_active = True
            time.sleep(0.05)
            self.assertTrue(eng_ex.snapshot()["dictation"]["active"])
            host_ex.dictation_active = False
            time.sleep(0.06)
            self.assertFalse(eng_ex.snapshot()["dictation"]["active"])
            self.assertEqual(eng_ex.led.status_color, (255, 0, 0))

            # 3) Exact mode where dictation is already active while Engine is idle:
            #    pressing macos.dictation treats it as stop without entering preoccupied or lighting blue.
            host_ex.dictation_active = True
            fake_ex.drain()
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng_ex.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng_ex.wait_for_actions())
            self.assertEqual(eng_ex._dictation_state, "idle")
            self.assertTrue(eng_ex._dictation_ignore_until_off)
            self.assertFalse(eng_ex.snapshot()["dictation"]["active"])
            self.assertEqual(eng_ex.led.status_color, (255, 0, 0))
            self.assertEqual(fake_ex.drain(), [])
        finally:
            eng_ex.stop()

        # 4) Passive monitor (via Engine.start()):
        #    - ignores already-active True at startup until it drops to False
        #    - detects external F5 start (False -> True) and turns blue
        #    - restores on app switch (True -> False)
        #    - ignores trailing True immediately after KB1 stop press until it drops to False
        host_mon = FakeHostSystem(
            accessibility_trusted=True,
            platform="darwin",
            dictation_active=True,
        )
        fake_mon = FakeKb1()
        eng_mon = Engine(
            Settings(),
            keymap,
            transport=fake_mon,
            host_system=host_mon,
            dictation_poll_interval_s=0.015,
            dictation_start_poll_interval_s=0.015,
            dictation_start_grace_s=0.10,
            dictation_release_debounce_polls=1,
        )
        with (
            mock.patch("kb1hub.engine.enumerate_kb1", return_value=[]),
            mock.patch("kb1hub.engine.MediaSource.start"),
            mock.patch("kb1hub.engine.KeyboardSource.start"),
        ):
            try:
                eng_mon.start()
                time.sleep(0.06)
                # Startup True must be ignored
                self.assertFalse(eng_mon.snapshot()["dictation"]["active"])
                self.assertEqual(eng_mon.led.status_color, (255, 0, 0))

                # Drop to False clears ignore latch
                host_mon.dictation_active = False
                time.sleep(0.05)
                self.assertFalse(eng_mon._dictation_ignore_until_off)

                # External F5 start -> lights blue
                host_mon.dictation_active = True
                time.sleep(0.06)
                self.assertTrue(eng_mon.snapshot()["dictation"]["active"])
                self.assertEqual(eng_mon.led.status_color, (0, 0x1D, 0xAD))

                # App switch -> turns off
                host_mon.dictation_active = False
                time.sleep(0.06)
                self.assertFalse(eng_mon.snapshot()["dictation"]["active"])
                self.assertEqual(eng_mon.led.status_color, (255, 0, 0))

                # KB1 start -> active -> KB1 stop while trailing True persists -> must NOT bounce back to blue
                host_mon.dictation_active = True
                time.sleep(0.06)
                self.assertTrue(eng_mon.snapshot()["dictation"]["active"])

                eng_mon.dispatch_key(Event("key", key="K01", state={"down": True}))
                eng_mon.dispatch_key(Event("key", key="K01", state={"down": False}))
                self.assertTrue(eng_mon.wait_for_actions())
                self.assertFalse(eng_mon.snapshot()["dictation"]["active"])
                time.sleep(0.06)
                self.assertFalse(eng_mon.snapshot()["dictation"]["active"])
                self.assertEqual(eng_mon.led.status_color, (255, 0, 0))

                # After trailing True clears, next external start works again
                host_mon.dictation_active = False
                time.sleep(0.05)
                host_mon.dictation_active = True
                time.sleep(0.06)
                self.assertTrue(eng_mon.snapshot()["dictation"]["active"])
            finally:
                eng_mon.stop()


if __name__ == "__main__":
    unittest.main()
