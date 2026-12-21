"""引擎: 事件分发中枢。

职责:
  - 持设备 (真实/Fake)、LedController、事件总线;
  - 启动状态源 (媒体/键盘);
  - key 事件 → keymap.profiles[active].keys[key].on_press 动作链;
  - media 事件 → led 规则匹配 → 常驻灯色;
  - 对外提供 snapshot() 给 API / 未来 UI。
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait as wait_futures
from dataclasses import dataclass
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from . import actions as act
from .actions import builtin as _builtin_actions  # noqa: F401 注册默认动作

from .config import HotSettingsUpdate, KeymapConfig, Settings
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
from .platform import HostSystem, create_host_system

logger = logging.getLogger(__name__)

_PHYSICAL_KEYS = frozenset({"K01", "K02", "K03"})
_CHORD_ROTATIONS = ("knob.cw", "knob.ccw")


@dataclass(frozen=True, slots=True)
class _DictationTriggerToken:
    intent: Literal["start", "stop"]
    gen: int


class Engine:
    def __init__(
        self,
        settings: Settings,
        keymap: KeymapConfig,
        *,
        transport: Any | None = None,
        keymap_path: str | Path | None = None,
        settings_path: str | Path | None = None,
        long_press_ms: int | None = None,
        double_press_ms: int | None = None,
        host_system: HostSystem | None = None,
        dictation_poll_interval_s: float = 0.25,
        dictation_start_poll_interval_s: float = 0.06,
        dictation_start_grace_s: float = 2.0,
        dictation_preoccupied_timeout_s: float = 60.0,
        dictation_release_debounce_polls: int = 2,
    ):
        self.settings = settings
        self.keymap = keymap
        self._keymap_path = Path(keymap_path) if keymap_path else None
        self._settings_path = Path(settings_path) if settings_path else None
        self.host_system: HostSystem = (
            host_system if host_system is not None else create_host_system()
        )
        self.long_press_ms = (
            long_press_ms if long_press_ms is not None else settings.gestures.long_press_ms
        )
        self.double_press_ms = (
            double_press_ms
            if double_press_ms is not None
            else settings.gestures.double_press_ms
        )
        self.bus = EventBus()
        self.device_mode: str = "mock"
        self._tport = transport
        self.led: LedController = LedController(
            transport or FakeKb1(),
            profile=self._load_led_profile(),
        )
        self._sources: list = []
        self._media_source: MediaSource | None = None
        self._keyboard_source: KeyboardSource | None = None
        self._started = False
        self._lock = threading.RLock()
        self._gesture_lock = threading.Lock()
        self._ui_lock = threading.Lock()
        self._action_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._pending_futures: set[Future[None]] = set()
        self._action_executor: ThreadPoolExecutor | None = self._make_action_executor()
        self._ui_subs: set[Callable[[str, dict[str, Any]], None]] = set()
        self._pending_long: dict[str, threading.Timer] = {}
        self._long_fired: set[str] = set()
        self._pending_click: dict[str, tuple[threading.Timer, Event]] = {}
        self._chord_suppressed: set[str] = set()
        self._gauge_held_keys: set[str] = set()
        self._physical_down: set[str] = set()
        self._physical_key_gen: dict[str, int] = {}
        self._active_fn: int = 0
        self._active_profile: str = "fn0"
        self._last_media: dict[str, Any] = {}
        self._last_actions: list[dict[str, Any]] = []
        self.dictation_poll_interval_s = max(0.005, float(dictation_poll_interval_s))
        self.dictation_start_poll_interval_s = max(
            0.005, float(dictation_start_poll_interval_s)
        )
        self.dictation_start_grace_s = max(0.01, float(dictation_start_grace_s))
        self.dictation_preoccupied_timeout_s = max(0.01, float(dictation_preoccupied_timeout_s))
        self.dictation_release_debounce_polls = max(1, int(dictation_release_debounce_polls))
        self._dictation_state: str = "idle"
        self._dictation_gen: int = 0
        self._dictation_timer: threading.Timer | None = None
        self._dictation_started_at: float = 0.0
        self._dictation_mic_off_streak: int = 0
        self._dictation_timeout_deadline: float = 0.0
        self._dictation_end_flash_gen: int | None = None
        self._dictation_ignore_until_off: bool = False
        self._dictation_monitor_thread: threading.Thread | None = None
        self._dictation_action_lock = threading.Lock()
        self._manual_led_color: tuple[int, int, int] | None = None

        self.bus.subscribe(self._on_event, kind="key")
        self.bus.subscribe(self._on_event, kind="media")
        self.bus.subscribe(self._on_event, kind="layer")

    def subscribe_ui(self, fn: Callable[[str, dict[str, Any]], None]) -> None:
        with self._ui_lock:
            self._ui_subs.add(fn)

    def unsubscribe_ui(self, fn: Callable[[str, dict[str, Any]], None]) -> None:
        with self._ui_lock:
            self._ui_subs.discard(fn)

    def _notify_ui(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._ui_lock:
            subs = list(self._ui_subs)
        for fn in subs:
            try:
                fn(event_type, payload)
            except Exception:
                logger.debug("UI 订阅回调异常", exc_info=True)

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
    @staticmethod
    def _make_action_executor() -> ThreadPoolExecutor:
        return ThreadPoolExecutor(max_workers=4, thread_name_prefix="kb1-action")

    def start(self) -> None:
        if self._started:
            return
        self._stop_event.clear()
        with self._action_lock:
            if self._action_executor is None:
                self._action_executor = self._make_action_executor()
        warns = self.attach_hardware()
        for w in warns:
            logger.warning(w)
        self.led = LedController(
            self._tport or FakeKb1(),
            profile=self._load_led_profile(),
        )
        self._started = True

        media = MediaSource(
            self.bus,
            apps=self.settings.media.apps,
            interval_s=self.settings.media.poll_interval_s,
            host_system=self.host_system,
        )
        self._media_source = media
        self._sources.append(media)

        its = enumerate_kb1(self.settings.device.vid, self.settings.device.pid)
        consumer = find_interface(its, "consumer")
        vendor = self._tport if self.device_mode == "real" else None
        kb = KeyboardSource(
            self.bus,
            consumer_iface=consumer,
            vendor_dev=vendor,
            vid=self.settings.device.vid,
            pid=self.settings.device.pid,
            on_vendor_reconnected=self._on_vendor_reconnected,
        )
        self._keyboard_source = kb
        self._sources.append(kb)

        for src in self._sources:
            src.start()
        # 初始灯色: 空状态 → 停止(红)
        self.apply_media("stopped")
        if self.host_system.platform_info().platform == "darwin":
            monitor = threading.Thread(
                target=self._dictation_monitor_loop,
                name="kb1-dictation-monitor",
                daemon=True,
            )
            with self._lock:
                self._dictation_monitor_thread = monitor
            monitor.start()
        logger.info("engine started (device=%s)", self.device_mode)

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            self._cancel_dictation_locked()
            self._dictation_end_flash_gen = None
            self._dictation_ignore_until_off = False
            monitor = self._dictation_monitor_thread
            self._dictation_monitor_thread = None
            self.led.cancel_overlay()
        if monitor is not None and monitor is not threading.current_thread():
            monitor.join(timeout=1.0)
        with self._gesture_lock:
            for t in self._pending_long.values():
                t.cancel()
            self._pending_long.clear()
            for t, _ in self._pending_click.values():
                t.cancel()
            self._pending_click.clear()
            self._long_fired.clear()
            self._chord_suppressed.clear()
            self._gauge_held_keys.clear()
            self._physical_down.clear()
        for src in self._sources:
            try:
                src.stop()
            except Exception:
                pass
        self._sources.clear()
        self._media_source = None
        self._keyboard_source = None
        with self._action_lock:
            executor = self._action_executor
            self._action_executor = None
        if executor is not None:
            wait_on_stop = not threading.current_thread().name.startswith("kb1-action")
            executor.shutdown(wait=wait_on_stop, cancel_futures=True)
        with self._action_lock:
            self._pending_futures.clear()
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
        elif event.kind == "layer":
            self.set_layer(int(event.state.get("fn", 0)))

    def set_layer(self, fn: int) -> None:
        if not 0 <= fn <= 4:
            raise ValueError(f"非法 Fn 层号: {fn!r} (应为 0..4)")
        platform = self.host_system.platform_info().platform
        with self._lock:
            self._active_fn = fn
            self._active_profile = f"fn{fn}"
            self._manual_led_color = None
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())

    def cycle_layer(
        self,
        direction: str = "next",
        *,
        hold_gauge: bool = False,
        chord_key: str | None = None,
        chord_gen: int | None = None,
    ) -> int:
        """在 Fn0..Fn4 间循环步进活动层并触发逐灯 Layer Gauge。"""
        if direction not in ("next", "prev"):
            raise ValueError(f"非法切换方向: {direction!r} (应为 next 或 prev)")
        step = 1 if direction == "next" else -1
        platform = self.host_system.platform_info().platform
        with self._lock:
            next_fn = (self._active_fn + step) % 5
            effective_hold = hold_gauge
            if effective_hold and chord_key:
                with self._gesture_lock:
                    if chord_gen is not None and (
                        chord_key not in self._physical_down
                        or self._physical_key_gen.get(chord_key) != chord_gen
                    ):
                        effective_hold = False
                    else:
                        self._gauge_held_keys.add(chord_key)
            self.led.show_layer_gauge(next_fn, hold=effective_hold)
            self._active_fn = next_fn
            self._active_profile = f"fn{next_fn}"
            self._manual_led_color = None
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())
        return next_fn

    def _has_effective_chord_binding(self, key: str, profile: str | None = None) -> bool:
        """判断物理键在当前层或 default 中是否配置了有效组合旋转绑定。"""
        if key not in _PHYSICAL_KEYS:
            return False
        if profile is None:
            with self._lock:
                profile = self._active_profile
                keymap = self.keymap
        else:
            with self._lock:
                keymap = self.keymap
        for rot in _CHORD_ROTATIONS:
            binding = keymap.resolve_binding(f"{key}+{rot}", profile)
            if binding is not None and bool(binding.on_press):
                return True
        return False

    def _resolve_chord_event(self, event: Event) -> Event | None:
        """若旋转旋钮时按住存在有效绑定的物理键，则解析为 Chord Control 事件并抑制参与键。"""
        key = event.key or ""
        if key not in _CHORD_ROTATIONS or event.state.get("down", True) is False:
            return None
        held_keys = [
            k
            for k in (event.state.get("held_keys") or [])
            if isinstance(k, str) and k in _PHYSICAL_KEYS
        ]
        if not held_keys:
            return None
        with self._lock:
            profile = self._active_profile
            keymap = self.keymap
        matched_key: str | None = None
        matched_id: str | None = None
        for candidate in held_keys:
            chord_id = f"{candidate}+{key}"
            binding = keymap.resolve_binding(chord_id, profile)
            if binding is not None and binding.on_press:
                matched_key = candidate
                matched_id = chord_id
                break
        if matched_key is None or matched_id is None:
            return None
        with self._gesture_lock:
            for hk in held_keys:
                t = self._pending_long.pop(hk, None)
                if t is not None:
                    t.cancel()
                self._chord_suppressed.add(hk)
            chord_gen = (
                self._physical_key_gen.get(matched_key, 0)
                if matched_key in self._physical_down
                else None
            )
        state = dict(event.state)
        state["chord_key"] = matched_key
        if chord_gen is not None:
            state["chord_gen"] = chord_gen
        return Event("key", key=matched_id, state=state, ts=event.ts)

    def dispatch_key(self, event: Event) -> None:
        chord_event = self._resolve_chord_event(event)
        if chord_event is not None:
            self.dispatch_key(chord_event)
            return

        key = event.key or ""
        if key:
            self._notify_ui(
                "key_activity",
                {
                    "key": key,
                    "down": bool(event.state.get("down", True)),
                    "ts": event.ts,
                },
            )
        if key in ("knob.press_cw", "knob.press_ccw"):
            with self._gesture_lock:
                t = self._pending_long.pop("knob.press", None)
                if t is not None:
                    t.cancel()
                self._long_fired.add("knob.press")

        down = event.state.get("down", True)
        if key in _PHYSICAL_KEYS:
            release_gauge = False
            with self._gesture_lock:
                self._physical_key_gen[key] = self._physical_key_gen.get(key, 0) + 1
                if down is False:
                    self._physical_down.discard(key)
                    if key in self._gauge_held_keys:
                        self._gauge_held_keys.discard(key)
                        release_gauge = len(self._gauge_held_keys) == 0
                else:
                    self._physical_down.add(key)
            if release_gauge:
                self.led.release_layer_gauge()

        with self._lock:
            active_profile = self._active_profile
            keymap = self.keymap

        binding = keymap.resolve_binding(key, active_profile)
        if binding is None:
            if down is False and key in _PHYSICAL_KEYS:
                with self._gesture_lock:
                    self._chord_suppressed.discard(key)
            logger.debug("未映射的按键: %s (layer=%s)", key, active_profile)
            return

        defer_on_press = bool(
            binding.on_long_press
            or binding.on_double_press
            or (
                key in _PHYSICAL_KEYS
                and self._has_effective_chord_binding(key, profile=active_profile)
            )
        )
        if not defer_on_press:
            if down is False:
                if key in _PHYSICAL_KEYS:
                    with self._gesture_lock:
                        self._chord_suppressed.discard(key)
                return
            if event.state.get("suppressed"):
                return
            self._run_action_list(binding.on_press, event)
            return

        if down is not False:
            with self._gesture_lock:
                if binding.on_double_press and key in self._pending_click:
                    click_timer, _ = self._pending_click.pop(key)
                    click_timer.cancel()
                    self._long_fired.add(key)
                    self._chord_suppressed.discard(key)
                    double_actions = binding.on_double_press
                else:
                    double_actions = None
                    self._long_fired.discard(key)
                    self._chord_suppressed.discard(key)
                    stale = self._pending_long.pop(key, None)
                    if stale is not None:
                        stale.cancel()
                    if binding.on_long_press:
                        t = threading.Timer(
                            self.long_press_ms / 1000.0,
                            self._fire_long_press,
                            args=(key, event, binding.on_long_press),
                        )
                        t.daemon = True
                        self._pending_long[key] = t
                        t.start()
            if double_actions is not None:
                self._run_action_list(double_actions, event)
            return

        with self._gesture_lock:
            t = self._pending_long.pop(key, None)
            if t is not None:
                t.cancel()
            already_fired = key in self._long_fired
            self._long_fired.discard(key)
            chord_suppressed = key in self._chord_suppressed
            self._chord_suppressed.discard(key)

        if already_fired or chord_suppressed or event.state.get("suppressed"):
            return

        if binding.on_press:
            if binding.on_double_press:
                with self._gesture_lock:
                    stale_click = self._pending_click.pop(key, None)
                    if stale_click is not None:
                        stale_click[0].cancel()
                    t = threading.Timer(
                        self.double_press_ms / 1000.0,
                        self._fire_single_click,
                        args=(key, event, binding.on_press),
                    )
                    t.daemon = True
                    self._pending_click[key] = (t, event)
                    t.start()
            else:
                self._run_action_list(binding.on_press, event)

    def _fire_long_press(self, key: str, event: Event, actions) -> None:
        with self._gesture_lock:
            self._pending_long.pop(key, None)
            self._long_fired.add(key)
        self._run_action_list(actions, event)

    def _fire_single_click(self, key: str, event: Event, actions) -> None:
        with self._gesture_lock:
            self._pending_click.pop(key, None)
        self._run_action_list(actions, event)

    def _on_action_future_done(self, fut: Future[None]) -> None:
        with self._action_lock:
            self._pending_futures.discard(fut)

    def wait_for_actions(self, timeout: float = 2.0) -> bool:
        """等待当前所有已调度的后台动作链执行完成 (用于测试同步)。"""
        deadline = time.monotonic() + timeout
        while True:
            with self._action_lock:
                pending = [f for f in self._pending_futures if not f.done()]
            if not pending:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            _done, not_done = wait_futures(pending, timeout=remaining)
            if not_done and time.monotonic() >= deadline:
                return False

    def _run_action_list(self, key_actions, event: Event) -> None:
        steps = list(key_actions)
        if not steps:
            return
        with self._action_lock:
            executor = self._action_executor
            if self._stop_event.is_set() or executor is None:
                return
            fut = executor.submit(self._execute_action_list, steps, event)
            self._pending_futures.add(fut)
        fut.add_done_callback(self._on_action_future_done)

    def wait_interruptible(self, seconds: float) -> bool:
        """可被 stop() 中断的等待；若已请求停止返回 True，超时返回 False。"""
        return self._stop_event.wait(seconds)

    def _record_action_result(self, action_name: str, ok: bool, ts: float) -> None:
        with self._action_lock:
            self._last_actions.append(
                {"action": action_name, "ok": ok, "ts": ts}
            )
            self._last_actions = self._last_actions[-20:]

    def _run_action(
        self, cls: type[act.Action], params: dict[str, Any], event: Event
    ) -> act.ActionResult:
        platform = self.host_system.platform_info().platform
        if not cls.is_supported_on(platform):
            msg = (
                "该动作仅支持 macOS 系统"
                if cls.platforms == ("darwin",)
                else f"该动作不支持当前平台 ({platform})"
            )
            return act.ActionResult(False, msg)
        ctx = act.ActionContext(event=event, engine=self)
        return cls().run(ctx, params)

    def _execute_action_list(self, key_actions, event: Event) -> None:
        for ka in key_actions:
            if self._stop_event.is_set():
                break
            cls = act.get_action(ka.action)
            if cls is None:
                logger.warning("未知动作类型: %s", ka.action)
                continue
            try:
                result = self._run_action(cls, ka.params, event)
            except Exception:
                logger.exception("动作 %s 执行异常", ka.action)
                continue
            self._record_action_result(ka.action, result.ok, event.ts)
        self._notify_ui("state", self.snapshot())

    def _probe_dictation_capture(self) -> tuple[bool, bool]:
        """探测听写采集状态；返回 `(is_active, is_exact)`。"""
        probe_dictation = getattr(self.host_system, "is_dictation_active", None)
        if callable(probe_dictation):
            exact = probe_dictation()
            if exact is not None:
                return bool(exact), True
        return bool(self.host_system.is_microphone_active()), False

    def _start_dictation_poll_delay(self, remaining: float | None = None) -> float:
        rem = self.dictation_start_grace_s if remaining is None else remaining
        return min(
            self.dictation_start_poll_interval_s,
            self.dictation_poll_interval_s,
            max(0.005, rem),
        )

    def _cancel_dictation_locked(self) -> None:
        if self._dictation_timer is not None:
            self._dictation_timer.cancel()
            self._dictation_timer = None
        self._dictation_gen += 1
        self._dictation_state = "idle"
        self._dictation_mic_off_streak = 0
        self._dictation_timeout_deadline = 0.0

    def _begin_dictation_trigger(self) -> _DictationTriggerToken | None:
        """在执行 trigger_dictation() 前锁定本次意图并暂停后台释放轮询，避免关闭竞态。"""
        if self._stop_event.is_set():
            return None
        platform = self.host_system.platform_info().platform
        if platform != "darwin":
            return None
        with self._lock:
            if self._stop_event.is_set() or not self.keymap.dictation_led.enabled:
                return None
            if self._dictation_state != "idle":
                if self._dictation_timer is not None:
                    self._dictation_timer.cancel()
                    self._dictation_timer = None
                self._dictation_gen += 1
                return _DictationTriggerToken(intent="stop", gen=self._dictation_gen)
            return _DictationTriggerToken(intent="start", gen=self._dictation_gen)

    def _abort_dictation_trigger(self, token: _DictationTriggerToken | None) -> None:
        """当停止听写触发失败时恢复后台轮询/超时计时器。"""
        if token is None or token.intent != "stop":
            return
        with self._lock:
            if (
                self._stop_event.is_set()
                or token.gen != self._dictation_gen
                or self._dictation_state == "idle"
                or not self.keymap.dictation_led.enabled
            ):
                return
            if self._dictation_state == "starting":
                remaining = max(
                    0.005,
                    self.dictation_start_grace_s - (time.monotonic() - self._dictation_started_at),
                )
                delay = self._start_dictation_poll_delay(remaining)
                self._schedule_dictation_timer_locked(
                    delay, self._on_dictation_poll, self._dictation_gen
                )
            elif self._dictation_state == "active":
                self._schedule_dictation_timer_locked(
                    self.dictation_poll_interval_s,
                    self._on_dictation_poll,
                    self._dictation_gen,
                )
            elif self._dictation_state == "preoccupied":
                remaining = max(0.005, self._dictation_timeout_deadline - time.monotonic())
                self._schedule_dictation_timer_locked(
                    remaining, self._on_dictation_timeout, self._dictation_gen
                )

    def run_dictation_trigger(self, trigger_fn: Callable[[], None]) -> None:
        """串行执行听写触发并原子推进状态机 (不跨外部调用持 _lock)。"""
        should_notify_ui = False
        with self._dictation_action_lock:
            if self._stop_event.is_set():
                return
            token = self._begin_dictation_trigger()
            if token is not None and token.intent == "stop":
                was_active, is_exact = False, False
            else:
                was_active, is_exact = self._probe_dictation_capture()
            try:
                trigger_fn()
            except Exception:
                self._abort_dictation_trigger(token)
                raise
            if (token is None or token.intent != "stop") and not was_active:
                post_active, _ = self._probe_dictation_capture()
            else:
                post_active = False
            should_notify_ui = bool(
                self.notify_dictation_triggered(
                    was_mic_active=was_active,
                    _is_exact_probe=is_exact,
                    _post_active=post_active,
                    _trigger_token=token,
                    _defer_ui_notify=True,
                )
            )
        if should_notify_ui:
            self._notify_ui("state", self.snapshot())

    def _schedule_dictation_timer_locked(
        self, delay_s: float, fn: Callable[[int], None], gen: int
    ) -> None:
        if self._stop_event.is_set():
            return
        t = threading.Timer(max(0.001, delay_s), fn, args=(gen,))
        t.daemon = True
        self._dictation_timer = t
        t.start()

    def _is_dictation_lighting_active_locked(self, platform: str) -> bool:
        return (
            platform == "darwin"
            and bool(self.keymap.dictation_led.enabled)
            and self._dictation_state in ("active", "preoccupied")
        )

    def _activate_dictation_locked(self, *, platform: str) -> bool:
        if self._dictation_end_flash_gen is not None:
            self.led.cancel_overlay(if_gen=self._dictation_end_flash_gen)
            self._dictation_end_flash_gen = None
        self._cancel_dictation_locked()
        self._dictation_state = "active"
        self._dictation_mic_off_streak = 0
        self._dictation_ignore_until_off = False
        self._schedule_dictation_timer_locked(
            self.dictation_poll_interval_s, self._on_dictation_poll, self._dictation_gen
        )
        return self._finish_dictation_transition_locked(None, platform=platform)

    def _finish_dictation_transition_locked(
        self,
        end_flash: tuple[str, int] | None,
        *,
        platform: str,
    ) -> bool:
        if self._stop_event.is_set():
            return False
        flash_rgb: tuple[int, int, int] | None = None
        flash_ms = 0
        if end_flash is not None:
            color, duration_ms = end_flash
            try:
                flash_rgb = parse_hex_color(color)
                flash_ms = duration_ms
            except ValueError:
                logger.warning("无效听写结束闪灯颜色: %r", color)
        self._apply_media_locked(
            self._last_media.get("state"),
            platform=platform,
            send=flash_rgb is None,
        )
        if flash_rgb is not None and not self._stop_event.is_set():
            self._dictation_end_flash_gen = self.led.flash(
                flash_rgb, duration_ms=flash_ms
            )
        else:
            self._dictation_end_flash_gen = None
        return True

    def _stop_dictation_for_flash_locked(self, d_cfg: Any) -> tuple[str, int] | None:
        prev_state = self._dictation_state
        self._cancel_dictation_locked()
        if prev_state in ("active", "preoccupied") and d_cfg.end_flash_enabled:
            return (d_cfg.end_flash_color, d_cfg.end_flash_ms)
        return None

    def notify_dictation_triggered(
        self,
        *,
        was_mic_active: bool | None = None,
        _is_exact_probe: bool = False,
        _post_active: bool = False,
        _trigger_token: _DictationTriggerToken | None = None,
        _defer_ui_notify: bool = False,
    ) -> bool:
        """在成功派发 macos.dictation 后推进混合听写灯态状态机 (仅 macOS)。"""
        if self._stop_event.is_set():
            return False
        platform = self.host_system.platform_info().platform
        if platform != "darwin":
            return False
        is_stop_intent = _trigger_token is not None and _trigger_token.intent == "stop"
        if is_stop_intent:
            pre_mic = False
        elif was_mic_active is None:
            pre_mic, _is_exact_probe = self._probe_dictation_capture()
        else:
            pre_mic = bool(was_mic_active)
        transitioned = False
        with self._lock:
            if self._stop_event.is_set():
                return False
            d_cfg = self.keymap.dictation_led
            if not d_cfg.enabled:
                self._cancel_dictation_locked()
                return False
            if _trigger_token is not None and _trigger_token.gen != self._dictation_gen:
                return False
            end_flash: tuple[str, int] | None = None
            if is_stop_intent or self._dictation_state != "idle":
                if self._dictation_state == "idle":
                    return False
                prev_state = self._dictation_state
                end_flash = self._stop_dictation_for_flash_locked(d_cfg)
                if prev_state == "active":
                    self._dictation_ignore_until_off = True
                if prev_state == "starting":
                    return False
                transitioned = self._finish_dictation_transition_locked(
                    end_flash, platform=platform
                )
            elif _is_exact_probe and pre_mic:
                self._dictation_ignore_until_off = True
                return False
            elif not pre_mic:
                if _post_active:
                    transitioned = self._activate_dictation_locked(platform=platform)
                else:
                    self._cancel_dictation_locked()
                    self._dictation_state = "starting"
                    self._dictation_started_at = time.monotonic()
                    self._dictation_ignore_until_off = False
                    self._schedule_dictation_timer_locked(
                        self._start_dictation_poll_delay(),
                        self._on_dictation_poll,
                        self._dictation_gen,
                    )
                    return False
            else:
                if self._dictation_end_flash_gen is not None:
                    self.led.cancel_overlay(if_gen=self._dictation_end_flash_gen)
                    self._dictation_end_flash_gen = None
                self._cancel_dictation_locked()
                self._dictation_state = "preoccupied"
                self._dictation_timeout_deadline = (
                    time.monotonic() + self.dictation_preoccupied_timeout_s
                )
                self._schedule_dictation_timer_locked(
                    self.dictation_preoccupied_timeout_s,
                    self._on_dictation_timeout,
                    self._dictation_gen,
                )
                transitioned = self._finish_dictation_transition_locked(
                    end_flash, platform=platform
                )
        if transitioned and not _defer_ui_notify:
            self._notify_ui("state", self.snapshot())
        return transitioned

    def _dictation_monitor_loop(self) -> None:
        """macOS 精确听写进程被动监听: 同步系统快捷键/菜单触发的听写开始与退出。"""
        initial_active, is_exact = self._probe_dictation_capture()
        if not is_exact:
            return
        with self._lock:
            if self._stop_event.is_set():
                return
            self._dictation_ignore_until_off = initial_active
        while not self._stop_event.wait(self.dictation_poll_interval_s):
            with self._lock:
                if (
                    self._stop_event.is_set()
                    or not self.keymap.dictation_led.enabled
                    or self._dictation_state != "idle"
                ):
                    continue
            if not self._dictation_action_lock.acquire(blocking=False):
                continue
            transitioned = False
            try:
                platform = self.host_system.platform_info().platform
                if platform != "darwin":
                    return
                active, is_exact = self._probe_dictation_capture()
                if not is_exact:
                    return
                with self._lock:
                    if (
                        self._stop_event.is_set()
                        or not self.keymap.dictation_led.enabled
                        or self._dictation_state != "idle"
                    ):
                        continue
                    if not active:
                        self._dictation_ignore_until_off = False
                        continue
                    if self._dictation_ignore_until_off:
                        continue
                    transitioned = self._activate_dictation_locked(platform=platform)
            finally:
                self._dictation_action_lock.release()
            if transitioned:
                self._notify_ui("state", self.snapshot())

    def _on_dictation_poll(self, gen: int) -> None:
        if self._stop_event.is_set():
            return
        with self._lock:
            if gen != self._dictation_gen or self._dictation_state not in ("starting", "active"):
                return
        platform = self.host_system.platform_info().platform
        mic_active, _ = self._probe_dictation_capture()
        transitioned = False
        with self._lock:
            if self._stop_event.is_set() or gen != self._dictation_gen:
                return
            d_cfg = self.keymap.dictation_led
            end_flash: tuple[str, int] | None = None
            if not d_cfg.enabled:
                self._cancel_dictation_locked()
            elif self._dictation_state == "starting":
                if mic_active:
                    if self._dictation_end_flash_gen is not None:
                        self.led.cancel_overlay(if_gen=self._dictation_end_flash_gen)
                        self._dictation_end_flash_gen = None
                    self._dictation_state = "active"
                    self._dictation_mic_off_streak = 0
                    self._schedule_dictation_timer_locked(
                        self.dictation_poll_interval_s, self._on_dictation_poll, gen
                    )
                    transitioned = self._finish_dictation_transition_locked(
                        None, platform=platform
                    )
                else:
                    elapsed = time.monotonic() - self._dictation_started_at
                    if elapsed >= self.dictation_start_grace_s:
                        self._cancel_dictation_locked()
                        return
                    next_delay = self._start_dictation_poll_delay(
                        self.dictation_start_grace_s - elapsed
                    )
                    self._schedule_dictation_timer_locked(
                        next_delay, self._on_dictation_poll, gen
                    )
                    return
            elif self._dictation_state == "active":
                if mic_active:
                    self._dictation_mic_off_streak = 0
                    self._schedule_dictation_timer_locked(
                        self.dictation_poll_interval_s, self._on_dictation_poll, gen
                    )
                    return
                self._dictation_mic_off_streak += 1
                if self._dictation_mic_off_streak < self.dictation_release_debounce_polls:
                    self._schedule_dictation_timer_locked(
                        self.dictation_poll_interval_s, self._on_dictation_poll, gen
                    )
                    return
                self._cancel_dictation_locked()
                if d_cfg.end_flash_enabled:
                    end_flash = (d_cfg.end_flash_color, d_cfg.end_flash_ms)
                transitioned = self._finish_dictation_transition_locked(
                    end_flash, platform=platform
                )
            else:
                return
            if not d_cfg.enabled:
                transitioned = self._finish_dictation_transition_locked(
                    end_flash, platform=platform
                )
        if transitioned:
            self._notify_ui("state", self.snapshot())

    def _on_dictation_timeout(self, gen: int) -> None:
        if self._stop_event.is_set():
            return
        platform = self.host_system.platform_info().platform
        transitioned = False
        with self._lock:
            if (
                self._stop_event.is_set()
                or gen != self._dictation_gen
                or self._dictation_state != "preoccupied"
            ):
                return
            d_cfg = self.keymap.dictation_led
            end_flash: tuple[str, int] | None = None
            self._cancel_dictation_locked()
            if d_cfg.enabled and d_cfg.end_flash_enabled:
                end_flash = (d_cfg.end_flash_color, d_cfg.end_flash_ms)
            transitioned = self._finish_dictation_transition_locked(
                end_flash, platform=platform
            )
        if transitioned:
            self._notify_ui("state", self.snapshot())

    def _on_vendor_reconnected(self) -> None:
        platform = self.host_system.platform_info().platform
        with self._lock:
            self._apply_media_locked(
                self._last_media.get("state"), platform=platform, force=True
            )
        self._notify_ui("state", self.snapshot())

    def set_manual_led(self, rgb: tuple[int, int, int]) -> None:
        """通过 set_led 动作设置常驻手动灯色；听写激活期间暂存并在退出后生效。"""
        platform = self.host_system.platform_info().platform
        with self._lock:
            self._manual_led_color = rgb
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())

    def _apply_media_locked(
        self,
        state: Optional[str],
        *,
        platform: str,
        send: bool = True,
        force: bool = False,
    ) -> None:
        clean_state = state or "stopped"
        self._last_media = {"state": clean_state}
        active_profile = self._active_profile
        keymap = self.keymap
        idle_color = self.settings.led.idle_color
        dictation_active = self._is_dictation_lighting_active_locked(platform)
        dictation_color = keymap.dictation_led.active_color
        if not dictation_active and self._manual_led_color is not None:
            self.led.set_status(self._manual_led_color, send=send, force=force)
            return
        color: str | None = None
        if dictation_active:
            color = dictation_color
        else:
            best_score = 0
            for rule in keymap.led:
                if not rule.when:
                    continue
                matched = all(
                    (k == "media" and v == clean_state)
                    or (k == "layer" and v == active_profile)
                    for k, v in rule.when.items()
                )
                if matched and len(rule.when) > best_score:
                    best_score = len(rule.when)
                    color = rule.color
            if color is None:
                color = idle_color
        try:
            self.led.set_status(parse_hex_color(color), send=send, force=force)
        except ValueError:
            logger.warning("无效颜色: %r", color)

    def apply_media(self, state: Optional[str]) -> None:
        platform = self.host_system.platform_info().platform
        with self._lock:
            if not self._is_dictation_lighting_active_locked(platform):
                self._manual_led_color = None
            self._apply_media_locked(state, platform=platform)
        self._notify_ui("state", self.snapshot())

    def _load_led_profile(self) -> led_profile.LedPayloadProfile:
        if self._keymap_path is not None:
            candidate = self._keymap_path.parent / "led_payload.yaml"
            if candidate.is_file():
                return led_profile.LedPayloadProfile.load(candidate)
        return led_profile.LedPayloadProfile.load()

    # ── 运行时状态 (给 API / UI) ─────────────────────────────
    def snapshot(self) -> dict[str, Any]:
        info = self.host_system.platform_info()
        perm = self.host_system.input_permission_status()
        with self._lock:
            active_fn = self._active_fn
            active_profile = self._active_profile
            last_media = dict(self._last_media)
            keymap_version = self.keymap.version
            long_press_ms = self.long_press_ms
            double_press_ms = self.double_press_ms
            dictation_active = self._is_dictation_lighting_active_locked(info.platform)
        with self._action_lock:
            last_actions = list(self._last_actions)
        return {
            "device_mode": self.device_mode,
            "active_fn": active_fn,
            "active_profile": active_profile,
            "media": last_media,
            "led_status_color": self.led.status_color,
            "dictation": {"active": dictation_active},
            "keymap_version": keymap_version,
            "gestures": {
                "long_press_ms": long_press_ms,
                "double_press_ms": double_press_ms,
            },
            "last_actions": last_actions,
            "started": self._started,
            "accessibility_trusted": bool(perm.granted),
            "host": {
                "platform": info.platform,
                "display_name": info.display_name,
                "input_permission_required": perm.required,
                "input_permission_granted": perm.granted,
                "input_permission_hint": perm.guidance,
                "hid_permission_hint": info.hid_permission_hint,
            },
        }

    def reload_keymap(self, keymap: KeymapConfig, *, persist: bool = False) -> None:
        platform = self.host_system.platform_info().platform
        with self._lock:
            self._cancel_dictation_locked()
            self._dictation_end_flash_gen = None
            self._dictation_ignore_until_off = False
            self._manual_led_color = None
            self.keymap = keymap
            if persist and self._keymap_path is not None:
                keymap.save_yaml(self._keymap_path)
            # 立即用新规则刷新灯色
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())
        logger.info("keymap 已重载 (version=%d, persist=%s)", keymap.version, persist)

    def reload_settings(
        self, update: dict[str, Any], *, persist: bool = False
    ) -> Settings:
        """热更新允许在线修改的配置项 (media/led.idle_color/gestures/log)。"""
        patch = HotSettingsUpdate.model_validate(update)
        platform = self.host_system.platform_info().platform
        with self._lock:
            new_led = self.settings.led.model_copy(
                update={"idle_color": patch.led.idle_color}
                if patch.led is not None
                else {}
            )
            new_settings = self.settings.model_copy(
                update={
                    "media": patch.media if patch.media is not None else self.settings.media,
                    "led": new_led,
                    "gestures": (
                        patch.gestures
                        if patch.gestures is not None
                        else self.settings.gestures
                    ),
                    "log": patch.log if patch.log is not None else self.settings.log,
                }
            )
            self.settings = new_settings
            self.long_press_ms = new_settings.gestures.long_press_ms
            self.double_press_ms = new_settings.gestures.double_press_ms
            if self._media_source is not None:
                self._media_source.apps = list(new_settings.media.apps)
                self._media_source.interval = new_settings.media.poll_interval_s
            logging.getLogger("kb1hub").setLevel(
                getattr(logging, new_settings.log.level, logging.INFO)
            )
            if persist and self._settings_path is not None:
                new_settings.save_yaml(self._settings_path)
            self._manual_led_color = None
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())
        logger.info("settings 已热重载 (persist=%s)", persist)
        return new_settings

    def test_action(self, action_name: str, params: dict[str, Any]) -> dict[str, Any]:
        """在宿主端即时试跑单条动作并记入最近动作流。"""
        cls = act.get_action(action_name)
        if cls is None:
            raise ValueError(f"未知动作类型: {action_name}")
        evt = Event("key", key="ui.test")
        result = self._run_action(cls, params, evt)
        self._record_action_result(action_name, result.ok, evt.ts)
        self._notify_ui("state", self.snapshot())
        return {"ok": result.ok, "message": result.message}

    def reconnect_device(self) -> dict[str, Any]:
        """重新枚举并尝试连接真实 KB1 硬件, 不中断守护进程。"""
        platform = self.host_system.platform_info().platform
        with self._lock:
            old = self._tport
            if old is not None and self.device_mode == "real" and hasattr(old, "close"):
                try:
                    old.close()
                except Exception:
                    pass
            self._tport = None
            self.device_mode = "mock"
            warns = self.attach_hardware()
            self.led = LedController(
                self._tport or FakeKb1(),
                profile=self._load_led_profile(),
            )
            if self._keyboard_source is not None:
                self._keyboard_source.reset_vendor_state(
                    self._tport if self.device_mode == "real" else None
                )
            with self._gesture_lock:
                self._chord_suppressed.clear()
                self._gauge_held_keys.clear()
                self._physical_down.clear()
            self._apply_media_locked(self._last_media.get("state"), platform=platform)
        self._notify_ui("state", self.snapshot())
        return {"ok": True, "device_mode": self.device_mode, "warnings": warns}
