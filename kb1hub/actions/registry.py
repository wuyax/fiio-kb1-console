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


def action_schemas() -> list[dict[str, Any]]:
    """给未来 UI: 全部动作及其参数表单定义。"""
    out = []
    for cls in _REGISTRY.values():
        out.append(
            {
                "name": cls.name,
                "title": cls.title,
                "description": cls.description,
                "params": cls.schema,
            }
        )
    return sorted(out, key=lambda d: d["name"])
