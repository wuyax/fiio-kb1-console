"""引擎测试: 键→动作分发 与 媒体→灯色规则 (全部用 FakeKb1)。"""

import os
import tempfile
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
from kb1hub.device.mock import FakeKb1
from kb1hub.engine import Engine
from kb1hub.events import Event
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
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        self.assertEqual(eng.recorded, [{"k": 1}])

    def test_unknown_key_ignored(self):
        eng = make_engine()
        eng.dispatch_key(Event("key", key="NOPE"))
        self.assertEqual(eng.recorded, [])

    def test_media_key_also_dispatches(self):
        eng = make_engine()
        eng.dispatch_key(Event("key", key="media.play_pause"))
        self.assertEqual(eng.recorded, [{"k": 2}])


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
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            self.assertEqual(eng.recorded, [{"layer": "fn1"}, {"layer": "default"}])

            eng.reload_keymap(keymap, persist=True)
            self.assertTrue(os.path.exists(path))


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
        self.assertEqual(eng.recorded, [{"g": "short"}])
        eng.stop()

    def test_long_press_fires_and_suppresses_short(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        time.sleep(0.08)
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        time.sleep(0.08)
        self.assertEqual(eng.recorded, [{"g": "long"}])
        eng.stop()

    def test_double_press_fires_and_cancels_short(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        time.sleep(0.1)
        self.assertEqual(eng.recorded, [{"g": "double"}])
        eng.stop()

    def test_knob_press_cw_suppresses_knob_press_short_and_long(self):
        eng = self._make_gesture_engine()
        eng.dispatch_key(Event("key", key="knob.press", state={"down": True}))
        eng.dispatch_key(Event("key", key="knob.press_cw", state={"down": True}))
        time.sleep(0.08)
        eng.dispatch_key(Event("key", key="knob.press", state={"down": False, "suppressed": True}))
        time.sleep(0.08)
        self.assertEqual(eng.recorded, [{"g": "knob_press_cw"}])
        eng.stop()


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
        self.assertTrue(eng.snapshot()["accessibility_trusted"])

        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        self.assertEqual(host.hotkeys, ["cmd+shift+4"])
        self.assertEqual(eng.snapshot()["last_actions"][-1]["action"], "keyboard.hotkey")
        self.assertTrue(eng.snapshot()["last_actions"][-1]["ok"])

    def test_untrusted_accessibility_returns_chinese_guidance(self):
        host = FakeHostSystem(accessibility_trusted=False)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)
        self.assertFalse(eng.snapshot()["accessibility_trusted"])

        res = eng.test_action("keyboard.hotkey", {"keys": "cmd+c"})
        self.assertFalse(res["ok"])
        self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res["message"])
        self.assertEqual(res["message"], ACCESSIBILITY_ERROR_MSG)
        self.assertEqual(host.hotkeys, [])

    def test_invalid_hotkey_returns_failure_without_sending(self):
        host = FakeHostSystem(accessibility_trusted=True)
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1(), host_system=host)

        for bad_params in ({}, {"keys": ""}, {"keys": "cmd+bogus"}, {"keys": "cmd+shift"}):
            with self.subTest(bad_params=bad_params):
                res = eng.test_action("keyboard.hotkey", bad_params)
                self.assertFalse(res["ok"])
        self.assertEqual(host.hotkeys, [])


if __name__ == "__main__":
    unittest.main()
