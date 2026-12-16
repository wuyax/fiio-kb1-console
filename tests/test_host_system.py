"""macOS 宿主系统边界适配器与快捷键规范化测试。"""

import unittest

from kb1hub.host_system import (
    ACCESSIBILITY_ERROR_MSG,
    FakeHostSystem,
    MacHostSystem,
    normalize_hotkey,
)


class TestNormalizeHotkey(unittest.TestCase):
    def test_canonicalizes_modifiers_aliases_and_keys(self):
        self.assertEqual(normalize_hotkey("Command+C"), (["cmd"], "c"))
        self.assertEqual(normalize_hotkey("shift+meta+4"), (["cmd", "shift"], "4"))
        self.assertEqual(normalize_hotkey("Option+Control+Return"), (["ctrl", "alt"], "enter"))
        self.assertEqual(normalize_hotkey("ctrl+tab"), (["ctrl"], "tab"))
        self.assertEqual(normalize_hotkey("space"), ([], "space"))
        self.assertEqual(normalize_hotkey("F12"), ([], "f12"))
        self.assertEqual(normalize_hotkey("esc"), ([], "escape"))
        self.assertEqual(normalize_hotkey("bs"), ([], "backspace"))
        self.assertEqual(normalize_hotkey("del"), ([], "delete"))
        self.assertEqual(normalize_hotkey("cmd+plus"), (["cmd"], "="))
        self.assertEqual(normalize_hotkey("cmd+ArrowLeft"), (["cmd"], "left"))
        self.assertEqual(normalize_hotkey("ctrl+pgup"), (["ctrl"], "pageup"))

    def test_rejects_empty_unknown_or_incomplete_hotkeys(self):
        for bad in ("", "   ", "cmd+", "+c", "cmd++c", "cmd+unknownkey", "cmd+shift", "a+b"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_hotkey(bad)


class TestHostSystemAdapters(unittest.TestCase):
    def test_fake_host_system_records_and_enforces_trust(self):
        host = FakeHostSystem(accessibility_trusted=True)
        self.assertTrue(host.is_accessibility_trusted())
        host.send_hotkey("Shift+Command+C")
        self.assertEqual(host.hotkeys, ["cmd+shift+c"])

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as ctx:
            host.send_hotkey("cmd+c")
        self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", str(ctx.exception))

    def test_mac_host_system_accessibility_check_returns_bool(self):
        mac = MacHostSystem()
        self.assertIsInstance(mac.is_accessibility_trusted(), bool)


if __name__ == "__main__":
    unittest.main()
