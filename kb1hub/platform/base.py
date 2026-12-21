"""宿主系统抽象边界: PlatformInfo / PermissionStatus / HostSystem 协议与内存桩。"""

from __future__ import annotations

import sys
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from .validators import (
    clean_optional_str,
    format_hotkey,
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

PlatformId = Literal["darwin", "win32", "linux", "other"]

ACCESSIBILITY_ERROR_MSG = (
    "未获得 macOS「辅助功能」权限，无法模拟键盘/鼠标输入。"
    "请前往：系统设置 → 隐私与安全性 → 辅助功能，勾选运行 kb1hub 的终端或应用后重试。"
)

DEFAULT_DND_SHORTCUT_NAME = "Toggle Do Not Disturb"
DND_SETUP_GUIDANCE = (
    "未配置 macOS 勿扰模式触发方式。请任选其一完成设置："
    "1) 在「系统设置 → 键盘 → 键盘快捷键 → 专注模式」中为「打开/关闭勿扰模式」设置快捷键；"
    "2) 在「快捷指令」App 中创建名为「Toggle Do Not Disturb」（或参数指定的名称）的快捷指令（添加「设定专注模式 → 切换勿扰模式」操作）。"
)

_PLATFORM_DISPLAY_NAMES: dict[PlatformId, str] = {
    "darwin": "macOS",
    "win32": "Windows",
    "linux": "Linux",
    "other": "Other",
}


def normalize_platform_id(platform_name: str | None = None) -> PlatformId:
    """将 `sys.platform` 规范化为四类标准平台标识。"""
    raw = (platform_name if platform_name is not None else sys.platform).lower()
    if raw == "darwin":
        return "darwin"
    if raw.startswith("win"):
        return "win32"
    if raw.startswith("linux"):
        return "linux"
    return "other"


def hid_permission_hint(platform_name: str | None = None) -> str:
    """返回指定平台打开 KB1 HID 接口的权限/连接排查指引。"""
    plat = normalize_platform_id(platform_name)
    if plat == "darwin":
        return (
            "macOS 需要『输入监视』权限才能访问键盘类 HID 设备。\n"
            "请打开 系统设置 → 隐私与安全性 → 输入监视,\n"
            "把运行本程序的终端 (或打包后的 App) 加入并开启。"
        )
    if plat == "win32":
        return (
            "Windows 无法打开 KB1 HID 接口。\n"
            "请确认未运行 FiiO/Sayo 官方配置工具占用设备，并检查 USB 连接（必要时尝试以管理员权限运行）。"
        )
    if plat == "linux":
        return (
            "Linux 需要为 KB1 配置 udev 权限规则才能以普通用户打开 HID 设备。\n"
            "请在 /etc/udev/rules.d/99-fiio-kb1.rules 添加 VID=8089 PID=0008 的 hidraw 规则，"
            "确认当前用户在 plugdev/input 组后执行 sudo udevadm control --reload-rules && sudo udevadm trigger。"
        )
    return "无法访问 KB1 HID 设备，请检查 USB 连接与当前操作系统的 HID 设备访问权限。"


@dataclass(frozen=True, slots=True)
class PlatformInfo:
    """宿主平台元数据。"""

    platform: PlatformId
    display_name: str
    hid_permission_hint: str


@dataclass(frozen=True, slots=True)
class PermissionStatus:
    """宿主输入模拟权限状态。"""

    required: bool
    granted: bool
    guidance: str = ""


@runtime_checkable
class HostSystem(Protocol):
    """宿主系统操作边界协议。"""

    def platform_info(self) -> PlatformInfo:
        """返回当前宿主平台标识、展示名与 HID 权限提示。"""

    def input_permission_status(self) -> PermissionStatus:
        """返回模拟输入所需权限状态及未授权时的提示文本。"""

    def is_accessibility_trusted(self) -> bool:
        """检查当前进程是否具备模拟输入权限 (兼容入口)。"""

    def send_hotkey(self, keys: str) -> None:
        """向当前焦点应用合成一次快捷键按下与抬起事件 (支持 `mod` 逻辑修饰键)。"""

    def open_url(self, url: str, browser: str | None = None) -> None:
        """使用默认或指定浏览器打开合法的 http/https 网址。"""

    def launch_app(self, app: str) -> None:
        """启动或激活指定桌面应用程序。"""

    def get_clipboard_text(self) -> str | None:
        """读取当前系统剪贴板文本；若不可用则返回 None。"""

    def set_clipboard_text(self, text: str) -> None:
        """写入系统剪贴板文本。"""

    def type_text(self, text: str) -> None:
        """不经剪贴板直接逐字合成文本输入事件。"""

    def mouse_click(self, button: str = "left", clicks: int = 1) -> None:
        """在当前光标位置合成鼠标单击或双击事件。"""

    def mouse_scroll(self, direction: str = "down", amount: int = 3) -> None:
        """按指定方向与行数步数合成鼠标滚轮事件。"""

    def control_volume(self, kind: str) -> None:
        """通过系统原生媒体键控制系统输出音量/静音并触发原生 OSD。"""

    def adjust_brightness(self, direction: str) -> None:
        """通过系统原生亮度通道调节屏幕亮度并触发原生 OSD。"""

    def trigger_dictation(self) -> None:
        """触发系统语音听写开关。"""

    def is_microphone_active(self) -> bool:
        """查询系统默认音频输入设备当前是否处于活跃采集状态。"""

    def is_dictation_active(self) -> bool | None:
        """查询系统语音听写引擎是否正在采集输入；若当前宿主无法区分听写进程则返回 None。"""

    def trigger_mission_control(self) -> None:
        """触发 macOS 调度中心 (Mission Control)。"""

    def trigger_spotlight(self) -> None:
        """触发 macOS 聚焦搜索 (Spotlight)。"""

    def toggle_do_not_disturb(self, shortcut_name: str | None = None) -> None:
        """切换 macOS 勿扰/专注模式。"""

    def control_media(self, verb: str, app: str | None = None) -> None:
        """向媒体播放器发送播放/暂停/切歌/停止控制命令。"""

    def get_media_state(self, apps: list[str]) -> tuple[str | None, str | None]:
        """查询当前媒体播放状态，返回 `(state, matched_app)`。"""


class _UnimplementedHostSystem:
    """未实现平台/骨架适配器的共享基类，统一参数校验与安全默认值。"""

    _not_implemented_prefix: str = "当前宿主系统暂不支持此操作"

    def platform_info(self) -> PlatformInfo:
        raise NotImplementedError

    def _not_implemented_message(self, op: str) -> str:
        return f"{self._not_implemented_prefix} ({op})"

    def input_permission_status(self) -> PermissionStatus:
        return PermissionStatus(required=False, granted=True, guidance="")

    def is_accessibility_trusted(self) -> bool:
        return True

    def send_hotkey(self, keys: str) -> None:
        resolve_hotkey_for_platform(keys, self.platform_info().platform)
        raise NotImplementedError(self._not_implemented_message("send_hotkey"))

    def open_url(self, url: str, browser: str | None = None) -> None:
        validate_http_url(url)
        clean_optional_str(browser)
        raise NotImplementedError(self._not_implemented_message("open_url"))

    def launch_app(self, app: str) -> None:
        validate_app_name(app)
        raise NotImplementedError(self._not_implemented_message("launch_app"))

    def get_clipboard_text(self) -> str | None:
        return None

    def set_clipboard_text(self, text: str) -> None:
        validate_clipboard_text(text)
        raise NotImplementedError(self._not_implemented_message("set_clipboard_text"))

    def type_text(self, text: str) -> None:
        validate_type_text(text)
        raise NotImplementedError(self._not_implemented_message("type_text"))

    def mouse_click(self, button: str = "left", clicks: int = 1) -> None:
        validate_mouse_click(button, clicks)
        raise NotImplementedError(self._not_implemented_message("mouse_click"))

    def mouse_scroll(self, direction: str = "down", amount: int = 3) -> None:
        validate_mouse_scroll(direction, amount)
        raise NotImplementedError(self._not_implemented_message("mouse_scroll"))

    def control_volume(self, kind: str) -> None:
        validate_volume_op(kind)
        raise NotImplementedError(self._not_implemented_message("control_volume"))

    def adjust_brightness(self, direction: str) -> None:
        validate_brightness_direction(direction)
        raise NotImplementedError(self._not_implemented_message("adjust_brightness"))

    def trigger_dictation(self) -> None:
        raise NotImplementedError(self._not_implemented_message("trigger_dictation"))

    def is_microphone_active(self) -> bool:
        return False

    def is_dictation_active(self) -> bool | None:
        return None

    def trigger_mission_control(self) -> None:
        raise NotImplementedError(
            self._not_implemented_message("trigger_mission_control")
        )

    def trigger_spotlight(self) -> None:
        raise NotImplementedError(self._not_implemented_message("trigger_spotlight"))

    def toggle_do_not_disturb(self, shortcut_name: str | None = None) -> None:
        validate_shortcut_name(shortcut_name)
        raise NotImplementedError(
            self._not_implemented_message("toggle_do_not_disturb")
        )

    def control_media(self, verb: str, app: str | None = None) -> None:
        validate_media_verb(verb)
        clean_optional_str(app)
        raise NotImplementedError(self._not_implemented_message("control_media"))

    def get_media_state(self, apps: list[str]) -> tuple[str | None, str | None]:
        return "stopped", None


class FakeHostSystem:
    """用于测试的内存宿主系统桩。"""

    def __init__(
        self,
        *,
        accessibility_trusted: bool = True,
        clipboard_text: str | None = "",
        muted: bool = False,
        platform: PlatformId = "darwin",
        media_state: tuple[str | None, str | None] = ("stopped", None),
        dictation_enabled: bool = True,
        dictation_error: str | None = None,
        mic_active: bool | Callable[[], bool] | Sequence[bool] = False,
        dictation_active: bool | Callable[[], bool | None] | Sequence[bool | None] | None = None,
        mission_control_error: str | None = None,
        spotlight_enabled: bool = True,
        spotlight_error: str | None = None,
        dnd_configured: bool = True,
        dnd_error: str | None = None,
        dnd_requires_trust: bool = False,
    ) -> None:
        self.platform: PlatformId = normalize_platform_id(platform)
        self.accessibility_trusted = accessibility_trusted
        self.hotkeys: list[str] = []
        self.opened_urls: list[tuple[str, str | None]] = []
        self.launched_apps: list[str] = []
        self.media_commands: list[tuple[str, str | None]] = []
        self.media_state: tuple[str | None, str | None] = media_state
        self.clipboard_text: str | None = clipboard_text
        self.clipboard_history: list[str] = []
        self.typed_texts: list[str] = []
        self.mouse_clicks: list[tuple[str, int]] = []
        self.mouse_scrolls: list[tuple[str, int]] = []
        self.muted: bool = bool(muted)
        self.volume_ops: list[str] = []
        self.brightness_ops: list[str] = []
        self.dictation_enabled: bool = bool(dictation_enabled)
        self.dictation_error: str | None = dictation_error
        self.dictation_triggers: int = 0
        self._mic_sequence: deque[bool] | None = None
        self.mic_active: bool | Callable[[], bool]
        if callable(mic_active):
            self.mic_active = mic_active
        elif isinstance(mic_active, Sequence) and not isinstance(mic_active, (str, bytes)):
            self._mic_sequence = deque(bool(x) for x in mic_active)
            self.mic_active = False
        else:
            self.mic_active = bool(mic_active)
        self._dictation_sequence: deque[bool | None] | None = None
        self.dictation_active: bool | Callable[[], bool | None] | None
        if callable(dictation_active):
            self.dictation_active = dictation_active
        elif isinstance(dictation_active, Sequence) and not isinstance(dictation_active, (str, bytes)):
            self._dictation_sequence = deque(
                None if x is None else bool(x) for x in dictation_active
            )
            self.dictation_active = None
        elif dictation_active is None:
            self.dictation_active = None
        else:
            self.dictation_active = bool(dictation_active)
        self.mission_control_error: str | None = mission_control_error
        self.mission_control_triggers: int = 0
        self.spotlight_enabled: bool = bool(spotlight_enabled)
        self.spotlight_error: str | None = spotlight_error
        self.spotlight_triggers: int = 0
        self.dnd_configured: bool = bool(dnd_configured)
        self.dnd_error: str | None = dnd_error
        self.dnd_requires_trust: bool = bool(dnd_requires_trust)
        self.dnd_toggles: list[str | None] = []
        self.media_keys: list[str] = []
        self.ops: list[tuple[str, Any]] = []

    def platform_info(self) -> PlatformInfo:
        return PlatformInfo(
            platform=self.platform,
            display_name=_PLATFORM_DISPLAY_NAMES[self.platform],
            hid_permission_hint=hid_permission_hint(self.platform),
        )

    def input_permission_status(self) -> PermissionStatus:
        required = self.platform == "darwin"
        granted = bool(self.accessibility_trusted) if required else True
        guidance = ACCESSIBILITY_ERROR_MSG if required else ""
        return PermissionStatus(required=required, granted=granted, guidance=guidance)

    def is_accessibility_trusted(self) -> bool:
        return self.input_permission_status().granted

    def _require_input_permission(self) -> None:
        perm = self.input_permission_status()
        if perm.required and not perm.granted:
            raise PermissionError(perm.guidance or ACCESSIBILITY_ERROR_MSG)

    def send_hotkey(self, keys: str) -> None:
        mods, key = resolve_hotkey_for_platform(keys, self.platform)
        self._require_input_permission()
        canonical = format_hotkey(mods, key)
        self.hotkeys.append(canonical)
        self.ops.append(("send_hotkey", canonical))

    def open_url(self, url: str, browser: str | None = None) -> None:
        clean_url = validate_http_url(url)
        clean_browser = clean_optional_str(browser)
        self.opened_urls.append((clean_url, clean_browser))
        self.ops.append(("open_url", (clean_url, clean_browser)))

    def launch_app(self, app: str) -> None:
        clean_app = validate_app_name(app)
        self.launched_apps.append(clean_app)
        self.ops.append(("launch_app", clean_app))

    def get_clipboard_text(self) -> str | None:
        self.ops.append(("get_clipboard", self.clipboard_text))
        return self.clipboard_text

    def set_clipboard_text(self, text: str) -> None:
        clean_text = validate_clipboard_text(text)
        self.clipboard_text = clean_text
        self.clipboard_history.append(clean_text)
        self.ops.append(("set_clipboard", clean_text))

    def type_text(self, text: str) -> None:
        clean_text = validate_type_text(text)
        self._require_input_permission()
        self.typed_texts.append(clean_text)
        self.ops.append(("type_text", clean_text))

    def mouse_click(self, button: str = "left", clicks: int = 1) -> None:
        btn, cnt = validate_mouse_click(button, clicks)
        self._require_input_permission()
        self.mouse_clicks.append((btn, cnt))

    def mouse_scroll(self, direction: str = "down", amount: int = 3) -> None:
        dir_val, amt = validate_mouse_scroll(direction, amount)
        self._require_input_permission()
        self.mouse_scrolls.append((dir_val, amt))

    def control_volume(self, kind: str) -> None:
        op = validate_volume_op(kind)
        self._require_input_permission()
        self.volume_ops.append(op)
        self.ops.append(("control_volume", op))
        if op == "up":
            self.muted = False
            self.media_keys.append("sound_up")
        elif op == "down":
            self.media_keys.append("sound_down")
        elif op == "toggle":
            self.muted = not self.muted
            self.media_keys.append("mute")
        elif op == "mute":
            if not self.muted:
                self.muted = True
                self.media_keys.append("mute")
        elif op == "unmute":
            if self.muted:
                self.muted = False
                self.media_keys.append("mute")

    def _require_darwin(self, op: str) -> None:
        if self.platform != "darwin":
            raise NotImplementedError(
                f"当前宿主系统暂不支持此操作 ({op} on {self.platform})"
            )

    def adjust_brightness(self, direction: str) -> None:
        clean_dir = validate_brightness_direction(direction)
        self._require_darwin("adjust_brightness")
        self._require_input_permission()
        self.brightness_ops.append(clean_dir)
        self.ops.append(("adjust_brightness", clean_dir))

    def trigger_dictation(self) -> None:
        self._require_darwin("trigger_dictation")
        self._require_input_permission()
        if self.dictation_error:
            raise RuntimeError(self.dictation_error)
        if not self.dictation_enabled:
            raise RuntimeError(
                "macOS 听写未开启或快捷键已禁用，请在「系统设置 → 键盘 → 听写」中启用后重试。"
            )
        self.dictation_triggers += 1
        self.ops.append(("trigger_dictation", None))

    def is_microphone_active(self) -> bool:
        if self.platform != "darwin":
            return False
        if self._mic_sequence:
            val = self._mic_sequence.popleft()
            self.mic_active = val
            return val
        if callable(self.mic_active):
            return bool(self.mic_active())
        return bool(self.mic_active)

    def is_dictation_active(self) -> bool | None:
        if self.platform != "darwin":
            return None
        if self._dictation_sequence:
            val = self._dictation_sequence.popleft()
            self.dictation_active = val
            return val
        if callable(self.dictation_active):
            res = self.dictation_active()
            return None if res is None else bool(res)
        if self.dictation_active is None:
            return None
        return bool(self.dictation_active)

    def trigger_mission_control(self) -> None:
        self._require_darwin("trigger_mission_control")
        if self.mission_control_error:
            raise RuntimeError(self.mission_control_error)
        self.mission_control_triggers += 1
        self.ops.append(("trigger_mission_control", None))

    def trigger_spotlight(self) -> None:
        self._require_darwin("trigger_spotlight")
        self._require_input_permission()
        if self.spotlight_error:
            raise RuntimeError(self.spotlight_error)
        if not self.spotlight_enabled:
            raise RuntimeError(
                "macOS 聚焦搜索 (Spotlight) 快捷键已禁用，请在「系统设置 → 键盘 → 键盘快捷键 → 聚焦」中启用后重试。"
            )
        self.spotlight_triggers += 1
        self.ops.append(("trigger_spotlight", None))

    def toggle_do_not_disturb(
        self, shortcut_name: str | None = DEFAULT_DND_SHORTCUT_NAME
    ) -> None:
        clean_name = validate_shortcut_name(shortcut_name)
        self._require_darwin("toggle_do_not_disturb")
        if self.dnd_requires_trust:
            self._require_input_permission()
        if self.dnd_error:
            raise RuntimeError(self.dnd_error)
        if not self.dnd_configured:
            raise RuntimeError(DND_SETUP_GUIDANCE)
        self.dnd_toggles.append(clean_name)
        self.ops.append(("toggle_do_not_disturb", clean_name))

    def control_media(self, verb: str, app: str | None = None) -> None:
        clean_verb = validate_media_verb(verb)
        clean_app = clean_optional_str(app)
        self.media_commands.append((clean_verb, clean_app))
        self.ops.append(("control_media", (clean_verb, clean_app)))

    def get_media_state(self, apps: list[str]) -> tuple[str | None, str | None]:
        return self.media_state
