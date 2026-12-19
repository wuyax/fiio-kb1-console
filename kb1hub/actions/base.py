"""动作抽象: 未来 UI 从 registry 的 schema 渲染表单, 每个动作为一个插件。

约定:
  - name/schema/title 是给 UI 的契约 (API /api/v1/actions);
  - run(ctx, params) 是执行入口, ctx 只暴露引擎提供的白名单能力;
  - 新增内置动作 = 在 builtin.py 加一个类 + @register_action。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..platform.base import normalize_platform_id

if TYPE_CHECKING:
    from ..engine import Engine
    from ..events import Event


@dataclass(slots=True)
class ActionContext:
    event: "Event"
    engine: "Engine"


class ActionResult:
    def __init__(self, ok: bool = True, message: str = ""):
        self.ok = ok
        self.message = message


class Action(ABC):
    name: str = ""
    title: str = ""
    description: str = ""
    # UI 分组与排序元数据 (经 action_schemas() 下发给表单): group 为空表示未分组。
    group: str = ""
    order: int = 0
    # 平台作用域 (为空元组表示跨平台支持; 如 ("darwin",) 表示仅限 macOS)。
    platforms: tuple[str, ...] = ()
    # params schema (JSON Schema 子集): 未来 UI 据此渲染表单
    schema: dict[str, Any] = {}

    @classmethod
    def is_supported_on(cls, platform: str) -> bool:
        """判断当前动作是否支持指定宿主平台。"""
        if not cls.platforms:
            return True
        return normalize_platform_id(platform) in cls.platforms

    @abstractmethod
    def run(self, ctx: ActionContext, params: dict[str, Any]) -> ActionResult:
        raise NotImplementedError
