"""LED 载荷构建器。

现状: KB1 (SayoDevice 2x6F 家族) 的 LIGHT/PALETTE 载荷**尚未公开文档化**。
v2 报文头 (<report_id>/<echo>/<checksum16>/<len>/<cmd>/<index>) 已确认,
但 cmd=0x11 (LIGHT) 的数据区布局未知。

因此设计成一个可校准的构建器:
1. `config/led_payload.yaml` 提供时 -> 按表组装 (校准完成即用)
2. 缺表时 -> 抛 LedCalibrationRequired, 提示用 `kb1hub sniff` 抓包校准

校准来源: 官方 FiiO/SayoDevice Windows 配置工具改一次静态颜色,
抓 USB HID 输出报告, 把 0x21 报文录入 led_payload.yaml。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from . import protocol

DEFAULT_PAYLOAD_FILE = "config/led_payload.yaml"
_PACKAGE_DEFAULT_PAYLOAD = (
    Path(__file__).resolve().parent.parent.parent / "config" / "led_payload.yaml"
)


class LedCalibrationRequired(RuntimeError):
    pass


class LedPayloadProfile:
    """从 led_payload.yaml 加载的校准表。"""

    def __init__(self, mapping: dict[str, Any] | None = None):
        self.mapping: dict[str, Any] = mapping or {}
        self.kind = self.mapping.get("light_payload", {})

    @classmethod
    def _resolve_default_path(cls) -> Path:
        env_dir = os.environ.get("KB1HUB_CONFIG")
        if env_dir:
            candidate = Path(env_dir) / "led_payload.yaml"
            if candidate.exists():
                return candidate
        cwd_candidate = Path(DEFAULT_PAYLOAD_FILE)
        if cwd_candidate.exists():
            return cwd_candidate
        return _PACKAGE_DEFAULT_PAYLOAD

    @classmethod
    def load(cls, path: str | Path | None = None) -> "LedPayloadProfile":
        p = Path(path) if path else cls._resolve_default_path()
        if not p.exists():
            return cls()
        import yaml

        return cls(yaml.safe_load(p.read_text(encoding="utf-8")) or {})


def _channels(rgb: tuple[int, int, int], brightness: int) -> dict[str, int]:
    r, g, b = rgb
    return {"r": r & 0xFF, "g": g & 0xFF, "b": b & 0xFF, "brightness": brightness & 0xFF}


def build_per_led_payloads(
    profile: LedPayloadProfile,
    led_colors: dict[int, tuple[int, int, int]],
    default_rgb: tuple[int, int, int] = (0, 0, 0),
    brightness: int = 255,
) -> list[tuple[int, bytes]]:
    """按每颗 LED 索引分别填充 RGB 颜色并返回 [(index, payload), ...]。"""
    kind = profile.kind
    if not kind:
        raise LedCalibrationRequired(
            "LED 载荷未校准。请使用 `kb1hub sniff` 抓取官方配置工具的"
            "灯光报文, 写入 config/led_payload.yaml (键: light_payload)。"
        )
    mode = kind.get("mode")

    if mode == "template":
        leds = kind.get("leds") or []
        if not leds:
            raise LedCalibrationRequired("light_payload.mode=template 缺少 leds 列表")
        length = int(kind.get("length", 56))
        r_off = int(kind.get("r_offset", 0x14))
        g_off = int(kind.get("g_offset", 0x15))
        b_off = int(kind.get("b_offset", 0x16))
        bright_off = kind.get("brightness_offset")
        layer_count = int(kind.get("layer_count", 1))
        layer_offset = int(kind.get("layer_offset", 0x10))
        layer_stride = int(kind.get("layer_stride", 8))
        out: list[tuple[int, bytes]] = []
        for entry in leds:
            idx = int(entry["index"])
            channels = _channels(led_colors.get(idx, default_rgb), brightness)
            raw = bytes.fromhex(str(entry.get("template", "")).replace(" ", ""))
            buf = bytearray(length)
            buf[: len(raw)] = raw[:length]
            buf[r_off] = channels["r"]
            buf[g_off] = channels["g"]
            buf[b_off] = channels["b"]
            if bright_off is not None:
                buf[int(bright_off)] = max(0, min(100, round(brightness * 100 / 255)))
            if layer_count > 1:
                slot_bytes = bytes(buf[layer_offset : layer_offset + layer_stride])
                for slot in range(1, layer_count):
                    start = layer_offset + slot * layer_stride
                    if start + layer_stride <= length:
                        buf[start : start + layer_stride] = slot_bytes
            out.append((idx, bytes(buf)))
        return out

    if mode in (None, "direct"):
        idx = int(kind.get("index", 0))
        channels = _channels(led_colors.get(idx, default_rgb), brightness)
        order = kind.get("order", "rgb")  # 如 rgb/bgr/brgb
        data = bytes(channels[c] for c in order)
        return [(idx, data)]

    if mode == "palette":
        pal = kind.get("palette", {})
        idx = int(pal.get("index", 1))
        channels = _channels(led_colors.get(idx, default_rgb), brightness)
        entry = bytes(channels[c] for c in pal.get("entry_order", "rgb"))
        return [(idx, entry)]

    raise LedCalibrationRequired(f"未知 light_payload.mode: {mode}")


def build_light_payloads(
    profile: LedPayloadProfile,
    rgb: tuple[int, int, int],
    brightness: int = 255,
) -> list[tuple[int, bytes]]:
    """返回 [(index, payload), ...]。未校准则抛 LedCalibrationRequired。

    支持三种载荷形态:
      - template: 按 led_payload.leds 每颗灯模板填入 R/G/B (56B SayoDevice API v2 布局)
      - direct:   data = [order 指定的通道字节]
      - palette:  色表条目载荷
    """
    return build_per_led_payloads(profile, {}, default_rgb=rgb, brightness=brightness)


def build_light_payload(
    profile: LedPayloadProfile,
    rgb: tuple[int, int, int],
    brightness: int = 255,
) -> tuple[int, bytes]:
    """兼容单灯入口: 返回第一条 (index, payload)。"""
    return build_light_payloads(profile, rgb, brightness)[0]


# 兼容便捷入口: 未校准快速失败
def build_static_color_payload(rgb, brightness=255):
    return build_light_payload(LedPayloadProfile(), rgb, brightness)
