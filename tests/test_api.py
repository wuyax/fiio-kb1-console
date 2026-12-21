"""REST API、SSE 实时流与静态 Web UI 托管测试 (无硬件依赖)。"""

import contextlib
import io
import json
import os
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from kb1hub.api import ApiServer
from kb1hub.api.server import _Kb1HttpServer
from kb1hub.config import KeymapConfig, Settings
from kb1hub.device.mock import FakeKb1
from kb1hub.engine import Engine
from kb1hub.events import Event
from kb1hub.host_system import FakeHostSystem


class TestApiAndWebUi(unittest.TestCase):
    def _make_server(
        self,
        *,
        keymap_path: str | None = None,
        settings_path: str | None = None,
        web_dir: Path | None = None,
        host_system: FakeHostSystem | None = None,
    ):
        eng = Engine(
            Settings(),
            KeymapConfig.from_yaml("config/keymap.yaml"),
            transport=FakeKb1(),
            keymap_path=keymap_path,
            settings_path=settings_path,
            host_system=host_system or FakeHostSystem(),
        )
        return eng, ApiServer(eng, "127.0.0.1", 0, web_dir=web_dir)

    def test_static_web_assets_served_and_missing_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            web_dir = Path(td)
            _eng, srv = self._make_server(web_dir=web_dir)

            # 未构建时返回友好的中文 503 指引页
            status, ctype, body, _hdr = srv.route_bytes("GET", "/", None)
            self.assertEqual(status, 503)
            self.assertTrue(ctype.startswith("text/html"))
            self.assertIn("Web 控制台尚未构建", body.decode("utf-8"))

            # 写入构建产物 fixture (含哈希资源与二进制 PNG)
            (web_dir / "index.html").write_text("<!doctype html><html>kb1hub</html>", encoding="utf-8")
            assets = web_dir / "assets"
            assets.mkdir()
            (assets / "index-abc123.js").write_text("console.log('kb1');", encoding="utf-8")
            (assets / "index-abc123.css").write_text("body{color:red}", encoding="utf-8")
            png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            (assets / "icon.png").write_bytes(png_bytes)

            status, ctype, body, hdr = srv.route_bytes("GET", "/", None)
            self.assertEqual(status, 200)
            self.assertTrue(ctype.startswith("text/html"))
            self.assertEqual(hdr.get("Cache-Control"), "no-cache")
            self.assertIn(b"kb1hub", body)

            status, ctype, body, hdr = srv.route_bytes("GET", "/assets/index-abc123.js", None)
            self.assertEqual(status, 200)
            self.assertTrue(ctype.startswith("application/javascript"))
            self.assertIn("immutable", hdr.get("Cache-Control", ""))

            status, ctype, body, _ = srv.route_bytes("GET", "/assets/index-abc123.css", None)
            self.assertEqual(status, 200)
            self.assertTrue(ctype.startswith("text/css"))

            status, ctype, body, _ = srv.route_bytes("GET", "/assets/icon.png", None)
            self.assertEqual(status, 200)
            self.assertEqual(ctype, "image/png")
            self.assertEqual(body, png_bytes)

            # 路径穿越防护
            status, _ctype, _body, _ = srv.route_bytes("GET", "/assets/../../pyproject.toml", None)
            self.assertIn(status, (403, 404))

    def test_loopback_cors_and_origin_protection(self):
        _eng, srv = self._make_server()

        status, _ct, _body, hdr = srv.route_bytes(
            "GET", "/api/v1/health", None, origin="http://127.0.0.1:5173"
        )
        self.assertEqual(status, 200)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "http://127.0.0.1:5173")

        status, _ct, _body, hdr = srv.route_bytes(
            "GET", "/api/v1/health", None, origin="https://evil.example"
        )
        self.assertEqual(status, 200)
        self.assertNotIn("Access-Control-Allow-Origin", hdr)

        status, _ct, _body, _hdr = srv.route_bytes(
            "POST", "/api/v1/layer", json.dumps({"fn": 1}), origin="https://evil.example"
        )
        self.assertEqual(status, 403)

        status, _ct, _body, _hdr = srv.route_bytes(
            "PUT", "/api/v1/config/settings", "{}", origin="https://evil.example"
        )
        self.assertEqual(status, 403)

        status, _ct, _body, hdr = srv.route_bytes(
            "POST", "/api/v1/layer", json.dumps({"fn": 1}), origin="http://localhost:5173"
        )
        self.assertEqual(status, 200)
        self.assertEqual(hdr.get("Access-Control-Allow-Origin"), "http://localhost:5173")

    def test_layout_state_layer_and_preview(self):
        eng, srv = self._make_server()
        status, body = srv.route("GET", "/api/v1/layout", None)
        self.assertEqual(status, 200)
        layout = json.loads(body)
        self.assertEqual(layout["layers"], ["fn0", "fn1", "fn2", "fn3", "fn4"])
        self.assertIn("gestures", layout)
        key_ids = [k["id"] for k in layout["keys"]]
        self.assertEqual(key_ids[:3], ["K01", "K02", "K03"])
        self.assertIn("knob.press_ccw", key_ids)
        self.assertIn("knob.press_cw", key_ids)
        knob_ccw = next(k for k in layout["keys"] if k["id"] == "knob.ccw")
        self.assertIn("左旋", knob_ccw["label"])
        k01 = layout["keys"][0]
        self.assertTrue(k01["supports_gestures"])

        expected_chords = [
            "K01+knob.ccw",
            "K01+knob.cw",
            "K02+knob.ccw",
            "K02+knob.cw",
            "K03+knob.ccw",
            "K03+knob.cw",
        ]
        for chord_id in expected_chords:
            self.assertIn(chord_id, key_ids)
            meta = next(k for k in layout["keys"] if k["id"] == chord_id)
            self.assertEqual(meta["kind"], "chord")
            self.assertFalse(meta["supports_gestures"])

        status, body = srv.route("POST", "/api/v1/layer", json.dumps({"fn": 3}))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["active_profile"], "fn3")
        self.assertEqual(eng.snapshot()["active_fn"], 3)

        status, _ = srv.route("POST", "/api/v1/layer", json.dumps({"fn": 9}))
        self.assertEqual(status, 400)

        status, _ = srv.route(
            "POST", "/api/v1/led/preview", json.dumps({"color": "#00FF00", "duration_ms": 200})
        )
        self.assertEqual(status, 200)
        eng.led._cancel_flash()

        status, _ = srv.route("POST", "/api/v1/led/preview", json.dumps({"color": "bad"}))
        self.assertEqual(status, 400)

    def test_put_keymap_reloads_and_persists(self):
        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            eng, srv = self._make_server(keymap_path=km_path)
            payload = {
                "version": 2,
                "profiles": {
                    "default": {
                        "keys": {
                            "K01+knob.cw": {
                                "on_press": [
                                    {"action": "layer.cycle", "params": {"direction": "next"}}
                                ]
                            }
                        }
                    },
                    "fn2": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "launch_app", "params": {"app": "Music"}}
                                ],
                                "on_long_press": [
                                    {"action": "flash_led", "params": {"color": "#00BFFF"}}
                                ],
                            }
                        }
                    },
                },
                "led": [{"when": {"media": "playing"}, "color": "#00FF00"}],
            }
            status, body = srv.route("PUT", "/api/v1/config/keymap", json.dumps(payload))
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"ok": True})
            self.assertEqual(eng.keymap.version, 2)
            self.assertTrue(os.path.exists(km_path))
            reloaded = KeymapConfig.from_yaml(km_path)
            self.assertEqual(reloaded.version, 2)
            self.assertIn("K01+knob.cw", reloaded.profiles["default"].keys)
            self.assertEqual(
                reloaded.profiles["default"].keys["K01+knob.cw"].on_press[0].action,
                "layer.cycle",
            )
            self.assertIn("K01", reloaded.profiles["fn2"].keys)
            self.assertEqual(
                reloaded.profiles["fn2"].keys["K01"].on_long_press[0].action,
                "flash_led",
            )

    def test_put_settings_reloads_persists_and_keeps_readonly_fields(self):
        with tempfile.TemporaryDirectory() as td:
            st_path = os.path.join(td, "settings.yaml")
            eng, srv = self._make_server(settings_path=st_path)
            payload = {
                "media": {"apps": ["Spotify", "Music"], "poll_interval_s": 2.5},
                "led": {"idle_color": "#112233", "profile": "hijack"},
                "gestures": {"long_press_ms": 600, "double_press_ms": 250},
                "log": {"level": "DEBUG"},
                "device": {"vid": 1, "pid": 2},
                "api": {"port": 9999},
            }
            status, body = srv.route("PUT", "/api/v1/config/settings", json.dumps(payload))
            self.assertEqual(status, 200)
            updated = json.loads(body)
            self.assertEqual(updated["media"]["apps"], ["Spotify", "Music"])
            self.assertEqual(updated["led"]["idle_color"], "#112233")
            self.assertEqual(updated["gestures"]["long_press_ms"], 600)
            self.assertEqual(eng.long_press_ms, 600)
            self.assertEqual(eng.double_press_ms, 250)
            # 只读字段未被篡改
            self.assertEqual(updated["device"]["vid"], 0x8089)
            self.assertEqual(updated["api"]["port"], 8765)
            self.assertEqual(updated["led"]["profile"], "kb1-unknown")

            reloaded = Settings.from_yaml(st_path)
            self.assertEqual(reloaded.gestures.long_press_ms, 600)
            self.assertEqual(reloaded.led.idle_color, "#112233")

            bad_status, _ = srv.route(
                "PUT",
                "/api/v1/config/settings",
                json.dumps({"led": {"idle_color": "not-hex"}}),
            )
            self.assertEqual(bad_status, 400)

    def test_post_actions_test_and_device_reconnect(self):
        eng, srv = self._make_server()
        status, body = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "flash_led", "params": {"color": "#00BFFF", "duration_ms": 150}}),
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])
        eng.led._cancel_flash()
        self.assertEqual(eng.snapshot()["last_actions"][-1]["action"], "flash_led")

        bad_status, _ = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "does.not.exist", "params": {}}),
        )
        self.assertEqual(bad_status, 400)

        rec_status, rec_body = srv.route("POST", "/api/v1/device/reconnect", None)
        self.assertEqual(rec_status, 200)
        rec = json.loads(rec_body)
        self.assertTrue(rec["ok"])
        self.assertIn(rec["device_mode"], ("real", "mock"))

    def test_layer_cycle_action_schema_and_test_endpoint(self):
        eng, srv = self._make_server()
        status, body = srv.route("GET", "/api/v1/actions", None)
        self.assertEqual(status, 200)
        actions = json.loads(body)
        by_name = {a["name"]: a for a in actions}
        self.assertIn("layer.cycle", by_name)
        direction_spec = by_name["layer.cycle"]["params"]["direction"]
        self.assertEqual(direction_spec["enum"], ["next", "prev"])
        self.assertEqual(direction_spec["default"], "next")

        eng.led.transport.drain()
        st1, b1 = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "layer.cycle", "params": {"direction": "next"}}),
        )
        self.assertEqual(st1, 200)
        self.assertEqual(json.loads(b1), {"ok": True, "message": "fn1"})
        self.assertEqual(eng.snapshot()["active_fn"], 1)
        self.assertEqual(len(eng.led.transport.drain()), 4)

        st2, b2 = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "layer.cycle", "params": {"direction": "prev"}}),
        )
        self.assertEqual(st2, 200)
        self.assertEqual(json.loads(b2), {"ok": True, "message": "fn0"})
        self.assertEqual(eng.snapshot()["active_fn"], 0)
        eng.led._cancel_flash()

        st_bad, b_bad = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "layer.cycle", "params": {"direction": "sideways"}}),
        )
        self.assertEqual(st_bad, 200)
        self.assertFalse(json.loads(b_bad)["ok"])

    def test_sse_events_stream_emits_state_and_key_activity(self):
        eng, srv = self._make_server()
        r_fd, w_fd = os.pipe()
        reader = os.fdopen(r_fd, "r", encoding="utf-8")
        writer = os.fdopen(w_fd, "wb")

        t = threading.Thread(target=srv.stream_sse, args=(writer,), daemon=True)
        t.start()
        try:
            def read_event():
                ev_type = ""
                ev_data = ""
                while True:
                    line = reader.readline()
                    if line in ("", "\n"):
                        break
                    if line.startswith("event:"):
                        ev_type = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        ev_data = line.split(":", 1)[1].strip()
                return ev_type, json.loads(ev_data)

            ev_type, payload = read_event()
            self.assertEqual(ev_type, "state")
            self.assertEqual(payload["active_fn"], 0)
            self.assertIn("accessibility_trusted", payload)

            eng.dispatch_key(Event("key", key="K01", state={"down": True}))
            ev_type, payload = read_event()
            self.assertEqual(ev_type, "key_activity")
            self.assertEqual(payload["key"], "K01")
            self.assertTrue(payload["down"])
        finally:
            srv.stop()
            writer.close()
            reader.close()
            t.join(timeout=2)
            self.assertEqual(len(eng._ui_subs), 0)

    def test_sse_handler_closes_connection_after_stream_ends(self):
        _eng, srv = self._make_server()
        Handler = srv._handler()
        s_srv, s_cli = socket.socketpair()
        s_cli.settimeout(2)
        t = threading.Thread(
            target=Handler, args=(s_srv, ("127.0.0.1", 12345), None), daemon=True
        )
        t.start()
        try:
            s_cli.sendall(b"GET /api/v1/events HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
            resp = s_cli.recv(4096)
            self.assertIn(b"200 OK", resp)
            self.assertIn(b"text/event-stream", resp)
            self.assertNotIn(b"connection: keep-alive", resp.lower())

            srv.stop()
            t.join(timeout=2)
            self.assertFalse(t.is_alive())
        finally:
            srv.stop()
            s_cli.close()
            s_srv.close()
            t.join(timeout=2)

    def test_http_server_suppresses_client_disconnect_errors(self):
        _eng, srv = self._make_server()
        with _Kb1HttpServer(
            ("127.0.0.1", 0), srv._handler(), bind_and_activate=False
        ) as httpd:
            for err in (
                ConnectionResetError(54, "Connection reset by peer"),
                BrokenPipeError(32, "Broken pipe"),
                ConnectionAbortedError(53, "Software caused connection abort"),
            ):
                buf = io.StringIO()
                try:
                    raise err
                except OSError:
                    with contextlib.redirect_stderr(buf):
                        httpd.handle_error(None, ("127.0.0.1", 53475))
                self.assertEqual(buf.getvalue(), "")

            buf = io.StringIO()
            try:
                raise RuntimeError("boom")
            except RuntimeError:
                with self.assertLogs("kb1hub.api.server", level="ERROR") as logs:
                    with contextlib.redirect_stderr(buf):
                        httpd.handle_error(None, ("127.0.0.1", 53475))
            self.assertTrue(any("boom" in msg for msg in logs.output))

    def test_delay_action_schema_and_validation(self):
        _eng, srv = self._make_server()
        status, body = srv.route("GET", "/api/v1/actions", None)
        self.assertEqual(status, 200)
        actions = {a["name"]: a for a in json.loads(body)}
        self.assertIn("delay", actions)
        ms_schema = actions["delay"]["params"]["ms"]
        self.assertEqual(ms_schema["type"], "integer")
        self.assertEqual(ms_schema["default"], 100)
        self.assertEqual(ms_schema["min"], 10)
        self.assertEqual(ms_schema["max"], 10000)

        for bad_ms in (9, 10001, -1, "100", True, 12.5, None):
            st, res_body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "delay", "params": {"ms": bad_ms}}),
            )
            self.assertEqual(st, 200)
            self.assertFalse(json.loads(res_body)["ok"], msg=f"expected fail for ms={bad_ms!r}")

            km_st, _ = srv.route(
                "PUT",
                "/api/v1/config/keymap",
                json.dumps(
                    {
                        "version": 1,
                        "profiles": {
                            "fn0": {
                                "keys": {
                                    "K01": {
                                        "on_press": [{"action": "delay", "params": {"ms": bad_ms}}]
                                    }
                                }
                            }
                        },
                        "led": [],
                    }
                ),
            )
            self.assertEqual(km_st, 400, msg=f"expected 400 for keymap ms={bad_ms!r}")

        ok_st, ok_body = srv.route(
            "POST",
            "/api/v1/actions/test",
            json.dumps({"action": "delay", "params": {"ms": 15}}),
        )
        self.assertEqual(ok_st, 200)
        self.assertTrue(json.loads(ok_body)["ok"])

    def test_concurrent_action_execution_and_sse_state_updates_are_thread_safe(self):
        from kb1hub.config import KeyAction, KeyBinding, Profile

        keymap = KeymapConfig(
            version=1,
            profiles={
                "fn0": Profile(
                    keys={
                        "K01": KeyBinding(
                            on_press=[
                                KeyAction(action="delay", params={"ms": 10}),
                                KeyAction(action="set_led", params={"color": "#00FF00"}),
                            ]
                        ),
                        "K02": KeyBinding(
                            on_press=[
                                KeyAction(action="set_led", params={"color": "#0000FF"}),
                            ]
                        ),
                    }
                )
            },
        )
        eng = Engine(Settings(), keymap, transport=FakeKb1())
        srv = ApiServer(eng, "127.0.0.1", 0)
        r_fd, w_fd = os.pipe()
        reader = os.fdopen(r_fd, "r", encoding="utf-8")
        writer = os.fdopen(w_fd, "wb")

        sse_events: list[tuple[str, dict]] = []

        def drain_sse():
            while True:
                ev_type = ""
                ev_data = ""
                while True:
                    line = reader.readline()
                    if line == "":
                        return
                    if line == "\n":
                        break
                    if line.startswith("event:"):
                        ev_type = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        ev_data = line.split(":", 1)[1].strip()
                if ev_type and ev_data:
                    sse_events.append((ev_type, json.loads(ev_data)))

        t = threading.Thread(target=srv.stream_sse, args=(writer,), daemon=True)
        r_t = threading.Thread(target=drain_sse, daemon=True)
        t.start()
        r_t.start()
        try:
            for i in range(24):
                eng.dispatch_key(
                    Event("key", key="K01" if i % 2 == 0 else "K02", state={"down": True})
                )
                _ = eng.snapshot()["last_actions"]
            self.assertTrue(eng.wait_for_actions(timeout=3.0))
            snap = eng.snapshot()
            self.assertEqual(len(snap["last_actions"]), 20)
        finally:
            srv.stop()
            writer.close()
            t.join(timeout=2)
            r_t.join(timeout=2)
            reader.close()
            eng.stop()

        state_events = [p for kind, p in sse_events if kind == "state"]
        self.assertGreaterEqual(len(state_events), 1)
        self.assertTrue(all(len(p["last_actions"]) <= 20 for p in state_events))

    def test_accessibility_state_and_keyboard_hotkey_api(self):
        host = FakeHostSystem(accessibility_trusted=False)
        eng, srv = self._make_server(host_system=host)
        try:
            # GET /api/v1/actions exposes keyboard.hotkey with format=hotkey
            status, body = srv.route("GET", "/api/v1/actions", None)
            self.assertEqual(status, 200)
            actions = json.loads(body)
            hotkey_def = next((a for a in actions if a["name"] == "keyboard.hotkey"), None)
            self.assertIsNotNone(hotkey_def)
            self.assertEqual(hotkey_def["params"]["keys"]["format"], "hotkey")

            # GET /api/v1/state exposes accessibility_trusted=False and host metadata
            status, body = srv.route("GET", "/api/v1/state", None)
            self.assertEqual(status, 200)
            state_payload = json.loads(body)
            self.assertFalse(state_payload["accessibility_trusted"])
            self.assertEqual(state_payload["host"]["platform"], "darwin")
            self.assertTrue(state_payload["host"]["input_permission_required"])
            self.assertFalse(state_payload["host"]["input_permission_granted"])

            # POST /api/v1/actions/test fails with Chinese guidance when untrusted
            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "keyboard.hotkey", "params": {"keys": "cmd+c"}}),
            )
            self.assertEqual(status, 200)
            res = json.loads(body)
            self.assertFalse(res["ok"])
            self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res["message"])

            # Flip trust to True -> state updates and test_action succeeds
            host.accessibility_trusted = True
            status, body = srv.route("GET", "/api/v1/state", None)
            self.assertTrue(json.loads(body)["accessibility_trusted"])

            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "keyboard.hotkey", "params": {"keys": "Shift+Command+4"}}),
            )
            self.assertEqual(status, 200)
            res = json.loads(body)
            self.assertTrue(res["ok"])
            self.assertEqual(host.hotkeys, ["cmd+shift+4"])

            # PUT /api/v1/config/keymap accepts cross-platform mod hotkey
            mod_km = {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "keyboard.hotkey", "params": {"keys": "mod+c"}}
                                ]
                            }
                        }
                    }
                },
                "led": [],
            }
            status, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(mod_km))
            self.assertEqual(status, 200)

            # PUT /api/v1/config/keymap rejects invalid keyboard.hotkey
            bad_km = {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "keyboard.hotkey", "params": {"keys": "bad+key"}}
                                ]
                            }
                        }
                    }
                },
                "led": [],
            }
            status, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(bad_km))
            self.assertEqual(status, 400)
        finally:
            eng.stop()

    def test_open_url_and_type_text_api(self):
        host = FakeHostSystem(accessibility_trusted=True, clipboard_text="orig-clip")
        eng, srv = self._make_server(host_system=host)
        try:
            # 1. GET /api/v1/actions exposes open_url and type_text schemas
            status, body = srv.route("GET", "/api/v1/actions", None)
            self.assertEqual(status, 200)
            actions = {a["name"]: a for a in json.loads(body)}
            self.assertIn("open_url", actions)
            self.assertEqual(actions["open_url"]["params"]["url"]["format"], "url")
            self.assertTrue(actions["open_url"]["params"]["browser"]["optional"])
            self.assertIn("type_text", actions)
            self.assertEqual(actions["type_text"]["params"]["mode"]["enum"], ["paste", "type"])
            self.assertEqual(actions["type_text"]["params"]["mode"]["default"], "paste")

            # 2. POST /api/v1/actions/test for open_url (default, specified browser, bad scheme)
            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "open_url", "params": {"url": "https://example.com"}}),
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])

            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps(
                    {
                        "action": "open_url",
                        "params": {"url": "http://localhost:8765", "browser": "Arc"},
                    }
                ),
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])
            self.assertEqual(
                host.opened_urls,
                [("https://example.com", None), ("http://localhost:8765", "Arc")],
            )

            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "open_url", "params": {"url": "javascript:alert(1)"}}),
            )
            self.assertEqual(status, 200)
            self.assertFalse(json.loads(body)["ok"])

            # 3. POST /api/v1/actions/test for type_text paste & type & untrusted
            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "type_text", "params": {"text": "测试文本"}}),
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])
            self.assertEqual(host.clipboard_text, "orig-clip")
            self.assertEqual(host.hotkeys, ["cmd+v"])

            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "type_text", "params": {"text": "direct", "mode": "type"}}),
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["ok"])
            self.assertEqual(host.typed_texts, ["direct"])

            host.accessibility_trusted = False
            status, body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "type_text", "params": {"text": "blocked", "mode": "paste"}}),
            )
            self.assertEqual(status, 200)
            res = json.loads(body)
            self.assertFalse(res["ok"])
            self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res["message"])

            # 4. PUT /api/v1/config/keymap validates open_url and type_text
            for bad_step in (
                {"action": "open_url", "params": {"url": "file:///etc/passwd"}},
                {"action": "open_url", "params": {"url": "javascript:alert(1)"}},
                {"action": "type_text", "params": {"text": ""}},
                {"action": "type_text", "params": {"text": "hi", "mode": "unknown"}},
            ):
                bad_km = {
                    "version": 1,
                    "profiles": {"fn0": {"keys": {"K01": {"on_press": [bad_step]}}}},
                    "led": [],
                }
                status, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(bad_km))
                self.assertEqual(status, 400, msg=f"expected 400 for {bad_step!r}")

            good_km = {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "open_url", "params": {"url": "https://example.com"}},
                                    {"action": "type_text", "params": {"text": "hi", "mode": "paste"}},
                                ]
                            }
                        }
                    }
                },
                "led": [],
            }
            status, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(good_km))
            self.assertEqual(status, 200)
        finally:
            eng.stop()

    def test_mouse_actions_and_media_volume_api(self):
        host = FakeHostSystem(accessibility_trusted=False)
        eng, srv = self._make_server(host_system=host)
        try:
            status, body = srv.route("GET", "/api/v1/actions", None)
            self.assertEqual(status, 200)
            by_name = {a["name"]: a for a in json.loads(body)}

            # media 动作每操作独立注册; 不再有混合的 media.control
            self.assertNotIn("media.control", by_name)
            for vaction in (
                "media.play", "media.pause", "media.play_pause",
                "media.next", "media.previous", "media.stop",
                "media.volume_up", "media.volume_down", "media.volume_mute",
                "media.volume_unmute", "media.volume_mute_toggle",
            ):
                self.assertIn(vaction, by_name)
            # 音量动作 schema 为空; 播放动作仅暴露可选 app
            self.assertEqual(by_name["media.volume_up"]["params"], {})
            self.assertEqual(by_name["media.volume_mute_toggle"]["params"], {})
            self.assertEqual(list(by_name["media.next"]["params"]), ["app"])
            self.assertTrue(by_name["media.next"]["params"]["app"]["optional"])
            # UI 分组与顺序元数据: 媒体动作同组, 且 previous 紧邻 next 之前, 播放类在音量类之前
            media_order = [a for a in json.loads(body) if a["name"].startswith("media.")]
            for a in media_order:
                self.assertEqual(a["group"], "媒体")
            idx = {a["name"]: i for i, a in enumerate(media_order)}
            self.assertLess(idx["media.previous"], idx["media.next"])
            self.assertEqual(idx["media.next"] - idx["media.previous"], 1)
            self.assertLess(idx["media.play"], idx["media.volume_mute_toggle"])

            # mouse.click & mouse.scroll schemas expose proper min/max and enums
            self.assertIn("mouse.click", by_name)
            click_params = by_name["mouse.click"]["params"]
            self.assertEqual(click_params["button"]["enum"], ["left", "right", "middle"])
            self.assertEqual(click_params["button"]["default"], "left")
            self.assertEqual(click_params["clicks"]["type"], "integer")
            self.assertEqual(click_params["clicks"]["default"], 1)
            self.assertEqual(click_params["clicks"]["min"], 1)
            self.assertEqual(click_params["clicks"]["max"], 2)

            self.assertIn("mouse.scroll", by_name)
            scroll_params = by_name["mouse.scroll"]["params"]
            self.assertEqual(scroll_params["direction"]["enum"], ["up", "down", "left", "right"])
            self.assertEqual(scroll_params["direction"]["default"], "down")
            self.assertEqual(scroll_params["amount"]["type"], "integer")
            self.assertEqual(scroll_params["amount"]["default"], 3)
            self.assertEqual(scroll_params["amount"]["min"], 1)
            self.assertEqual(scroll_params["amount"]["max"], 50)

            # Untrusted accessibility returns Chinese guidance
            for action_name, params in (
                ("mouse.click", {"button": "left", "clicks": 1}),
                ("mouse.scroll", {"direction": "down", "amount": 3}),
                ("media.volume_up", {}),
            ):
                st, res_body = srv.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": action_name, "params": params}),
                )
                self.assertEqual(st, 200)
                res = json.loads(res_body)
                self.assertFalse(res["ok"])
                self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", res["message"])

            # Trusted accessibility runs mouse.click and mouse.scroll
            host.accessibility_trusted = True
            st, res_body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "mouse.click", "params": {"button": "middle", "clicks": 2}}),
            )
            self.assertEqual(st, 200)
            self.assertTrue(json.loads(res_body)["ok"])
            self.assertEqual(host.mouse_clicks, [("middle", 2)])

            st, res_body = srv.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "mouse.scroll", "params": {"direction": "right", "amount": 8}}),
            )
            self.assertEqual(st, 200)
            self.assertTrue(json.loads(res_body)["ok"])
            self.assertEqual(host.mouse_scrolls, [("right", 8)])

            # media 音量动作可经 /api/v1/actions/test 试跑并路由至 HostSystem
            for vaction in (
                "media.volume_up",
                "media.volume_down",
                "media.volume_mute",
                "media.volume_unmute",
                "media.volume_mute_toggle",
            ):
                st, res_body = srv.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": vaction, "params": {}}),
                )
                self.assertEqual(st, 200)
                res = json.loads(res_body)
                self.assertTrue(res["ok"], (vaction, res))
                self.assertEqual(res["message"], vaction)
            self.assertEqual(
                host.volume_ops,
                ["up", "down", "mute", "unmute", "toggle"],
            )
            self.assertEqual(
                host.media_keys,
                ["sound_up", "sound_down", "mute", "mute", "mute"],
            )

            # PUT /api/v1/config/keymap validates mouse & media bounds/enums
            good_km = {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "mouse.click", "params": {"button": "left", "clicks": 2}},
                                ]
                            },
                            "knob.cw": {
                                "on_press": [
                                    {"action": "mouse.scroll", "params": {"direction": "up", "amount": 5}},
                                    {"action": "media.volume_up"},
                                ]
                            },
                        }
                    }
                },
                "led": [],
            }
            st, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(good_km))
            self.assertEqual(st, 200)

            # PUT 仍接受旧格式 media.control 载荷 (加载期迁移)
            legacy_km = {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "media.control", "params": {"cmd": "next", "app": "Safari"}},
                                    {"action": "media.control", "params": {"cmd": "volume.mute"}},
                                ]
                            }
                        }
                    }
                },
                "led": [],
            }
            status, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(legacy_km))
            self.assertEqual(status, 200)
            keymap = json.loads(srv.route("GET", "/api/v1/config/keymap", None)[1])
            steps = keymap["profiles"]["fn0"]["keys"]["K01"]["on_press"]
            self.assertEqual(
                [s["action"] for s in steps], ["media.next", "media.volume_mute_toggle"]
            )
            self.assertEqual(steps[0]["params"], {"app": "Safari"})
            self.assertEqual(steps[1]["params"], {})

            for bad_step in (
                {"action": "mouse.click", "params": {"button": "left", "clicks": 0}},
                {"action": "mouse.click", "params": {"button": "left", "clicks": 3}},
                {"action": "mouse.click", "params": {"button": "side", "clicks": 1}},
                {"action": "mouse.scroll", "params": {"direction": "down", "amount": 0}},
                {"action": "mouse.scroll", "params": {"direction": "down", "amount": 51}},
                {"action": "mouse.scroll", "params": {"direction": "diagonal", "amount": 3}},
                {"action": "media.control", "params": {"cmd": "volume.unknown"}},
            ):
                bad_km = {
                    "version": 1,
                    "profiles": {"fn0": {"keys": {"K01": {"on_press": [bad_step]}}}},
                    "led": [],
                }
                st, _ = srv.route("PUT", "/api/v1/config/keymap", json.dumps(bad_km))
                self.assertEqual(st, 400, msg=f"expected 400 for {bad_step!r}")
        finally:
            eng.stop()

    def test_platform_scoped_actions_and_brightness_across_darwin_and_win32(self):
        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac, srv_mac = self._make_server(host_system=mac_host)
        try:
            st, body = srv_mac.route("GET", "/api/v1/actions", None)
            self.assertEqual(st, 200)
            mac_actions = {a["name"]: a for a in json.loads(body)}
            for name in ("macos.brightness_down", "macos.brightness_up"):
                self.assertIn(name, mac_actions)
                self.assertEqual(mac_actions[name]["group"], "macOS 系统")
                self.assertEqual(mac_actions[name]["params"], {})
                self.assertEqual(mac_actions[name]["platforms"], ["darwin"])
                self.assertTrue(mac_actions[name]["supported"])
            self.assertEqual(mac_actions["media.volume_up"]["platforms"], [])
            self.assertTrue(mac_actions["media.volume_up"]["supported"])

            for name, expected_dir in (
                ("macos.brightness_down", "down"),
                ("macos.brightness_up", "up"),
            ):
                st, res_body = srv_mac.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": name, "params": {}}),
                )
                self.assertEqual(st, 200)
                res = json.loads(res_body)
                self.assertTrue(res["ok"], res)
                self.assertEqual(mac_host.brightness_ops[-1], expected_dir)
        finally:
            eng_mac.stop()

        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            win_host = FakeHostSystem(platform="win32")
            eng_win, srv_win = self._make_server(keymap_path=km_path, host_system=win_host)
            try:
                st, body = srv_win.route("GET", "/api/v1/actions", None)
                self.assertEqual(st, 200)
                win_actions = {a["name"]: a for a in json.loads(body)}
                # Full catalog is still returned on win32, with supported=False on macOS actions
                self.assertEqual(set(win_actions), set(mac_actions))
                for name in ("macos.brightness_down", "macos.brightness_up"):
                    self.assertEqual(win_actions[name]["platforms"], ["darwin"])
                    self.assertFalse(win_actions[name]["supported"])
                self.assertTrue(win_actions["media.volume_up"]["supported"])

                # Permissive keymap save & load on win32 containing macOS brightness steps
                cross_km = {
                    "version": 1,
                    "profiles": {
                        "fn0": {
                            "keys": {
                                "knob.ccw": {
                                    "on_press": [{"action": "macos.brightness_down", "params": {}}]
                                },
                                "knob.cw": {
                                    "on_press": [{"action": "macos.brightness_up", "params": {}}]
                                },
                            }
                        }
                    },
                    "led": [],
                }
                put_st, _ = srv_win.route("PUT", "/api/v1/config/keymap", json.dumps(cross_km))
                self.assertEqual(put_st, 200)
                get_st, get_body = srv_win.route("GET", "/api/v1/config/keymap", None)
                self.assertEqual(get_st, 200)
                loaded_km = json.loads(get_body)
                self.assertEqual(
                    loaded_km["profiles"]["fn0"]["keys"]["knob.ccw"]["on_press"][0]["action"],
                    "macos.brightness_down",
                )

                # Test action on win32 fails clearly without crashing or calling host
                test_st, test_body = srv_win.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": "macos.brightness_up", "params": {}}),
                )
                self.assertEqual(test_st, 200)
                res = json.loads(test_body)
                self.assertFalse(res["ok"])
                self.assertEqual(res["message"], "该动作仅支持 macOS 系统")
                self.assertEqual(win_host.brightness_ops, [])
            finally:
                eng_win.stop()

    def test_dictation_action_api_across_darwin_and_win32(self):
        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac, srv_mac = self._make_server(host_system=mac_host)
        try:
            st, body = srv_mac.route("GET", "/api/v1/actions", None)
            self.assertEqual(st, 200)
            mac_actions = {a["name"]: a for a in json.loads(body)}
            self.assertIn("macos.dictation", mac_actions)
            self.assertEqual(mac_actions["macos.dictation"]["group"], "macOS 系统")
            self.assertEqual(mac_actions["macos.dictation"]["params"], {})
            self.assertEqual(mac_actions["macos.dictation"]["platforms"], ["darwin"])
            self.assertTrue(mac_actions["macos.dictation"]["supported"])

            st, res_body = srv_mac.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "macos.dictation", "params": {}}),
            )
            self.assertEqual(st, 200)
            self.assertTrue(json.loads(res_body)["ok"])
            self.assertEqual(mac_host.dictation_triggers, 1)

            mac_host.dictation_enabled = False
            st, dis_body = srv_mac.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "macos.dictation", "params": {}}),
            )
            self.assertEqual(st, 200)
            dis_res = json.loads(dis_body)
            self.assertFalse(dis_res["ok"])
            self.assertIn("系统设置 → 键盘 → 听写", dis_res["message"])
            self.assertEqual(mac_host.dictation_triggers, 1)
        finally:
            eng_mac.stop()

        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            win_host = FakeHostSystem(platform="win32")
            eng_win, srv_win = self._make_server(keymap_path=km_path, host_system=win_host)
            try:
                st, body = srv_win.route("GET", "/api/v1/actions", None)
                self.assertEqual(st, 200)
                win_actions = {a["name"]: a for a in json.loads(body)}
                self.assertEqual(win_actions["macos.dictation"]["platforms"], ["darwin"])
                self.assertFalse(win_actions["macos.dictation"]["supported"])

                cross_km = {
                    "version": 1,
                    "profiles": {
                        "fn0": {
                            "keys": {
                                "K01": {
                                    "on_press": [{"action": "macos.dictation", "params": {}}]
                                }
                            }
                        }
                    },
                    "led": [],
                }
                put_st, _ = srv_win.route("PUT", "/api/v1/config/keymap", json.dumps(cross_km))
                self.assertEqual(put_st, 200)
                get_st, get_body = srv_win.route("GET", "/api/v1/config/keymap", None)
                self.assertEqual(get_st, 200)
                loaded_km = json.loads(get_body)
                self.assertEqual(
                    loaded_km["profiles"]["fn0"]["keys"]["K01"]["on_press"][0]["action"],
                    "macos.dictation",
                )

                test_st, test_body = srv_win.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": "macos.dictation", "params": {}}),
                )
                self.assertEqual(test_st, 200)
                res = json.loads(test_body)
                self.assertFalse(res["ok"])
                self.assertEqual(res["message"], "该动作仅支持 macOS 系统")
                self.assertEqual(win_host.dictation_triggers, 0)
            finally:
                eng_win.stop()

    def test_dictation_lighting_api_and_sse_across_darwin_and_win32(self):
        import time

        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            mac_host = FakeHostSystem(
                accessibility_trusted=True, platform="darwin", mic_active=False
            )
            eng_mac = Engine(
                Settings(),
                KeymapConfig(version=1, profiles={}, led=[]),
                transport=FakeKb1(),
                keymap_path=km_path,
                host_system=mac_host,
                dictation_poll_interval_s=0.015,
                dictation_start_poll_interval_s=0.015,
                dictation_start_grace_s=0.10,
            )
            srv_mac = ApiServer(eng_mac, "127.0.0.1", 0)
            r_fd, w_fd = os.pipe()
            reader = os.fdopen(r_fd, "r", encoding="utf-8")
            writer = os.fdopen(w_fd, "wb")
            sse_states: list[dict] = []

            def drain_sse() -> None:
                while True:
                    ev_type = ""
                    ev_data = ""
                    while True:
                        line = reader.readline()
                        if line == "":
                            return
                        if line == "\n":
                            break
                        if line.startswith("event:"):
                            ev_type = line.split(":", 1)[1].strip()
                        elif line.startswith("data:"):
                            ev_data = line.split(":", 1)[1].strip()
                    if ev_type == "state" and ev_data:
                        sse_states.append(json.loads(ev_data))

            sse_thread = threading.Thread(target=srv_mac.stream_sse, args=(writer,), daemon=True)
            read_thread = threading.Thread(target=drain_sse, daemon=True)
            sse_thread.start()
            read_thread.start()
            try:
                # 1) Legacy GET returns default dictation_led
                st, body = srv_mac.route("GET", "/api/v1/config/keymap", None)
                self.assertEqual(st, 200)
                km_json = json.loads(body)
                self.assertFalse(km_json["dictation_led"]["enabled"])
                self.assertEqual(km_json["dictation_led"]["end_flash_ms"], 400)

                # 2) PUT rejects invalid dictation_led fields
                for bad_dl in (
                    {"enabled": True, "active_color": "red"},
                    {"enabled": True, "end_flash_color": "#12345"},
                    {"enabled": True, "end_flash_ms": 99},
                    {"enabled": True, "end_flash_ms": 5001},
                ):
                    bad_km = {**km_json, "dictation_led": bad_dl}
                    bad_st, _ = srv_mac.route("PUT", "/api/v1/config/keymap", json.dumps(bad_km))
                    self.assertEqual(bad_st, 400)

                # 3) PUT valid dictation_led persists & GET /state + SSE reflect activation/deactivation
                good_km = {
                    "version": 1,
                    "profiles": km_json["profiles"],
                    "led": [{"when": {"media": "stopped"}, "color": "#0000FF"}],
                    "dictation_led": {
                        "enabled": True,
                        "active_color": "#ff3b30",
                        "end_flash_enabled": True,
                        "end_flash_color": "#34c759",
                        "end_flash_ms": 120,
                    },
                }
                put_st, _ = srv_mac.route("PUT", "/api/v1/config/keymap", json.dumps(good_km))
                self.assertEqual(put_st, 200)
                eng_mac.apply_media("stopped")

                st, _ = srv_mac.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": "macos.dictation", "params": {}}),
                )
                self.assertEqual(st, 200)
                mac_host.mic_active = True
                time.sleep(0.04)

                state_st, state_body = srv_mac.route("GET", "/api/v1/state", None)
                self.assertEqual(state_st, 200)
                state_active = json.loads(state_body)
                self.assertEqual(state_active["dictation"], {"active": True})
                self.assertEqual(state_active["led_status_color"], [255, 59, 48])

                # Wait into active, then drop mic -> reverts to stopped rule (#0000FF)
                time.sleep(0.04)
                mac_host.mic_active = False
                time.sleep(0.08)

                state_st2, state_body2 = srv_mac.route("GET", "/api/v1/state", None)
                self.assertEqual(state_st2, 200)
                state_idle = json.loads(state_body2)
                self.assertEqual(state_idle["dictation"], {"active": False})
                self.assertEqual(state_idle["led_status_color"], [0, 0, 255])

                self.assertTrue(any(s.get("dictation", {}).get("active") for s in sse_states))
                self.assertFalse(sse_states[-1]["dictation"]["active"])
            finally:
                eng_mac.stop()
                with contextlib.suppress(OSError):
                    writer.close()
                sse_thread.join(timeout=1.5)
                read_thread.join(timeout=1.5)
                with contextlib.suppress(OSError):
                    reader.close()

        # win32: PUT/GET dictation_led works, runtime state stays inactive
        win_host = FakeHostSystem(platform="win32", mic_active=True)
        eng_win, srv_win = self._make_server(host_system=win_host)
        try:
            win_km = {
                "version": 1,
                "profiles": {},
                "led": [{"when": {"media": "stopped"}, "color": "#0000FF"}],
                "dictation_led": {
                    "enabled": True,
                    "active_color": "#FF3B30",
                    "end_flash_enabled": True,
                    "end_flash_color": "#34C759",
                    "end_flash_ms": 400,
                },
            }
            put_st, _ = srv_win.route("PUT", "/api/v1/config/keymap", json.dumps(win_km))
            self.assertEqual(put_st, 200)
            eng_win.apply_media("stopped")
            st, state_body = srv_win.route("GET", "/api/v1/state", None)
            self.assertEqual(st, 200)
            win_state = json.loads(state_body)
            self.assertEqual(win_state["dictation"], {"active": False})
            self.assertEqual(win_state["led_status_color"], [0, 0, 255])
        finally:
            eng_win.stop()

    def test_mission_control_spotlight_and_dnd_api_across_darwin_and_win32(self):
        from kb1hub.platform.base import DEFAULT_DND_SHORTCUT_NAME, DND_SETUP_GUIDANCE

        mac_host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        eng_mac, srv_mac = self._make_server(host_system=mac_host)
        try:
            st, body = srv_mac.route("GET", "/api/v1/actions", None)
            self.assertEqual(st, 200)
            mac_actions = {a["name"]: a for a in json.loads(body)}
            for name, expected_order in (
                ("macos.mission_control", 20),
                ("macos.spotlight", 30),
                ("macos.do_not_disturb", 50),
            ):
                self.assertIn(name, mac_actions)
                self.assertEqual(mac_actions[name]["group"], "macOS 系统")
                self.assertEqual(mac_actions[name]["order"], expected_order)
                self.assertEqual(mac_actions[name]["platforms"], ["darwin"])
                self.assertTrue(mac_actions[name]["supported"])

            self.assertEqual(mac_actions["macos.mission_control"]["params"], {})
            self.assertEqual(mac_actions["macos.spotlight"]["params"], {})
            self.assertEqual(
                mac_actions["macos.do_not_disturb"]["params"]["shortcut_name"]["default"],
                DEFAULT_DND_SHORTCUT_NAME,
            )
            self.assertTrue(
                mac_actions["macos.do_not_disturb"]["params"]["shortcut_name"]["optional"]
            )

            # Test mission_control & spotlight on darwin
            for name in ("macos.mission_control", "macos.spotlight"):
                st, res_body = srv_mac.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": name, "params": {}}),
                )
                self.assertEqual(st, 200)
                self.assertTrue(json.loads(res_body)["ok"])
            self.assertEqual(mac_host.mission_control_triggers, 1)
            self.assertEqual(mac_host.spotlight_triggers, 1)

            # Test do_not_disturb: default, custom, empty, and unconfigured guidance
            for params, expected in (
                ({}, DEFAULT_DND_SHORTCUT_NAME),
                ({"shortcut_name": "Focus Work"}, "Focus Work"),
                ({"shortcut_name": ""}, None),
            ):
                st, res_body = srv_mac.route(
                    "POST",
                    "/api/v1/actions/test",
                    json.dumps({"action": "macos.do_not_disturb", "params": params}),
                )
                self.assertEqual(st, 200)
                self.assertTrue(json.loads(res_body)["ok"])
                self.assertEqual(mac_host.dnd_toggles[-1], expected)

            mac_host.dnd_configured = False
            st, dnd_err_body = srv_mac.route(
                "POST",
                "/api/v1/actions/test",
                json.dumps({"action": "macos.do_not_disturb", "params": {}}),
            )
            self.assertEqual(st, 200)
            dnd_err = json.loads(dnd_err_body)
            self.assertFalse(dnd_err["ok"])
            self.assertEqual(dnd_err["message"], DND_SETUP_GUIDANCE)
        finally:
            eng_mac.stop()

        with tempfile.TemporaryDirectory() as td:
            km_path = os.path.join(td, "keymap.yaml")
            win_host = FakeHostSystem(platform="win32")
            eng_win, srv_win = self._make_server(keymap_path=km_path, host_system=win_host)
            try:
                st, body = srv_win.route("GET", "/api/v1/actions", None)
                self.assertEqual(st, 200)
                win_actions = {a["name"]: a for a in json.loads(body)}
                for name in (
                    "macos.mission_control",
                    "macos.spotlight",
                    "macos.do_not_disturb",
                ):
                    self.assertEqual(win_actions[name]["platforms"], ["darwin"])
                    self.assertFalse(win_actions[name]["supported"])

                # Permissive keymap save & load on win32
                cross_km = {
                    "version": 1,
                    "profiles": {
                        "fn0": {
                            "keys": {
                                "K01": {
                                    "on_press": [
                                        {"action": "macos.mission_control", "params": {}},
                                        {"action": "macos.spotlight", "params": {}},
                                        {
                                            "action": "macos.do_not_disturb",
                                            "params": {"shortcut_name": "Focus Work"},
                                        },
                                    ]
                                }
                            }
                        }
                    },
                    "led": [],
                }
                put_st, _ = srv_win.route("PUT", "/api/v1/config/keymap", json.dumps(cross_km))
                self.assertEqual(put_st, 200)
                get_st, get_body = srv_win.route("GET", "/api/v1/config/keymap", None)
                self.assertEqual(get_st, 200)
                loaded_km = json.loads(get_body)
                self.assertEqual(
                    [s["action"] for s in loaded_km["profiles"]["fn0"]["keys"]["K01"]["on_press"]],
                    ["macos.mission_control", "macos.spotlight", "macos.do_not_disturb"],
                )

                # Invalid shortcut_name type returns 400
                bad_km = {
                    "version": 1,
                    "profiles": {
                        "fn0": {
                            "keys": {
                                "K01": {
                                    "on_press": [
                                        {
                                            "action": "macos.do_not_disturb",
                                            "params": {"shortcut_name": 123},
                                        }
                                    ]
                                }
                            }
                        }
                    },
                    "led": [],
                }
                bad_st, _ = srv_win.route("PUT", "/api/v1/config/keymap", json.dumps(bad_km))
                self.assertEqual(bad_st, 400)

                # Test actions on win32 fail cleanly without touching host
                for name in (
                    "macos.mission_control",
                    "macos.spotlight",
                    "macos.do_not_disturb",
                ):
                    test_st, test_body = srv_win.route(
                        "POST",
                        "/api/v1/actions/test",
                        json.dumps({"action": name, "params": {}}),
                    )
                    self.assertEqual(test_st, 200)
                    res = json.loads(test_body)
                    self.assertFalse(res["ok"])
                    self.assertEqual(res["message"], "该动作仅支持 macOS 系统")
                self.assertEqual(win_host.mission_control_triggers, 0)
                self.assertEqual(win_host.spotlight_triggers, 0)
                self.assertEqual(win_host.dnd_toggles, [])
            finally:
                eng_win.stop()


if __name__ == "__main__":
    unittest.main()
