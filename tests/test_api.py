"""REST API 与内置 Web UI 路由测试 (无硬件依赖)。"""

import json
import os
import tempfile
import unittest

from kb1hub.api import ApiServer
from kb1hub.config import KeymapConfig, Settings
from kb1hub.device.mock import FakeKb1
from kb1hub.engine import Engine


class TestApiAndWebUi(unittest.TestCase):
    def _make_server(self, keymap_path: str | None = None):
        eng = Engine(
            Settings(),
            KeymapConfig.from_yaml("config/keymap.yaml"),
            transport=FakeKb1(),
            keymap_path=keymap_path,
        )
        return eng, ApiServer(eng, "127.0.0.1", 0)

    def test_static_web_assets_served(self):
        _eng, srv = self._make_server()
        status, ctype, body = srv.route_http("GET", "/assets/app.css", None)
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("text/css"))
        self.assertIn("color-scheme: light dark", body)
        self.assertIn(".knob-widget", body)

        status, ctype, body = srv.route_http("GET", "/assets/app.js", None)
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("application/javascript"))
        self.assertIn("knob.press_cw", body)
        self.assertIn("on_long_press", body)

        status, ctype, body = srv.route_http("GET", "/", None)
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("text/html"))
        self.assertIn("trigger-tabs", body)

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
        k01 = layout["keys"][0]
        self.assertTrue(k01["supports_gestures"])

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
                    }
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
            self.assertIn("K01", reloaded.profiles["fn2"].keys)
            self.assertEqual(
                reloaded.profiles["fn2"].keys["K01"].on_long_press[0].action,
                "flash_led",
            )


if __name__ == "__main__":
    unittest.main()
