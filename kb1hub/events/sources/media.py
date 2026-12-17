"""媒体状态源: 轮询应用播放状态 → media 事件。

通过 `HostSystem.get_media_state()` 隔离操作系统差异:
  - macOS: AppleScript (Music / Spotify 等)
  - Windows / Linux: 预留 SMTC / MPRIS2 适配位
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ...platform import create_host_system
from .. import Event
from . import Source

if TYPE_CHECKING:
    from ...platform import HostSystem

logger = logging.getLogger(__name__)


def fetch_state(app: str, *, host_system: HostSystem | None = None) -> str | None:
    """返回 canonical state: 'playing'/'paused'/'stopped', 应用未运行则 None。"""
    host = host_system if host_system is not None else create_host_system()
    state, matched_app = host.get_media_state([app])
    return state if matched_app else None


class MediaSource(Source):
    def __init__(
        self,
        bus,
        apps: list[str],
        interval_s: float = 1.0,
        *,
        host_system: HostSystem | None = None,
    ):
        super().__init__(bus)
        self.apps = apps
        self.interval = interval_s
        self.host_system: HostSystem = (
            host_system if host_system is not None else create_host_system()
        )
        self._last: tuple[str | None, str | None] = (None, None)

    def _loop(self) -> None:
        # 启动时立即推一次
        self._poll_once()
        while not self._stop_evt.is_set():
            try:
                self._stop_evt.wait(self.interval)
                if self._stop_evt.is_set():
                    break
                self._poll_once()
            except Exception:
                logger.exception("媒体轮询异常")

    def _poll_once(self) -> None:
        state, app = self._scan()
        if (state, app) == self._last:
            return
        self._last = (state, app)
        self.bus.emit(Event("media", state={"state": state, "app": app}))
        logger.info("media state -> %s (%s)", state, app)

    def _scan(self) -> tuple[str | None, str | None]:
        return self.host_system.get_media_state(self.apps)
