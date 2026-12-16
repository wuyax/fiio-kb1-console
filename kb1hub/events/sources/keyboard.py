"""键盘源: 把 KB1 物理输入映射为 key 事件。

支持两路输入:
  - 消费控制接口 (UsagePage 0x0C / Usage 0x01) 读取标准 HID 用法码:
    播放/暂停/上一曲/下一曲/停止/音量;
  - 厂商 0x21 通道轮询 KEY_STATUS (0x1E, index=0) 的 6 位低电平有效位掩码:
    data[0] & 0x3F (0=按下, 1=松开), 映射为 K01..K03 与 knob.press/cw/ccw。
"""

from __future__ import annotations

import logging
import struct
import time
from typing import Any, Callable

from ...device.hid import (
    PID,
    VID,
    Interface,
    Kb1Disconnected,
    Kb1Error,
    Kb1Hid,
    Kb1PermissionError,
    enumerate_kb1,
    find_interface,
)
from ...device.protocol import Cmd, parse_info_fn
from .. import Event
from . import Source

logger = logging.getLogger(__name__)

# 消费控制 USB HID Usage → 逻辑键名 (与 config/keymap.yaml 的 keys 对应)
CONSUMER_MAP: dict[int, str] = {
    0xB5: "media.next",
    0xB6: "media.prev",
    0xB7: "media.stop",
    0xCD: "media.play_pause",
    0xE2: "volume.mute",
    0xE9: "volume.up",
    0xEA: "volume.down",
}

# 厂商通道 KEY_STATUS (0x1E, index=0) bit → 逻辑键名 (按 KEY 0x10 x 坐标标定)
VENDOR_KEY_BITS: dict[int, str] = {
    2: "K01",         # idx=2, x=1250 (左键)
    1: "K02",         # idx=1, x=3150 (中键)
    0: "K03",         # idx=0, x=5050 (右键)
    3: "knob.press",  # idx=3, x=8000 (旋钮按下)
    4: "knob.cw",     # idx=4, x=8750 (旋钮顺时针)
    5: "knob.ccw",    # idx=5, x=7250 (旋钮逆时针)
}


_KEEP_VENDOR_DEV = object()


_VENDOR_REPORT_IDS = (0x21, 0x22, 0x02)


class KeyboardSource(Source):
    def __init__(
        self,
        bus,
        consumer_iface: Interface | None = None,
        vendor_dev: Kb1Hid | None = None,
        poll_s: float = 0.004,
        *,
        vid: int = VID,
        pid: int = PID,
        reconnect_s: float = 2.0,
        fn_poll_s: float = 0.25,
        on_vendor_reconnected: Callable[[], None] | None = None,
    ):
        super().__init__(bus)
        self.consumer_iface = consumer_iface
        self.vendor_dev = vendor_dev
        self.poll_s = poll_s
        self.vid = vid
        self.pid = pid
        self.reconnect_s = reconnect_s
        self.fn_poll_s = fn_poll_s
        self._on_vendor_reconnected = on_vendor_reconnected
        self._consumer_dev: Kb1Hid | None = None
        self._want_consumer: bool = consumer_iface is not None
        self._pressed: set[str] = set()
        self._held_physical_keys: list[str] = []
        self._vendor_mask: int = 0x3F
        self._knob_rotated_while_pressed: bool = False
        self._knob_cycle_bit: int | None = None
        self._knob_saw_both_low: bool = False
        self._last_fn: int | None = None
        self._next_consumer_retry: float = 0.0
        self._next_vendor_retry: float = 0.0
        self._next_fn_poll: float = 0.0

    def start(self) -> None:
        try:
            if self.consumer_iface is not None:
                dev = Kb1Hid(self.consumer_iface)
                dev.open()
                self._consumer_dev = dev
                logger.info("消费控制接口已打开")
        except Kb1PermissionError:
            logger.warning("无输入监视权限, 键盘事件源停用: %s", "见 KB1 权限提示")
        except Exception:
            logger.exception("消费控制接口打开失败")
        super().start()

    def stop(self) -> None:
        super().stop()
        if self._consumer_dev is not None:
            try:
                self._consumer_dev.close()
            except Exception:
                pass
            self._consumer_dev = None

    def _loop(self) -> None:
        while not self._stop_evt.is_set():
            try:
                self._poll_consumer()
                self._poll_vendor()
            except Exception:
                logger.exception("KeyboardSource 轮询异常")
            self._stop_evt.wait(self.poll_s)

    # ---- 消费控制 ----
    def _try_reopen_consumer(self) -> None:
        try:
            its = enumerate_kb1(self.vid, self.pid)
            iface = find_interface(its, "consumer")
            if iface is None:
                self._next_consumer_retry = time.monotonic() + self.reconnect_s
                return
            dev = Kb1Hid(iface)
            dev.open()
            self._consumer_dev = dev
            self.consumer_iface = iface
            logger.info("消费控制接口已自动重连")
        except (Kb1Error, OSError):
            self._next_consumer_retry = time.monotonic() + self.reconnect_s

    def _poll_consumer(self) -> None:
        dev = self._consumer_dev
        if dev is None or not dev.is_open:
            if self._want_consumer and time.monotonic() >= self._next_consumer_retry:
                self._try_reopen_consumer()
            return
        try:
            for _ in range(32):
                raw = dev.read(0)
                if raw is None or len(raw) < 2:
                    break
                if raw[0] in _VENDOR_REPORT_IDS:
                    continue
                # 消费控制输入报告: 报告ID + 16bit 用法位集合 (典型压紧)
                (code,) = struct_unpack_from(raw)
                if code:
                    self._emit_consumer(code)
                elif self._pressed:
                    for name in list(self._pressed):
                        self.bus.emit(Event("key", key=name, state={"down": False}))
                    self._pressed.clear()
        except (Kb1Error, OSError) as exc:
            logger.warning("消费控制接口中断(锁屏或断开), 稍后自动重连: %s", exc)
            try:
                dev.close()
            except Exception:
                pass
            self._consumer_dev = None
            self._pressed.clear()
            self._next_consumer_retry = time.monotonic() + self.reconnect_s
            return

    def _emit_consumer(self, code: int) -> None:
        name = CONSUMER_MAP.get(code)
        if name is None:
            logger.debug("未知消费用法 0x%X", code)
            return
        if name in self._pressed:
            return
        self._pressed.add(name)
        self.bus.emit(Event("key", key=name, state={"down": True, "usage": code}))

    # ---- 厂商通道 (KEY_STATUS 0x1E 轮询) ----
    def reset_vendor_state(self, vendor_dev: Any = _KEEP_VENDOR_DEV) -> None:
        """重置厂商通道按键/层状态，可选替换 vendor_dev 句柄。"""
        if vendor_dev is not _KEEP_VENDOR_DEV:
            self.vendor_dev = vendor_dev
        self._vendor_mask = 0x3F
        self._held_physical_keys.clear()
        self._knob_rotated_while_pressed = False
        self._knob_cycle_bit = None
        self._knob_saw_both_low = False
        self._last_fn = None
        self._next_fn_poll = 0.0

    def _handle_vendor_disconnect(self, exc: BaseException, context: str) -> None:
        if isinstance(exc, Kb1Disconnected) or not getattr(self.vendor_dev, "is_open", True):
            logger.warning("厂商 v2 通道中断(锁屏或断开), 稍后自动重连: %s", exc)
            self._held_physical_keys.clear()
            self._next_vendor_retry = time.monotonic() + self.reconnect_s
        else:
            logger.debug("%s失败", context, exc_info=True)

    def _poll_vendor(self) -> None:
        if self.vendor_dev is None:
            return
        if not getattr(self.vendor_dev, "is_open", True):
            if hasattr(self.vendor_dev, "reopen") and time.monotonic() >= self._next_vendor_retry:
                if self.vendor_dev.reopen(vid=self.vid, pid=self.pid):
                    logger.info("厂商 v2 通道已自动重连")
                    self.reset_vendor_state()
                    if self._on_vendor_reconnected is not None:
                        try:
                            self._on_vendor_reconnected()
                        except Exception:
                            logger.exception("厂商重连回调异常")
                else:
                    self._next_vendor_retry = time.monotonic() + self.reconnect_s
            return
        try:
            resp = self.vendor_dev.query_cmd(Cmd.KEY_STATUS, index=0, timeout_ms=50)
        except (Kb1Error, OSError) as exc:
            self._handle_vendor_disconnect(exc, "KEY_STATUS 轮询")
            return
        except Exception:
            logger.debug("KEY_STATUS 轮询失败", exc_info=True)
            return
        if resp is None:
            return
        for cmd, _index, data in resp.cmds:
            if cmd != int(Cmd.KEY_STATUS) or not data:
                continue
            mask = data[0] & 0x3F
            if mask == self._vendor_mask:
                continue
            knob_down_now = not bool(mask & (1 << 3))
            knob_was_down = not bool(self._vendor_mask & (1 << 3))

            # 1) 先处理物理键 (bit 2, 1, 0 -> K01..K03) 与旋钮按下位 (bit 3) 的按下跳变
            for bit in (2, 1, 0, 3):
                name = VENDOR_KEY_BITS[bit]
                was_down = not bool(self._vendor_mask & (1 << bit))
                is_down = not bool(mask & (1 << bit))
                if is_down and not was_down:
                    if bit in (2, 1, 0) and name not in self._held_physical_keys:
                        self._held_physical_keys.append(name)
                    if bit == 3:
                        self._knob_rotated_while_pressed = False
                    self.bus.emit(
                        Event("key", key=name, state={"down": True, "bit": bit})
                    )

            # 2) 再处理旋钮旋转位 (bit 4/5): KB1 实机为两相正交编码器
            #    CW: 11(3F) -> 10(2F) -> 00(0F) -> 01(1F) -> 11(3F)
            #    CCW: 11(3F) -> 01(1F) -> 00(0F) -> 10(2F) -> 11(3F)
            held_now = list(reversed(self._held_physical_keys))
            knob_pressed = knob_down_now or knob_was_down
            prev_ab = (self._vendor_mask >> 4) & 0x03
            curr_ab = (mask >> 4) & 0x03
            if curr_ab != prev_ab:
                if curr_ab == 3:
                    if self._knob_cycle_bit is not None:
                        self.bus.emit(
                            Event(
                                "key",
                                key=VENDOR_KEY_BITS[self._knob_cycle_bit],
                                state={"down": False, "bit": self._knob_cycle_bit},
                            )
                        )
                    self._knob_cycle_bit = None
                    self._knob_saw_both_low = False
                elif self._knob_cycle_bit is None:
                    if prev_ab == 3 and curr_ab == 2:
                        self._knob_cycle_bit = 4
                        self._emit_knob_turn(4, knob_pressed, held_now)
                    elif prev_ab == 3 and curr_ab == 1:
                        self._knob_cycle_bit = 5
                        self._emit_knob_turn(5, knob_pressed, held_now)
                    elif curr_ab == 0:
                        self._knob_saw_both_low = True
                    elif self._knob_saw_both_low and curr_ab == 1:
                        self._knob_cycle_bit = 4
                        self._knob_saw_both_low = False
                        self._emit_knob_turn(4, knob_pressed, held_now)
                    elif self._knob_saw_both_low and curr_ab == 2:
                        self._knob_cycle_bit = 5
                        self._knob_saw_both_low = False
                        self._emit_knob_turn(5, knob_pressed, held_now)
                elif (self._knob_cycle_bit == 4 and prev_ab == 1 and curr_ab == 2) or (
                    self._knob_cycle_bit == 5 and prev_ab == 2 and curr_ab == 1
                ):
                    self.bus.emit(
                        Event(
                            "key",
                            key=VENDOR_KEY_BITS[self._knob_cycle_bit],
                            state={"down": False, "bit": self._knob_cycle_bit},
                        )
                    )
                    self._emit_knob_turn(self._knob_cycle_bit, knob_pressed, held_now)

            # 3) 最后处理物理键 (bit 2, 1, 0 -> K01..K03) 与旋钮按下位 (bit 3) 的松开跳变
            for bit in (2, 1, 0, 3):
                name = VENDOR_KEY_BITS[bit]
                was_down = not bool(self._vendor_mask & (1 << bit))
                is_down = not bool(mask & (1 << bit))
                if not is_down and was_down:
                    if bit in (2, 1, 0) and name in self._held_physical_keys:
                        self._held_physical_keys.remove(name)
                    state = {"down": False, "bit": bit}
                    if bit == 3:
                        state["suppressed"] = self._knob_rotated_while_pressed
                        self._knob_rotated_while_pressed = False
                    self.bus.emit(Event("key", key=name, state=state))
            self._vendor_mask = mask

        if time.monotonic() >= self._next_fn_poll:
            self._next_fn_poll = time.monotonic() + self.fn_poll_s
            self._poll_vendor_layer()

    def _emit_knob_turn(self, bit: int, knob_pressed: bool, held_now: list[str]) -> None:
        if knob_pressed:
            key_name = "knob.press_cw" if bit == 4 else "knob.press_ccw"
            self._knob_rotated_while_pressed = True
            self.bus.emit(
                Event(
                    "key",
                    key=key_name,
                    state={"down": True, "bit": bit, "pressed": True},
                )
            )
            return
        state: dict[str, object] = {"down": True, "bit": bit}
        if held_now:
            state["held_keys"] = held_now
        self.bus.emit(Event("key", key=VENDOR_KEY_BITS[bit], state=state))

    def _poll_vendor_layer(self) -> None:
        if self.vendor_dev is None:
            return
        try:
            info_resp = self.vendor_dev.query_cmd(Cmd.INFO, index=0, timeout_ms=50)
        except (Kb1Error, OSError) as exc:
            self._handle_vendor_disconnect(exc, "INFO 层号轮询")
            return
        except Exception:
            logger.debug("INFO 层号轮询失败", exc_info=True)
            return
        if info_resp is None:
            return
        for cmd, _index, data in info_resp.cmds:
            if cmd != int(Cmd.INFO):
                continue
            fn = parse_info_fn(data)
            if fn is None:
                continue
            if self._last_fn is None:
                self._last_fn = fn
                logger.debug("KB1 layer baseline -> fn%d", fn)
                continue
            if fn != self._last_fn:
                self._last_fn = fn
                self.bus.emit(
                    Event("layer", key=f"fn{fn}", state={"fn": fn, "profile": f"fn{fn}"})
                )
                logger.info("KB1 layer -> fn%d", fn)


def struct_unpack_from(raw: bytes) -> tuple:
    if len(raw) >= 4:
        return (struct.unpack_from("<H", raw, 1)[0],)
    return (0,) if len(raw) < 2 else (raw[1],)
