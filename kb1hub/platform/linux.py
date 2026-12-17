"""Linux 桌面宿主系统适配器预留骨架 (Phase 3 待实现)。"""

from __future__ import annotations

from .base import PlatformInfo, _UnimplementedHostSystem, hid_permission_hint


class LinuxHostSystem(_UnimplementedHostSystem):
    """Linux (X11/Wayland) 宿主系统适配器骨架。"""

    _not_implemented_prefix = "Linux 宿主系统适配将在 Phase 3 实现"

    def platform_info(self) -> PlatformInfo:
        return PlatformInfo(
            platform="linux",
            display_name="Linux",
            hid_permission_hint=hid_permission_hint("linux"),
        )
