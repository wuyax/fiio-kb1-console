"""SayoDevice 厂商 HID 协议 (API v2)。

报文格式已从官方开源代码 (SayoGroup/SayoDeviceStreamingAssistant) 与
社区逆向文档 (khang06, SayoDevice O3C) 核对:

v2 (64B 报告):
  [0]=report_id(0x21) [1]=echo [2:4]=uint16 LE 校验和 [4:6]=uint16 LE 长度
  [6]=cmd [7]=index [8:8+len-4]=data, 补零到报告长度
校验和 = 把整包(含补零, 校验和字段先清零)按 16 位小端字累加, 取低 16 位。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

REPORT_ID_NORMAL = 0x21      # 64B, UsagePage 0xFF11
REPORT_ID_HIGHSPEED = 0x22   # 1024B, UsagePage 0xFF12
REPORT_ID_V1 = 0x02          # 64B, UsagePage 0xFF00 (API v1)

# 官方 web 配置 UI 使用的 echo 值 (设备似乎不校验, 保持取值一致即可)
DEFAULT_ECHO = 0x03


class Cmd(IntEnum):
    """API v2 命令表 (来自官方 web UI 前端历次逆向)。"""

    INFO = 0x00
    DEVICE_NAME = 0x01
    SYS_INFO = 0x02
    SETTING = 0x03
    BLE = 0x04
    DEVICE_LOCK = 0x05
    DEVICE_UNLOCK = 0x06
    SAVE = 0x0D
    SYS_CONTROL = 0x0E
    KEY = 0x10            # 键位映射配置
    LIGHT = 0x11          # 灯光
    PALETTE = 0x12        # 调色板
    SCRIPT_PREVIEW = 0x19
    SCRIPT_STEP = 0x1A
    KEY_STATUS = 0x1E     # 按键状态上报
    KEY_DATA = 0x1F       # 按键数据
    IMAGE = 0x20
    SCREEN_START = 0x21
    SCREEN_MAIN = 0x22
    SCREEN_SLEEP = 0x23
    DISPLAY = 0x25


class ProtocolError(ValueError):
    pass


def checksum16(buf: bytes) -> int:
    """16 位小端字累加和 (要求 len(buf) 为偶数)。"""
    if len(buf) % 2:
        raise ProtocolError("checksum requires even-length buffer")
    total = 0
    for i in range(0, len(buf), 2):
        total += buf[i] | (buf[i + 1] << 8)
    return total & 0xFFFF


def build_v2_packet(
    cmd: int | Cmd,
    index: int = 0,
    data: bytes = b"",
    *,
    report_id: int = REPORT_ID_NORMAL,
    echo: int = DEFAULT_ECHO,
    size: int = 64,
) -> bytes:
    """组装 v2 报文 (report_id/echo/checksum/len/cmd/index + data, 补零到 size)。"""
    length = 4 + len(data)
    if length > size - 4:
        raise ProtocolError(f"payload too large: {len(data)}B > {size - 8}B")
    buf = bytearray(size)
    buf[0] = report_id
    buf[1] = echo & 0xFF
    buf[4] = length & 0xFF
    buf[5] = (length >> 8) & 0xFF
    buf[6] = int(cmd) & 0xFF
    buf[7] = index & 0xFF
    buf[8 : 8 + len(data)] = data
    cs = checksum16(bytes(buf))
    buf[2] = cs & 0xFF
    buf[3] = (cs >> 8) & 0xFF
    return bytes(buf)


@dataclass(frozen=True, slots=True)
class V2Response:
    report_id: int
    echo: int
    checksum: int
    cmds: tuple[tuple[int, int, bytes], ...]  # (cmd, index, data)


def parse_v2_packet(pkt: bytes) -> V2Response:
    """解析设备返回的报告 (可能含多个连续命令, 尾部补零被忽略)。"""
    if len(pkt) < 8:
        raise ProtocolError("packet too short")
    report_id, echo = pkt[0], pkt[1]
    checksum = pkt[2] | (pkt[3] << 8)
    body = pkt[4:]
    cmds: list[tuple[int, int, bytes]] = []
    off = 0
    while off + 4 <= len(body):
        length = body[off] | (body[off + 1] << 8)
        if length < 4 or length > len(body) - off:
            break  # 尾部补零
        cmd, index = body[off + 2], body[off + 3]
        cmds.append((cmd, index, bytes(body[off + 4 : off + length])))
        off += (length + 3) & ~3
    return V2Response(report_id, echo, checksum, tuple(cmds))


def parse_info_fn(data: bytes) -> int | None:
    """从 INFO (0x00) 应答数据区解析当前激活的 Fn 层号 (0..4)。"""
    if len(data) < 10:
        return None
    fn = data[9]
    return fn if 0 <= fn <= 4 else None
