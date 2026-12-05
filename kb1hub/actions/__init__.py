"""动作系统导出。导入本包即完成内置动作注册。"""

from ..actions.base import Action, ActionContext, ActionResult
from ..actions.registry import action_schemas, get_action, register_action

from ..actions import builtin as _builtin  # noqa: F401  (触发注册)

__all__ = [
    "Action",
    "ActionContext",
    "ActionResult",
    "action_schemas",
    "get_action",
    "register_action",
    "_builtin",
]
