"""配置模型 (pydantic): settings.yaml + keymap.yaml 的强类型加载与校验。

未来的 UI 直接读写同一份结构 (REST /api/v1/config 返回此模型 JSON),
所以字段命名与嵌套即 API 契约——改动请同步版本号。
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from .device.lights import parse_hex_color
from .host_system import normalize_hotkey, validate_http_url

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

# 旧 `media.control{cmd}` → 独立媒体动作 的加载期迁移映射 (version:1 兼容)。
_LEGACY_MEDIA_CMD_MAP: dict[str, str] = {
    "play": "media.play",
    "pause": "media.pause",
    "play_pause": "media.play_pause",
    "next": "media.next",
    "previous": "media.previous",
    "stop": "media.stop",
    "volume.up": "media.volume_up",
    "volume.down": "media.volume_down",
    "volume.mute": "media.volume_mute_toggle",
}
# 播放类动作才接受 `app` 参数; 音量类动作作用于系统输出, 迁移时丢弃 `app`/`cmd`。
_PLAYBACK_ACTIONS: set[str] = {
    "media.play", "media.pause", "media.play_pause",
    "media.next", "media.previous", "media.stop",
}


def _migrate_legacy_media_step(step: dict[str, Any]) -> dict[str, Any]:
    """把旧格式的 media.control 步骤改写为独立媒体动作; 未知 cmd 抛错保持配置严格。"""
    if step.get("action") != "media.control":
        return step
    params = step.get("params")
    if not isinstance(params, dict):
        raise ValueError("media.control 参数必须是一个对象")
    cmd = params.get("cmd")
    if not isinstance(cmd, str):
        raise ValueError("media.control 参数 cmd 必须是字符串")
    new_action = _LEGACY_MEDIA_CMD_MAP.get(cmd)
    if new_action is None:
        raise ValueError(f"media.control 未知命令 {cmd!r}: 已迁移为独立媒体动作")
    new_params: dict[str, Any] = {}
    app = params.get("app")
    if new_action in _PLAYBACK_ACTIONS and isinstance(app, str) and app:
        new_params["app"] = app
    logging.getLogger(__name__).info("keymap 迁移: media.control[%s] → %s", cmd, new_action)
    return {"action": new_action, "params": new_params}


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


def _validate_hex_color(value: Any, field_name: str) -> str:
    """校验 #RRGGBB 十六进制颜色并规范化为大写。"""
    if not isinstance(value, str) or not _HEX_COLOR_RE.match(value):
        raise ValueError(f"{field_name} 必须是 #RRGGBB 格式")
    parse_hex_color(value)
    return value.upper()


class LedHotUpdate(BaseModel):
    idle_color: str

    @field_validator("idle_color")
    @classmethod
    def _validate_color(cls, v: str) -> str:
        return _validate_hex_color(v, "idle_color")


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

        from .actions import get_action

        cls = get_action(self.action)
        if cls is None:
            return self
        for pname, pspec in cls.schema.items():
            if pname not in self.params:
                continue
            val = self.params[pname]
            if pspec.get("type") == "string":
                if val is not None and not isinstance(val, str):
                    raise ValueError(f"{self.action}.{pname} 必须是字符串")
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


class DictationLedConfig(BaseModel):
    """macOS 语音听写灯光配置 (非 macOS 宿主运行时忽略)。"""

    enabled: bool = False
    active_color: str = "#FF3B30"
    end_flash_enabled: bool = False
    end_flash_color: str = "#34C759"
    end_flash_ms: int = Field(default=400, ge=100, le=5000)

    @field_validator("active_color")
    @classmethod
    def _validate_active_color(cls, v: Any) -> str:
        return _validate_hex_color(v, "active_color")

    @field_validator("end_flash_color")
    @classmethod
    def _validate_end_flash_color(cls, v: Any) -> str:
        return _validate_hex_color(v, "end_flash_color")

    @field_validator("end_flash_ms", mode="before")
    @classmethod
    def _reject_bool_ms(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("end_flash_ms 必须是 100..5000 之间的整数")
        return v


class KeymapConfig(BaseModel):
    version: int = 1
    profiles: dict[str, Profile] = Field(default_factory=dict)
    led: list[LedRule] = Field(default_factory=list)
    dictation_led: DictationLedConfig = Field(default_factory=DictationLedConfig)

    @field_validator("dictation_led", mode="before")
    @classmethod
    def _default_if_none(cls, v: Any) -> Any:
        return DictationLedConfig() if v is None else v

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_media_control(cls, data: Any) -> Any:
        """加载期把旧 `media.control{cmd}` 步骤规范化为独立媒体动作。"""
        if not isinstance(data, dict):
            return data
        profiles = data.get("profiles")
        if not isinstance(profiles, dict):
            return data
        for profile in profiles.values():
            if not isinstance(profile, dict):
                continue
            keys = profile.get("keys")
            if not isinstance(keys, dict):
                continue
            for binding in keys.values():
                if not isinstance(binding, dict):
                    continue
                for trigger in ("on_press", "on_long_press", "on_double_press"):
                    steps = binding.get(trigger)
                    if not isinstance(steps, list):
                        continue
                    binding[trigger] = [
                        _migrate_legacy_media_step(step) if isinstance(step, dict) else step
                        for step in steps
                    ]
        return data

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
