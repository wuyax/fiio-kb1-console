"""配置模型 (pydantic): settings.yaml + keymap.yaml 的强类型加载与校验。

未来的 UI 直接读写同一份结构 (REST /api/v1/config 返回此模型 JSON),
所以字段命名与嵌套即 API 契约——改动请同步版本号。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator


def _load_yaml(path: str | Path) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: 顶层必须是映射")
    return data


# ─────────────────────────── settings ───────────────────────────


class DeviceConfig(BaseModel):
    vid: int = 0x8089
    pid: int = 0x0008
    interface: Literal["v2", "v1"] = "v2"

    @field_validator("vid", "pid", mode="before")
    @classmethod
    def _coerce_int(cls, v: Any) -> Any:
        return int(v, 0) if isinstance(v, str) else v


class MediaConfig(BaseModel):
    apps: list[str] = Field(default_factory=lambda: ["Music", "Spotify"])
    poll_interval_s: float = 1.0


class LedConfig(BaseModel):
    profile: str = "kb1-unknown"
    idle_color: str = "#000000"


class ApiConfig(BaseModel):
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8765


class LogConfig(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class Settings(BaseModel):
    device: DeviceConfig = Field(default_factory=DeviceConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    led: LedConfig = Field(default_factory=LedConfig)
    api: ApiConfig = Field(default_factory=ApiConfig)
    log: LogConfig = Field(default_factory=LogConfig)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Settings":
        return cls.model_validate(_load_yaml(path))


# ─────────────────────────── keymap ───────────────────────────


class KeyAction(BaseModel):
    action: str
    params: dict[str, Any] = Field(default_factory=dict)

    def dump_ui(self) -> dict[str, Any]:
        """给未来 UI 的形态 (API 契约)。"""
        return {"action": self.action, "params": self.params}


class KeyBinding(BaseModel):
    on_press: list[KeyAction] = Field(default_factory=list)


class Profile(BaseModel):
    keys: dict[str, KeyBinding] = Field(default_factory=dict)


class LedRule(BaseModel):
    when: dict[str, str]
    color: str


class KeymapConfig(BaseModel):
    version: int = 1
    profiles: dict[str, Profile] = Field(default_factory=dict)
    led: list[LedRule] = Field(default_factory=list)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "KeymapConfig":
        return cls.model_validate(_load_yaml(path))

    def resolve(self, profile: str = "default") -> Profile:
        if profile not in self.profiles:
            return self.profiles.get("default", Profile())
        return self.profiles[profile]
