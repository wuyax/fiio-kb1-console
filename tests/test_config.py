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
            {"action": "type_text", "params": {"text": "ok", "mode": 123}},
            {"action": "type_text", "params": {"text": "ok", "mode": None}},
        ]
        for step in bad_cases:
            with self.subTest(step=step):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {"version": 1, "profiles": {"fn0": {"keys": {"K01": {"on_press": [step]}}}}}
                    )

    def test_mouse_and_media_volume_action_validation(self):
        from pydantic import ValidationError

        ok_km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "mouse.click", "params": {"button": "right", "clicks": 2}},
                                    {"action": "mouse.scroll", "params": {"direction": "up", "amount": 50}},
                                    {"action": "media.volume_up"},
                                    {"action": "media.volume_down"},
                                    {"action": "media.volume_mute_toggle"},
                                ]
                            }
                        }
                    }
                },
            }
        )
        steps = ok_km.resolve_binding("K01", "fn0").on_press
        self.assertEqual(len(steps), 5)

        bad_cases = [
            {"action": "mouse.click", "params": {"button": "side", "clicks": 1}},
            {"action": "mouse.click", "params": {"button": "left", "clicks": 0}},
            {"action": "mouse.click", "params": {"button": "left", "clicks": 3}},
            {"action": "mouse.click", "params": {"button": "left", "clicks": True}},
            {"action": "mouse.scroll", "params": {"direction": "diagonal", "amount": 3}},
            {"action": "mouse.scroll", "params": {"direction": "down", "amount": 0}},
            {"action": "mouse.scroll", "params": {"direction": "down", "amount": 51}},
            {"action": "mouse.scroll", "params": {"direction": "down", "amount": False}},
            {"action": "media.control", "params": {"cmd": "volume.bogus"}},
        ]
        for bad_step in bad_cases:
            with self.subTest(bad_step=bad_step):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {
                            "version": 1,
                            "profiles": {"fn0": {"keys": {"K01": {"on_press": [bad_step]}}}},
                        }
                    )

    def test_legacy_media_control_steps_migrate_on_load(self):
        from pydantic import ValidationError

        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "media.control", "params": {"cmd": "previous"}},
                                    {"action": "media.control", "params": {"cmd": "volume.mute"}},
                                    {"action": "media.control", "params": {"cmd": "next", "app": "Safari"}},
                                    {"action": "media.control", "params": {"cmd": "volume.up"}},
                                ]
                            }
                        }
                    }
                },
            }
        )
        steps = km.resolve_binding("K01", "fn0").on_press
        self.assertEqual(
            [s.action for s in steps],
            ["media.previous", "media.volume_mute_toggle", "media.next", "media.volume_up"],
        )
        # 播放动作保留 app; 音量动作丢弃 app 与 cmd
        self.assertEqual(steps[2].params, {"app": "Safari"})
        self.assertEqual(steps[1].params, {})
        self.assertEqual(steps[3].params, {})
        for step in steps:
            self.assertNotIn("cmd", step.params)
        # app 空串不迁移
        km2 = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {"fn0": {"keys": {"K01": {"on_press": [
                    {"action": "media.control", "params": {"cmd": "play", "app": ""}},
                ]}}}},
            }
        )
        self.assertEqual(km2.resolve_binding("K01", "fn0").on_press[0].params, {})

        # 未知旧 cmd 拒绝加载, 保持配置严格
        for bad_cmd in ("bogus", 123):
            with self.subTest(bad_cmd=bad_cmd):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {
                            "version": 1,
                            "profiles": {"fn0": {"keys": {"K01": {"on_press": [
                                {"action": "media.control", "params": {"cmd": bad_cmd}},
                            ]}}}},
                        }
                    )
        # 非 dict params 也拒绝
        with self.assertRaises(ValidationError):
            KeymapConfig.model_validate(
                {"version": 1, "profiles": {"fn0": {"keys": {"K01": {"on_press": [
                    {"action": "media.control", "params": "nope"},
                ]}}}}}
            )

    def test_dictation_led_defaults_backward_compat_and_validation(self):
        from pydantic import ValidationError

        # 1) 旧版 version: 1 keymap 省略 dictation_led 时无损加载并填入默认值
        legacy = KeymapConfig.model_validate({"version": 1, "profiles": {}, "led": []})
        self.assertEqual(legacy.version, 1)
        self.assertFalse(legacy.dictation_led.enabled)
        self.assertEqual(legacy.dictation_led.active_color, "#FF3B30")
        self.assertFalse(legacy.dictation_led.end_flash_enabled)
        self.assertEqual(legacy.dictation_led.end_flash_color, "#34C759")
        self.assertEqual(legacy.dictation_led.end_flash_ms, 400)

        # 2) 显式配置与大小写归一化 + YAML 往返
        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {},
                "led": [],
                "dictation_led": {
                    "enabled": True,
                    "active_color": "#ff3b30",
                    "end_flash_enabled": True,
                    "end_flash_color": "#34c759",
                    "end_flash_ms": 1200,
                },
            }
        )
        self.assertTrue(km.dictation_led.enabled)
        self.assertEqual(km.dictation_led.active_color, "#FF3B30")
        self.assertTrue(km.dictation_led.end_flash_enabled)
        self.assertEqual(km.dictation_led.end_flash_color, "#34C759")
        self.assertEqual(km.dictation_led.end_flash_ms, 1200)

        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "keymap.yaml")
            km.save_yaml(p)
            reloaded = KeymapConfig.from_yaml(p)
            self.assertEqual(reloaded.model_dump(), km.model_dump())

        # 3) 颜色与时长边界严格校验
        for bad_dictation_led in (
            {"active_color": "FF3B30"},
            {"active_color": "#FFF"},
            {"active_color": "#GGGGGG"},
            {"end_flash_color": "red"},
            {"end_flash_ms": 99},
            {"end_flash_ms": 5001},
            {"end_flash_ms": True},
            {"end_flash_ms": False},
            {"end_flash_ms": 400.5},
            {"end_flash_ms": "fast"},
        ):
            with self.subTest(bad_dictation_led=bad_dictation_led):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {"version": 1, "profiles": {}, "dictation_led": bad_dictation_led}
                    )

    def test_macos_system_actions_config_validation(self):
        from pydantic import ValidationError
        import kb1hub.actions.builtin as _builtin  # noqa: F401

        km = KeymapConfig.model_validate(
            {
                "version": 1,
                "profiles": {
                    "fn0": {
                        "keys": {
                            "K01": {
                                "on_press": [
                                    {"action": "macos.mission_control"},
                                    {"action": "macos.spotlight", "params": {}},
                                    {"action": "macos.do_not_disturb"},
                                    {
                                        "action": "macos.do_not_disturb",
                                        "params": {"shortcut_name": "Focus Work"},
                                    },
                                    {
                                        "action": "macos.do_not_disturb",
                                        "params": {"shortcut_name": ""},
                                    },
                                ]
                            }
                        }
                    }
                },
            }
        )
        steps = km.resolve_binding("K01", "fn0").on_press
        self.assertEqual(len(steps), 5)

        for bad_val in (123, True, ["Focus"]):
            with self.subTest(bad_val=bad_val):
                with self.assertRaises(ValidationError):
                    KeymapConfig.model_validate(
                        {
                            "version": 1,
                            "profiles": {
                                "fn0": {
                                    "keys": {
                                        "K01": {
                                            "on_press": [
                                                {
                                                    "action": "macos.do_not_disturb",
                                                    "params": {"shortcut_name": bad_val},
                                                }
                                            ]
                                        }
                                    }
                                }
                            },
                        }
                    )


if __name__ == "__main__":
    unittest.main()
