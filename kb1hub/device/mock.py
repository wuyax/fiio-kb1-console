"""内存假设备: 无硬件环境下驱动引擎/测试协议收发。"""

from __future__ import annotations

import queue
import threading
from typing import Any

from . import protocol


class FakeKb1:
    """实现 Kb1Hid 同款接口的最小替代。

    - write_cmd: 记录到 sink(list/queue)
    - 可脚本化 read 返回 (每包一次 pop)
    - 线程安全
    """

    def __init__(self, responses: list[bytes] | None = None):
        self.sink: queue.Queue[bytes] = queue.Queue()
        self._responses: queue.Queue[bytes] = queue.Queue()
        for r in responses or []:
            self._responses.put(r)
        self.closed = False

    # ---- 写 ----
    def write(self, buf: bytes) -> int:
        self.sink.put(bytes(buf))
        return len(buf)

    def write_cmd(self, cmd, index=0, data=b"", *, report_id=0x21, size=64) -> None:
        pkt = protocol.build_v2_packet(
            cmd, index, data, report_id=report_id, size=size
        )
        self.write(pkt)

    # ---- 读 ----
    def read(self, timeout_ms: int = 500) -> bytes | None:
        try:
            return self._responses.get(timeout=timeout_ms / 1000)
        except queue.Empty:
            return None

    def query_cmd(
        self,
        cmd,
        index: int = 0,
        data: bytes = b"",
        *,
        report_id: int = 0x21,
        size: int = 64,
        timeout_ms: int = 200,
    ) -> protocol.V2Response | None:
        self.write_cmd(cmd, index, data, report_id=report_id, size=size)
        try:
            raw = self._responses.get_nowait()
        except queue.Empty:
            return None
        return protocol.parse_v2_packet(raw)

    def close(self) -> None:
        self.closed = True

    @property
    def is_open(self) -> bool:
        return not self.closed

    # ---- 测试辅助 ----
    def push_response(self, pkt: bytes) -> None:
        self._responses.put(pkt)

    def drain(self) -> list[bytes]:
        out: list[bytes] = []
        while not self.sink.empty():
            out.append(self.sink.get_nowait())
        return out
