"""事件模型与线程安全的事件总线。

所有状态源 (键盘/媒体/系统) 统一产出 Event, 引擎负责分发:
  - kind="key"   : key=键标识 (media.play_pause / K04 / knob.press ...)
  - kind="media" : state={"state": "playing|paused|stopped", "app": "Music"}
  - kind="system": 预留 (CPU/网络等, 未来)
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

Handler = Callable[["Event"], None]


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    key: Optional[str] = None
    state: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class EventBus:
    """简单线程安全订阅/分发; 处理器同步执行 (现阶段无需并发)。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: list[tuple[Optional[str], Handler]] = []
        self._history: list[Event] = []

    def subscribe(self, fn: Handler, kind: Optional[str] = None) -> None:
        with self._lock:
            self._subs.append((kind, fn))

    def unsubscribe(self, fn: Handler) -> None:
        with self._lock:
            self._subs = [(kind, sub) for kind, sub in self._subs if sub is not fn]

    def emit(self, event: Event) -> None:
        self._history.append(event)
        if len(self._history) > 200:
            self._history = self._history[-100:]
        with self._lock:
            subs = list(self._subs)
        for kind, fn in subs:
            if kind is None or kind == event.kind:
                try:
                    fn(event)
                except Exception:  # 单源异常不拖垮总线
                    import logging

                    logging.getLogger(__name__).exception("事件处理器异常")
