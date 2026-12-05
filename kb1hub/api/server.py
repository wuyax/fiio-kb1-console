"""薄 API 层: 未来 UI 的接入点 (loopback REST)。

原则: UI 永不直连 HID; 本服务只读/改配置与状态。
当前端点 (均 /api/v1):
  GET  /health           存活检查
  GET  /state            运行时快照 (齿轮/灯色/最近动作)
  GET  /config/keymap    当前键位/规则 (JSON)
  PUT  /config/keymap    更新并热重载 (请求体为 KeymapConfig JSON)
  GET  /config/settings  全局设置 (JSON)
  GET  /actions          动作注册表+参数 schema (UI 表单渲染源)
  GET  /devices          USB 枚举结果
WebSocket (实时事件推送) 在 UI 阶段再补, 接口路径 /ws 已预留。
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..engine import Engine

logger = logging.getLogger(__name__)


class ApiServer:
    def __init__(self, engine: "Engine", host: str, port: int):
        self.engine = engine
        self.host = host
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._httpd = ThreadingHTTPServer((self.host, self.port), self._handler())
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="api-server", daemon=True
        )
        self._thread.start()
        logger.info("API 已监听 http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # 静默
                pass

            def _dispatch(self) -> None:
                route = self.path.split("?")[0]
                body = None
                if self.command in ("PUT", "POST"):
                    length = int(self.headers.get("Content-Length", 0))
                    if length:
                        body = self.rfile.read(length).decode("utf-8", "replace")
                status, payload = server.route(self.command, route, body)
                body_bytes = payload.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, PUT, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)

            def do_GET(self): self._dispatch()
            def do_PUT(self): self._dispatch()
            def do_POST(self): self._dispatch()
            def do_OPTIONS(self): self.send_response(204); self.end_headers()

        return Handler

    def route(self, method: str, path: str, body: str | None):
        """(status, json_text)。全部异常在调用方兜底。"""
        from ..actions import action_schemas
        from ..config import KeymapConfig
        from ..device import enumerate_kb1

        base = "/api/v1"
        try:
            if method == "GET" and path == f"{base}/health":
                return 200, json.dumps({"ok": True, "device": self.engine.device_mode})
            if method == "GET" and path == f"{base}/state":
                return 200, json.dumps(self.engine.snapshot(), ensure_ascii=False)
            if method == "GET" and path == f"{base}/config/keymap":
                return 200, self.engine.keymap.model_dump_json(indent=2)
            if method == "PUT" and path == f"{base}/config/keymap":
                new = KeymapConfig.model_validate(json.loads(body or "{}"))
                self.engine.reload_keymap(new)
                return 200, json.dumps({"ok": True})
            if method == "GET" and path == f"{base}/config/settings":
                return 200, self.engine.settings.model_dump_json(indent=2)
            if method == "GET" and path == f"{base}/actions":
                return 200, json.dumps(action_schemas(), ensure_ascii=False)
            if method == "GET" and path == f"{base}/devices":
                devs = [
                    {"usage_page": f"0x{i.usage_page:04X}", "usage": f"0x{i.usage:04X}"}
                    for i in enumerate_kb1(self.engine.settings.device.vid, self.engine.settings.device.pid)
                ]
                return 200, json.dumps({"count": len(devs), "interfaces": devs})
            return 404, json.dumps({"error": "not found"})
        except Exception as exc:
            logger.exception("API 处理异常: %s %s", method, path)
            return 500, json.dumps({"error": str(exc)}, ensure_ascii=False)
