"""未知宿主操作系统安全降级适配器。"""

from __future__ import annotations

from .base import PlatformInfo, _UnimplementedHostSystem, hid_permission_hint


class UnsupportedHostSystem(_UnimplementedHostSystem):
    """当运行在尚未支持的操作系统上时提供安全降级，避免引擎崩溃。"""

    def __init__(self, platform_name: str = "other") -> None:
        self._raw_platform = platform_name

    def _not_implemented_message(self, op: str) -> str:
        return f"当前操作系统 ({self._raw_platform}) 暂不支持宿主操作: {op}"

    def platform_info(self) -> PlatformInfo:
        return PlatformInfo(
            platform="other",
            display_name="Other",
            hid_permission_hint=hid_permission_hint("other"),
        )
