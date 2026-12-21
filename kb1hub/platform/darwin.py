"""macOS 宿主系统适配器: ApplicationServices / CoreGraphics / CoreAudio / AppleScript。"""

from __future__ import annotations

import ctypes
import logging
import os
import plistlib
import subprocess
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from .base import (
    ACCESSIBILITY_ERROR_MSG,
    DEFAULT_DND_SHORTCUT_NAME,
    DND_SETUP_GUIDANCE,
    PermissionStatus,
    PlatformInfo,
    hid_permission_hint,
)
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
    validate_shortcut_name,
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

_FN_MODIFIER_FLAG = 0x00800000  # kCGEventFlagMaskSecondaryFn
_SYMBOLIC_MODIFIER_MASK = (
    _MODIFIER_FLAGS["shift"]
    | _MODIFIER_FLAGS["ctrl"]
    | _MODIFIER_FLAGS["alt"]
    | _MODIFIER_FLAGS["cmd"]
    | _FN_MODIFIER_FLAG
)
_FN_VIRTUAL_KEYCODE = 63
_MODIFIER_ONLY_KEYCODE = 65535
_DOUBLE_TAP_MODIFIER_SPECS: tuple[tuple[int, int], ...] = (
    (_FN_MODIFIER_FLAG, _FN_VIRTUAL_KEYCODE),
    (_MODIFIER_FLAGS["cmd"], 55),
    (_MODIFIER_FLAGS["alt"], 58),
    (_MODIFIER_FLAGS["ctrl"], 59),
    (_MODIFIER_FLAGS["shift"], 56),
)
_MODIFIER_KEYCODE_TO_FLAG: dict[int, int] = {
    **{kc: flag for flag, kc in _DOUBLE_TAP_MODIFIER_SPECS},
    54: _MODIFIER_FLAGS["cmd"],
    60: _MODIFIER_FLAGS["shift"],
    61: _MODIFIER_FLAGS["alt"],
    62: _MODIFIER_FLAGS["ctrl"],
}
_DEFAULT_SYMBOLIC_HOTKEYS_PATH = (
    Path.home() / "Library" / "Preferences" / "com.apple.symbolichotkeys.plist"
)
_DEFAULT_ASSISTANT_PREFS_PATH = (
    Path.home() / "Library" / "Preferences" / "com.apple.assistant.support.plist"
)
_DEFAULT_HITOOLBOX_PREFS_PATH = (
    Path.home() / "Library" / "Preferences" / "com.apple.HIToolbox.plist"
)
_KCG_EVENT_FLAGS_CHANGED = 12
_DICTATION_MENU_APPLESCRIPT = """
tell application "System Events"
    set frontProc to first process whose frontmost is true
    set mb to menu bar 1 of frontProc
    set candidateMenus to {}
    repeat with mbName in {"Edit", "编辑", "編輯"}
        if exists menu bar item (mbName as text) of mb then
            set end of candidateMenus to menu 1 of menu bar item (mbName as text) of mb
        end if
    end repeat
    repeat with mbi in every menu bar item of mb
        try
            set end of candidateMenus to menu 1 of mbi
        end try
    end repeat
    repeat with m in candidateMenus
        try
            set itemNames to name of every menu item of m
            repeat with idx from 1 to count of itemNames
                set itemName to item idx of itemNames
                if itemName is not missing value then
                    repeat with prefix in {"Start Dictation", "Stop Dictation", "Cancel Dictation", "开始听写", "停止听写", "取消听写", "開始聽寫", "停止聽寫", "取消聽寫"}
                        if (itemName as text) starts with (prefix as text) then
                            set mi to menu item idx of m
                            if enabled of mi then
                                click mi
                                return "OK"
                            else
                                return "NO_FOCUS"
                            end if
                        end if
                    end repeat
                end if
            end repeat
        end try
    end repeat
end tell
return "NO_MENU"
""".strip()
_SPOTLIGHT_SYMBOLIC_ENTRY = 64
_DICTATION_SYMBOLIC_ENTRY = 164
_DND_SYMBOLIC_ENTRY = 175
_SPOTLIGHT_DEFAULT_KEYCODE = _MAC_KEYCODES["space"]
_SPOTLIGHT_DEFAULT_FLAGS = _MODIFIER_FLAGS["cmd"]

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

# CoreAudio 属性常量 (用于只读查询静音状态、输入设备与听写进程运行状态)
_K_AUDIO_OBJECT_SYSTEM_OBJECT = 1
_K_AUDIO_HARDWARE_PROP_DEVICES = 0x64657623  # 'dev#'
_K_AUDIO_HARDWARE_PROP_DEFAULT_OUTPUT_DEVICE = 0x644F7574  # 'dOut'
_K_AUDIO_HARDWARE_PROP_DEFAULT_INPUT_DEVICE = 0x64496E20  # 'dIn '
_K_AUDIO_HARDWARE_PROP_PROCESS_OBJECT_LIST = 0x70727323  # 'prs#'
_K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL = 0x676C6F62  # 'glob'
_K_AUDIO_OBJECT_PROP_SCOPE_INPUT = 0x696E7074  # 'inpt'
_K_AUDIO_OBJECT_PROP_SCOPE_OUTPUT = 0x6F757470  # 'outp'
_K_AUDIO_DEVICE_PROP_STREAMS = 0x73746D23  # 'stm#'
_K_AUDIO_DEVICE_PROP_MUTE = 0x6D757465  # 'mute'
_K_AUDIO_DEVICE_PROP_IS_RUNNING_SOMEWHERE = 0x676F6E65  # 'gone'
_K_AUDIO_PROCESS_PROP_BUNDLE_ID = 0x70626964  # 'pbid'
_K_AUDIO_PROCESS_PROP_IS_RUNNING_INPUT = 0x70697269  # 'piri'
_K_CF_STRING_ENCODING_UTF8 = 0x08000100
_DICTATION_AUDIO_BUNDLE_IDS: frozenset[str] = frozenset(
    {"com.apple.CoreSpeech", "com.apple.DictationIM"}
)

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


@dataclass(frozen=True, slots=True)
class SymbolicHotkey:
    """解析后的 macOS com.apple.symbolichotkeys 条目。"""

    entry_id: str
    enabled: bool
    kind: Literal["standard", "double_tap", "unconfigured"]
    ascii_code: int | None = None
    keycode: int | None = None
    modifiers: int = 0


def _resolve_double_tap_modifier(flags: int) -> tuple[int, int] | None:
    for flag, keycode in _DOUBLE_TAP_MODIFIER_SPECS:
        if flags & flag:
            return keycode, flag
    return None


def _parse_symbolic_hotkey_entry(entry_id: str, raw: Any) -> SymbolicHotkey | None:
    if not isinstance(raw, dict):
        return None
    enabled = bool(raw.get("enabled", False))
    value = raw.get("value")
    if not isinstance(value, dict):
        return SymbolicHotkey(entry_id=entry_id, enabled=enabled, kind="unconfigured")
    params = value.get("parameters")
    if not isinstance(params, (list, tuple)) or len(params) < 3:
        return SymbolicHotkey(entry_id=entry_id, enabled=enabled, kind="unconfigured")
    ascii_raw, keycode_raw, mods_raw = params[0], params[1], params[2]
    if any(
        isinstance(v, bool) or not isinstance(v, int)
        for v in (ascii_raw, keycode_raw, mods_raw)
    ):
        return SymbolicHotkey(entry_id=entry_id, enabled=enabled, kind="unconfigured")

    if keycode_raw == _FN_VIRTUAL_KEYCODE:
        return SymbolicHotkey(
            entry_id=entry_id,
            enabled=enabled,
            kind="double_tap",
            ascii_code=ascii_raw,
            keycode=_FN_VIRTUAL_KEYCODE,
            modifiers=_FN_MODIFIER_FLAG,
        )
    if keycode_raw == _MODIFIER_ONLY_KEYCODE:
        resolved = _resolve_double_tap_modifier(mods_raw)
        if resolved is not None:
            mod_keycode, mod_flag = resolved
            return SymbolicHotkey(
                entry_id=entry_id,
                enabled=enabled,
                kind="double_tap",
                ascii_code=ascii_raw,
                keycode=mod_keycode,
                modifiers=mod_flag,
            )
        return SymbolicHotkey(
            entry_id=entry_id,
            enabled=enabled,
            kind="unconfigured",
            ascii_code=ascii_raw,
            keycode=_MODIFIER_ONLY_KEYCODE,
            modifiers=mods_raw,
        )
    if 0 <= keycode_raw < _MODIFIER_ONLY_KEYCODE:
        if value.get("type") == "modifier" and keycode_raw in _MODIFIER_KEYCODE_TO_FLAG:
            return SymbolicHotkey(
                entry_id=entry_id,
                enabled=enabled,
                kind="double_tap",
                ascii_code=ascii_raw,
                keycode=keycode_raw,
                modifiers=_MODIFIER_KEYCODE_TO_FLAG[keycode_raw],
            )
        return SymbolicHotkey(
            entry_id=entry_id,
            enabled=enabled,
            kind="standard",
            ascii_code=ascii_raw,
            keycode=keycode_raw,
            modifiers=mods_raw & _SYMBOLIC_MODIFIER_MASK,
        )
    return SymbolicHotkey(entry_id=entry_id, enabled=enabled, kind="unconfigured")


class MacHostSystem:
    """基于 macOS ApplicationServices / CoreGraphics 的宿主系统适配器。"""

    def __init__(
        self,
        *,
        symbolic_hotkeys_path: str | os.PathLike[str] | None = None,
        assistant_prefs_path: str | os.PathLike[str] | None = None,
        hitoolbox_prefs_path: str | os.PathLike[str] | None = None,
        command_runner: Callable[..., Any] | None = None,
    ) -> None:
        self._fw_lock = threading.Lock()
        self._app_services: ctypes.CDLL | None = None
        self._core_foundation: ctypes.CDLL | None = None
        self._coreaudio: ctypes.CDLL | None = None
        self._symbolic_hotkeys_path: Path = (
            Path(symbolic_hotkeys_path)
            if symbolic_hotkeys_path is not None
            else _DEFAULT_SYMBOLIC_HOTKEYS_PATH
        )
        self._assistant_prefs_path: Path = (
            Path(assistant_prefs_path)
            if assistant_prefs_path is not None
            else _DEFAULT_ASSISTANT_PREFS_PATH
        )
        self._hitoolbox_prefs_path: Path = (
            Path(hitoolbox_prefs_path)
            if hitoolbox_prefs_path is not None
            else _DEFAULT_HITOOLBOX_PREFS_PATH
        )
        self._command_runner = command_runner

    @staticmethod
    def _load_plist_dict(path: Path) -> dict[str, Any] | None:
        try:
            with open(path, "rb") as fh:
                data = plistlib.load(fh)
        except (
            FileNotFoundError,
            PermissionError,
            OSError,
            plistlib.InvalidFileException,
            ValueError,
            TypeError,
        ):
            logger.debug("读取 plist 失败: %s", path, exc_info=True)
            return None
        return data if isinstance(data, dict) else None

    def _is_dictation_enabled(self) -> bool | None:
        seen_explicit_flag = False
        for path, key in (
            (self._assistant_prefs_path, "Dictation Enabled"),
            (self._hitoolbox_prefs_path, "AppleDictationAutoEnable"),
        ):
            data = self._load_plist_dict(path)
            if data is not None and key in data:
                seen_explicit_flag = True
                if bool(data[key]):
                    return True
        return False if seen_explicit_flag else None

    def read_symbolic_hotkey(self, entry_id: str | int) -> SymbolicHotkey | None:
        """读取 com.apple.symbolichotkeys.plist 中指定条目的启用状态与键位定义。"""
        data = self._load_plist_dict(self._symbolic_hotkeys_path)
        if data is None:
            return None
        hotkeys = data.get("AppleSymbolicHotKeys")
        if not isinstance(hotkeys, dict):
            return None
        key = str(entry_id)
        return _parse_symbolic_hotkey_entry(key, hotkeys.get(key))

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

            cf = self._load_core_foundation_locked()
            return self._app_services, cf

    def _load_core_foundation_locked(self) -> ctypes.CDLL:
        if self._core_foundation is None:
            cf = ctypes.CDLL(
                "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
            )
            cf.CFRelease.restype = None
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            cf.CFStringGetCString.restype = ctypes.c_bool
            cf.CFStringGetCString.argtypes = [
                ctypes.c_void_p,
                ctypes.c_char_p,
                ctypes.c_long,
                ctypes.c_uint32,
            ]
            self._core_foundation = cf
        return self._core_foundation

    def _load_core_foundation(self) -> ctypes.CDLL:
        with self._fw_lock:
            return self._load_core_foundation_locked()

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
                ca.AudioObjectGetPropertyDataSize.restype = ctypes.c_int32
                ca.AudioObjectGetPropertyDataSize.argtypes = [
                    ctypes.c_uint32,
                    ctypes.POINTER(_AudioObjectPropertyAddress),
                    ctypes.c_uint32,
                    ctypes.c_void_p,
                    ctypes.POINTER(ctypes.c_uint32),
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
    def _post_keyboard_events(
        app_svc: ctypes.CDLL,
        cf: ctypes.CDLL,
        events: Sequence[tuple[int, int, bool, Any]],
        *,
        event_type: int | None = None,
    ) -> None:
        for keycode, flags, is_down, unicode_units in events:
            ev = app_svc.CGEventCreateKeyboardEvent(None, keycode, is_down)
            if not ev:
                raise RuntimeError("CGEventCreateKeyboardEvent 创建键盘事件失败")
            try:
                if event_type is not None:
                    app_svc.CGEventSetType(ev, event_type)
                app_svc.CGEventSetFlags(ev, flags)
                if unicode_units is not None:
                    app_svc.CGEventKeyboardSetUnicodeString(
                        ev, len(unicode_units), unicode_units
                    )
                app_svc.CGEventPost(_CG_HID_EVENT_TAP, ev)
            finally:
                cf.CFRelease(ev)

    @staticmethod
    def _post_keyboard_tap(
        app_svc: ctypes.CDLL,
        cf: ctypes.CDLL,
        keycode: int,
        *,
        flags: int = 0,
        unicode_units: Any = None,
    ) -> None:
        MacHostSystem._post_keyboard_events(
            app_svc,
            cf,
            [
                (keycode, flags, True, unicode_units),
                (keycode, flags, False, unicode_units),
            ],
        )

    @staticmethod
    def _post_modifier_double_tap(
        app_svc: ctypes.CDLL,
        cf: ctypes.CDLL,
        keycode: int,
        flag: int,
        *,
        interval_s: float = 0.05,
    ) -> None:
        for tap_idx in range(2):
            MacHostSystem._post_keyboard_events(
                app_svc,
                cf,
                [
                    (keycode, flag, True, None),
                    (keycode, 0, False, None),
                ],
                event_type=_KCG_EVENT_FLAGS_CHANGED,
            )
            if tap_idx == 0 and interval_s > 0:
                time.sleep(interval_s)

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

    @staticmethod
    def _read_coreaudio_u32(
        ca: Any,
        obj_id: int,
        selector: int,
        scope: int,
        *,
        element: int = 0,
        check_exists: bool = False,
    ) -> int | None:
        addr = _AudioObjectPropertyAddress(selector, scope, element)
        if check_exists and not ca.AudioObjectHasProperty(obj_id, ctypes.byref(addr)):
            return None
        val = ctypes.c_uint32(0)
        size = ctypes.c_uint32(ctypes.sizeof(val))
        err = ca.AudioObjectGetPropertyData(
            obj_id,
            ctypes.byref(addr),
            0,
            None,
            ctypes.byref(size),
            ctypes.byref(val),
        )
        return int(val.value) if err == 0 else None

    @staticmethod
    def _read_coreaudio_u32_array(
        ca: Any,
        obj_id: int,
        selector: int,
        scope: int,
        *,
        element: int = 0,
    ) -> list[int] | None:
        addr = _AudioObjectPropertyAddress(selector, scope, element)
        size = ctypes.c_uint32(0)
        err = ca.AudioObjectGetPropertyDataSize(
            obj_id, ctypes.byref(addr), 0, None, ctypes.byref(size)
        )
        if err != 0:
            return None
        count = size.value // 4
        if count <= 0:
            return []
        buf = (ctypes.c_uint32 * count)()
        err = ca.AudioObjectGetPropertyData(
            obj_id,
            ctypes.byref(addr),
            0,
            None,
            ctypes.byref(size),
            ctypes.byref(buf),
        )
        if err != 0:
            return None
        actual = min(count, size.value // 4)
        return [int(buf[i]) for i in range(actual)]

    @staticmethod
    def _read_coreaudio_cfstring(
        ca: Any,
        cf: Any,
        obj_id: int,
        selector: int,
        scope: int,
        *,
        element: int = 0,
    ) -> str | None:
        addr = _AudioObjectPropertyAddress(selector, scope, element)
        cf_ptr = ctypes.c_void_p(0)
        size = ctypes.c_uint32(ctypes.sizeof(cf_ptr))
        err = ca.AudioObjectGetPropertyData(
            obj_id,
            ctypes.byref(addr),
            0,
            None,
            ctypes.byref(size),
            ctypes.byref(cf_ptr),
        )
        if err != 0 or not cf_ptr.value:
            return None
        try:
            buf = ctypes.create_string_buffer(512)
            ok = cf.CFStringGetCString(
                cf_ptr, buf, len(buf), _K_CF_STRING_ENCODING_UTF8
            )
            if not ok:
                return None
            return buf.value.decode("utf-8", "replace")
        finally:
            cf.CFRelease(cf_ptr)

    def is_dictation_active(self) -> bool | None:
        """通过 CoreAudio Process Objects (macOS 14.2+) 精确检测听写进程是否正在采集麦克风输入。"""
        try:
            ca = self._load_coreaudio()
            cf = self._load_core_foundation()
            proc_ids = self._read_coreaudio_u32_array(
                ca,
                _K_AUDIO_OBJECT_SYSTEM_OBJECT,
                _K_AUDIO_HARDWARE_PROP_PROCESS_OBJECT_LIST,
                _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
            )
            if proc_ids is None:
                return None
            for proc_id in proc_ids:
                bundle_id = self._read_coreaudio_cfstring(
                    ca,
                    cf,
                    proc_id,
                    _K_AUDIO_PROCESS_PROP_BUNDLE_ID,
                    _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                )
                if bundle_id not in _DICTATION_AUDIO_BUNDLE_IDS:
                    continue
                running_in = self._read_coreaudio_u32(
                    ca,
                    proc_id,
                    _K_AUDIO_PROCESS_PROP_IS_RUNNING_INPUT,
                    _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                )
                if running_in:
                    return True
            return False
        except OSError:
            logger.debug("加载 CoreAudio/CoreFoundation 查询听写状态失败", exc_info=True)
            return None

    def is_microphone_active(self) -> bool:
        """通过 CoreAudio 查询任一输入设备是否正在被采集 (无录音权限弹窗)。"""
        try:
            ca = self._load_coreaudio()
            if hasattr(ca, "AudioObjectGetPropertyDataSize"):
                dev_ids = self._read_coreaudio_u32_array(
                    ca,
                    _K_AUDIO_OBJECT_SYSTEM_OBJECT,
                    _K_AUDIO_HARDWARE_PROP_DEVICES,
                    _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                )
                if dev_ids is not None:
                    for dev_id in dev_ids:
                        stream_addr = _AudioObjectPropertyAddress(
                            _K_AUDIO_DEVICE_PROP_STREAMS,
                            _K_AUDIO_OBJECT_PROP_SCOPE_INPUT,
                            0,
                        )
                        stream_size = ctypes.c_uint32(0)
                        err = ca.AudioObjectGetPropertyDataSize(
                            dev_id,
                            ctypes.byref(stream_addr),
                            0,
                            None,
                            ctypes.byref(stream_size),
                        )
                        if err != 0 or stream_size.value == 0:
                            continue
                        running = self._read_coreaudio_u32(
                            ca,
                            dev_id,
                            _K_AUDIO_DEVICE_PROP_IS_RUNNING_SOMEWHERE,
                            _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                            check_exists=True,
                        )
                        if running:
                            return True
                    return False
            dev_id = self._read_coreaudio_u32(
                ca,
                _K_AUDIO_OBJECT_SYSTEM_OBJECT,
                _K_AUDIO_HARDWARE_PROP_DEFAULT_INPUT_DEVICE,
                _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
            )
            if not dev_id:
                return False
            running = self._read_coreaudio_u32(
                ca,
                dev_id,
                _K_AUDIO_DEVICE_PROP_IS_RUNNING_SOMEWHERE,
                _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
                check_exists=True,
            )
            return bool(running)
        except OSError:
            logger.debug("加载 CoreAudio 查询麦克风状态失败", exc_info=True)
            return False

    def _get_output_muted(self) -> bool | None:
        try:
            ca = self._load_coreaudio()
            dev_id = self._read_coreaudio_u32(
                ca,
                _K_AUDIO_OBJECT_SYSTEM_OBJECT,
                _K_AUDIO_HARDWARE_PROP_DEFAULT_OUTPUT_DEVICE,
                _K_AUDIO_OBJECT_PROP_SCOPE_GLOBAL,
            )
            if dev_id:
                for elem in (0, 1):
                    muted = self._read_coreaudio_u32(
                        ca,
                        dev_id,
                        _K_AUDIO_DEVICE_PROP_MUTE,
                        _K_AUDIO_OBJECT_PROP_SCOPE_OUTPUT,
                        element=elem,
                        check_exists=True,
                    )
                    if muted is not None:
                        return bool(muted)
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

    def _run_subprocess(self, cmd: list[str], *, timeout: float = 6) -> Any:
        if self._command_runner is not None:
            return self._command_runner(cmd, timeout=timeout)
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )

    def _dispatch_symbolic_hotkey(
        self,
        app_svc: ctypes.CDLL,
        cf: ctypes.CDLL,
        entry: SymbolicHotkey,
    ) -> bool:
        """若符号热键条目已配置可派发按键则发送 CGEvent 并返回 True，否则返回 False。"""
        if entry.kind == "standard" and entry.keycode is not None:
            self._post_keyboard_tap(app_svc, cf, entry.keycode, flags=entry.modifiers)
            return True
        if entry.kind == "double_tap" and entry.keycode is not None:
            self._post_modifier_double_tap(app_svc, cf, entry.keycode, entry.modifiers)
            return True
        return False

    def _trigger_dictation_via_menu(self) -> None:
        try:
            proc = self._run_subprocess(
                ["osascript", "-e", _DICTATION_MENU_APPLESCRIPT],
                timeout=6,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("触发听写失败: 未找到系统命令 osascript") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("触发听写超时 (6s)") from exc
        except (subprocess.SubprocessError, OSError) as exc:
            raise RuntimeError(f"触发听写失败 ({exc})") from exc

        rc = getattr(proc, "returncode", 0)
        raw_err = getattr(proc, "stderr", None) or ""
        err_text = raw_err.strip() if isinstance(raw_err, str) else ""
        if rc != 0:
            low_err = err_text.lower()
            if "-1743" in err_text or "not authorized" in low_err or "not allowed" in low_err:
                raise PermissionError(
                    "macOS 听写菜单触发需要「自动化 (System Events)」及「辅助功能」权限: "
                    "系统设置 → 隐私与安全性 → 自动化 / 辅助功能。"
                )
            raise RuntimeError(f"触发听写失败 ({err_text or f'exit={rc}'})")

        raw_out = getattr(proc, "stdout", None) or ""
        status = raw_out.strip() if isinstance(raw_out, str) else ""
        if status == "OK":
            return
        if status == "NO_FOCUS":
            raise RuntimeError(
                "当前窗口未聚焦到可输入文本框，无法启动听写。请先点击输入框后重试，或在「系统设置 → 键盘 → 听写 → 快捷键」中配置全局快捷键。"
            )
        raise RuntimeError(
            "当前前台应用菜单不支持直接触发听写，请在「系统设置 → 键盘 → 听写 → 快捷键」中设置自定义快捷键（如双击 Control 键）后重试。"
        )

    def trigger_dictation(self) -> None:
        app_svc, cf = self._require_trusted()
        dictation_enabled = self._is_dictation_enabled()
        if dictation_enabled is False:
            raise RuntimeError(
                "macOS 听写未开启，请在「系统设置 → 键盘 → 听写」中开启听写后重试。"
            )
        entry = self.read_symbolic_hotkey(_DICTATION_SYMBOLIC_ENTRY)
        if entry is not None and entry.enabled and self._dispatch_symbolic_hotkey(app_svc, cf, entry):
            return
        if dictation_enabled is True:
            self._trigger_dictation_via_menu()
            return
        if entry is not None and not entry.enabled:
            raise RuntimeError(
                "macOS 听写未开启或快捷键已禁用，请在「系统设置 → 键盘 → 听写」中启用后重试。"
            )
        self._post_modifier_double_tap(
            app_svc, cf, _FN_VIRTUAL_KEYCODE, _FN_MODIFIER_FLAG
        )

    def _run_checked_subprocess(
        self,
        args: Sequence[str],
        *,
        timeout: float = 6,
        not_found_message: str,
        failure_prefix: str,
        failure_suffix: str = "",
    ) -> Any:
        try:
            proc = self._run_subprocess(list(args), timeout=timeout)
        except FileNotFoundError as exc:
            raise RuntimeError(f"{not_found_message}{failure_suffix}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"{failure_prefix} (超时 {timeout:g}s){failure_suffix}"
            ) from exc
        except (subprocess.SubprocessError, OSError) as exc:
            raise RuntimeError(f"{failure_prefix} ({exc}){failure_suffix}") from exc
        rc = getattr(proc, "returncode", 0)
        if rc != 0:
            raw_err = getattr(proc, "stderr", None) or getattr(proc, "stdout", None) or ""
            detail = raw_err.strip() if isinstance(raw_err, str) else ""
            reason = detail or f"exit={rc}"
            raise RuntimeError(f"{failure_prefix} ({reason}){failure_suffix}")
        return proc

    def trigger_mission_control(self) -> None:
        self._run_checked_subprocess(
            ["open", "-a", "Mission Control"],
            timeout=6,
            not_found_message="触发调度中心 (Mission Control) 失败: 未找到系统命令 open",
            failure_prefix="触发调度中心 (Mission Control) 失败",
        )

    def trigger_spotlight(self) -> None:
        app_svc, cf = self._require_trusted()
        entry = self.read_symbolic_hotkey(_SPOTLIGHT_SYMBOLIC_ENTRY)
        if entry is not None and not entry.enabled:
            raise RuntimeError(
                "macOS 聚焦搜索 (Spotlight) 快捷键已禁用，请在「系统设置 → 键盘 → 键盘快捷键 → 聚焦」中启用后重试。"
            )
        if entry is not None and self._dispatch_symbolic_hotkey(app_svc, cf, entry):
            return
        self._post_keyboard_tap(
            app_svc,
            cf,
            _SPOTLIGHT_DEFAULT_KEYCODE,
            flags=_SPOTLIGHT_DEFAULT_FLAGS,
        )

    def toggle_do_not_disturb(
        self, shortcut_name: str | None = DEFAULT_DND_SHORTCUT_NAME
    ) -> None:
        clean_shortcut = validate_shortcut_name(shortcut_name)
        entry = self.read_symbolic_hotkey(_DND_SYMBOLIC_ENTRY)
        if (
            entry is not None
            and entry.enabled
            and entry.kind in ("standard", "double_tap")
            and entry.keycode is not None
        ):
            app_svc, cf = self._require_trusted()
            self._dispatch_symbolic_hotkey(app_svc, cf, entry)
            return

        if clean_shortcut is None:
            raise RuntimeError(DND_SETUP_GUIDANCE)

        self._run_checked_subprocess(
            ["shortcuts", "run", clean_shortcut],
            timeout=10,
            not_found_message=f"运行快捷指令「{clean_shortcut}」失败 (未找到 shortcuts 命令)",
            failure_prefix=f"运行快捷指令「{clean_shortcut}」失败",
            failure_suffix=f"。{DND_SETUP_GUIDANCE}",
        )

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
