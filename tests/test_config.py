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
        finally:
            os.unlink(name)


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


if __name__ == "__main__":
    unittest.main()
