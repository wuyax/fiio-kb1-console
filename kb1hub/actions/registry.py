"""动作注册表: name -> Action 类; 未来 UI 依赖 action_schemas() 生成配置表单。"""

from __future__ import annotations

from typing import Any

from .base import Action

_REGISTRY: dict[str, type[Action]] = {}


def register_action(cls: type[Action]) -> type[Action]:
    _REGISTRY[cls.name] = cls
    return cls


def get_action(name: str) -> type[Action] | None:
    return _REGISTRY.get(name)


# 分组显示顺序 (组名 -> 优先级; 未列入的组排最后)。
_GROUP_ORDER: dict[str, int] = {
    "媒体": 0,
    "输入与快捷": 1,
    "应用与命令": 2,
    "层与流程": 3,
    "灯光": 4,
}


def action_schemas() -> list[dict[str, Any]]:
    """给未来 UI: 全部动作及其参数表单定义 (按 组→组内顺序→名称 排序)。"""
    out = []
    for cls in _REGISTRY.values():
        out.append(
            {
                "name": cls.name,
                "title": cls.title,
                "description": cls.description,
                "group": cls.group,
                "order": cls.order,
                "params": cls.schema,
            }
        )
    return sorted(
        out,
        key=lambda d: (_GROUP_ORDER.get(d["group"], 99), d["order"], d["name"]),
    )
