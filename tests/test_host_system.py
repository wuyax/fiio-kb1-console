"""macOS 宿主系统边界适配器与快捷键规范化测试。"""

import unittest

from kb1hub.host_system import (
    ACCESSIBILITY_ERROR_MSG,
    FakeHostSystem,
    HostSystem,
    MacHostSystem,
    normalize_hotkey,
    validate_http_url,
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

    def test_fake_host_system_mouse_click_and_scroll(self):
        host = FakeHostSystem(accessibility_trusted=True)
        host.mouse_click("left", 1)
        host.mouse_click("right", 2)
        host.mouse_click("middle", 1)
        self.assertEqual(
            host.mouse_clicks,
            [("left", 1), ("right", 2), ("middle", 1)],
        )

        host.mouse_scroll("up", 3)
        host.mouse_scroll("down", 10)
        host.mouse_scroll("left", 1)
        host.mouse_scroll("right", 50)
        self.assertEqual(
            host.mouse_scrolls,
            [("up", 3), ("down", 10), ("left", 1), ("right", 50)],
        )

        for bad_btn in ("", "side", 123):
            with self.assertRaises(ValueError):
                host.mouse_click(bad_btn, 1)  # type: ignore[arg-type]
        for bad_clicks in (0, 3, -1, True, "1"):
            with self.assertRaises(ValueError):
                host.mouse_click("left", bad_clicks)  # type: ignore[arg-type]
        for bad_dir in ("", "diagonal", None):
            with self.assertRaises(ValueError):
                host.mouse_scroll(bad_dir, 3)  # type: ignore[arg-type]
        for bad_amt in (0, 51, -2, True, "3"):
            with self.assertRaises(ValueError):
                host.mouse_scroll("down", bad_amt)  # type: ignore[arg-type]

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as click_ctx:
            host.mouse_click("left", 1)
        self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", str(click_ctx.exception))

        with self.assertRaises(PermissionError) as scroll_ctx:
            host.mouse_scroll("down", 3)
        self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", str(scroll_ctx.exception))

    def test_mac_host_system_accessibility_check_and_protocol(self):
        from kb1hub.host_system import HostSystem

        mac = MacHostSystem()
        self.assertIsInstance(mac, HostSystem)
        self.assertIsInstance(mac.is_accessibility_trusted(), bool)
        with self.assertRaises(ValueError):
            mac.mouse_click("invalid", 1)
        with self.assertRaises(ValueError):
            mac.mouse_click("left", 3)
        with self.assertRaises(ValueError):
            mac.mouse_scroll("diagonal", 3)
        with self.assertRaises(ValueError):
            mac.mouse_scroll("down", 51)

    def test_validate_http_url_accepts_http_https_and_rejects_others(self):
        self.assertEqual(validate_http_url("https://example.com/a?b=1"), "https://example.com/a?b=1")
        self.assertEqual(validate_http_url("  http://localhost:8765  "), "http://localhost:8765")
        for bad in (
            "",
            "   ",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "data:text/html,hi",
            "ftp://example.com",
            "example.com",
            "http://",
            "https:///path",
            "https://bad url.com",
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_http_url(bad)

    def test_fake_host_system_open_url_records_url_and_browser(self):
        host = FakeHostSystem(accessibility_trusted=False)
        host.open_url("https://example.com")
        host.open_url("http://localhost:8765", browser="  Safari  ")
        self.assertEqual(
            host.opened_urls,
            [
                ("https://example.com", None),
                ("http://localhost:8765", "Safari"),
            ],
        )
        with self.assertRaises(ValueError):
            host.open_url("file:///etc/passwd")

    def test_fake_host_system_clipboard_and_type_text_enforce_trust_and_protocol(self):
        host = FakeHostSystem(accessibility_trusted=True, clipboard_text="before")
        self.assertIsInstance(host, HostSystem)
        self.assertIsInstance(MacHostSystem(), HostSystem)

        self.assertEqual(host.get_clipboard_text(), "before")
        host.set_clipboard_text("temp")
        self.assertEqual(host.get_clipboard_text(), "temp")

        host.type_text("hello 世界")
        self.assertEqual(host.typed_texts, ["hello 世界"])
        self.assertEqual(host.get_clipboard_text(), "temp")

        with self.assertRaises(ValueError):
            host.type_text("")

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as ctx:
            host.type_text("blocked")
        self.assertIn("系统设置 → 隐私与安全性 → 辅助功能", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
