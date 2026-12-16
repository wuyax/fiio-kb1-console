"""macOS 宿主系统边界适配器: 辅助功能权限检测与核心输入合成。

提供单一操作系统边界 `HostSystem` 协议:
  - `MacHostSystem`: 通过 `ctypes` 调用 macOS `ApplicationServices` (AXIsProcessTrusted / CGEvent)
  - `FakeHostSystem`: 用于测试的内存桩适配器
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

ACCESSIBILITY_ERROR_MSG = (
    "未获得 macOS「辅助功能」权限，无法模拟键盘/鼠标输入。"
    "请前往：系统设置 → 隐私与安全性 → 辅助功能，勾选运行 kb1hub 的终端或应用后重试。"
)

_MODIFIER_ORDER: tuple[str, ...] = ("cmd", "ctrl", "alt", "shift")

_MODIFIER_ALIASES: dict[str, str] = {
    "cmd": "cmd",
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "win": "cmd",
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "alt",
    "option": "alt",
    "opt": "alt",
    "shift": "shift",
}

_KEY_ALIASES: dict[str, str] = {
    "return": "enter",
    "enter": "enter",
    "esc": "escape",
    "escape": "escape",
    "bs": "backspace",
    "backspace": "backspace",
    "del": "delete",
    "delete": "delete",
    "forwarddelete": "delete",
    "space": "space",
    "spacebar": "space",
    "tab": "tab",
    "up": "up",
    "arrowup": "up",
    "down": "down",
    "arrowdown": "down",
    "left": "left",
    "arrowleft": "left",
    "right": "right",
    "arrowright": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pgup": "pageup",
    "pagedown": "pagedown",
    "pgdn": "pagedown",
    "pgdown": "pagedown",
    "minus": "-",
    "equal": "=",
    "plus": "=",
    "leftbracket": "[",
    "bracketleft": "[",
    "rightbracket": "]",
    "bracketright": "]",
    "semicolon": ";",
    "quote": "'",
    "backslash": "\\",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "grave": "`",
    "backtick": "`",
}

# macOS HIToolbox/Events.h US ANSI 虚拟键码
_MAC_KEYCODES: dict[str, int] = {
    "a": 0x00,
    "s": 0x01,
    "d": 0x02,
    "f": 0x03,
    "h": 0x04,
    "g": 0x05,
    "z": 0x06,
    "x": 0x07,
    "c": 0x08,
    "v": 0x09,
    "b": 0x0B,
    "q": 0x0C,
    "w": 0x0D,
    "e": 0x0E,
    "r": 0x0F,
    "y": 0x10,
    "t": 0x11,
    "1": 0x12,
    "2": 0x13,
    "3": 0x14,
    "4": 0x15,
    "6": 0x16,
    "5": 0x17,
    "=": 0x18,
    "9": 0x19,
    "7": 0x1A,
    "-": 0x1B,
    "8": 0x1C,
    "0": 0x1D,
    "]": 0x1E,
    "o": 0x1F,
    "u": 0x20,
    "[": 0x21,
    "i": 0x22,
    "p": 0x23,
    "enter": 0x24,
    "l": 0x25,
    "j": 0x26,
    "'": 0x27,
    "k": 0x28,
    ";": 0x29,
    "\\": 0x2A,
    ",": 0x2B,
    "/": 0x2C,
    "n": 0x2D,
    "m": 0x2E,
    ".": 0x2F,
    "tab": 0x30,
    "space": 0x31,
    "`": 0x32,
    "backspace": 0x33,
    "escape": 0x35,
    "f17": 0x40,
    "f18": 0x4F,
    "f19": 0x50,
    "f20": 0x5A,
    "f5": 0x60,
    "f6": 0x61,
    "f7": 0x62,
    "f3": 0x63,
    "f8": 0x64,
    "f9": 0x65,
    "f11": 0x67,
    "f13": 0x69,
    "f16": 0x6A,
    "f14": 0x6B,
    "f10": 0x6D,
    "f12": 0x6F,
    "f15": 0x71,
    "home": 0x73,
    "pageup": 0x74,
    "delete": 0x75,
    "f4": 0x76,
    "end": 0x77,
    "f2": 0x78,
    "pagedown": 0x79,
    "f1": 0x7A,
    "left": 0x7B,
    "right": 0x7C,
    "down": 0x7D,
    "up": 0x7E,
}

_MODIFIER_FLAGS: dict[str, int] = {
    "shift": 0x00020000,  # kCGEventFlagMaskShift
    "ctrl": 0x00040000,   # kCGEventFlagMaskControl
    "alt": 0x00080000,    # kCGEventFlagMaskAlternate
    "cmd": 0x00100000,    # kCGEventFlagMaskCommand
}

_CG_HID_EVENT_TAP = 0


def normalize_hotkey(raw: str) -> tuple[list[str], str]:
    """解析并规范化快捷键字符串, 返回 `(modifiers, key)`。

    modifiers 按固定顺序 `cmd`, `ctrl`, `alt`, `shift` 去重排列。
    遇到空串、缺少主键、多主键或未知键名时抛出 `ValueError`。
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("快捷键不能为空")

    parts = [p.strip().lower() for p in raw.split("+")]
    if any(not p for p in parts):
        raise ValueError(f"快捷键格式无效: {raw!r}")

    mods_set: set[str] = set()
    main_key: str | None = None

    for token in parts:
        mod = _MODIFIER_ALIASES.get(token)
        if mod is not None:
            mods_set.add(mod)
            continue
        canonical_key = _KEY_ALIASES.get(token, token)
        if canonical_key not in _MAC_KEYCODES:
            raise ValueError(f"不支持的键名: {token!r}")
        if main_key is not None:
            raise ValueError(f"快捷键只能包含一个非修饰键: {raw!r}")
        main_key = canonical_key

    if main_key is None:
        raise ValueError(f"快捷键缺少主键 (不能只有修饰键): {raw!r}")

    ordered_mods = [m for m in _MODIFIER_ORDER if m in mods_set]
    return ordered_mods, main_key


def format_hotkey(modifiers: list[str], key: str) -> str:
    """将规范化后的修饰键列表与主键格式化为 `cmd+shift+4` 形式。"""
    return "+".join([*modifiers, key])


def validate_http_url(url: str) -> str:
    """校验并规范化 URL，严格仅允许 `http://` 与 `https://` 协议且 host 非空。"""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("网址不能为空")
    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("网址不能包含空白字符")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("仅允许 http:// 或 https:// 协议的网址")
    return cleaned


@runtime_checkable
class HostSystem(Protocol):
    """宿主系统操作边界协议。"""

    def is_accessibility_trusted(self) -> bool:
        """检查当前进程是否已获得 macOS 辅助功能授权。"""

    def send_hotkey(self, keys: str) -> None:
        """向当前焦点应用合成一次快捷键按下与抬起事件。"""

    def open_url(self, url: str, browser: str | None = None) -> None:
        """使用默认或指定浏览器打开合法的 http/https 网址。"""

    def get_clipboard_text(self) -> str | None:
        """读取当前系统剪贴板文本；若不可用则返回 None。"""

    def set_clipboard_text(self, text: str) -> None:
        """写入系统剪贴板文本。"""

    def type_text(self, text: str) -> None:
        """不经剪贴板直接逐字合成文本输入事件。"""


class FakeHostSystem:
    """用于测试的内存宿主系统桩。"""

    def __init__(
        self,
        *,
        accessibility_trusted: bool = True,
        clipboard_text: str | None = "",
    ) -> None:
        self.accessibility_trusted = accessibility_trusted
        self.hotkeys: list[str] = []
        self.opened_urls: list[tuple[str, str | None]] = []
        self.clipboard_text: str | None = clipboard_text
        self.clipboard_history: list[str] = []
        self.typed_texts: list[str] = []
        self.ops: list[tuple[str, Any]] = []

    def is_accessibility_trusted(self) -> bool:
        return bool(self.accessibility_trusted)

    def send_hotkey(self, keys: str) -> None:
        mods, key = normalize_hotkey(keys)
        if not self.is_accessibility_trusted():
            raise PermissionError(ACCESSIBILITY_ERROR_MSG)
        canonical = format_hotkey(mods, key)
        self.hotkeys.append(canonical)
        self.ops.append(("send_hotkey", canonical))

    def open_url(self, url: str, browser: str | None = None) -> None:
        clean_url = validate_http_url(url)
        clean_browser = browser.strip() if isinstance(browser, str) and browser.strip() else None
        self.opened_urls.append((clean_url, clean_browser))
        self.ops.append(("open_url", (clean_url, clean_browser)))

    def get_clipboard_text(self) -> str | None:
        self.ops.append(("get_clipboard", self.clipboard_text))
        return self.clipboard_text

    def set_clipboard_text(self, text: str) -> None:
        if not isinstance(text, str):
            raise ValueError("剪贴板内容必须是字符串")
        self.clipboard_text = text
        self.clipboard_history.append(text)
        self.ops.append(("set_clipboard", text))

    def type_text(self, text: str) -> None:
        if not isinstance(text, str) or not text:
            raise ValueError("输入文本不能为空")
        if not self.is_accessibility_trusted():
            raise PermissionError(ACCESSIBILITY_ERROR_MSG)
        self.typed_texts.append(text)
        self.ops.append(("type_text", text))


class MacHostSystem:
    """基于 macOS ApplicationServices / CoreGraphics 的宿主系统适配器。"""

    def __init__(self) -> None:
        self._app_services: ctypes.CDLL | None = None
        self._core_foundation: ctypes.CDLL | None = None

    def _load_frameworks(self) -> tuple[ctypes.CDLL, ctypes.CDLL]:
        if self._app_services is None:
            app_svc = ctypes.CDLL(
                "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
            )
            app_svc.AXIsProcessTrusted.restype = ctypes.c_bool
            app_svc.AXIsProcessTrusted.argtypes = []

            app_svc.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
            app_svc.CGEventCreateKeyboardEvent.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint16,
                ctypes.c_bool,
            ]

            app_svc.CGEventSetFlags.restype = None
            app_svc.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

            app_svc.CGEventKeyboardSetUnicodeString.restype = None
            app_svc.CGEventKeyboardSetUnicodeString.argtypes = [
                ctypes.c_void_p,
                ctypes.c_ulong,
                ctypes.POINTER(ctypes.c_uint16),
            ]

            app_svc.CGEventPost.restype = None
            app_svc.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]

            self._app_services = app_svc

        if self._core_foundation is None:
            cf = ctypes.CDLL(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
            cf.CFRelease.restype = None
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            self._core_foundation = cf

        return self._app_services, self._core_foundation

    def is_accessibility_trusted(self) -> bool:
        try:
            app_svc, _cf = self._load_frameworks()
            return bool(app_svc.AXIsProcessTrusted())
        except OSError:
            logger.debug("加载 ApplicationServices 失败", exc_info=True)
            return False

    def send_hotkey(self, keys: str) -> None:
        mods, key = normalize_hotkey(keys)
        if not self.is_accessibility_trusted():
            raise PermissionError(ACCESSIBILITY_ERROR_MSG)

        app_svc, cf = self._load_frameworks()
        keycode = _MAC_KEYCODES[key]
        flags = 0
        for mod in mods:
            flags |= _MODIFIER_FLAGS[mod]

        for is_down in (True, False):
            ev = app_svc.CGEventCreateKeyboardEvent(None, keycode, is_down)
            if not ev:
                raise RuntimeError("CGEventCreateKeyboardEvent 创建键盘事件失败")
            try:
                app_svc.CGEventSetFlags(ev, flags)
                app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
            finally:
                cf.CFRelease(ev)

    def open_url(self, url: str, browser: str | None = None) -> None:
        clean_url = validate_http_url(url)
        clean_browser = browser.strip() if isinstance(browser, str) and browser.strip() else None
        cmd = ["open", "-a", clean_browser, clean_url] if clean_browser else ["open", clean_url]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=6)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(detail or f"打开网址失败 (exit={proc.returncode})")

    @staticmethod
    def _utf8_env() -> dict[str, str]:
        return {**os.environ, "LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}

    def get_clipboard_text(self) -> str | None:
        try:
            proc = subprocess.run(
                ["pbpaste"],
                capture_output=True,
                env=self._utf8_env(),
                check=False,
                timeout=3,
            )
        except (subprocess.SubprocessError, OSError):
            logger.debug("读取系统剪贴板失败", exc_info=True)
            return None
        if proc.returncode != 0:
            return None
        try:
            return proc.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def set_clipboard_text(self, text: str) -> None:
        if not isinstance(text, str):
            raise ValueError("剪贴板内容必须是字符串")
        proc = subprocess.run(
            ["pbcopy"],
            input=text.encode("utf-8"),
            capture_output=True,
            env=self._utf8_env(),
            check=False,
            timeout=3,
        )
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", "replace").strip() if proc.stderr else ""
            raise RuntimeError(detail or f"写入系统剪贴板失败 (exit={proc.returncode})")

    def type_text(self, text: str) -> None:
        if not isinstance(text, str) or not text:
            raise ValueError("输入文本不能为空")
        if not self.is_accessibility_trusted():
            raise PermissionError(ACCESSIBILITY_ERROR_MSG)

        app_svc, cf = self._load_frameworks()
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        for ch in normalized:
            if ch == "\n":
                self._post_keycode(app_svc, cf, _MAC_KEYCODES["enter"])
                continue
            if ch == "\t":
                self._post_keycode(app_svc, cf, _MAC_KEYCODES["tab"])
                continue
            utf16 = ch.encode("utf-16-le")
            units = (ctypes.c_uint16 * (len(utf16) // 2)).from_buffer_copy(utf16)
            for is_down in (True, False):
                ev = app_svc.CGEventCreateKeyboardEvent(None, 0, is_down)
                if not ev:
                    raise RuntimeError("CGEventCreateKeyboardEvent 创建文本事件失败")
                try:
                    app_svc.CGEventSetFlags(ev, 0)
                    app_svc.CGEventKeyboardSetUnicodeString(ev, len(units), units)
                    app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
                finally:
                    cf.CFRelease(ev)

    @staticmethod
    def _post_keycode(app_svc: ctypes.CDLL, cf: ctypes.CDLL, keycode: int) -> None:
        for is_down in (True, False):
            ev = app_svc.CGEventCreateKeyboardEvent(None, keycode, is_down)
            if not ev:
                raise RuntimeError("CGEventCreateKeyboardEvent 创建按键事件失败")
            try:
                app_svc.CGEventSetFlags(ev, 0)
                app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
            finally:
                cf.CFRelease(ev)
