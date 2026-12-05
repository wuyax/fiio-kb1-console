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

from pathlib import Path
from typing import Any

from . import protocol

DEFAULT_PAYLOAD_FILE = "config/led_payload.yaml"


class LedCalibrationRequired(RuntimeError):
    pass


class LedPayloadProfile:
    """从 led_payload.yaml 加载的校准表。"""

    def __init__(self, mapping: dict[str, Any] | None = None):
        self.mapping: dict[str, Any] = mapping or {}
        self.kind = self.mapping.get("light_payload", {})

    @classmethod
    def load(cls, path: str | Path | None = None) -> "LedPayloadProfile":
        p = Path(path) if path else Path(DEFAULT_PAYLOAD_FILE)
        if not p.exists():
            return cls()
        import yaml

        return cls(yaml.safe_load(p.read_text(encoding="utf-8")) or {})


def build_light_payload(
    profile: LedPayloadProfile,
    rgb: tuple[int, int, int],
    brightness: int = 255,
) -> tuple[int, bytes]:
    """返回 (index, payload)。未校准则抛异常。

    预留两种载荷形态 (待抓包确认):
      - 直接色:  data = [r,g,b] 或 [brightness,r,g,b]
      - 调色板:  先 PALETTE(0x12) 写入色表, LIGHT(0x11) 引用色表号
    """
    kind = profile.kind
    if not kind:
        raise LedCalibrationRequired(
            "LED 载荷未校准。请使用 `kb1hub sniff` 抓取官方配置工具的"
            "灯光报文, 写入 config/led_payload.yaml (键: light_payload)。"
        )
    r, g, b = rgb
    if kind.get("mode") in (None, "direct"):
        order = kind.get("order", "rgb")  # 如 rgb/bgr/brgb
        channels = {"r": r, "g": g, "b": b, "brightness": brightness}
        data = bytes(channels[c] for c in order)
        return int(kind.get("index", 0)), data
    if kind.get("mode") == "palette":
        pal = kind.get("palette", {})
        idx = int(pal.get("index", 1))
        entry = bytes(channels[c] for c in pal.get("entry_order", "rgb"))
        return idx, entry
    raise LedCalibrationRequired(f"未知 light_payload.mode: {kind.get('mode')}")


# 兼容便捷入口: 未校准快速失败
def build_static_color_payload(rgb, brightness=255):
    return build_light_payload(LedPayloadProfile(), rgb, brightness)
