"""内置动作组: 媒体控制 / 打开应用 / 运行脚本 / 灯光。

执行层永远只做一件事 (单一职责), 组合由 config/keymap.yaml 的 on_press
列表完成——未来 UI 就是在编辑这个列表。
"""

from __future__ import annotations

import logging
import os
import shlex
import subprocess
import time
from typing import Any, Callable

from ..device.lights import parse_hex_color
from ..platform import (
    DEFAULT_DND_SHORTCUT_NAME,
    HostSystem,
    clean_optional_str,
    format_hotkey,
    normalize_hotkey,
    validate_http_url,
    validate_mouse_click,
    validate_mouse_scroll,
    validate_shortcut_name,
)
from .base import Action, ActionContext, ActionResult
from .registry import register_action

logger = logging.getLogger(__name__)

# ─────────────────────────── 媒体控制 ───────────────────────────

# 每个媒体操作一个独立 Action (执行层只做一件事): 播放类动作面向目标应用并接受可选
# `app`, 音量类动作作用于系统输出且不接收任何参数。旧 `media.control{cmd}` 由
# KeymapConfig 加载期规范化迁移 (见 kb1hub/config.py), 这里不再保留混合动作。


def _target_app(ctx: ActionContext, app: str | None) -> str:
    """解析播放动作目标应用: 显式 app 或全局默认媒体应用。"""
    return app or (ctx.engine.settings.media.apps or ["Music"])[0]


class _PlaybackAction(Action):
    """播放类动作基类: 通过宿主系统媒体控制接口向目标应用发送播放命令。"""

    group = "媒体"
    description = "向目标应用发送媒体播放控制命令。"
    schema = {
        "app": {"type": "string", "title": "目标应用 (留空=默认)", "optional": True},
    }
    _verb = ""

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        app = params.get("app")
        if app is not None and not isinstance(app, str):
            return ActionResult(False, "app 参数必须是字符串")
        clean_app = app.strip() if isinstance(app, str) else None
        target = _target_app(ctx, clean_app or None)
        try:
            ctx.engine.host_system.control_media(self._verb, app=target)
        except (ValueError, RuntimeError, NotImplementedError, OSError) as exc:
            return ActionResult(False, str(exc))
        logger.info("%s -> %s", self.name, target)
        return ActionResult(message=f"{self.name} → {target}")


@register_action
class MediaPlayAction(_PlaybackAction):
    name = "media.play"
    title = "播放"
    order = 0
    _verb = "play"


@register_action
class MediaPauseAction(_PlaybackAction):
    name = "media.pause"
    title = "暂停"
    order = 10
    _verb = "pause"


@register_action
class MediaPlayPauseAction(_PlaybackAction):
    name = "media.play_pause"
    title = "播放/暂停"
    order = 20
    _verb = "play_pause"


@register_action
class MediaPreviousAction(_PlaybackAction):
    name = "media.previous"
    title = "上一曲"
    order = 30
    _verb = "previous"


@register_action
class MediaNextAction(_PlaybackAction):
    name = "media.next"
    title = "下一曲"
    order = 40
    _verb = "next"


@register_action
class MediaStopAction(_PlaybackAction):
    name = "media.stop"
    title = "停止"
    order = 50
    _verb = "stop"


class _VolumeAction(Action):
    """音量类动作基类: 通过系统原生媒体键控制系统输出音量与 OSD。"""

    group = "媒体"
    description = "通过系统原生音量键控制系统输出音量并显示原生 OSD (需开启系统输入权限)。"
    schema: dict[str, Any] = {}
    _kind = ""

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        def _do_volume(host: HostSystem) -> ActionResult:
            host.control_volume(self._kind)
            logger.info("%s", self.name)
            return ActionResult(message=self.name)

        return _run_trusted_host_op(ctx, _do_volume)


@register_action
class MediaVolumeUpAction(_VolumeAction):
    name = "media.volume_up"
    title = "音量+"
    order = 60
    _kind = "up"


@register_action
class MediaVolumeDownAction(_VolumeAction):
    name = "media.volume_down"
    title = "音量−"
    order = 70
    _kind = "down"


@register_action
class MediaVolumeMuteAction(_VolumeAction):
    name = "media.volume_mute"
    title = "静音"
    order = 80
    _kind = "mute"


@register_action
class MediaVolumeUnmuteAction(_VolumeAction):
    name = "media.volume_unmute"
    title = "取消静音"
    order = 90
    _kind = "unmute"


@register_action
class MediaVolumeMuteToggleAction(_VolumeAction):
    name = "media.volume_mute_toggle"
    title = "静音切换"
    order = 100
    _kind = "toggle"


# ─────────────────────────── macOS 系统控制 ───────────────────────────


class _MacBrightnessAction(Action):
    """macOS 原生屏幕亮度调节动作基类。"""

    group = "macOS 系统"
    platforms = ("darwin",)
    description = (
        "通过 macOS 原生亮度通道调节屏幕亮度并触发系统 OSD "
        "(需开启辅助功能权限；第三方外接屏可配合 MonitorControl / BetterDisplay)。"
    )
    schema: dict[str, Any] = {}
    _direction = ""

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        def _do_brightness(host: HostSystem) -> ActionResult:
            host.adjust_brightness(self._direction)
            logger.info("%s", self.name)
            return ActionResult(message=self.name)

        return _run_trusted_host_op(ctx, _do_brightness)


@register_action
class MacBrightnessDownAction(_MacBrightnessAction):
    name = "macos.brightness_down"
    title = "屏幕亮度−"
    order = 0
    _direction = "down"


@register_action
class MacBrightnessUpAction(_MacBrightnessAction):
    name = "macos.brightness_up"
    title = "屏幕亮度+"
    order = 10
    _direction = "up"


@register_action
class MacMissionControlAction(Action):
    """macOS 调度中心 (Mission Control) 触发动作。"""

    name = "macos.mission_control"
    title = "调度中心"
    description = "打开或退出 macOS 调度中心 (Mission Control)。"
    group = "macOS 系统"
    order = 20
    platforms = ("darwin",)
    schema: dict[str, Any] = {}

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        try:
            ctx.engine.host_system.trigger_mission_control()
        except (PermissionError, ValueError, RuntimeError, NotImplementedError, OSError) as exc:
            return ActionResult(False, str(exc))
        logger.info("%s", self.name)
        return ActionResult(message=self.name)


@register_action
class MacSpotlightAction(Action):
    """macOS 聚焦搜索 (Spotlight) 触发动作。"""

    name = "macos.spotlight"
    title = "聚焦搜索"
    description = (
        "打开或关闭 macOS 聚焦搜索 (Spotlight，优先读取系统快捷键配置，"
        "未自定义时默认 Cmd+Space；需开启辅助功能权限)。"
    )
    group = "macOS 系统"
    order = 30
    platforms = ("darwin",)
    schema: dict[str, Any] = {}

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        def _do_spotlight(host: HostSystem) -> ActionResult:
            host.trigger_spotlight()
            logger.info("%s", self.name)
            return ActionResult(message=self.name)

        return _run_trusted_host_op(ctx, _do_spotlight)


@register_action
class MacDictationAction(Action):
    """macOS 系统语音听写开关动作。"""

    name = "macos.dictation"
    title = "语音听写"
    description = (
        "开关 macOS 语音听写 (自动读取「系统设置 → 键盘 → 听写」快捷键，"
        "未自定义时默认双击 Fn；需开启辅助功能权限)。"
    )
    group = "macOS 系统"
    order = 40
    platforms = ("darwin",)
    schema: dict[str, Any] = {}

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        def _do_dictation(host: HostSystem) -> ActionResult:
            run_trigger = getattr(ctx.engine, "run_dictation_trigger", None)
            if callable(run_trigger):
                run_trigger(host.trigger_dictation)
                logger.info("%s", self.name)
                return ActionResult(message=self.name)
            was_mic_active = bool(host.is_microphone_active())
            host.trigger_dictation()
            logger.info("%s", self.name)
            on_dictation = getattr(ctx.engine, "notify_dictation_triggered", None)
            if callable(on_dictation):
                on_dictation(was_mic_active=was_mic_active)
            return ActionResult(message=self.name)

        return _run_trusted_host_op(ctx, _do_dictation)


@register_action
class MacDoNotDisturbAction(Action):
    """macOS 勿扰/专注模式切换动作。"""

    name = "macos.do_not_disturb"
    title = "勿扰模式"
    description = (
        "切换 macOS 勿扰/专注模式 (优先触发系统快捷键条目 175，"
        "未启用时回退运行指定快捷指令)。"
    )
    group = "macOS 系统"
    order = 50
    platforms = ("darwin",)
    schema = {
        "shortcut_name": {
            "type": "string",
            "title": "快捷指令名称 (留空=仅用系统快捷键)",
            "optional": True,
            "default": DEFAULT_DND_SHORTCUT_NAME,
            "placeholder": DEFAULT_DND_SHORTCUT_NAME,
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw_name = (
            params["shortcut_name"]
            if "shortcut_name" in params
            else DEFAULT_DND_SHORTCUT_NAME
        )
        try:
            clean_name = validate_shortcut_name(raw_name)
            ctx.engine.host_system.toggle_do_not_disturb(clean_name)
        except (PermissionError, ValueError, RuntimeError, NotImplementedError, OSError) as exc:
            return ActionResult(False, str(exc))
        logger.info("%s (shortcut=%s)", self.name, clean_name or "system-hotkey-only")
        msg = self.name if not clean_name else f"{self.name} ({clean_name})"
        return ActionResult(message=msg)


# ─────────────────────────── 打开应用 ───────────────────────────


@register_action
class LaunchAppAction(Action):
    name = "launch_app"
    title = "打开应用"
    description = "一键启动桌面应用"
    group = "应用与命令"
    schema = {
        "app": {
            "type": "string",
            "title": "应用名",
            "placeholder": "例如 Music / Safari / Chrome",
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        app = params.get("app", "")
        if not isinstance(app, str) or not app.strip():
            return ActionResult(False, "缺少 app 参数")
        clean_app = app.strip()
        try:
            ctx.engine.host_system.launch_app(clean_app)
        except (ValueError, RuntimeError, NotImplementedError, OSError) as exc:
            return ActionResult(False, str(exc))
        logger.info("launch_app %s", clean_app)
        return ActionResult(message=clean_app)


# ─────────────────────────── 运行脚本 ───────────────────────────


@register_action
class RunScriptAction(Action):
    name = "run_script"
    title = "运行脚本/命令"
    description = "执行 shell 命令 (高阶玩法)"
    group = "应用与命令"
    schema = {
        "cmd": {"type": "string", "title": "命令"},
        "timeout_s": {"type": "integer", "title": "超时(秒)", "optional": True},
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        cmd = params.get("cmd", "")
        timeout = float(params.get("timeout_s", 10))
        if not cmd:
            return ActionResult(False, "缺少 cmd 参数")
        try:
            subprocess.run(
                shlex.split(cmd, posix=(os.name != "nt")) if _looks_shell(cmd) else [cmd],
                check=False,
                timeout=timeout,
            )
        except (subprocess.SubprocessError, OSError) as exc:
            return ActionResult(False, str(exc))
        return ActionResult(message=cmd)


def _looks_shell(cmd: str) -> bool:
    # 含空格或特殊字符时按 shell 拆分, 否则视为单条可执行文件
    return " " in cmd or any(ch in cmd for ch in "|;&$`()<>")


# ─────────────────────────── 灯光 ───────────────────────────


@register_action
class SetLedAction(Action):
    name = "set_led"
    title = "设置灯色"
    description = "把背光设为指定颜色 (常驻)"
    group = "灯光"
    schema = {"color": {"type": "color", "title": "颜色", "default": "#FF00FF"}}

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        try:
            rgb = parse_hex_color(params.get("color", "#FF00FF"))
        except ValueError as exc:
            return ActionResult(False, str(exc))
        set_manual = getattr(ctx.engine, "set_manual_led", None)
        if callable(set_manual):
            set_manual(rgb)
        else:
            ctx.engine.led.set_status(rgb)
        return ActionResult(message=params.get("color"))


@register_action
class FlashLedAction(Action):
    name = "flash_led"
    title = "闪一下灯"
    description = "短暂显示颜色后恢复状态色"
    group = "灯光"
    schema = {
        "color": {"type": "color", "title": "颜色", "default": "#00BFFF"},
        "duration_ms": {"type": "integer", "title": "时长(ms)", "default": 600},
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        try:
            rgb = parse_hex_color(params.get("color", "#00BFFF"))
        except ValueError as exc:
            return ActionResult(False, str(exc))
        ctx.engine.led.flash(rgb, int(params.get("duration_ms", 600)))
        return ActionResult(message="flash")


def _wait_interruptible(ctx: ActionContext, seconds: float) -> bool:
    """优先调用引擎白名单的可中断等待；若桩对象未实现则退回 time.sleep。"""
    wait_fn = getattr(ctx.engine, "wait_interruptible", None)
    if callable(wait_fn):
        return bool(wait_fn(seconds))
    time.sleep(seconds)
    return False


def _run_trusted_host_op(
    ctx: ActionContext,
    op: Callable[[HostSystem], ActionResult],
) -> ActionResult:
    """校验系统输入权限后执行宿主输入操作，并将已知异常转为失败 ActionResult。"""
    host = ctx.engine.host_system
    perm = host.input_permission_status()
    if perm.required and not perm.granted:
        return ActionResult(
            False,
            perm.guidance or "未获得系统输入模拟权限，请在系统安全/权限设置中授权后重试。",
        )
    try:
        return op(host)
    except (PermissionError, ValueError, RuntimeError, NotImplementedError, OSError) as exc:
        return ActionResult(False, str(exc))


# ─────────────────────────── 延时等待 ───────────────────────────


@register_action
class DelayAction(Action):
    name = "delay"
    title = "延时等待"
    description = "在动作步骤间等待指定毫秒数 (10–10000ms)"
    group = "层与流程"
    schema = {
        "ms": {
            "type": "integer",
            "title": "延时 (ms)",
            "default": 100,
            "min": 10,
            "max": 10000,
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw_ms = params.get("ms", 100) if "ms" in params else 100
        if isinstance(raw_ms, bool) or not isinstance(raw_ms, int):
            return ActionResult(False, "ms 必须是 10..10000 之间的整数")
        if not 10 <= raw_ms <= 10000:
            return ActionResult(False, "ms 必须在 10..10000 之间")
        if _wait_interruptible(ctx, raw_ms / 1000.0):
            return ActionResult(False, "已取消延时")
        return ActionResult(message=f"{raw_ms}ms")


# ─────────────────────────── 键盘快捷键 ───────────────────────────


@register_action
class KeyboardHotkeyAction(Action):
    name = "keyboard.hotkey"
    title = "键盘快捷键"
    description = "向当前焦点应用发送单键或修饰键组合 (支持 mod 跨平台主修饰键；需系统输入权限)"
    group = "输入与快捷"
    schema = {
        "keys": {
            "type": "string",
            "title": "快捷键",
            "format": "hotkey",
            "placeholder": "例如 mod+c / cmd+shift+4",
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw = params.get("keys", "")
        if not isinstance(raw, str):
            return ActionResult(False, "快捷键参数必须是字符串")
        try:
            mods, key = normalize_hotkey(raw)
        except ValueError as exc:
            return ActionResult(False, str(exc))

        canonical = format_hotkey(mods, key)

        def _send(host: HostSystem) -> ActionResult:
            host.send_hotkey(canonical)
            logger.info("keyboard.hotkey %s", canonical)
            return ActionResult(message=canonical)

        return _run_trusted_host_op(ctx, _send)


# ─────────────────────────── 打开网页 ───────────────────────────


@register_action
class OpenUrlAction(Action):
    name = "open_url"
    title = "打开网页"
    description = "使用系统默认或指定浏览器打开 http:// / https:// 网址"
    group = "应用与命令"
    schema = {
        "url": {
            "type": "string",
            "title": "网址",
            "format": "url",
            "placeholder": "https://example.com",
        },
        "browser": {
            "type": "string",
            "title": "浏览器 (留空=默认)",
            "optional": True,
            "placeholder": "例如 Safari / Google Chrome / Arc",
        },
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw_url = params.get("url", "")
        if not isinstance(raw_url, str):
            return ActionResult(False, "网址参数必须是字符串")
        try:
            clean_url = validate_http_url(raw_url)
        except ValueError as exc:
            return ActionResult(False, str(exc))

        browser = params.get("browser")
        if browser is not None and not isinstance(browser, str):
            return ActionResult(False, "浏览器参数必须是字符串")
        clean_browser = clean_optional_str(browser)

        try:
            ctx.engine.host_system.open_url(clean_url, browser=clean_browser)
        except (ValueError, RuntimeError, NotImplementedError, OSError) as exc:
            return ActionResult(False, str(exc))

        logger.info("open_url %s (browser=%s)", clean_url, clean_browser or "default")
        msg = clean_url if not clean_browser else f"{clean_url} ({clean_browser})"
        return ActionResult(message=msg)


# ─────────────────────────── 一键文本 ───────────────────────────


@register_action
class TypeTextAction(Action):
    name = "type_text"
    title = "输入文本"
    description = "默认经剪贴板粘贴输出中文/Emoji/多行并恢复原剪贴板，或选 type 逐字键入 (需系统输入权限)"
    group = "输入与快捷"
    schema = {
        "text": {
            "type": "string",
            "title": "文本内容",
            "placeholder": "例如 你好世界 / 常用文本片段",
        },
        "mode": {
            "type": "string",
            "title": "输入模式",
            "enum": ["paste", "type"],
            "default": "paste",
        },
    }
    DEFAULT_PASTE_DELAY_S = 0.08

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        text = params.get("text", "")
        if not isinstance(text, str) or not text.strip():
            return ActionResult(False, "文本内容不能为空")

        mode = params.get("mode", "paste")
        if mode is None:
            mode = "paste"
        if not isinstance(mode, str) or mode not in ("paste", "type"):
            return ActionResult(False, f"非法输入模式: {mode!r} (应为 paste 或 type)")

        if mode == "type":
            def _do_type(host: HostSystem) -> ActionResult:
                host.type_text(text)
                logger.info("type_text mode=type len=%d", len(text))
                return ActionResult(message=f"type ({len(text)} chars)")

            return _run_trusted_host_op(ctx, _do_type)

        def _do_paste(host: HostSystem) -> ActionResult:
            prev_clipboard = host.get_clipboard_text()
            try:
                host.set_clipboard_text(text)
                host.send_hotkey("mod+v")
                if self.DEFAULT_PASTE_DELAY_S > 0:
                    _wait_interruptible(ctx, self.DEFAULT_PASTE_DELAY_S)
            finally:
                if prev_clipboard is not None:
                    try:
                        host.set_clipboard_text(prev_clipboard)
                    except Exception:
                        logger.debug("恢复原剪贴板失败", exc_info=True)

            logger.info("type_text mode=paste len=%d", len(text))
            return ActionResult(message=f"paste ({len(text)} chars)")

        return _run_trusted_host_op(ctx, _do_paste)


# ─────────────────────────── 鼠标点击与滚轮 ───────────────────────────


@register_action
class MouseClickAction(Action):
    name = "mouse.click"
    title = "鼠标点击"
    description = "模拟鼠标左/右/中键单击或双击 (需开启系统输入权限)"
    group = "输入与快捷"
    schema = {
        "button": {
            "type": "string",
            "title": "按键",
            "enum": ["left", "right", "middle"],
            "default": "left",
        },
        "clicks": {
            "type": "integer",
            "title": "点击次数",
            "default": 1,
            "min": 1,
            "max": 2,
        },
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw_button = params["button"] if "button" in params else "left"
        raw_clicks = params["clicks"] if "clicks" in params else 1
        try:
            button, clicks = validate_mouse_click(raw_button, raw_clicks)
        except ValueError as exc:
            return ActionResult(False, str(exc))

        def _click(host: HostSystem) -> ActionResult:
            host.mouse_click(button, clicks)
            logger.info("mouse.click %s x%d", button, clicks)
            return ActionResult(message=f"{button} x{clicks}")

        return _run_trusted_host_op(ctx, _click)


@register_action
class MouseScrollAction(Action):
    name = "mouse.scroll"
    title = "鼠标滚轮"
    description = "按指定方向与步数模拟鼠标滚轮滚动 (需开启系统输入权限)"
    group = "输入与快捷"
    schema = {
        "direction": {
            "type": "string",
            "title": "滚动方向",
            "enum": ["up", "down", "left", "right"],
            "default": "down",
        },
        "amount": {
            "type": "integer",
            "title": "滚动步数",
            "default": 3,
            "min": 1,
            "max": 50,
        },
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        raw_dir = params["direction"] if "direction" in params else "down"
        raw_amount = params["amount"] if "amount" in params else 3
        try:
            direction, amount = validate_mouse_scroll(raw_dir, raw_amount)
        except ValueError as exc:
            return ActionResult(False, str(exc))

        def _scroll(host: HostSystem) -> ActionResult:
            host.mouse_scroll(direction, amount)
            logger.info("mouse.scroll %s %d", direction, amount)
            return ActionResult(message=f"{direction} {amount}")

        return _run_trusted_host_op(ctx, _scroll)


# ─────────────────────────── 层切换 ───────────────────────────


@register_action
class LayerCycleAction(Action):
    name = "layer.cycle"
    title = "循环切换层"
    description = "在 Fn0–Fn4 间循环切换活动层并显示机身 Layer Gauge"
    group = "层与流程"
    schema = {
        "direction": {
            "type": "string",
            "title": "切换方向",
            "enum": ["next", "prev"],
            "default": "next",
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        direction = params.get("direction", "next")
        if direction is None:
            direction = "next"
        if not isinstance(direction, str) or direction not in ("next", "prev"):
            return ActionResult(False, f"非法切换方向: {direction!r} (应为 next 或 prev)")
        chord_key = ctx.event.state.get("chord_key")
        chord_gen = ctx.event.state.get("chord_gen")
        hold = bool(chord_key)
        next_fn = ctx.engine.cycle_layer(
            direction,
            hold_gauge=hold,
            chord_key=chord_key if isinstance(chord_key, str) else None,
            chord_gen=chord_gen if isinstance(chord_gen, int) else None,
        )
        return ActionResult(message=f"fn{next_fn}")
