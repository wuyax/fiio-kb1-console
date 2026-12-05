"""状态源基础与实现。"""

from .. import EventBus

__all__ = ["Source", "MediaSource", "KeyboardSource"]


class Source:
    """状态源基类: 后台线程轮询/监听 → 投递 Event。"""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        import threading

        self._stop_evt = threading.Event()
        self._thread = None

    def start(self) -> None:
        import threading

        self._thread = threading.Thread(
            target=self._loop, name=self.__class__.__name__, daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_evt.set()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _loop(self) -> None:  # pragma: no cover - 子类实现
        raise NotImplementedError


# 子模块依赖 `Source`, 必须在类定义之后导入
from .keyboard import KeyboardSource
from .media import MediaSource
