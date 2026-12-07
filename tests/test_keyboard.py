"""键盘源与按键分发单元测试 (无硬件依赖)。"""

import ctypes
import sys
import unittest

import hid

from kb1hub.actions import Action, ActionContext, ActionResult, register_action
from kb1hub.config import KeyAction, KeyBinding, KeymapConfig, Profile, Settings
from kb1hub.device import hid as kb_hid
from kb1hub.device.mock import FakeKb1
from kb1hub.device.protocol import Cmd, build_v2_packet
from kb1hub.engine import Engine
from kb1hub.events import Event, EventBus
from kb1hub.events.sources.keyboard import KeyboardSource


@register_action
class _KeyTestAction(Action):
    name = "test.key_record"

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        ctx.engine.recorded.append(params)
        return ActionResult()


class TestFindInterface(unittest.TestCase):
    def test_selects_v2_v1_and_consumer(self):
        ifaces = [
            kb_hid.Interface(b"p1", 0xFF00, 0x01, 1),
            kb_hid.Interface(b"p2", 0xFF11, 0x02, 1),
            kb_hid.Interface(b"p3", 0x000C, 0x01, 1),
        ]
        self.assertEqual(kb_hid.find_interface(ifaces, "v2").path, b"p2")
        self.assertEqual(kb_hid.find_interface(ifaces, "v1").path, b"p1")
        self.assertEqual(kb_hid.find_interface(ifaces, "consumer").path, b"p3")
        self.assertIsNone(kb_hid.find_interface(ifaces, "unknown"))


class TestVendorKeyPolling(unittest.TestCase):
    def test_key_status_press_and_release(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),  # bit2=0 -> K01 down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x37\x00\x00\x00"),  # bit3=0 -> knob.press down
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._poll_vendor()
        src._poll_vendor()
        src._poll_vendor()

        self.assertEqual([(e.key, e.state["down"]) for e in seen], [
            ("K01", True),
            ("K01", False),
            ("knob.press", True),
        ])
        sent = fake.drain()
        self.assertEqual(len(sent), 3)


class TestDispatchKeyReleaseIgnored(unittest.TestCase):
    def test_release_event_does_not_trigger_on_press(self):
        keymap = KeymapConfig(
            version=1,
            profiles={
                "default": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="test.key_record", params={"k": 1})
                            ]
                        )
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1())
        eng.recorded = []
        eng.dispatch_key(Event("key", key="K01", state={"down": True}))
        eng.dispatch_key(Event("key", key="K01", state={"down": False}))
        self.assertEqual(eng.recorded, [{"k": 1}])


class TestDarwinNonExclusive(unittest.TestCase):
    def test_sets_non_exclusive_on_darwin(self):
        kb_hid._set_darwin_non_exclusive()
        if sys.platform == "darwin":
            lib = ctypes.CDLL(hid.__file__)
            getter = getattr(lib, "hid_darwin_get_open_exclusive", None)
            if getter is not None:
                getter.restype = ctypes.c_int
                self.assertEqual(getter(), 0)


if __name__ == "__main__":
    unittest.main()
