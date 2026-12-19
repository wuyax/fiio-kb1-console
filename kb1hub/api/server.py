"""薄 API 层 + Web 配置面板托管 + SSE 实时事件流 (loopback REST)。

原则: UI 永不直连 HID; 本服务只读/改配置、触发测试动作与推送状态。
当前端点:
  GET  /                       Web 可视化配置面板 (静态构建产物)
  GET  /assets/*               前端静态资源 (带哈希与缓存头)
  GET  /api/v1/health          存活检查
  GET  /api/v1/state           运行时快照 (层号/灯色/媒体/手势时长/最近动作)
  GET  /api/v1/events          SSE 实时事件流 (state / key_activity)
  GET  /api/v1/layout          KB1 物理键位与层元数据
  GET  /api/v1/config/keymap   当前键位/规则 (JSON)
  PUT  /api/v1/config/keymap   更新、持久化 YAML 并热重载
  GET  /api/v1/config/settings 全局设置 (JSON)
  PUT  /api/v1/config/settings 热更新可调全局设置并持久化 settings.yaml
  GET  /api/v1/actions         动作注册表+参数 schema (UI 表单渲染源)
  POST /api/v1/actions/test    即时试跑单条动作
  GET  /api/v1/devices         USB 枚举结果
  POST /api/v1/device/reconnect 重新连接硬件
  POST /api/v1/led/preview     临时试灯 (#RRGGBB)
  POST /api/v1/layer           切换当前软件预览/激活层 (fn 0..4)
"""

from __future__ import annotations

import json
import logging
import mimetypes
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from pydantic import ValidationError

if TYPE_CHECKING:
    from ..engine import Engine

logger = logging.getLogger(__name__)

_WEB_DIR = Path(__file__).resolve().parent / "web"

_MIME_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

_MISSING_WEB_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>FiiO KB1 控制台 - 前端尚未构建</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; max-width: 640px; margin: 4rem auto; padding: 0 1.25rem; line-height: 1.6; color: #1f2937; }
    code, pre { background: #f3f4f6; padding: 0.2rem 0.45rem; border-radius: 6px; font-family: ui-monospace, monospace; }
    pre { padding: 0.9rem 1rem; overflow-x: auto; }
  </style>
</head>
<body>
  <h1>Web 控制台尚未构建</h1>
  <p>当前未找到编译后的静态资源 <code>kb1hub/api/web/index.html</code>（构建产物已从 git 忽略）。</p>
  <p>请在仓库根目录执行以下命令完成构建，然后刷新本页面：</p>
  <pre>cd web &amp;&amp; pnpm install &amp;&amp; pnpm build</pre>
  <p>若正在进行前端开发，也可以启动 Vite 开发服务器（自动代理 <code>/api</code>）：</p>
  <pre>cd web &amp;&amp; pnpm dev</pre>
</body>
</html>
"""

_KB1_LAYOUT = {
    "model": "FiiO KB1",
    "layers": ["fn0", "fn1", "fn2", "fn3", "fn4"],
    "gestures": {"long_press_ms": 450, "double_press_ms": 300},
    "keys": [
        {"id": "K01", "label": "左键 K01", "kind": "key", "x": 1250, "led_index": 2, "supports_gestures": True},
        {"id": "K02", "label": "中键 K02", "kind": "key", "x": 3150, "led_index": 1, "supports_gestures": True},
        {"id": "K03", "label": "右键 K03", "kind": "key", "x": 5050, "led_index": 0, "supports_gestures": True},
        {"id": "knob.ccw", "label": "旋钮 · 左旋（逆时针）", "kind": "knob_turn", "x": 7250, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press", "label": "旋钮 · 按压", "kind": "knob", "x": 8000, "led_index": 3, "supports_gestures": True},
        {"id": "knob.cw", "label": "旋钮 · 右旋（顺时针）", "kind": "knob_turn", "x": 8750, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press_ccw", "label": "旋钮 · 按压 + 左旋", "kind": "knob_press_turn", "x": 7250, "led_index": 3, "supports_gestures": False},
        {"id": "knob.press_cw", "label": "旋钮 · 按压 + 右旋", "kind": "knob_press_turn", "x": 8750, "led_index": 3, "supports_gestures": False},
        {"id": "K01+knob.ccw", "label": "组合 · K01 + 旋钮左旋", "kind": "chord", "led_index": 2, "supports_gestures": False},
        {"id": "K01+knob.cw", "label": "组合 · K01 + 旋钮右旋", "kind": "chord", "led_index": 2, "supports_gestures": False},
        {"id": "K02+knob.ccw", "label": "组合 · K02 + 旋钮左旋", "kind": "chord", "led_index": 1, "supports_gestures": False},
        {"id": "K02+knob.cw", "label": "组合 · K02 + 旋钮右旋", "kind": "chord", "led_index": 1, "supports_gestures": False},
        {"id": "K03+knob.ccw", "label": "组合 · K03 + 旋钮左旋", "kind": "chord", "led_index": 0, "supports_gestures": False},
        {"id": "K03+knob.cw", "label": "组合 · K03 + 旋钮右旋", "kind": "chord", "led_index": 0, "supports_gestures": False},
    ],
    "consumer_keys": [
        {"id": "media.prev", "label": "上一曲", "supports_gestures": False},
        {"id": "media.play_pause", "label": "播放/暂停", "supports_gestures": False},
        {"id": "media.next", "label": "下一曲", "supports_gestures": False},
        {"id": "media.stop", "label": "停止", "supports_gestures": False},
    ],
}


def _is_loopback_origin(origin: str) -> bool:
    try:
        parsed = urlparse(origin.strip())
    except ValueError:
        return False
    if parsed.scheme != "http" or not parsed.hostname:
        return False
    return parsed.hostname.lower() in {"127.0.0.1", "localhost", "::1"}


def _cors_headers(origin: str | None) -> dict[str, str]:
    if origin and _is_loopback_origin(origin):
        return {
            "Access-Control-Allow-Origin": origin,
            "Vary": "Origin",
            "Access-Control-Allow-Methods": "GET, PUT, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        }
    return {}


class _Kb1HttpServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
            logger.debug("客户端已断开连接 %s: %s", client_address, exc)
            return
        logger.exception("HTTP 请求处理异常 (%s)", client_address)


class ApiServer:
    def __init__(
        self,
        engine: "Engine",
        host: str,
        port: int,
        *,
        web_dir: Path | None = None,
    ):
        self.engine = engine
        self.host = host
        self.port = port
        self.web_dir = (web_dir or _WEB_DIR).resolve()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._stop_evt = threading.Event()

    def start(self) -> None:
        self._stop_evt.clear()
        self._httpd = _Kb1HttpServer((self.host, self.port), self._handler())
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, name="api-server", daemon=True
        )
        self._thread.start()
        logger.info("API 已监听 http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        self._stop_evt.set()
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None

    def stream_sse(self, wfile: Any) -> None:
        """向可写字节流持续推送 SSE 事件, 直至连接断开或服务停止。"""
        q: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue(maxsize=64)

        def on_ui_event(ev_type: str, payload: dict[str, Any]) -> None:
            if q.full():
                try:
                    q.get_nowait()
                except queue.Empty:
                    pass
            try:
                q.put_nowait((ev_type, payload))
            except queue.Full:
                pass

        self.engine.subscribe_ui(on_ui_event)
        try:
            initial = (
                f"event: state\ndata: {json.dumps(self.engine.snapshot(), ensure_ascii=False)}\n\n"
            ).encode("utf-8")
            wfile.write(initial)
            wfile.flush()

            last_ping = time.monotonic()
            while not self._stop_evt.is_set():
                try:
                    item = q.get(timeout=0.2)
                except queue.Empty:
                    if time.monotonic() - last_ping >= 15.0:
                        wfile.write(b": keepalive\n\n")
                        wfile.flush()
                        last_ping = time.monotonic()
                    continue
                if item is None:
                    break
                ev_type, payload = item
                chunk = (
                    f"event: {ev_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                ).encode("utf-8")
                wfile.write(chunk)
                wfile.flush()
                last_ping = time.monotonic()
        except (BrokenPipeError, ConnectionResetError, OSError, ValueError):
            pass
        finally:
            self.engine.unsubscribe_ui(on_ui_event)

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # 静默
                pass

            def _send_sse(self) -> None:
                origin = self.headers.get("Origin")
                if origin and not _is_loopback_origin(origin):
                    payload = json.dumps({"error": "forbidden origin"}).encode("utf-8")
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                for k, v in _cors_headers(origin).items():
                    self.send_header(k, v)
                # HTTP/1.0 SSE 以连接关闭为边界；发送 Connection: keep-alive 会导致
                # BaseHTTPRequestHandler 将 close_connection 置为 False，流结束后继续在
                # handle() 中 readline()，进而在浏览器断开时触发 ConnectionResetError。
                self.close_connection = True
                self.end_headers()
                server.stream_sse(self.wfile)

            def _dispatch(self) -> None:
                route = self.path.split("?")[0]
                origin = self.headers.get("Origin")
                body = None
                if self.command in ("PUT", "POST"):
                    length = int(self.headers.get("Content-Length", 0))
                    if length:
                        body = self.rfile.read(length).decode("utf-8", "replace")
                status, content_type, body_bytes, extra_headers = server.route_bytes(
                    self.command, route, body, origin=origin
                )
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                for k, v in extra_headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)

            def do_GET(self):
                route = self.path.split("?")[0]
                if route == "/api/v1/events":
                    self._send_sse()
                    return
                self._dispatch()

            def do_PUT(self):
                self._dispatch()

            def do_POST(self):
                self._dispatch()

            def do_OPTIONS(self):
                origin = self.headers.get("Origin")
                if origin and not _is_loopback_origin(origin):
                    self.send_response(403)
                    self.end_headers()
                    return
                self.send_response(204)
                for k, v in _cors_headers(origin).items():
                    self.send_header(k, v)
                self.end_headers()

        return Handler

    def route(self, method: str, path: str, body: str | None) -> tuple[int, str]:
        """兼容入口: 返回 (status, body_text)。"""
        status, _ctype, payload = self.route_http(method, path, body)
        return status, payload

    def route_http(
        self, method: str, path: str, body: str | None, *, origin: str | None = None
    ) -> tuple[int, str, str]:
        """兼容入口: 返回 (status, content_type, body_text)。"""
        status, ctype, body_bytes, _headers = self.route_bytes(
            method, path, body, origin=origin
        )
        return status, ctype, body_bytes.decode("utf-8", "replace")

    def _serve_static(self, path: str, headers: dict[str, str]) -> tuple[int, str, bytes, dict[str, str]]:
        json_ct = "application/json; charset=utf-8"
        if path in ("/", "/index.html"):
            index_file = self.web_dir / "index.html"
            if not index_file.is_file():
                out_headers = {**headers, "Cache-Control": "no-cache"}
                return 503, "text/html; charset=utf-8", _MISSING_WEB_HTML.encode("utf-8"), out_headers
            out_headers = {**headers, "Cache-Control": "no-cache"}
            return 200, "text/html; charset=utf-8", index_file.read_bytes(), out_headers

        rel = path.lstrip("/")
        if not rel:
            return 404, json_ct, b'{"error": "not found"}', headers
        try:
            candidate = (self.web_dir / rel).resolve()
        except (OSError, ValueError):
            return 404, json_ct, b'{"error": "not found"}', headers

        if not candidate.is_relative_to(self.web_dir):
            return 403, json_ct, b'{"error": "forbidden"}', headers
        if not candidate.is_file():
            return 404, json_ct, b'{"error": "not found"}', headers

        ext = candidate.suffix.lower()
        ctype = _MIME_TYPES.get(ext) or mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        cache = "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-cache"
        return 200, ctype, candidate.read_bytes(), {**headers, "Cache-Control": cache}

    def route_bytes(
        self,
        method: str,
        path: str,
        body: str | None,
        *,
        origin: str | None = None,
    ) -> tuple[int, str, bytes, dict[str, str]]:
        """(status, content_type, body_bytes, headers)。全部异常在调用方兜底。"""
        from ..actions import action_schemas
        from ..config import KeymapConfig
        from ..device import enumerate_kb1, parse_hex_color

        json_ct = "application/json; charset=utf-8"
        headers = _cors_headers(origin)
        base = "/api/v1"

        def json_resp(status: int, obj: Any) -> tuple[int, str, bytes, dict[str, str]]:
            return status, json_ct, json.dumps(obj, ensure_ascii=False).encode("utf-8"), headers

        try:
            if method in ("PUT", "POST") and origin and not _is_loopback_origin(origin):
                return json_resp(403, {"error": "forbidden origin"})

            if method == "GET" and not path.startswith("/api/"):
                return self._serve_static(path, headers)

            if method == "GET" and path == f"{base}/health":
                return json_resp(200, {"ok": True, "device": self.engine.device_mode})
            if method == "GET" and path == f"{base}/state":
                return json_resp(200, self.engine.snapshot())
            if method == "GET" and path == f"{base}/layout":
                layout = {
                    **_KB1_LAYOUT,
                    "gestures": {
                        "long_press_ms": self.engine.long_press_ms,
                        "double_press_ms": self.engine.double_press_ms,
                    },
                }
                return json_resp(200, layout)
            if method == "GET" and path == f"{base}/config/keymap":
                return 200, json_ct, self.engine.keymap.model_dump_json(indent=2).encode("utf-8"), headers
            if method == "PUT" and path == f"{base}/config/keymap":
                try:
                    new = KeymapConfig.model_validate(json.loads(body or "{}"))
                except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                    return json_resp(400, {"error": str(exc)})
                self.engine.reload_keymap(new, persist=True)
                return json_resp(200, {"ok": True})
            if method == "GET" and path == f"{base}/config/settings":
                return 200, json_ct, self.engine.settings.model_dump_json(indent=2).encode("utf-8"), headers
            if method == "PUT" and path == f"{base}/config/settings":
                try:
                    data = json.loads(body or "{}")
                    if not isinstance(data, dict):
                        raise ValueError("settings payload 必须是 JSON 对象")
                    updated = self.engine.reload_settings(data, persist=True)
                except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                    return json_resp(400, {"error": str(exc)})
                return 200, json_ct, updated.model_dump_json(indent=2).encode("utf-8"), headers
            if method == "GET" and path == f"{base}/actions":
                platform = self.engine.host_system.platform_info().platform
                return json_resp(200, action_schemas(platform=platform))
            if method == "POST" and path == f"{base}/actions/test":
                try:
                    data = json.loads(body or "{}")
                    action_name = data.get("action")
                    params = data.get("params") or {}
                    if not isinstance(action_name, str) or not action_name.strip():
                        raise ValueError("action 必须是非空字符串")
                    if not isinstance(params, dict):
                        raise ValueError("params 必须是 JSON 对象")
                    result = self.engine.test_action(action_name, params)
                except (json.JSONDecodeError, ValueError) as exc:
                    return json_resp(400, {"error": str(exc)})
                return json_resp(200, result)
            if method == "GET" and path == f"{base}/devices":
                devs = [
                    {
                        "usage_page": f"0x{i.usage_page:04X}",
                        "usage": f"0x{i.usage:04X}",
                        "interface_number": i.interface_number,
                    }
                    for i in enumerate_kb1(
                        self.engine.settings.device.vid, self.engine.settings.device.pid
                    )
                ]
                return json_resp(
                    200,
                    {
                        "device_mode": self.engine.device_mode,
                        "count": len(devs),
                        "interfaces": devs,
                    },
                )
            if method == "POST" and path == f"{base}/device/reconnect":
                return json_resp(200, self.engine.reconnect_device())
            if method == "POST" and path == f"{base}/led/preview":
                data = json.loads(body or "{}")
                color = str(data.get("color", ""))
                duration_ms = int(data.get("duration_ms", 1500))
                try:
                    rgb = parse_hex_color(color)
                except ValueError as exc:
                    return json_resp(400, {"error": str(exc)})
                self.engine.led.flash(rgb, duration_ms=max(100, min(10000, duration_ms)))
                return json_resp(200, {"ok": True})
            if method == "POST" and path == f"{base}/layer":
                data = json.loads(body or "{}")
                fn = data.get("fn")
                if not isinstance(fn, int) or isinstance(fn, bool) or not 0 <= fn <= 4:
                    return json_resp(400, {"error": "fn 必须是 0..4 整数"})
                self.engine.set_layer(fn)
                return json_resp(
                    200, {"ok": True, "active_fn": fn, "active_profile": f"fn{fn}"}
                )
            return json_resp(404, {"error": "not found"})
        except Exception as exc:
            logger.exception("API 处理异常: %s %s", method, path)
            return json_resp(500, {"error": str(exc)})
