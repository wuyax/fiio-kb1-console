"""宿主操作系统边界包: 工厂分派、协议定义与平台校验器。"""

from __future__ import annotations

import sys

from .base import (
    ACCESSIBILITY_ERROR_MSG,
    DEFAULT_DND_SHORTCUT_NAME,
    DND_SETUP_GUIDANCE,
    FakeHostSystem,
    HostSystem,
    PermissionStatus,
    PlatformId,
    PlatformInfo,
    hid_permission_hint,
    normalize_platform_id,
)
from .darwin import MacHostSystem
from .linux import LinuxHostSystem
from .unsupported import UnsupportedHostSystem
from .validators import (
    clean_optional_str,
    format_hotkey,
    normalize_hotkey,
    resolve_hotkey_for_platform,
    resolve_hotkey_modifiers,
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
from .windows import WinHostSystem


def create_host_system(platform_name: str | None = None) -> HostSystem:
    """按运行平台创建对应的 HostSystem 适配器。"""
    raw = (platform_name if platform_name is not None else sys.platform).lower()
    plat = normalize_platform_id(raw)
    if plat == "darwin":
        return MacHostSystem()
    if plat == "win32":
        return WinHostSystem()
    if plat == "linux":
        return LinuxHostSystem()
    return UnsupportedHostSystem(raw)


__all__ = [
    "ACCESSIBILITY_ERROR_MSG",
    "DEFAULT_DND_SHORTCUT_NAME",
    "DND_SETUP_GUIDANCE",
    "FakeHostSystem",
    "HostSystem",
    "LinuxHostSystem",
    "MacHostSystem",
    "PermissionStatus",
    "PlatformId",
    "PlatformInfo",
    "UnsupportedHostSystem",
    "WinHostSystem",
    "clean_optional_str",
    "create_host_system",
    "format_hotkey",
    "hid_permission_hint",
    "normalize_hotkey",
    "normalize_platform_id",
    "resolve_hotkey_for_platform",
    "resolve_hotkey_modifiers",
    "validate_app_name",
    "validate_brightness_direction",
    "validate_clipboard_text",
    "validate_http_url",
    "validate_media_verb",
    "validate_mouse_click",
    "validate_mouse_scroll",
    "validate_shortcut_name",
    "validate_type_text",
    "validate_volume_op",
]
