"""配置模型测试。"""

import os
import tempfile
import unittest

from kb1hub.config import DeviceConfig, KeymapConfig, Settings


class TestSettings(unittest.TestCase):
    def test_hex_coercion(self):
        s = Settings.model_validate({"device": {"vid": "0x8089", "pid": "0x0008"}})
        self.assertEqual(s.device.vid, 0x8089)
        self.assertEqual(s.device.pid, 8)

    def test_from_yaml_roundtrip(self):
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
            f.write("device:\n  vid: 0x8089\n  pid: 0x0008\napi:\n  port: 9999\n")
            name = f.name
        try:
            s = Settings.from_yaml(name)
            self.assertEqual(s.api.port, 9999)
            self.assertEqual(s.gestures.long_press_ms, 450)
            self.assertEqual(s.gestures.double_press_ms, 300)
        finally:
            os.unlink(name)

    def test_save_yaml_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "settings.yaml")
            s = Settings.model_validate(
                {
                    "media": {"apps": ["Spotify"], "poll_interval_s": 2.0},
                    "gestures": {"long_press_ms": 550, "double_press_ms": 250},
                }
            )
            s.save_yaml(p)
            reloaded = Settings.from_yaml(p)
            self.assertEqual(reloaded.model_dump(), s.model_dump())


class TestKeymap(unittest.TestCase):
    def test_parse(self):
        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "default": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "launch_app", "params": {"app": "Music"}}
                                ]
                            }
                        }
                    }
                },
                "led": [{"when": {"media": "playing"}, "color": "#00FF00"}],
            }
        )
        binding = km.resolve("default").keys["K01"]
        self.assertEqual(binding.on_press[0].action, "launch_app")
        self.assertEqual(km.led[0].color, "#00FF00")
        self.assertEqual(km.version, 1)

    def test_load_default_keymap_yaml(self):
        km = KeymapConfig.from_yaml("config/keymap.yaml")
        self.assertEqual(km.resolve("default").keys, {})
        self.assertEqual(len(km.led), 3)

    def test_resolve_binding_layer_override_and_save_yaml(self):
        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "default": {
                        "keys": {
                            "K01": {"on_press": [{"action": "launch_app", "params": {"app": "Music"}}]}
                        }
                    },
                    "fn1": {
                        "keys": {
                            "K02": {"on_press": [{"action": "launch_app", "params": {"app": "Safari"}}]}
                        }
                    },
                },
            }
        )
        self.assertEqual(km.resolve_binding("K02", "fn1").on_press[0].params["app"], "Safari")
        self.assertEqual(km.resolve_binding("K01", "fn1").on_press[0].params["app"], "Music")
        self.assertIsNone(km.resolve_binding("K03", "fn1"))

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "keymap.yaml")
            km.save_yaml(p)
            reloaded = KeymapConfig.from_yaml(p)
            self.assertEqual(reloaded.model_dump(), km.model_dump())

    def test_gesture_fields_parse_and_roundtrip(self):
        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [{"action": "launch_app", "params": {"app": "Music"}}],
                                "on_long_press": [{"action": "flash_led", "params": {"color": "#FF00FF"}}],
                                "on_double_press": [{"action": "run_script", "params": {"cmd": "echo hi"}}],
                            }
                        }
                    }
                },
            }
        )
        binding = km.resolve_binding("K01", "fn0")
        self.assertEqual(len(binding.on_press), 1)
        self.assertEqual(binding.on_long_press[0].action, "flash_led")
        self.assertEqual(binding.on_double_press[0].action, "run_script")
        self.assertFalse(binding.is_empty())

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "keymap.yaml")
            km.save_yaml(p)
            reloaded = KeymapConfig.from_yaml(p)
            self.assertEqual(reloaded.model_dump(), km.model_dump())

    def test_open_url_and_type_text_validation(self):
        from pydantic import ValidationError

        ok = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {
                                        "action": "open_url",
                                        "params": {"url": "https://example.com", "browser": "Safari"},
                                    },
                                    {
                                        "action": "type_text",
                                        "params": {"text": "你好", "mode": "paste"},
                                    },
                                    {
                                        "action": "type_text",
                                        "params": {"text": "abc", "mode": "type"},
                                    },
                                ]
                            }
                        }
                    }
                },
            }
        )
        self.assertEqual(len(ok.resolve_binding("K01", "fn0").on_press), 3)

        bad_cases = [
            {"action": "open_url", "params": {"url": ""}},
            {"action": "open_url", "params": {"url": "file:///etc/passwd"}},
            {"action": "open_url", "params": {"url": "javascript:alert(1)"}},
            {"action": "open_url", "params": {"url": "https://example.com", "browser": 123}},
            {"action": "type_text", "params": {"text": ""}},
            {"action": "type_text", "params": {"text": "   "}},
            {"action": "type_text", "params": {"text": "ok", "mode": "bad"}},
        ]
        for step in bad_cases:
            with self.subTest(step=step):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {"version": 1, "profiles": {"fn0": {"keys": {"K01": {"on_press": [step]}}}}}
                    )


if __name__ == "__main__":
    unittest.main()
