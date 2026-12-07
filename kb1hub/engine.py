"""引擎: 事件分发中枢。

职责:
  - 持设备 (真实/Fake)、LedController、事件总线;
  - 启动状态源 (媒体/键盘);
  - key 事件 → keymap.profiles[active].keys[key].on_press 动作链;
  - media 事件 → led 规则匹配 → 常驻灯色;
  - 对外提供 snapshot() 给 API / 未来 UI。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Optional

from . import actions as act
from .actions import builtin as _builtin_actions  # noqa: F401 注册默认动作

from .config import KeymapConfig, Settings
from .device import (
    Kb1Error,
    Kb1Hid,
    Kb1PermissionError,
    LedController,
    enumerate_kb1,
    find_interface,
    led_profile,
    parse_hex_color,
)
from .device.mock import FakeKb1
from .events import Event, EventBus
from .events.sources import KeyboardSource, MediaSource

logger = logging.getLogger(__name__)


class Engine:
    def __init__(
        self,
        settings: Settings,
        keymap: KeymapConfig,
        *,
        transport: Any | None = None,
    ):
        self.settings = settings
        self.keymap = keymap
        self.bus = EventBus()
        self.device_mode: str = "mock"
        self._tport = transport
        self.led: LedController = LedController(
            transport or FakeKb1(),
            profile=led_profile.LedPayloadProfile.load(),
        )
        self._sources: list = []
        self._started = False
        self._lock = threading.Lock()
        self._last_media: dict[str, Any] = {}
        self._last_actions: list[dict[str, Any]] = []

        self.bus.subscribe(self._on_event, kind="key")
        self.bus.subscribe(self._on_event, kind="media")

    # ── 硬件接入 ──────────────────────────────────────────────
    def attach_hardware(self) -> list[str]:
        """枚举并打开真实设备 (v2 厂商通道)。返回告警列表。"""
        warns: list[str] = []
        its = enumerate_kb1(
            self.settings.device.vid, self.settings.device.pid
        )
        if not its:
            warns.append("未检测到 FiiO KB1, 使用模拟设备运行")
            return warns
        iface = find_interface(its, self.settings.device.interface)
        if iface is None:
            warns.append("KB1 未暴露厂商通道, 使用模拟设备运行")
            return warns
        dev = Kb1Hid(iface)
        try:
            dev.open()
        except Kb1Error as exc:
            warns.append(f"设备打开失败, 使用模拟设备运行: {exc}")
            return warns
        self._tport = dev
        self.device_mode = "real"
        return warns

    # ── 生命周期 ──────────────────────────────────────────────
    def start(self) -> None:
        if self._started:
            return
        warns = self.attach_hardware()
        for w in warns:
            logger.warning(w)
        self.led = LedController(
            self._tport or FakeKb1(),
            profile=led_profile.LedPayloadProfile.load(),
        )
        self._started = True

        media = MediaSource(
            self.bus,
            apps=self.settings.media.apps,
            interval_s=self.settings.media.poll_interval_s,
        )
        self._sources.append(media)

        its = enumerate_kb1(self.settings.device.vid, self.settings.device.pid)
        consumer = find_interface(its, "consumer")
        vendor = self._tport if self.device_mode == "real" else None
        kb = KeyboardSource(self.bus, consumer_iface=consumer, vendor_dev=vendor)
        self._sources.append(kb)

        for src in self._sources:
            src.start()
        # 初始灯色: 空状态 → 停止(红)
        self.apply_media("stopped")
        logger.info("engine started (device=%s)", self.device_mode)

    def stop(self) -> None:
        for src in self._sources:
            try:
                src.stop()
            except Exception:
                pass
        self._sources.clear()
        tport = self._tport
        if tport is not None and hasattr(tport, "close"):
            try:
                tport.close()
            except Exception:
                pass
        self._started = False

    def run_forever(self) -> None:
        self.start()
        try:
            while True:
                threading.Event().wait(60)
        except KeyboardInterrupt:
            logger.info("收到中断, 退出")
        finally:
            self.stop()

    # ── 事件处理 ──────────────────────────────────────────────
    def _on_event(self, event: Event) -> None:
        if event.kind == "key":
            self.dispatch_key(event)
        elif event.kind == "media":
            self.apply_media(event.state.get("state"))

    def dispatch_key(self, event: Event) -> None:
        if event.state.get("down") is False:
            return
        profile = self.keymap.resolve("default")
        binding = profile.keys.get(event.key or "")
        if binding is None:
            logger.debug("未映射的按键: %s", event.key)
            return
        self._run_action_list(binding.on_press, event)

    def _run_action_list(self, key_actions, event: Event) -> None:
        for ka in key_actions:
            cls = act.get_action(ka.action)
            if cls is None:
                logger.warning("未知动作类型: %s", ka.action)
                continue
            ctx = act.ActionContext(event=event, engine=self)
            try:
                result = cls().run(ctx, ka.params)
            except Exception:
                logger.exception("动作 %s 执行异常", ka.action)
                continue
            self._last_actions.append(
                {"action": ka.action, "ok": result.ok, "ts": event.ts}
            )
            self._last_actions = self._last_actions[-20:]

    def apply_media(self, state: Optional[str]) -> None:
        state = state or "stopped"
        self._last_media = {"state": state}
        color = None
        for rule in self.keymap.led:
            want = rule.when.get("media")
            if want == state:
                color = rule.color
                break
        if color is None:
            color = self.settings.led.idle_color
        try:
            self.led.set_status(parse_hex_color(color))
        except ValueError:
            logger.warning("无效颜色: %r", color)

    # ── 运行时状态 (给 API / UI) ─────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        return {
            "device_mode": self.device_mode,
            "media": self._last_media,
            "led_status_color": self.led.status_color,
            "keymap_version": self.keymap.version,
            "last_actions": list(self._last_actions),
            "started": self._started,
        }

    def reload_keymap(self, keymap: KeymapConfig) -> None:
        with self._lock:
            self.keymap = keymap
        # 立即用新规则刷新灯色
        self.apply_media(self._last_media.get("state"))
        logger.info("keymap 已重载 (version=%d)", keymap.version)
