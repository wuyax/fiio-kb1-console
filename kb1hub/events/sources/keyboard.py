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

from ...device.hid import Interface, Kb1Hid, Kb1PermissionError
from ...device.protocol import Cmd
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


class KeyboardSource(Source):
    def __init__(
        self,
        bus,
        consumer_iface: Interface | None = None,
        vendor_dev: Kb1Hid | None = None,
        poll_s: float = 0.05,
    ):
        super().__init__(bus)
        self.consumer_iface = consumer_iface
        self.vendor_dev = vendor_dev
        self.poll_s = poll_s
        self._consumer_dev: Kb1Hid | None = None
        self._pressed: set[str] = set()
        self._vendor_mask: int = 0x3F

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
            self._poll_consumer()
            self._poll_vendor()
            self._stop_evt.wait(self.poll_s)

    # ---- 消费控制 ----
    def _poll_consumer(self) -> None:
        dev = self._consumer_dev
        if dev is None:
            return
        while True:
            raw = dev.read(10)
            if raw is None or len(raw) < 2:
                break
            # 消费控制输入报告: 报告ID + 16bit 用法位集合 (典型压紧)
            (code,) = struct_unpack_from(raw)
            if code:
                self._emit_consumer(code)
            elif self._pressed:
                for name in list(self._pressed):
                    self.bus.emit(Event("key", key=name, state={"down": False}))
                self._pressed.clear()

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
    def _poll_vendor(self) -> None:
        if self.vendor_dev is None:
            return
        try:
            resp = self.vendor_dev.query_cmd(Cmd.KEY_STATUS, index=0, timeout_ms=50)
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
            for bit, name in VENDOR_KEY_BITS.items():
                was_down = not bool(self._vendor_mask & (1 << bit))
                is_down = not bool(mask & (1 << bit))
                if is_down and not was_down:
                    self.bus.emit(
                        Event("key", key=name, state={"down": True, "bit": bit})
                    )
                elif not is_down and was_down:
                    self.bus.emit(
                        Event("key", key=name, state={"down": False, "bit": bit})
                    )
            self._vendor_mask = mask


def struct_unpack_from(raw: bytes) -> tuple:
    if len(raw) >= 4:
        return (struct.unpack_from("<H", raw, 1)[0],)
    return (0,) if len(raw) < 2 else (raw[1],)
