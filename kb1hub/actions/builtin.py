"""内置动作组: 媒体控制 / 打开应用 / 运行脚本 / 灯光。

执行层永远只做一件事 (单一职责), 组合由 config/keymap.yaml 的 on_press
列表完成——未来 UI 就是在编辑这个列表。
"""

from __future__ import annotations

import logging
import shlex
import subprocess
import time
from typing import Callable

from ..device.lights import parse_hex_color
from ..host_system import (
    ACCESSIBILITY_ERROR_MSG,
    HostSystem,
    clean_optional_str,
    format_hotkey,
    normalize_hotkey,
    validate_http_url,
    validate_mouse_click,
    validate_mouse_scroll,
)
from .base import Action, ActionContext, ActionResult
from .registry import register_action

logger = logging.getLogger(__name__)

# ─────────────────────────── 媒体控制 ───────────────────────────

@register_action
class MediaControlAction(Action):
    name = "media.control"
    title = "媒体控制"
    description = "控制默认播放器 (播放/暂停/上下曲/停止/音量)"
    schema = {
        "cmd": {
            "type": "string",
            "title": "命令",
            "enum": [
                "play",
                "pause",
                "play_pause",
                "next",
                "previous",
                "stop",
                "volume.up",
                "volume.down",
                "volume.mute",
            ],
        },
        "app": {"type": "string", "title": "目标应用 (留空=默认)", "optional": True},
    }

    _MAP = {
        "play": "play",
        "pause": "pause",
        "play_pause": "playpause",
        "next": "next track",
        "previous": "previous track",
        "stop": "stop",
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        cmd = params.get("cmd", "play_pause")
        if cmd in ("volume.up", "volume.down", "volume.mute"):
            return self._volume(cmd)
        app = params.get("app")
        target = app or (ctx.engine.settings.media.apps or ["Music"])[0]
        script = f'tell application "{target}" to {self._MAP.get(cmd, cmd)}'
        ok, detail = _run_osascript(script)
        if not ok:
            return ActionResult(False, detail)
        logger.info("media.control %s -> %s", cmd, target)
        return ActionResult(message=f"{cmd} → {target}")

    @staticmethod
    def _volume(cmd: str) -> ActionResult:
        if cmd == "volume.up":
            script = (
                "set v to (output volume of (get volume settings)) + 10\n"
                "if v > 100 then set v to 100\n"
                "set volume output volume v"
            )
        elif cmd == "volume.down":
            script = (
                "set v to (output volume of (get volume settings)) - 10\n"
                "if v < 0 then set v to 0\n"
                "set volume output volume v"
            )
        else:
            script = "set volume output muted (not (output muted of (get volume settings)))"
        ok, detail = _run_osascript(script)
        if not ok:
            return ActionResult(False, detail)
        logger.info("media.control %s", cmd)
        return ActionResult(message=cmd)


# ─────────────────────────── 打开应用 ───────────────────────────


@register_action
class LaunchAppAction(Action):
    name = "launch_app"
    title = "打开应用"
    description = "一键启动 App (经 `open -a`)"
    schema = {
        "app": {
            "type": "string",
            "title": "应用名",
            "placeholder": "例如 Music / Safari",
        }
    }

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        app = params.get("app", "")
        if not app:
            return ActionResult(False, "缺少 app 参数")
        subprocess.run(["open", "-a", app], check=False)
        logger.info("launch_app %s", app)
        return ActionResult(message=app)


# ─────────────────────────── 运行脚本 ───────────────────────────


@register_action
class RunScriptAction(Action):
    name = "run_script"
    title = "运行脚本/命令"
    description = "执行 shell 命令 (高阶玩法)"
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
                shlex.split(cmd) if _looks_shell(cmd) else [cmd],
                check=False, timeout=timeout,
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
    schema = {"color": {"type": "color", "title": "颜色", "default": "#FF00FF"}}

    def run(self, ctx: ActionContext, params: dict) -> ActionResult:
        try:
            rgb = parse_hex_color(params.get("color", "#FF00FF"))
        except ValueError as exc:
            return ActionResult(False, str(exc))
        ctx.engine.led.set_status(rgb)
        return ActionResult(message=params.get("color"))


@register_action
class FlashLedAction(Action):
    name = "flash_led"
    title = "闪一下灯"
    description = "短暂显示颜色后恢复状态色"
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
    """校验辅助功能授权后执行宿主输入操作，并将已知异常转为失败 ActionResult。"""
    host = ctx.engine.host_system
    if not host.is_accessibility_trusted():
        return ActionResult(False, ACCESSIBILITY_ERROR_MSG)
    try:
        return op(host)
    except (PermissionError, ValueError, RuntimeError, OSError) as exc:
        return ActionResult(False, str(exc))


# ─────────────────────────── 延时等待 ───────────────────────────


@register_action
class DelayAction(Action):
    name = "delay"
    title = "延时等待"
    description = "在动作步骤间等待指定毫秒数 (10–10000ms)"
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
    description = "向当前焦点应用发送单键或修饰键组合 (需开启 macOS 辅助功能权限)"
    schema = {
        "keys": {
            "type": "string",
            "title": "快捷键",
            "format": "hotkey",
            "placeholder": "例如 cmd+shift+4",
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
        except (ValueError, RuntimeError, OSError) as exc:
            return ActionResult(False, str(exc))

        logger.info("open_url %s (browser=%s)", clean_url, clean_browser or "default")
        msg = clean_url if not clean_browser else f"{clean_url} ({clean_browser})"
        return ActionResult(message=msg)


# ─────────────────────────── 一键文本 ───────────────────────────


@register_action
class TypeTextAction(Action):
    name = "type_text"
    title = "输入文本"
    description = "默认经剪贴板粘贴输出中文/Emoji/多行并恢复原剪贴板，或选 type 逐字键入 (需辅助功能权限)"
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
                host.send_hotkey("cmd+v")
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
    description = "模拟鼠标左/右/中键单击或双击 (需开启 macOS 辅助功能权限)"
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
    description = "按指定方向与步数模拟鼠标滚轮滚动 (需开启 macOS 辅助功能权限)"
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


def _run_osascript(script: str) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=6,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("osascript 失败: %s", exc)
        return False, str(exc)
    rc = getattr(proc, "returncode", 0)
    if isinstance(rc, int) and rc != 0:
        raw_err = getattr(proc, "stderr", "")
        err = raw_err.strip() if isinstance(raw_err, str) and raw_err.strip() else f"osascript exited with code {rc}"
        logger.warning("osascript 错误 (code=%d): %s", rc, err)
        return False, err
    raw_out = getattr(proc, "stdout", "")
    return True, raw_out.strip() if isinstance(raw_out, str) else ""
