"""hidapi 封装: 枚举/打开 KB1 并对厂商 HID 通道收发。

处理两类已知坑:
- macOS TCC: 键盘类设备被系统判定为"键盘", 打开需要
  『系统设置 → 隐私与安全性 → 输入监视/辅助功能』授权;
- hidapi 在 macOS 上按 usage_page 分别暴露同一 USB 接口下的多个顶层集合。
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import hid

from ..platform import hid_permission_hint
from . import protocol

logger = logging.getLogger(__name__)

VID = 0x8089
PID = 0x0008

USAGE_V2_NORMAL = (0xFF11, 0x02)   # ReportID 0x21, 64B
USAGE_V1 = (0xFF00, 0x01)          # ReportID 0x02, 64B
USAGE_CONSUMER = (0x000C, 0x01)    # 多媒体/消费控制 (读按键/音量事件用)


class Kb1Error(Exception):
    """设备相关错误基类。"""


class Kb1PermissionError(Kb1Error):
    hint = hid_permission_hint()

    def __init__(self, message: str | None = None) -> None:
        self.hint = hid_permission_hint()
        super().__init__(message or self.hint)


class Kb1NotFound(Kb1Error):
    pass


class Kb1Busy(Kb1Error):
    """接口被其它进程独占 (例如 FiiO/Sayo 官方配置工具正在运行)。"""


class Kb1Disconnected(Kb1Error):
    """设备已断开或句柄因锁屏/休眠失效。"""


@dataclass(frozen=True, slots=True)
class Interface:
    path: bytes
    usage_page: int
    usage: int
    interface_number: int

    @property
    def key(self) -> tuple[int, int]:
        return (self.usage_page, self.usage)


def enumerate_kb1(vid: int = VID, pid: int = PID) -> list[Interface]:
    out: list[Interface] = []
    for d in hid.enumerate(vid, pid):
        out.append(
            Interface(
                path=d["path"],
                usage_page=d["usage_page"],
                usage=d["usage"],
                interface_number=d.get("interface_number", -1),
            )
        )
    return out


def find_interface(
    interfaces: list[Interface], kind: str = "v2"
) -> Interface | None:
    want_map = {
        "v2": USAGE_V2_NORMAL,
        "v1": USAGE_V1,
        "consumer": USAGE_CONSUMER,
    }
    want = want_map.get(kind)
    if want is None:
        return None
    for it in interfaces:
        if it.key == want:
            return it
    return None


_darwin_non_exclusive_set = False


def _set_darwin_non_exclusive() -> None:
    """关闭 macOS hidapi 默认独占模式 (kIOHIDOptionsTypeSeizeDevice),
    避免打开厂商通道 / 消费控制接口时拦截系统原生多媒体按键。
    """
    global _darwin_non_exclusive_set
    if _darwin_non_exclusive_set or sys.platform != "darwin":
        return
    try:
        lib = ctypes.CDLL(hid.__file__)
        setter = getattr(lib, "hid_darwin_set_open_exclusive", None)
        if setter is not None:
            setter.argtypes = [ctypes.c_int]
            setter(0)
            _darwin_non_exclusive_set = True
            logger.debug("hid_darwin_set_open_exclusive(0) enabled")
    except Exception:
        logger.debug("无法设置 hid_darwin_set_open_exclusive(0)", exc_info=True)


class Kb1Hid:
    """打开一个 HID 顶层集合并暴露 write/read 原语。"""

    def __init__(self, interface: Interface | None = None):
        self._interface = interface
        self._dev: Any | None = None
        self._io_lock = threading.RLock()

    def open(self, interface: Interface | None = None) -> None:
        if interface is not None:
            self._interface = interface
        if self._interface is None:
            raise Kb1NotFound("未指定接口, 先调用 enumerate_kb1/find_interface")
        _set_darwin_non_exclusive()
        dev = hid.device()
        try:
            dev.open_path(self._interface.path)
        except OSError as exc:
            msg = str(exc).lower()
            # macOS 对键盘类设备最常见的拒绝就是 `open failed` (TCC),
            # 统一归为权限问题给出可执行指引。
            if "open failed" in msg or "permission" in msg or "denied" in msg or "permitted" in msg:
                raise Kb1PermissionError() from exc
            if "busy" in msg or "claimed" in msg:
                raise Kb1Busy(str(exc)) from exc
            raise Kb1Error(f"打开失败: {exc}") from exc
        self._dev = dev
        logger.debug(
            "opened %02x:%02x usage %04X:%04X",
            VID, PID, self._interface.usage_page, self._interface.usage,
        )

    @property
    def is_open(self) -> bool:
        return self._dev is not None

    def write(self, buf: bytes) -> int:
        with self._io_lock:
            if self._dev is None:
                raise Kb1Disconnected("设备未打开或已断开")
            try:
                # hidapi 首个字节为 report_id
                res = self._dev.write(buf)
            except (OSError, ValueError) as exc:
                self.close()
                raise Kb1Disconnected(f"HID 写入失败(锁屏/断开): {exc}") from exc
            if res < 0:
                self.close()
                raise Kb1Disconnected(f"HID 写入失败(ret={res})")
            return res

    def write_cmd(
        self,
        cmd: int | protocol.Cmd,
        index: int = 0,
        data: bytes = b"",
        *,
        report_id: int = protocol.REPORT_ID_NORMAL,
        size: int = 64,
    ) -> None:
        pkt = protocol.build_v2_packet(
            cmd, index, data, report_id=report_id, size=size
        )
        self.write(pkt)

    def read(self, timeout_ms: int = 500) -> bytes | None:
        with self._io_lock:
            if self._dev is None:
                raise Kb1Disconnected("设备未打开或已断开")
            try:
                self._dev.set_nonblocking(True)
                if timeout_ms <= 0:
                    raw = self._dev.read(1024)
                    return bytes(raw) if raw else None
                deadline = time.monotonic() + timeout_ms / 1000.0
                while True:
                    raw = self._dev.read(1024)
                    if raw:
                        return bytes(raw)
                    if time.monotonic() >= deadline:
                        return None
                    time.sleep(0.002)
            except (OSError, ValueError) as exc:
                self.close()
                raise Kb1Disconnected(f"HID 读取失败(锁屏/断开): {exc}") from exc

    def reopen(
        self,
        *,
        vid: int = VID,
        pid: int = PID,
        kind: str | None = None,
    ) -> bool:
        """关闭失效句柄并重新枚举打开同款接口。"""
        with self._io_lock:
            self.close()
            its = enumerate_kb1(vid, pid)
            if not its:
                return False
            if kind is not None:
                it = find_interface(its, kind)
            elif self._interface is not None:
                it = next((x for x in its if x.key == self._interface.key), None)
            else:
                it = None
            if it is None:
                return False
            try:
                self.open(it)
                return True
            except (Kb1Error, OSError):
                return False

    def query_cmd(
        self,
        cmd: int | protocol.Cmd,
        index: int = 0,
        data: bytes = b"",
        *,
        report_id: int = protocol.REPORT_ID_NORMAL,
        size: int = 64,
        timeout_ms: int = 200,
    ) -> protocol.V2Response | None:
        """发送一条命令并同步读取匹配 cmd 的应答 (跳过异步 0xFF 推送包)。"""
        want_cmd = int(cmd) & 0xFF
        with self._io_lock:
            while self.read(0):
                pass
            self.write_cmd(cmd, index, data, report_id=report_id, size=size)
            deadline = time.monotonic() + timeout_ms / 1000.0
            while True:
                rem_ms = max(0, int((deadline - time.monotonic()) * 1000))
                raw = self.read(rem_ms)
                if not raw:
                    return None
                try:
                    resp = protocol.parse_v2_packet(raw)
                except protocol.ProtocolError:
                    if time.monotonic() >= deadline:
                        return None
                    continue
                if any(c == want_cmd for c, _, _ in resp.cmds):
                    return resp
                if time.monotonic() >= deadline:
                    return None

    def close(self) -> None:
        with self._io_lock:
            if self._dev is not None:
                try:
                    self._dev.close()
                finally:
                    self._dev = None


def open_kb1_v2() -> Kb1Hid:
    """便利函数: 枚举并按 v2 通道自动打开。"""
    its = enumerate_kb1()
    if not its:
        raise Kb1NotFound("未找到 FiiO KB1, 请检查 USB 连接")
    it = find_interface(its, "v2")
    if it is None:
        raise Kb1NotFound("KB1 未暴露 v2 厂商通道")
    dev = Kb1Hid(it)
    dev.open()
    return dev
