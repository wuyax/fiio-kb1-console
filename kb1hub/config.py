"""配置模型 (pydantic): settings.yaml + keymap.yaml 的强类型加载与校验。

未来的 UI 直接读写同一份结构 (REST /api/v1/config 返回此模型 JSON),
所以字段命名与嵌套即 API 契约——改动请同步版本号。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from .device.lights import parse_hex_color
from .host_system import normalize_hotkey, validate_http_url

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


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
    poll_interval_s: float = Field(default=1.0, ge=0.2, le=30.0)


class LedConfig(BaseModel):
    profile: str = "kb1-unknown"
    idle_color: str = "#000000"


class GesturesConfig(BaseModel):
    long_press_ms: int = Field(default=450, ge=100, le=5000)
    double_press_ms: int = Field(default=300, ge=100, le=2000)


class ApiConfig(BaseModel):
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8765


class LogConfig(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class LedHotUpdate(BaseModel):
    idle_color: str

    @field_validator("idle_color")
    @classmethod
    def _validate_color(cls, v: str) -> str:
        if not _HEX_COLOR_RE.match(v):
            raise ValueError("idle_color 必须是 #RRGGBB 格式")
        parse_hex_color(v)
        return v.upper()


class HotSettingsUpdate(BaseModel):
    """允许通过 WebUI 热修改并持久化的配置子集 (不含 device/api/led.profile)。"""

    media: Optional[MediaConfig] = None
    led: Optional[LedHotUpdate] = None
    gestures: Optional[GesturesConfig] = None
    log: Optional[LogConfig] = None


class Settings(BaseModel):
    device: DeviceConfig = Field(default_factory=DeviceConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    led: LedConfig = Field(default_factory=LedConfig)
    gestures: GesturesConfig = Field(default_factory=GesturesConfig)
    api: ApiConfig = Field(default_factory=ApiConfig)
    log: LogConfig = Field(default_factory=LogConfig)

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Settings":
        return cls.model_validate(_load_yaml(path))

    def save_yaml(self, path: str | Path) -> None:
        """原子写回 settings.yaml 配置文件。"""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
        payload = yaml.safe_dump(
            self.model_dump(mode="json"),
            allow_unicode=True,
            sort_keys=False,
        )
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)


# ─────────────────────────── keymap ───────────────────────────


class KeyAction(BaseModel):
    action: str
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_action_params(self) -> "KeyAction":
        if self.action == "keyboard.hotkey":
            raw = self.params.get("keys", "")
            if not isinstance(raw, str):
                raise ValueError("keyboard.hotkey 参数 keys 必须是字符串")
            normalize_hotkey(raw)
        elif self.action == "open_url":
            raw_url = self.params.get("url", "")
            if not isinstance(raw_url, str):
                raise ValueError("open_url 参数 url 必须是字符串")
            validate_http_url(raw_url)
            browser = self.params.get("browser")
            if browser is not None and not isinstance(browser, str):
                raise ValueError("open_url 参数 browser 必须是字符串")
        elif self.action == "type_text":
            text = self.params.get("text", "")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("type_text 参数 text 不能为空")
            mode = self.params.get("mode")
            if mode is not None and (not isinstance(mode, str) or mode not in ("paste", "type")):
                raise ValueError(f"type_text 参数 mode 非法: {mode!r} (应为 paste 或 type)")

        from .actions import get_action

        cls = get_action(self.action)
        if cls is None:
            return self
        for pname, pspec in cls.schema.items():
            if pname not in self.params:
                continue
            val = self.params[pname]
            if pspec.get("type") == "integer":
                if isinstance(val, bool) or not isinstance(val, int):
                    raise ValueError(f"{self.action}.{pname} 必须是整数")
                if "min" in pspec and val < pspec["min"]:
                    raise ValueError(f"{self.action}.{pname} 不能小于 {pspec['min']}")
                if "max" in pspec and val > pspec["max"]:
                    raise ValueError(f"{self.action}.{pname} 不能大于 {pspec['max']}")
            enum_opts = pspec.get("enum")
            if enum_opts is not None:
                if not isinstance(val, str) or val not in enum_opts:
                    raise ValueError(f"{self.action}.{pname} 无效选项: {val!r}")
        return self

    def dump_ui(self) -> dict[str, Any]:
        """给未来 UI 的形态 (API 契约)。"""
        return {"action": self.action, "params": self.params}


class KeyBinding(BaseModel):
    on_press: list[KeyAction] = Field(default_factory=list)
    on_long_press: list[KeyAction] = Field(default_factory=list)
    on_double_press: list[KeyAction] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.on_press or self.on_long_press or self.on_double_press)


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

    def save_yaml(self, path: str | Path) -> None:
        """原子写回 YAML 配置文件。"""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
        payload = yaml.safe_dump(
            self.model_dump(mode="json"),
            allow_unicode=True,
            sort_keys=False,
        )
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, target)

    def resolve(self, profile: str = "default") -> Profile:
        if profile not in self.profiles:
            return self.profiles.get("default", Profile())
        return self.profiles[profile]

    def resolve_binding(self, key: str, profile: str = "default") -> Optional[KeyBinding]:
        """按目标层查找按键绑定，未配置时回退 default 层。"""
        prof = self.profiles.get(profile)
        if prof is not None and key in prof.keys:
            return prof.keys[key]
        if profile != "default":
            default_prof = self.profiles.get("default")
            if default_prof is not None and key in default_prof.keys:
                return default_prof.keys[key]
        return None
