"""macOS 宿主系统适配器: ApplicationServices / CoreGraphics / CoreAudio / AppleScript。"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import threading
from typing import Any

from .base import ACCESSIBILITY_ERROR_MSG, PermissionStatus, PlatformInfo, hid_permission_hint
from .validators import (
    clean_optional_str,
    resolve_hotkey_for_platform,
    validate_app_name,
    validate_brightness_direction,
    validate_clipboard_text,
    validate_http_url,
    validate_media_verb,
    validate_mouse_click,
    validate_mouse_scroll,
    validate_type_text,
    validate_volume_op,
)

logger = logging.getLogger(__name__)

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
_KCG_MOUSE_EVENT_CLICK_STATE = 1
_KCG_SCROLL_EVENT_UNIT_LINE = 1

_MOUSE_BUTTON_SPECS: dict[str, tuple[int, int, int]] = {
    # button_name: (cg_button, down_event_type, up_event_type)
    "left": (0, 1, 2),
    "right": (1, 3, 4),
    "middle": (2, 25, 26),
}

_SCROLL_DIRECTIONS: dict[str, tuple[int, int]] = {
    # direction: (vertical_sign, horizontal_sign)
    "up": (1, 0),
    "down": (-1, 0),
    "left": (0, 1),
    "right": (0, -1),
}

# macOS NX_SYSDEFINED / NX_SUBTYPE_AUX_CONTROL_BUTTONS
_NX_SYSDEFINED = 14
_NX_SUBTYPE_AUX_CONTROL_BUTTONS = 8
_KCG_EVENT_SUBTYPE_FIELD = 0x53
_KCG_EVENT_DATA1_FIELD = 0x95
_KCG_EVENT_DATA2_FIELD = 0x96
_NX_KEYDOWN_FLAG = 0x0A
_NX_KEYUP_FLAG = 0x0B
_NX_KEYTYPE_SOUND_UP = 0
_NX_KEYTYPE_SOUND_DOWN = 1
_NX_KEYTYPE_BRIGHTNESS_UP = 2
_NX_KEYTYPE_BRIGHTNESS_DOWN = 3
_NX_KEYTYPE_MUTE = 7

# CoreAudio 属性常量 (用于只读查询当前静音状态)
_K_AUDIO_OBJECT_SYSTEM_OBJECT = 1
_K_AUDIO_HARDWARE_PROP_DEFAULT_OUTPUT_DEVICE = 0x644F7574  # 'dOut'
_K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL = 0x676C6F62  # 'glob'
_K_AUDIO_OBJECT_PROP_SCOPE_OUTPUT = 0x6F757470  # 'outp'
_K_AUDIO_DEVICE_PROP_MUTE = 0x6D757465  # 'mute'

_PLAYBACK_APPLESCRIPT_VERBS: dict[str, str] = {
    "play": "play",
    "pause": "pause",
    "play_pause": "playpause",
    "previous": "previous track",
    "next": "next track",
    "stop": "stop",
}

_PLAYER_STATE_SCRIPT = (
    'if application "{app}" is running then '
    'tell application "{app}" to get player state'
)
_STOP_STATES = {"stopped", "not playing"}


class _CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


class _AudioObjectPropertyAddress(ctypes.Structure):
    _fields_ = [
        ("mSelector", ctypes.c_uint32),
        ("mScope", ctypes.c_uint32),
        ("mElement", ctypes.c_uint32),
    ]


class MacHostSystem:
    """基于 macOS ApplicationServices / CoreGraphics 的宿主系统适配器。"""

    def __init__(self) -> None:
        self._fw_lock = threading.Lock()
        self._app_services: ctypes.CDLL | None = None
        self._core_foundation: ctypes.CDLL | None = None
        self._coreaudio: ctypes.CDLL | None = None

    def platform_info(self) -> PlatformInfo:
        return PlatformInfo(
            platform="darwin",
            display_name="macOS",
            hid_permission_hint=hid_permission_hint("darwin"),
        )

    def input_permission_status(self) -> PermissionStatus:
        return PermissionStatus(
            required=True,
            granted=self.is_accessibility_trusted(),
            guidance=ACCESSIBILITY_ERROR_MSG,
        )

    def _load_frameworks(self) -> tuple[ctypes.CDLL, ctypes.CDLL]:
        with self._fw_lock:
            if self._app_services is None:
                app_svc = ctypes.CDLL(
                    "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices"
                )
                app_svc.AXIsProcessTrusted.restype = ctypes.c_bool
                app_svc.AXIsProcessTrusted.argtypes = []

                app_svc.CGEventCreate.restype = ctypes.c_void_p
                app_svc.CGEventCreate.argtypes = [ctypes.c_void_p]

                app_svc.CGEventGetType.restype = ctypes.c_uint32
                app_svc.CGEventGetType.argtypes = [ctypes.c_void_p]

                app_svc.CGEventSetType.restype = None
                app_svc.CGEventSetType.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

                app_svc.CGEventGetLocation.restype = _CGPoint
                app_svc.CGEventGetLocation.argtypes = [ctypes.c_void_p]

                app_svc.CGEventSetLocation.restype = None
                app_svc.CGEventSetLocation.argtypes = [ctypes.c_void_p, _CGPoint]

                app_svc.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
                app_svc.CGEventCreateKeyboardEvent.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint16,
                    ctypes.c_bool,
                ]

                app_svc.CGEventCreateMouseEvent.restype = ctypes.c_void_p
                app_svc.CGEventCreateMouseEvent.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    _CGPoint,
                    ctypes.c_uint32,
                ]

                app_svc.CGEventCreateScrollWheelEvent2.restype = ctypes.c_void_p
                app_svc.CGEventCreateScrollWheelEvent2.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    ctypes.c_uint32,
                    ctypes.c_int32,
                    ctypes.c_int32,
                    ctypes.c_int32,
                ]

                app_svc.CGEventGetFlags.restype = ctypes.c_uint64
                app_svc.CGEventGetFlags.argtypes = [ctypes.c_void_p]

                app_svc.CGEventSetFlags.restype = None
                app_svc.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

                app_svc.CGEventKeyboardSetUnicodeString.restype = None
                app_svc.CGEventKeyboardSetUnicodeString.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_ulong,
                    ctypes.POINTER(ctypes.c_uint16),
                ]

                app_svc.CGEventGetIntegerValueField.restype = ctypes.c_int64
                app_svc.CGEventGetIntegerValueField.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                ]

                app_svc.CGEventSetIntegerValueField.restype = None
                app_svc.CGEventSetIntegerValueField.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_uint32,
                    ctypes.c_int64,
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

    def _load_coreaudio(self) -> ctypes.CDLL:
        with self._fw_lock:
            if self._coreaudio is None:
                ca = ctypes.CDLL(
                    "/System/Library/Frameworks/CoreAudio.framework/CoreAudio"
                )
                ca.AudioObjectHasProperty.restype = ctypes.c_bool
                ca.AudioObjectHasProperty.argtypes = [
                    ctypes.c_uint32,
                    ctypes.POINTER(_AudioObjectPropertyAddress),
                ]
                ca.AudioObjectGetPropertyData.restype = ctypes.c_int32
                ca.AudioObjectGetPropertyData.argtypes = [
                    ctypes.c_uint32,
                    ctypes.POINTER(_AudioObjectPropertyAddress),
                    ctypes.c_uint32,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_uint32),
                    ctypes.c_void_p,
                ]
                self._coreaudio = ca
            return self._coreaudio

    def _require_trusted(self) -> tuple[ctypes.CDLL, ctypes.CDLL]:
        if not self.is_accessibility_trusted():
            raise PermissionError(ACCESSIBILITY_ERROR_MSG)
        return self._load_frameworks()

    def _current_cursor_pos(self, app_svc: ctypes.CDLL, cf: ctypes.CDLL) -> _CGPoint:
        probe = app_svc.CGEventCreate(None)
        if not probe:
            raise RuntimeError("CGEventCreate 获取鼠标位置失败")
        try:
            return app_svc.CGEventGetLocation(probe)
        finally:
            cf.CFRelease(probe)

    def is_accessibility_trusted(self) -> bool:
        try:
            app_svc, _cf = self._load_frameworks()
            return bool(app_svc.AXIsProcessTrusted())
        except OSError:
            logger.debug("加载 ApplicationServices 失败", exc_info=True)
            return False

    def send_hotkey(self, keys: str) -> None:
        mods, key = resolve_hotkey_for_platform(keys, "darwin")
        app_svc, cf = self._require_trusted()
        keycode = _MAC_KEYCODES[key]
        flags = 0
        for mod in mods:
            flags |= _MODIFIER_FLAGS[mod]
        self._post_keyboard_tap(app_svc, cf, keycode, flags=flags)

    def open_url(self, url: str, browser: str | None = None) -> None:
        clean_url = validate_http_url(url)
        clean_browser = clean_optional_str(browser)
        cmd = ["open", "-a", clean_browser, clean_url] if clean_browser else ["open", clean_url]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=6)
        except subprocess.SubprocessError as exc:
            raise RuntimeError(f"打开网址失败: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(detail or f"打开网址失败 (exit={proc.returncode})")

    def launch_app(self, app: str) -> None:
        clean_app = validate_app_name(app)
        try:
            proc = subprocess.run(
                ["open", "-a", clean_app],
                capture_output=True,
                text=True,
                check=False,
                timeout=6,
            )
        except subprocess.SubprocessError as exc:
            raise RuntimeError(f"打开应用失败: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(detail or f"打开应用失败 (exit={proc.returncode})")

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
        clean_text = validate_clipboard_text(text)
        try:
            proc = subprocess.run(
                ["pbcopy"],
                input=clean_text.encode("utf-8"),
                capture_output=True,
                env=self._utf8_env(),
                check=False,
                timeout=3,
            )
        except subprocess.SubprocessError as exc:
            raise RuntimeError(f"写入系统剪贴板失败: {exc}") from exc
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", "replace").strip() if proc.stderr else ""
            raise RuntimeError(detail or f"写入系统剪贴板失败 (exit={proc.returncode})")

    def type_text(self, text: str) -> None:
        clean_text = validate_type_text(text)
        app_svc, cf = self._require_trusted()
        normalized = clean_text.replace("\r\n", "\n").replace("\r", "\n")
        for ch in normalized:
            if ch == "\n":
                self._post_keyboard_tap(app_svc, cf, _MAC_KEYCODES["enter"])
                continue
            if ch == "\t":
                self._post_keyboard_tap(app_svc, cf, _MAC_KEYCODES["tab"])
                continue
            utf16 = ch.encode("utf-16-le")
            units = (ctypes.c_uint16 * (len(utf16) // 2)).from_buffer_copy(utf16)
            self._post_keyboard_tap(app_svc, cf, 0, unicode_units=units)

    @staticmethod
    def _post_keyboard_tap(
        app_svc: ctypes.CDLL,
        cf: ctypes.CDLL,
        keycode: int,
        *,
        flags: int = 0,
        unicode_units: Any = None,
    ) -> None:
        for is_down in (True, False):
            ev = app_svc.CGEventCreateKeyboardEvent(None, keycode, is_down)
            if not ev:
                raise RuntimeError("CGEventCreateKeyboardEvent 创建键盘事件失败")
            try:
                app_svc.CGEventSetFlags(ev, flags)
                if unicode_units is not None:
                    app_svc.CGEventKeyboardSetUnicodeString(
                        ev, len(unicode_units), unicode_units
                    )
                app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
            finally:
                cf.CFRelease(ev)

    def mouse_click(self, button: str = "left", clicks: int = 1) -> None:
        btn, cnt = validate_mouse_click(button, clicks)
        app_svc, cf = self._require_trusted()
        cg_button, down_type, up_type = _MOUSE_BUTTON_SPECS[btn]
        pos = self._current_cursor_pos(app_svc, cf)

        for click_state in range(1, cnt + 1):
            for ev_type in (down_type, up_type):
                ev = app_svc.CGEventCreateMouseEvent(None, ev_type, pos, cg_button)
                if not ev:
                    raise RuntimeError("CGEventCreateMouseEvent 创建鼠标事件失败")
                try:
                    app_svc.CGEventSetIntegerValueField(
                        ev, _KCG_MOUSE_EVENT_CLICK_STATE, click_state
                    )
                    app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
                finally:
                    cf.CFRelease(ev)

    def mouse_scroll(self, direction: str = "down", amount: int = 3) -> None:
        dir_val, amt = validate_mouse_scroll(direction, amount)
        app_svc, cf = self._require_trusted()
        v_sign, h_sign = _SCROLL_DIRECTIONS[dir_val]
        wheel1 = v_sign * amt
        wheel2 = h_sign * amt

        ev = app_svc.CGEventCreateScrollWheelEvent2(
            None, _KCG_SCROLL_EVENT_UNIT_LINE, 2, wheel1, wheel2, 0
        )
        if not ev:
            raise RuntimeError("CGEventCreateScrollWheelEvent2 创建滚轮事件失败")
        try:
            app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
        finally:
            cf.CFRelease(ev)

    def _create_system_media_cgevent(self, key_type: int, *, is_down: bool) -> int:
        """用纯 CoreGraphics 构造 NX_SYSDEFINED 系统媒体键 CGEventRef。

        避免加载 AppKit/NSEvent 以免命令行守护进程在 Dock 栏触发图标。
        调用方拥有返回的 CGEventRef，使用完毕后必须调用 CFRelease 释放。
        """
        app_svc, _cf = self._load_frameworks()
        ev = app_svc.CGEventCreate(None)
        if not ev:
            raise RuntimeError("CGEventCreate 创建系统媒体事件失败")
        state = _NX_KEYDOWN_FLAG if is_down else _NX_KEYUP_FLAG
        flags = state << 8
        data1 = (key_type << 16) | flags
        app_svc.CGEventSetType(ev, _NX_SYSDEFINED)
        app_svc.CGEventSetLocation(ev, _CGPoint(0.0, 0.0))
        app_svc.CGEventSetFlags(ev, flags)
        app_svc.CGEventSetIntegerValueField(
            ev, _KCG_EVENT_SUBTYPE_FIELD, _NX_SUBTYPE_AUX_CONTROL_BUTTONS
        )
        app_svc.CGEventSetIntegerValueField(ev, _KCG_EVENT_DATA1_FIELD, data1)
        app_svc.CGEventSetIntegerValueField(ev, _KCG_EVENT_DATA2_FIELD, -1)
        return ev

    def _post_system_media_key(self, key_type: int) -> None:
        app_svc, cf = self._load_frameworks()
        for is_down in (True, False):
            cg_ev = self._create_system_media_cgevent(key_type, is_down=is_down)
            try:
                app_svc.CGEventPost(_CG_HID_EVENT_TAP, cg_ev)
            finally:
                cf.CFRelease(cg_ev)

    def _get_output_muted(self) -> bool | None:
        try:
            ca = self._load_coreaudio()
            out_addr = _AudioObjectPropertyAddress(
                _K_AUDIO_HARDWARE_PROP_DEFAULT_OUTPUT_DEVICE,
                _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                0,
            )
            dev_id = ctypes.c_uint32(0)
            dev_size = ctypes.c_uint32(ctypes.sizeof(dev_id))
            err = ca.AudioObjectGetPropertyData(
                _K_AUDIO_OBJECT_SYSTEM_OBJECT,
                ctypes.byref(out_addr),
                0,
                None,
                ctypes.byref(dev_size),
                ctypes.byref(dev_id),
            )
            if err == 0 and dev_id.value != 0:
                for elem in (0, 1):
                    mute_addr = _AudioObjectPropertyAddress(
                        _K_AUDIO_DEVICE_PROP_MUTE,
                        _K_AUDIO_OBJECT_PROP_SCOPE_OUTPUT,
                        elem,
                    )
                    if not ca.AudioObjectHasProperty(dev_id.value, ctypes.byref(mute_addr)):
                        continue
                    muted_val = ctypes.c_uint32(0)
                    muted_size = ctypes.c_uint32(ctypes.sizeof(muted_val))
                    merr = ca.AudioObjectGetPropertyData(
                        dev_id.value,
                        ctypes.byref(mute_addr),
                        0,
                        None,
                        ctypes.byref(muted_size),
                        ctypes.byref(muted_val),
                    )
                    if merr == 0:
                        return bool(muted_val.value)
        except OSError:
            logger.debug("加载 CoreAudio 查询静音状态失败", exc_info=True)

        ok, out = self._run_osascript(
            "output muted of (get volume settings)", timeout=3, quiet=True
        )
        if not ok:
            return None
        raw = out.lower()
        if raw == "true":
            return True
        if raw == "false":
            return False
        return None

    def _fallback_set_output_muted(self, muted: bool) -> None:
        state_str = "true" if muted else "false"
        ok, detail = self._run_osascript(f"set volume output muted {state_str}", timeout=6)
        if not ok:
            raise RuntimeError(detail)

    def control_volume(self, kind: str) -> None:
        op = validate_volume_op(kind)
        self._require_trusted()
        if op == "up":
            self._post_system_media_key(_NX_KEYTYPE_SOUND_UP)
            return
        if op == "down":
            self._post_system_media_key(_NX_KEYTYPE_SOUND_DOWN)
            return
        if op == "toggle":
            self._post_system_media_key(_NX_KEYTYPE_MUTE)
            return

        muted = self._get_output_muted()
        if op == "mute":
            if muted is True:
                return
            if muted is False:
                self._post_system_media_key(_NX_KEYTYPE_MUTE)
                return
            self._fallback_set_output_muted(True)
            return

        if muted is False:
            return
        if muted is True:
            self._post_system_media_key(_NX_KEYTYPE_MUTE)
            return
        self._fallback_set_output_muted(False)

    def adjust_brightness(self, direction: str) -> None:
        clean_dir = validate_brightness_direction(direction)
        self._require_trusted()
        key_type = (
            _NX_KEYTYPE_BRIGHTNESS_UP
            if clean_dir == "up"
            else _NX_KEYTYPE_BRIGHTNESS_DOWN
        )
        self._post_system_media_key(key_type)

    def control_media(self, verb: str, app: str | None = None) -> None:
        clean_verb = validate_media_verb(verb)
        target = clean_optional_str(app) or "Music"
        as_verb = _PLAYBACK_APPLESCRIPT_VERBS[clean_verb]
        escaped_target = target.replace("\\", "\\\\").replace('"', '\\"')
        script = f'tell application "{escaped_target}" to {as_verb}'
        ok, detail = self._run_osascript(script, timeout=6)
        if not ok:
            raise RuntimeError(detail)

    def get_media_state(self, apps: list[str]) -> tuple[str | None, str | None]:
        for app in apps:
            clean_app = clean_optional_str(app)
            if clean_app is None:
                continue
            escaped_app = clean_app.replace("\\", "\\\\").replace('"', '\\"')
            ok, out = self._run_osascript(
                _PLAYER_STATE_SCRIPT.format(app=escaped_app), timeout=4, quiet=True
            )
            if not ok:
                continue
            raw = out.lower()
            if raw in _STOP_STATES:
                return "stopped", clean_app
            if raw == "playing":
                return "playing", clean_app
            if raw == "paused":
                return "paused", clean_app
        return "stopped", None

    @staticmethod
    def _run_osascript(
        script: str, *, timeout: float = 6, quiet: bool = False
    ) -> tuple[bool, str]:
        log_fn = logger.debug if quiet else logger.warning
        try:
            proc = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            log_fn("osascript 失败: %s", exc)
            return False, str(exc)
        rc = getattr(proc, "returncode", 0)
        if isinstance(rc, int) and rc != 0:
            raw_err = getattr(proc, "stderr", "")
            err = (
                raw_err.strip()
                if isinstance(raw_err, str) and raw_err.strip()
                else f"osascript exited with code {rc}"
            )
            log_fn("osascript 错误 (code=%d): %s", rc, err)
            return False, err
        raw_out = getattr(proc, "stdout", "")
        return True, raw_out.strip() if isinstance(raw_out, str) else ""
