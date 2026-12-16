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
        src._next_fn_poll = float("inf")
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
        try:
            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            eng.dispatch_key(Event("key", key="K01", state={"down": False}))
            self.assertTrue(eng.wait_for_actions())
            self.assertEqual(eng.recorded, [{"k": 1}])
        finally:
            eng.stop()


class TestDarwinNonExclusive(unittest.TestCase):
    def test_sets_non_exclusive_on_darwin(self):
        kb_hid._set_darwin_non_exclusive()
        if sys.platform == "darwin":
            lib = ctypes.CDLL(hid.__file__)
            getter = getattr(lib, "hid_darwin_get_open_exclusive", None)
            if getter is not None:
                getter.restype = ctypes.c_int
                self.assertEqual(getter(), 0)


class _BrokenConsumerDev:
    def __init__(self):
        self.is_open = True
        self.closed = False

    def read(self, timeout_ms: int = 10):
        raise OSError("read error")

    def close(self):
        self.closed = True
        self.is_open = False


class _RecoveringVendorDev:
    def __init__(self):
        self.is_open = True
        self.reopen_calls = 0

    def query_cmd(self, cmd, index=0, data=b"", **kw):
        self.is_open = False
        raise kb_hid.Kb1Disconnected("HID 读取失败(锁屏/断开): read error")

    def reopen(self, **kw):
        self.reopen_calls += 1
        self.is_open = True
        return True


class TestDisconnectRecovery(unittest.TestCase):
    def test_consumer_read_error_does_not_crash_and_clears_handle(self):
        bus = EventBus()
        src = KeyboardSource(bus, reconnect_s=60.0)
        broken = _BrokenConsumerDev()
        src._consumer_dev = broken
        src._want_consumer = True
        src._pressed.add("media.play_pause")

        src._poll_consumer()

        self.assertTrue(broken.closed)
        self.assertIsNone(src._consumer_dev)
        self.assertEqual(src._pressed, set())
        self.assertGreater(src._next_consumer_retry, 0.0)

    def test_vendor_disconnect_recovers_and_calls_callback(self):
        bus = EventBus()
        reconnected = []
        vdev = _RecoveringVendorDev()
        src = KeyboardSource(
            bus,
            vendor_dev=vdev,
            reconnect_s=0.0,
            on_vendor_reconnected=lambda: reconnected.append(True),
        )

        # 第一次轮询触发 Kb1Disconnected, 标记断开但不抛异常
        src._poll_vendor()
        self.assertFalse(vdev.is_open)
        self.assertEqual(reconnected, [])

        # 第二次轮询自动调用 reopen() 并触发重连回调
        src._poll_vendor()
        self.assertEqual(vdev.reopen_calls, 1)
        self.assertTrue(vdev.is_open)
        self.assertEqual(reconnected, [True])


class TestVendorLayerPolling(unittest.TestCase):
    def test_emits_layer_event_on_fn_change_only(self):
        bus = EventBus()
        layers: list[Event] = []
        bus.subscribe(layers.append, kind="layer")

        info_fn2 = bytearray(12)
        info_fn2[9] = 2
        info_fn4 = bytearray(12)
        info_fn4[9] = 4

        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
                build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn2)),
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
                build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn2)),
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
                build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn4)),
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake, fn_poll_s=0.0)
        src._poll_vendor()
        src._poll_vendor()
        src._poll_vendor()

        # 首次轮询仅记录基线 fn2，后续真实跳变到 fn4 时才发出 layer 事件
        self.assertEqual(
            [(e.key, e.state["fn"]) for e in layers],
            [("fn4", 4)],
        )

    def test_reconnect_preserves_host_layer_until_hardware_fn_changes(self):
        class _ReconnectingVendorKb1(FakeKb1):
            def __init__(self, responses):
                super().__init__(responses=responses)
                self.reopen_calls = 0

            def query_cmd(self, cmd, index=0, data=b"", **kw):
                if self.closed:
                    raise kb_hid.Kb1Disconnected("disconnected")
                return super().query_cmd(cmd, index=index, data=data, **kw)

            def reopen(self, **kw):
                self.reopen_calls += 1
                self.closed = False
                return True

        info_fn0 = bytearray(12)
        info_fn0[9] = 0
        info_fn3 = bytearray(12)
        info_fn3[9] = 3

        vdev = _ReconnectingVendorKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
                build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn0)),
            ]
        )
        eng = Engine(Settings(), KeymapConfig(version=1), transport=FakeKb1())
        eng.set_layer(2)
        self.assertEqual(eng.snapshot()["active_fn"], 2)

        src = KeyboardSource(eng.bus, vendor_dev=vdev, reconnect_s=0.0, fn_poll_s=0.0)

        # 1. 首次连接观测到硬件默认 Fn0：仅记基线，保留宿主活动层 Fn2
        src._poll_vendor()
        self.assertEqual(eng.snapshot()["active_fn"], 2)

        # 2. 模拟 USB 断开并重连，硬件重新汇报 Fn0：仍保留宿主 Fn2
        vdev.closed = True
        src._poll_vendor()
        vdev.push_response(build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"))
        vdev.push_response(build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn0)))
        src._poll_vendor()
        self.assertEqual(vdev.reopen_calls, 1)
        src._poll_vendor()
        self.assertEqual(eng.snapshot()["active_fn"], 2)

        # 3. 硬件物理层选择器真实从 Fn0 跳变到 Fn3：宿主跟随同步到 Fn3
        vdev.push_response(build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"))
        vdev.push_response(build_v2_packet(Cmd.INFO, index=0, data=bytes(info_fn3)))
        src._poll_vendor()
        self.assertEqual(eng.snapshot()["active_fn"], 3)
        self.assertEqual(eng.snapshot()["active_profile"], "fn3")


class TestKnobPressRotate(unittest.TestCase):
    def test_press_and_rotate_emits_press_cw_ccw_and_suppresses_press_release(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x37\x00\x00\x00"),  # bit3=0 knob.press down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x27\x00\x00\x00"),  # bit3=0 + bit4=0 -> knob.press_cw
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x37\x00\x00\x00"),  # bit4=1
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x17\x00\x00\x00"),  # bit3=0 + bit5=0 -> knob.press_ccw
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in range(5):
            src._poll_vendor()

        summary = [(e.key, e.state.get("down"), e.state.get("suppressed")) for e in seen]
        self.assertEqual(
            summary,
            [
                ("knob.press", True, None),
                ("knob.press_cw", True, None),
                ("knob.cw", False, None),
                ("knob.press_ccw", True, None),
                ("knob.ccw", False, None),
                ("knob.press", False, True),
            ],
        )

    def test_held_physical_keys_attached_to_knob_rotate_most_recent_first(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),  # K01 down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x39\x00\x00\x00"),  # K01+K02 down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x29\x00\x00\x00"),  # K01+K02+knob.cw down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x39\x00\x00\x00"),  # knob.cw up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),  # K02 up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x1b\x00\x00\x00"),  # K01+knob.ccw down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2f\x00\x00\x00"),  # standalone knob.cw
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),  # all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x33\x00\x00\x00"),  # K01+knob.press down
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x23\x00\x00\x00"),  # K01+knob.press+knob.cw
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in range(11):
            src._poll_vendor()

        cw_while_two = [e for e in seen if e.key == "knob.cw" and e.state.get("down") is True][0]
        self.assertEqual(cw_while_two.state.get("held_keys"), ["K02", "K01"])

        ccw_while_k01 = [e for e in seen if e.key == "knob.ccw" and e.state.get("down") is True][0]
        self.assertEqual(ccw_while_k01.state.get("held_keys"), ["K01"])

        standalone_cw = [e for e in seen if e.key == "knob.cw" and e.state.get("down") is True][1]
        self.assertFalse(standalone_cw.state.get("held_keys"))

        press_cw = [e for e in seen if e.key == "knob.press_cw"]
        self.assertEqual(len(press_cw), 1)
        self.assertTrue(press_cw[0].state.get("pressed"))

    def test_same_frame_key_press_and_knob_rotate_attaches_held_key(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        fake = FakeKb1(
            responses=[
                # 0x3F -> 0x2B: 同一帧同时按下 K01 (bit2=0) 与 knob.cw (bit4=0)
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2b\x00\x00\x00"),
                # 0x2B -> 0x3B: knob.cw 复位，仍按住 K01
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),
                # 0x3B -> 0x2F: 同一帧松开 K01 (bit2=1) 与触发 knob.cw (bit4=0)
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2f\x00\x00\x00"),
                # 0x2F -> 0x3F: all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
                # 0x3F -> 0x27: 同一帧按下 knob.press (bit3=0) 与 knob.cw (bit4=0)
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x27\x00\x00\x00"),
                # 0x27 -> 0x3F: all up
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3f\x00\x00\x00"),
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in range(6):
            src._poll_vendor()

        summary = [
            (
                e.key,
                e.state.get("down"),
                e.state.get("held_keys"),
                e.state.get("suppressed"),
            )
            for e in seen
        ]
        self.assertEqual(
            summary,
            [
                ("K01", True, None, None),
                ("knob.cw", True, ["K01"], None),
                ("knob.cw", False, None, None),
                ("knob.cw", True, ["K01"], None),
                ("K01", False, None, None),
                ("knob.cw", False, None, None),
                ("knob.press", True, None, None),
                ("knob.press_cw", True, None, None),
                ("knob.cw", False, None, None),
                ("knob.press", False, None, True),
            ],
        )

    def test_reset_vendor_state_replaces_dev_and_clears_cached_state(self):
        bus = EventBus()
        old_dev = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x3b\x00\x00\x00"),  # K01 down
            ]
        )
        src = KeyboardSource(bus, vendor_dev=old_dev)
        src._next_fn_poll = float("inf")
        src._poll_vendor()
        self.assertEqual(src._held_physical_keys, ["K01"])
        self.assertEqual(src._vendor_mask, 0x3B)

        new_dev = FakeKb1()
        src.reset_vendor_state(new_dev)
        self.assertIs(src.vendor_dev, new_dev)
        self.assertEqual(src._vendor_mask, 0x3F)
        self.assertEqual(src._held_physical_keys, [])
        self.assertIsNone(src._last_fn)
        self.assertEqual(src._next_fn_poll, 0.0)

    def test_quadrature_full_cw_and_ccw_cycles_emit_single_turn_each(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        # 实机抓包真实序列: CW = 3F -> 2F -> 0F -> 1F -> 3F; CCW = 3F -> 1F -> 0F -> 2F -> 3F
        masks = [0x2F, 0x0F, 0x1F, 0x3F, 0x1F, 0x0F, 0x2F, 0x3F]
        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=bytes([m, 0, 0, 0]))
                for m in masks
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in masks:
            src._poll_vendor()

        self.assertEqual(
            [(e.key, e.state.get("down")) for e in seen],
            [
                ("knob.cw", True),
                ("knob.cw", False),
                ("knob.ccw", True),
                ("knob.ccw", False),
            ],
        )

    def test_quadrature_skipped_entry_phase_determines_direction_from_exit(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        # 跳过起始单相: 3F -> 0F -> 1F -> 3F (CW), 然后 3F -> 0F -> 2F -> 3F (CCW)
        masks = [0x0F, 0x1F, 0x3F, 0x0F, 0x2F, 0x3F]
        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=bytes([m, 0, 0, 0]))
                for m in masks
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in masks:
            src._poll_vendor()

        self.assertEqual(
            [(e.key, e.state.get("down")) for e in seen],
            [
                ("knob.cw", True),
                ("knob.cw", False),
                ("knob.ccw", True),
                ("knob.ccw", False),
            ],
        )

    def test_quadrature_fast_continuous_spin_without_rest_emits_two_turns(self):
        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")

        # 连续快速右旋两格中间跳过 0x3F 休息态: 3F -> 2F -> 0F -> 1F -> 2F -> 0F -> 1F -> 3F
        masks = [0x2F, 0x0F, 0x1F, 0x2F, 0x0F, 0x1F, 0x3F]
        fake = FakeKb1(
            responses=[
                build_v2_packet(Cmd.KEY_STATUS, index=0, data=bytes([m, 0, 0, 0]))
                for m in masks
            ]
        )
        src = KeyboardSource(bus, vendor_dev=fake)
        src._next_fn_poll = float("inf")
        for _ in masks:
            src._poll_vendor()

        self.assertEqual(
            [(e.key, e.state.get("down")) for e in seen],
            [
                ("knob.cw", True),
                ("knob.cw", False),
                ("knob.cw", True),
                ("knob.cw", False),
            ],
        )


class TestConsumerFilteringAndQueryCmd(unittest.TestCase):
    def test_consumer_poll_uses_nonblocking_read_and_ignores_vendor_report_ids(self):
        class _MixedConsumerDev:
            def __init__(self, reports):
                self.is_open = True
                self.read_timeouts = []
                self._reports = list(reports)

            def read(self, timeout_ms: int = 10):
                self.read_timeouts.append(timeout_ms)
                if self._reports:
                    return self._reports.pop(0)
                return None

        bus = EventBus()
        seen: list[Event] = []
        bus.subscribe(seen.append, kind="key")
        src = KeyboardSource(bus)
        # macOS iface 1 混入 0x21 厂商报文后再跟一条真实消费键 0xCD (play_pause) 与松开 0x00
        vendor_pkt = build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2f\x00\x00\x00")
        cdev = _MixedConsumerDev([vendor_pkt, bytes([0x01, 0xCD, 0x00]), bytes([0x01, 0x00, 0x00])])
        src._consumer_dev = cdev

        src._poll_consumer()

        self.assertTrue(all(t == 0 for t in cdev.read_timeouts))
        self.assertEqual([(e.key, e.state.get("down")) for e in seen], [
            ("media.play_pause", True),
            ("media.play_pause", False),
        ])

    def test_query_cmd_skips_unsolicited_0xff_packets_and_returns_matching_reply(self):
        class _RawHidStub:
            def __init__(self, packets):
                self._packets = list(packets)

            def set_nonblocking(self, _flag):
                pass

            def read(self, _size):
                if self._packets:
                    return self._packets.pop(0)
                return []

            def write(self, _buf):
                return 64

        unsolicited = build_v2_packet(0xFF, index=0, data=b"\x10\x05", echo=0x00)
        key_status_reply = build_v2_packet(Cmd.KEY_STATUS, index=0, data=b"\x2f\x00\x00\x00")
        dev = kb_hid.Kb1Hid()
        # 跳过 drain 阶段(read([])), write_cmd 后先收到 0xFF 推送包, 再收到 KEY_STATUS 应答
        dev._dev = _RawHidStub([[], unsolicited, key_status_reply])

        resp = dev.query_cmd(Cmd.KEY_STATUS, index=0, timeout_ms=200)
        self.assertIsNotNone(resp)
        self.assertEqual(resp.cmds[0][0], int(Cmd.KEY_STATUS))
        self.assertEqual(resp.cmds[0][2], b"\x2f\x00\x00\x00")


if __name__ == "__main__":
    unittest.main()
