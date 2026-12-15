"""薄 API 层 + 轻量 Web 配置面板入口 (loopback REST)。

原则: UI 永不直连 HID; 本服务只读/改配置与状态。
当前端点:
  GET  /                       Web 可视化配置面板
  GET  /assets/app.css         面板样式
  GET  /assets/app.js          面板脚本
  GET  /api/v1/health          存活检查
  GET  /api/v1/state           运行时快照 (层号/灯色/媒体/最近动作)
  GET  /api/v1/layout          KB1 物理键位与层元数据
  GET  /api/v1/config/keymap   当前键位/规则 (JSON)
  PUT  /api/v1/config/keymap   更新、持久化 YAML 并热重载
  GET  /api/v1/config/settings 全局设置 (JSON)
  GET  /api/v1/actions         动作注册表+参数 schema (UI 表单渲染源)
  GET  /api/v1/devices         USB 枚举结果
  POST /api/v1/led/preview     临时试灯 (#RRGGBB)
  POST /api/v1/layer           切换当前软件预览/激活层 (fn 0..4)
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..engine import Engine

logger = logging.getLogger(__name__)

_WEB_DIR = Path(__file__).resolve().parent / "web"

_STATIC_FILES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/assets/app.css": ("app.css", "text/css; charset=utf-8"),
    "/assets/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

_KB1_LAYOUT = {
    "model": "FiiO KB1",
    "layers": ["fn0", "fn1", "fn2", "fn3", "fn4"],
    "gestures": {"long_press_ms": 450, "double_press_ms": 300},
    "keys": [
        {"id": "K01", "label": "左键 K01", "kind": "key", "x": 1250, "led_index": 2, "supports_gestures": True},
        {"id": "K02", "label": "中键 K02", "kind": "key", "x": 3150, "led_index": 1, "supports_gestures": True},
        {"id": "K03", "label": "右键 K03", "kind": "key", "x": 5050, "led_index": 0, "supports_gestures": True},
        {"id": "knob.ccw", "label": "旋钮 · 逆时针", "kind": "knob_turn", "x": 7250, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press", "label": "旋钮 · 按下", "kind": "knob", "x": 8000, "led_index": 3, "supports_gestures": True},
        {"id": "knob.cw", "label": "旋钮 · 顺时针", "kind": "knob_turn", "x": 8750, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press_ccw", "label": "旋钮 · 按下 + 逆时针", "kind": "knob_press_turn", "x": 7250, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press_cw", "label": "旋钮 · 按下 + 顺时针", "kind": "knob_press_turn", "x": 8750, "led_index": 3, "supports_gestures": False},
    ],
    "consumer_keys": [
        {"id": "media.prev", "label": "上一曲", "supports_gestures": False},
        {"id": "media.play_pause", "label": "播放/暂停", "supports_gestures": False},
        {"id": "media.next", "label": "下一曲", "supports_gestures": False},
        {"id": "media.stop", "label": "停止", "supports_gestures": False},
    ],
}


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
                status, content_type, payload = server.route_http(
                    self.command, route, body
                )
                body_bytes = payload.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)

            def do_GET(self): self._dispatch()
            def do_PUT(self): self._dispatch()
            def do_POST(self): self._dispatch()
            def do_OPTIONS(self):
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.end_headers()

        return Handler

    def route(self, method: str, path: str, body: str | None) -> tuple[int, str]:
        """兼容入口: 返回 (status, body_text)。"""
        status, _ctype, payload = self.route_http(method, path, body)
        return status, payload

    def route_http(
        self, method: str, path: str, body: str | None
    ) -> tuple[int, str, str]:
        """(status, content_type, body_text)。全部异常在调用方兜底。"""
        from ..actions import action_schemas
        from ..config import KeymapConfig
        from ..device import enumerate_kb1, parse_hex_color

        json_ct = "application/json; charset=utf-8"
        base = "/api/v1"
        try:
            if method == "GET" and path in _STATIC_FILES:
                fname, ctype = _STATIC_FILES[path]
                file_path = _WEB_DIR / fname
                if not file_path.is_file():
                    return 404, json_ct, json.dumps({"error": f"missing asset: {fname}"})
                return 200, ctype, file_path.read_text(encoding="utf-8")

            if method == "GET" and path == f"{base}/health":
                return 200, json_ct, json.dumps({"ok": True, "device": self.engine.device_mode})
            if method == "GET" and path == f"{base}/state":
                return 200, json_ct, json.dumps(self.engine.snapshot(), ensure_ascii=False)
            if method == "GET" and path == f"{base}/layout":
                return 200, json_ct, json.dumps(_KB1_LAYOUT, ensure_ascii=False)
            if method == "GET" and path == f"{base}/config/keymap":
                return 200, json_ct, self.engine.keymap.model_dump_json(indent=2)
            if method == "PUT" and path == f"{base}/config/keymap":
                new = KeymapConfig.model_validate(json.loads(body or "{}"))
                self.engine.reload_keymap(new, persist=True)
                return 200, json_ct, json.dumps({"ok": True})
            if method == "GET" and path == f"{base}/config/settings":
                return 200, json_ct, self.engine.settings.model_dump_json(indent=2)
            if method == "GET" and path == f"{base}/actions":
                return 200, json_ct, json.dumps(action_schemas(), ensure_ascii=False)
            if method == "GET" and path == f"{base}/devices":
                devs = [
                    {"usage_page": f"0x{i.usage_page:04X}", "usage": f"0x{i.usage:04X}"}
                    for i in enumerate_kb1(self.engine.settings.device.vid, self.engine.settings.device.pid)
                ]
                return 200, json_ct, json.dumps({"count": len(devs), "interfaces": devs})
            if method == "POST" and path == f"{base}/led/preview":
                data = json.loads(body or "{}")
                color = str(data.get("color", ""))
                duration_ms = int(data.get("duration_ms", 1500))
                try:
                    rgb = parse_hex_color(color)
                except ValueError as exc:
                    return 400, json_ct, json.dumps({"error": str(exc)}, ensure_ascii=False)
                self.engine.led.flash(rgb, duration_ms=max(100, min(10000, duration_ms)))
                return 200, json_ct, json.dumps({"ok": True})
            if method == "POST" and path == f"{base}/layer":
                data = json.loads(body or "{}")
                fn = data.get("fn")
                if not isinstance(fn, int) or isinstance(fn, bool) or not 0 <= fn <= 4:
                    return 400, json_ct, json.dumps({"error": "fn 必须是 0..4 整数"}, ensure_ascii=False)
                self.engine.set_layer(fn)
                return 200, json_ct, json.dumps(
                    {"ok": True, "active_fn": fn, "active_profile": f"fn{fn}"}
                )
            return 404, json_ct, json.dumps({"error": "not found"})
        except Exception as exc:
            logger.exception("API 处理异常: %s %s", method, path)
            return 500, json_ct, json.dumps({"error": str(exc)}, ensure_ascii=False)
