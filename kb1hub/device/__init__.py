"""硬件抽象层导出。"""

from .hid import (
    Interface,
    Kb1Busy,
    Kb1Disconnected,
    Kb1Error,
    Kb1Hid,
    Kb1NotFound,
    Kb1PermissionError,
    USAGE_CONSUMER,
    USAGE_V1,
    USAGE_V2_NORMAL,
    enumerate_kb1,
    find_interface,
    open_kb1_v2,
)
from .lights import LedController, parse_hex_color
from .mock import FakeKb1

__all__ = [
    "Interface",
    "Kb1Busy",
    "Kb1Disconnected",
    "Kb1Error",
    "Kb1Hid",
    "Kb1NotFound",
    "Kb1PermissionError",
    "USAGE_CONSUMER",
    "USAGE_V1",
    "USAGE_V2_NORMAL",
    "enumerate_kb1",
    "find_interface",
    "open_kb1_v2",
    "LedController",
    "parse_hex_color",
    "FakeKb1",
]
