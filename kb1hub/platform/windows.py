"""Windows 宿主系统适配器预留骨架 (Phase 2 待实现)。"""

from __future__ import annotations

from .base import PlatformInfo, _UnimplementedHostSystem, hid_permission_hint


class WinHostSystem(_UnimplementedHostSystem):
    """Windows 10/11 宿主系统适配器骨架。"""

    _not_implemented_prefix = "Windows 宿主系统适配将在 Phase 2 实现"

    def platform_info(self) -> PlatformInfo:
        return PlatformInfo(
            platform="win32",
            display_name="Windows",
            hid_permission_hint=hid_permission_hint("win32"),
        )
