"""媒体状态源: 轮询应用播放状态 → media 事件。

技术选型 (由简到繁):
  1. osascript 轮询 (现在): 覆盖 Apple Music / Spotify 等已适配应用的
     player state, 零第三方依赖;
  2. MediaRemote (未来): 全局 Now Playing, 连浏览器/TV app 都能拿;
     预留: 抽出 fetch_state() 为唯一平台相关点, 换实现不动调用方。
"""

from __future__ import annotations

import logging
import subprocess
import time

from .. import Event
from . import Source

logger = logging.getLogger(__name__)

_PLAYER_STATE_SCRIPT = (
    'if application "{app}" is running then '
    'tell application "{app}" to get player state'
)

# app 名 → 其 player state 中的"停止"表示
_STOP_STATES = {"stopped", "not playing"}


def fetch_state(app: str) -> str | None:
    """返回 canonical state: 'playing'/'paused'/'stopped', 应用未运行则 None。

    实现细节: `if application X is running` 不会拉起应用, 避免副作用。
    """
    try:
        proc = subprocess.run(
            ["osascript", "-e", _PLAYER_STATE_SCRIPT.format(app=app)],
            capture_output=True,
            text=True,
            timeout=4,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        # 应用运行中但脚本报错 (无 AppleScript 支持), 视为无信息
        return None
    raw = proc.stdout.strip().lower()
    if raw in _STOP_STATES:
        return "stopped"
    if raw == "playing":
        return "playing"
    if raw == "paused":
        return "paused"
    return None


class MediaSource(Source):
    def __init__(self, bus, apps: list[str], interval_s: float = 1.0):
        super().__init__(bus)
        self.apps = apps
        self.interval = interval_s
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
        for app in self.apps:
            st = fetch_state(app)
            if st is not None:
                return st, app
        # 所有应用都没给信息 → 归为停止
        return "stopped", None
