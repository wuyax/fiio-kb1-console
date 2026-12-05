"""键盘源: 把 KB1 物理输入映射为 key 事件。

当前实现 (KB1 原生按键 ID 未校准前的可用部分):
  - 消费控制接口 (UsagePage 0x0C / Usage 0x01) 读取标准 HID 用法码:
    播放/暂停/上一曲/下一曲/停止/音量 — 编码规范, 可直接用;
  - 厂商 0x21 通道的按键上报 (KEY_STATUS/KEY_DATA) 结构未知:
    本层会尝试解析并在数据上观 (log) 输出, 供校准用。

KB1 原生按键 ID (如 K01..K06) 需要 `kb1hub sniff` 抓包校准后补充映射。
"""

from __future__ import annotations

import logging
import time

from ...device.hid import Kb1Hid, Kb1PermissionError, Interface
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
        self._pressed: set[int] = set()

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
                for k in self._pressed:
                    self.bus.emit(Event("key", key=k, state={"down": False}))
                self._pressed.clear()

    def _emit_consumer(self, code: int) -> None:
        name = CONSUMER_MAP.get(code)
        if name is None:
            logger.debug("未知消费用法 0x%X", code)
            return
        self._pressed.add(code)
        self.bus.emit(Event("key", key=name, state={"down": True, "usage": code}))

    # ---- 厂商通道 (校准辅助) ----
    def _poll_vendor(self) -> None:
        if self.vendor_dev is None:
            return
        from ...device.protocol import Cmd, parse_v2_packet

        while True:
            raw = self.vendor_dev.read(10)
            if raw is None:
                break
            try:
                resp = parse_v2_packet(raw)
                for cmd, index, data in resp.cmds:
                    if cmd in (int(Cmd.KEY_STATUS), int(Cmd.KEY_DATA)):
                        # 结构待校准: 先上日志, 供 sniff 分析
                        logger.info(
                            "vendor key event cmd=0x%02X idx=%d data=%s",
                            cmd, index, data.hex(" "),
                        )
            except Exception:
                logger.debug("不可解析的厂商报告: %s", raw.hex(" "))


def struct_unpack_from(raw: bytes) -> tuple:
    import struct

    if len(raw) >= 4:
        return (struct.unpack_from("<H", raw, 1)[0],)
    return (0,) if len(raw) < 2 else (raw[1],)
