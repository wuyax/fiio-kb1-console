"""灯控: 把"颜色/效果"翻译成厂商 LIGHT/PALETTE 报文。"""

from __future__ import annotations

import logging
import threading
from typing import Protocol

from . import led_profile, protocol
from .hid import Kb1Error

logger = logging.getLogger(__name__)

# Layer Gauge 物理从左到右 LED 索引: K01(2), K02(1), K03(0), knob(3)
LAYER_GAUGE_LED_ORDER: tuple[int, ...] = (2, 1, 0, 3)
LAYER_GAUGE_COLOR: tuple[int, int, int] = (0, 191, 255)
LAYER_GAUGE_OFF: tuple[int, int, int] = (0, 0, 0)
LAYER_GAUGE_DURATION_MS: int = 1200


def layer_gauge_colors(fn: int) -> dict[int, tuple[int, int, int]]:
    """计算 Fn0..Fn4 对应的 4 颗 LED 目标 RGB 映射。"""
    if not 0 <= fn <= 4:
        raise ValueError(f"非法 Fn 层号: {fn!r} (应为 0..4)")
    return {
        led_idx: (LAYER_GAUGE_COLOR if pos < fn else LAYER_GAUGE_OFF)
        for pos, led_idx in enumerate(LAYER_GAUGE_LED_ORDER)
    }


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
    - `show_layer_gauge()`: 逐灯显示 Fn0..Fn4 层指示, 支持按住保持与到期恢复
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
        self._lock = threading.Lock()
        self._flash_timer: threading.Timer | None = None
        self._flash_active: bool = False
        self._gauge_active: bool = False
        self._gauge_held: bool = False
        self._last_sent_rgb: tuple[int, int, int] | None = None
        self._overlay_gen: int = 0

    def set_status(
        self, rgb: tuple[int, int, int], *, send: bool = True, force: bool = False
    ) -> None:
        with self._lock:
            self.status_color = rgb
            if force:
                self._last_sent_rgb = None
            if not send or self._flash_active or self._gauge_active or self._gauge_held:
                return
            if self._last_sent_rgb == rgb:
                return
            self._send_locked(rgb)

    def set_per_led(
        self,
        led_colors: dict[int, tuple[int, int, int]],
        default_rgb: tuple[int, int, int] = LAYER_GAUGE_OFF,
    ) -> None:
        """按每颗 LED 索引分别下发静态 RGB 颜色。"""
        with self._lock:
            self._send_per_led_locked(led_colors, default_rgb=default_rgb)

    def flash(self, rgb: tuple[int, int, int], duration_ms: int = 600) -> int:
        with self._lock:
            self._cancel_flash_locked()
            self._flash_active = True
            self._gauge_active = False
            self._gauge_held = False
            self._overlay_gen += 1
            gen = self._overlay_gen
            self._send_locked(rgb)
            self._start_restore_timer_locked(duration_ms, gen)
            return gen

    def show_layer_gauge(
        self,
        fn: int,
        *,
        hold: bool = False,
        duration_ms: int = LAYER_GAUGE_DURATION_MS,
    ) -> None:
        """显示 Fn0..Fn4 的逐灯 Layer Gauge; hold=True 时保持常亮直至 release_layer_gauge。"""
        colors = layer_gauge_colors(fn)
        with self._lock:
            self._cancel_flash_locked()
            self._overlay_gen += 1
            gen = self._overlay_gen
            self._flash_active = False
            self._gauge_active = True
            self._gauge_held = bool(hold)
            self._send_per_led_locked(colors)
            if not hold:
                self._start_restore_timer_locked(duration_ms, gen)

    def release_layer_gauge(self, duration_ms: int = LAYER_GAUGE_DURATION_MS) -> None:
        """结束按住保持并启动恢复计时器 (到期恢复 status_color)。"""
        with self._lock:
            if not self._gauge_active and not self._gauge_held:
                return
            self._cancel_flash_locked()
            self._flash_active = False
            self._gauge_held = False
            self._gauge_active = True
            self._overlay_gen += 1
            gen = self._overlay_gen
            self._start_restore_timer_locked(duration_ms, gen)

    def _start_restore_timer_locked(self, duration_ms: int, gen: int) -> None:
        t = threading.Timer(max(0, duration_ms) / 1000.0, self._restore, kwargs={"gen": gen})
        t.daemon = True
        self._flash_timer = t
        t.start()

    def _restore(self, gen: int | None = None) -> None:
        with self._lock:
            if gen is not None and gen != self._overlay_gen:
                return
            if self._gauge_held:
                return
            self._flash_timer = None
            self._flash_active = False
            self._gauge_active = False
            color = self.status_color
            if color is not None:
                self._send_locked(color)

    def _cancel_flash_locked(self) -> None:
        if self._flash_timer is not None:
            self._flash_timer.cancel()
            self._flash_timer = None

    def cancel_overlay(self, *, if_gen: int | None = None) -> None:
        """取消当前 flash 或 Layer Gauge 覆盖计时器与状态。"""
        with self._lock:
            if if_gen is not None and self._overlay_gen != if_gen:
                return
            self._cancel_flash_locked()
            self._flash_active = False
            self._gauge_active = False
            self._gauge_held = False
            self._overlay_gen += 1

    def _cancel_flash(self) -> None:
        self.cancel_overlay()

    def off(self) -> None:
        self.set_status((0, 0, 0))

    def save(self) -> None:
        """写入并持久化当前配置 (cmd 0x0D SAVE)。"""
        try:
            self.transport.write_cmd(protocol.Cmd.SAVE, 0, b"")
        except Exception:
            logger.warning("SAVE 命令失败 (忽略)", exc_info=True)

    def _send(self, rgb: tuple[int, int, int]) -> None:
        with self._lock:
            self._send_locked(rgb)

    def _send_locked(self, rgb: tuple[int, int, int]) -> None:
        try:
            payloads = led_profile.build_light_payloads(
                self.profile, rgb, self.brightness
            )
        except led_profile.LedCalibrationRequired as exc:
            # 校准缺失时静默降级: 记录但不崩溃 (POC 阶段友好)
            logger.warning("校准未完成, 跳过灯效下发: %s", exc)
            return
        if self._write_payloads_locked(payloads, desc=repr(rgb)):
            self._last_sent_rgb = rgb
        else:
            self._last_sent_rgb = None

    def _send_per_led_locked(
        self,
        led_colors: dict[int, tuple[int, int, int]],
        default_rgb: tuple[int, int, int] = LAYER_GAUGE_OFF,
    ) -> None:
        try:
            payloads = led_profile.build_per_led_payloads(
                self.profile, led_colors, default_rgb=default_rgb, brightness=self.brightness
            )
        except led_profile.LedCalibrationRequired as exc:
            logger.warning("校准未完成, 跳过灯效下发: %s", exc)
            return
        self._last_sent_rgb = None
        self._write_payloads_locked(payloads, desc=f"per_led({led_colors!r})")

    def _write_payloads_locked(self, payloads: list[tuple[int, bytes]], *, desc: str) -> bool:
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
            return False
        logger.debug("LIGHT -> %s (%d leds)", desc, len(payloads))
        return True
