"""引擎测试: 键→动作分发 与 媒体→灯色规则 (全部用 FakeKb1)。"""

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


if __name__ == "__main__":
    unittest.main()
