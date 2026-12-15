"""灯控: 把"颜色/效果"翻译成厂商 LIGHT/PALETTE 报文。"""

from __future__ import annotations

import logging
import threading
from typing import Protocol

from . import led_profile, protocol
from .hid import Kb1Error

logger = logging.getLogger(__name__)


class Transport(Protocol):
    def write_cmd(self, cmd, index=0, data=b"", **kw) -> None: ...
    def close(self) -> None: ...


def parse_hex_color(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) != 6:
        raise ValueError(f"非法颜色: {color!r} (需要 #RRGGBB)")
    return tuple(int(c[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


class LedController:
    """接收高层颜色指令, 组装协议报文下发。

    - `status_color`: 引擎根据状态规则决定的"常驻色"
    - `flash()`:      短暂覆盖显示某一颜色, 到期自动恢复 status_color
    """

    def __init__(
        self,
        transport: Transport,
        profile: led_profile.LedPayloadProfile | None = None,
        brightness: int = 255,
    ):
        self.transport = transport
        self.profile = profile or led_profile.LedPayloadProfile()
        self.brightness = brightness
        self.status_color: tuple[int, int, int] | None = None
        self._flash_timer: threading.Timer | None = None

    def set_status(self, rgb: tuple[int, int, int]) -> None:
        self.status_color = rgb
        self._send(rgb)

    def flash(self, rgb: tuple[int, int, int], duration_ms: int = 600) -> None:
        self._cancel_flash()
        self._send(rgb)
        t = threading.Timer(duration_ms / 1000, self._restore)
        t.daemon = True
        self._flash_timer = t
        t.start()

    def _restore(self) -> None:
        self._flash_timer = None
        if self.status_color is not None:
            self._send(self.status_color)

    def _cancel_flash(self) -> None:
        if self._flash_timer is not None:
            self._flash_timer.cancel()
            self._flash_timer = None

    def off(self) -> None:
        self.set_status((0, 0, 0))

    def save(self) -> None:
        """写入并持久化当前配置 (cmd 0x0D SAVE)。"""
        try:
            self.transport.write_cmd(protocol.Cmd.SAVE, 0, b"")
        except Exception:
            logger.warning("SAVE 命令失败 (忽略)", exc_info=True)

    def _send(self, rgb: tuple[int, int, int]) -> None:
        try:
            payloads = led_profile.build_light_payloads(
                self.profile, rgb, self.brightness
            )
        except led_profile.LedCalibrationRequired as exc:
            # 校准缺失时静默降级: 记录但不崩溃 (POC 阶段友好)
            logger.warning("校准未完成, 跳过灯效下发: %s", exc)
            return
        try:
            for index, payload in payloads:
                if hasattr(self.transport, "query_cmd"):
                    self.transport.query_cmd(
                        protocol.Cmd.LIGHT, index, payload, timeout_ms=100
                    )
                else:
                    self.transport.write_cmd(protocol.Cmd.LIGHT, index, payload)
        except (Kb1Error, OSError) as exc:
            logger.warning("灯效下发跳过(设备可能已锁屏或断开): %s", exc)
            return
        logger.debug("LIGHT -> %r (%d leds)", rgb, len(payloads))
