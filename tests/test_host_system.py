"""宿主系统边界适配器、跨平台校验与快捷键规范化测试。"""

import plistlib
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from kb1hub.host_system import (
    ACCESSIBILITY_ERROR_MSG,
    FakeHostSystem,
    HostSystem,
    LinuxHostSystem,
    MacHostSystem,
    UnsupportedHostSystem,
    WinHostSystem,
    create_host_system,
    format_hotkey,
    normalize_hotkey,
    resolve_hotkey_for_platform,
    validate_http_url,
    validate_volume_op,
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
        self.assertEqual(normalize_hotkey("mod+c"), (["mod"], "c"))
        self.assertEqual(normalize_hotkey("Primary+Shift+z"), (["mod", "shift"], "z"))
        self.assertEqual(normalize_hotkey("accel+v"), (["mod"], "v"))
        self.assertEqual(normalize_hotkey("cmdorctrl+s"), (["mod"], "s"))

    def test_resolves_logical_mod_per_target_platform_and_deduplicates(self):
        self.assertEqual(resolve_hotkey_for_platform("mod+c", "darwin"), (["cmd"], "c"))
        self.assertEqual(resolve_hotkey_for_platform("mod+c", "win32"), (["ctrl"], "c"))
        self.assertEqual(resolve_hotkey_for_platform("mod+c", "linux"), (["ctrl"], "c"))
        self.assertEqual(
            format_hotkey(*resolve_hotkey_for_platform("mod+cmd+c", "darwin")),
            "cmd+c",
        )
        self.assertEqual(
            format_hotkey(*resolve_hotkey_for_platform("mod+ctrl+c", "win32")),
            "ctrl+c",
        )
        self.assertEqual(
            format_hotkey(*resolve_hotkey_for_platform("mod+alt+shift+x", "linux")),
            "ctrl+alt+shift+x",
        )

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

    def test_validate_volume_op_and_fake_host_system_control_volume(self):
        for op in ("up", "down", "mute", "unmute", "toggle"):
            self.assertEqual(validate_volume_op(op), op)
        for bad in ("", "louder", None, 1, True):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_volume_op(bad)  # type: ignore[arg-type]

        host = FakeHostSystem(accessibility_trusted=True, muted=False)
        host.control_volume("mute")
        self.assertTrue(host.muted)
        self.assertEqual(host.media_keys, ["mute"])
        # 幂等静音: 已静音时不重复按键
        host.control_volume("mute")
        self.assertTrue(host.muted)
        self.assertEqual(host.media_keys, ["mute"])

        # 音量+ 会解除静音 (与 macOS 原生对齐)
        host.control_volume("up")
        self.assertFalse(host.muted)
        self.assertEqual(host.media_keys, ["mute", "sound_up"])

        # 已非静音时 unmute 为幂等 no-op
        host.control_volume("unmute")
        self.assertFalse(host.muted)
        self.assertEqual(host.media_keys, ["mute", "sound_up"])

        host.control_volume("toggle")
        self.assertTrue(host.muted)
        host.control_volume("unmute")
        self.assertFalse(host.muted)
        host.control_volume("down")
        self.assertEqual(
            host.media_keys,
            ["mute", "sound_up", "mute", "mute", "sound_down"],
        )
        self.assertEqual(
            host.volume_ops,
            ["mute", "mute", "up", "unmute", "toggle", "unmute", "down"],
        )

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as ctx:
            host.control_volume("up")
        self.assertEqual(str(ctx.exception), ACCESSIBILITY_ERROR_MSG)

    def test_mac_host_system_control_volume_dispatch_and_arm64_cgevent_construction(self):
        import threading
        from unittest import mock

        mac = MacHostSystem()
        with self.assertRaises(ValueError):
            mac.control_volume("invalid")

        # 校验 up/down/toggle 以及 mute/unmute 在静音状态 False/True/None 下的分派
        posted: list[int] = []
        fallback_calls: list[bool] = []
        with (
            mock.patch.object(mac, "_require_trusted"),
            mock.patch.object(mac, "_post_system_media_key", side_effect=posted.append),
            mock.patch.object(mac, "_fallback_set_output_muted", side_effect=fallback_calls.append),
        ):
            mac.control_volume("up")
            mac.control_volume("down")
            mac.control_volume("toggle")
            self.assertEqual(posted, [0, 1, 7])
            posted.clear()

            with mock.patch.object(mac, "_get_output_muted", return_value=False):
                mac.control_volume("mute")
                mac.control_volume("unmute")
            self.assertEqual(posted, [7])
            self.assertEqual(fallback_calls, [])
            posted.clear()

            with mock.patch.object(mac, "_get_output_muted", return_value=True):
                mac.control_volume("mute")
                mac.control_volume("unmute")
            self.assertEqual(posted, [7])
            self.assertEqual(fallback_calls, [])
            posted.clear()

            with mock.patch.object(mac, "_get_output_muted", return_value=None):
                mac.control_volume("mute")
                mac.control_volume("unmute")
            self.assertEqual(posted, [])
            self.assertEqual(fallback_calls, [True, False])

        self.assertFalse(hasattr(mac, "_load_appkit_objc"))
        self.assertFalse(hasattr(mac, "_appkit"))

        # 只读构造测试 (不调用 CGEventPost): 验证工作线程下纯 CoreGraphics 构造与字段完整
        if sys.platform == "darwin":
            app_svc, cf = mac._load_frameworks()
            observed_types: list[int] = []
            errors: list[BaseException] = []

            def worker():
                try:
                    for _ in range(3):
                        for key_type in (0, 1, 7):
                            for is_down in (True, False):
                                cg_ev = mac._create_system_media_cgevent(key_type, is_down=is_down)
                                try:
                                    ev_type = int(app_svc.CGEventGetType(cg_ev))
                                    observed_types.append(ev_type)
                                    expected_flags = (0x0A if is_down else 0x0B) << 8
                                    expected_data1 = (key_type << 16) | expected_flags
                                    self.assertEqual(ev_type, 14)
                                    self.assertEqual(int(app_svc.CGEventGetFlags(cg_ev)), expected_flags)
                                    self.assertEqual(
                                        int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x53)), 8
                                    )
                                    self.assertEqual(
                                        int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x95)),
                                        expected_data1,
                                    )
                                    self.assertEqual(
                                        int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x96)), -1
                                    )
                                finally:
                                    cf.CFRelease(cg_ev)
                except BaseException as exc:  # pragma: no cover
                    errors.append(exc)

            t = threading.Thread(target=worker)
            t.start()
            t.join(timeout=5)
            self.assertEqual(errors, [])
            self.assertEqual(observed_types, [14] * 18)

    def test_platform_factory_and_skeleton_adapters(self):
        self.assertIsInstance(create_host_system("darwin"), MacHostSystem)
        self.assertIsInstance(create_host_system("win32"), WinHostSystem)
        self.assertIsInstance(create_host_system("linux"), LinuxHostSystem)
        self.assertIsInstance(create_host_system("freebsd"), UnsupportedHostSystem)

        for adapter in (WinHostSystem(), LinuxHostSystem(), UnsupportedHostSystem("plan9")):
            self.assertIsInstance(adapter, HostSystem)
            info = adapter.platform_info()
            self.assertTrue(info.display_name)
            self.assertTrue(info.hid_permission_hint)
            perm = adapter.input_permission_status()
            self.assertFalse(perm.required)
            self.assertTrue(perm.granted)
            self.assertTrue(adapter.is_accessibility_trusted())
            self.assertEqual(adapter.get_media_state(["Music", "Spotify"]), ("stopped", None))
            self.assertIsNone(adapter.get_clipboard_text())

            # 参数校验在抛出 NotImplementedError 前执行
            with self.assertRaises(ValueError):
                adapter.send_hotkey("bad+key")
            with self.assertRaises(ValueError):
                adapter.open_url("file:///etc/passwd")
            with self.assertRaises(ValueError):
                adapter.launch_app("   ")
            with self.assertRaises(ValueError):
                adapter.control_volume("louder")
            with self.assertRaises(ValueError):
                adapter.control_media("rewind")

            with self.assertRaises(NotImplementedError):
                adapter.send_hotkey("mod+c")
            with self.assertRaises(NotImplementedError):
                adapter.open_url("https://example.com")
            with self.assertRaises(NotImplementedError):
                adapter.launch_app("Spotify")
            with self.assertRaises(NotImplementedError):
                adapter.control_volume("up")
            with self.assertRaises(NotImplementedError):
                adapter.control_media("play", app="Spotify")

    def test_mac_host_system_launch_app_and_media_adapters(self):
        mac = MacHostSystem()
        calls: list[list[str]] = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if len(cmd) >= 3 and cmd[0] == "osascript" and "get player state" in cmd[2]:
                if '"Music"' in cmd[2]:
                    return mock.Mock(returncode=0, stdout="", stderr="")
                return mock.Mock(returncode=0, stdout="playing\n", stderr="")
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch("kb1hub.platform.darwin.subprocess.run", side_effect=fake_run):
            mac.launch_app("  Safari  ")
            self.assertEqual(calls[-1], ["open", "-a", "Safari"])

            mac.control_media("next", app="Music")
            self.assertEqual(
                calls[-1],
                ["osascript", "-e", 'tell application "Music" to next track'],
            )

            self.assertEqual(
                mac.get_media_state(["Music", "Spotify"]),
                ("playing", "Spotify"),
            )

        with self.assertRaises(ValueError):
            mac.launch_app("")
        with self.assertRaises(ValueError):
            mac.control_media("bogus")

        with mock.patch(
            "kb1hub.platform.darwin.subprocess.run",
            return_value=mock.Mock(returncode=1, stdout="", stderr="Unable to find application"),
        ):
            with self.assertRaises(RuntimeError):
                mac.launch_app("NoSuchApp")

    def test_mac_host_system_media_poll_is_quiet_and_timeouts_raise_runtime_error(self):
        import subprocess

        mac = MacHostSystem()

        # get_media_state 失败时不刷 WARNING 日志
        with (
            mock.patch(
                "kb1hub.platform.darwin.subprocess.run",
                return_value=mock.Mock(returncode=1, stdout="", stderr="Application isn't running."),
            ),
            self.assertNoLogs("kb1hub.platform.darwin", level="WARNING"),
        ):
            self.assertEqual(mac.get_media_state(["Music", "Spotify"]), ("stopped", None))

        # open_url / launch_app / set_clipboard_text 超时统一转为 RuntimeError
        timeout_exc = subprocess.TimeoutExpired(cmd=["open"], timeout=6)
        with mock.patch("kb1hub.platform.darwin.subprocess.run", side_effect=timeout_exc):
            with self.assertRaises(RuntimeError):
                mac.open_url("https://example.com")
            with self.assertRaises(RuntimeError):
                mac.launch_app("Safari")
            with self.assertRaises(RuntimeError):
                mac.set_clipboard_text("hello")

    def test_hid_permission_hints_and_cli_info_and_selftest_cwd_anchoring(self):
        import contextlib
        import io
        import os
        import tempfile
        from pathlib import Path

        from kb1hub import main as cli_main
        from kb1hub.device.hid import Interface, Kb1PermissionError
        from kb1hub.host_system import hid_permission_hint

        self.assertIn("输入监视", hid_permission_hint("darwin"))
        self.assertIn("Windows", hid_permission_hint("win32"))
        self.assertIn("udev", hid_permission_hint("linux"))
        self.assertIn("USB", hid_permission_hint("freebsd"))
        self.assertTrue(Kb1PermissionError().hint)

        fake_iface = Interface(path=b"/dev/mock", usage_page=0xFF11, usage=0x02, interface_number=1)
        for plat, expect_mac_notice in (("darwin", True), ("win32", False)):
            with self.subTest(platform=plat):
                buf = io.StringIO()
                fake_dev = mock.Mock()
                with (
                    mock.patch("kb1hub.device.enumerate_kb1", return_value=[fake_iface]),
                    mock.patch("kb1hub.device.find_interface", return_value=fake_iface),
                    mock.patch("kb1hub.device.Kb1Hid", return_value=fake_dev),
                    mock.patch(
                        "kb1hub.platform.create_host_system",
                        return_value=FakeHostSystem(platform=plat),  # type: ignore[arg-type]
                    ),
                    contextlib.redirect_stdout(buf),
                ):
                    rc = cli_main.cmd_info(None)
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertIn("v2 通道可打开", out)
                self.assertEqual("输入监视" in out, expect_mac_notice)

        # 即使当前目录存在干扰用的 tests/，cmd_selftest 仍须锚定包自身的 tests/ 与仓库根
        repo_root = Path(cli_main.__file__).resolve().parent.parent
        orig_cwd = Path.cwd()
        observed: dict[str, object] = {}

        def fake_discover(start_dir, **kwargs):
            observed["start_dir"] = Path(start_dir).resolve()
            observed["cwd_during_discover"] = Path.cwd().resolve()
            return unittest.TestSuite()

        with tempfile.TemporaryDirectory() as decoy_dir:
            (Path(decoy_dir) / "tests").mkdir()
            try:
                os.chdir(decoy_dir)
                with (
                    mock.patch("unittest.defaultTestLoader.discover", side_effect=fake_discover),
                    mock.patch("unittest.TextTestRunner") as mock_runner,
                ):
                    mock_runner.return_value.run.return_value.wasSuccessful.return_value = True
                    rc = cli_main.cmd_selftest(None)
                self.assertEqual(rc, 0)
                self.assertEqual(observed["start_dir"], (repo_root / "tests").resolve())
                self.assertEqual(observed["cwd_during_discover"], repo_root.resolve())
                self.assertEqual(Path.cwd().resolve(), Path(decoy_dir).resolve())
            finally:
                os.chdir(orig_cwd)

    def test_adjust_brightness_across_host_adapters_and_mac_cgevent(self):
        # FakeHostSystem (darwin): validates direction, checks accessibility, records ops
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        with self.assertRaises(ValueError):
            host.adjust_brightness("max")
        host.adjust_brightness("down")
        host.adjust_brightness("up")
        self.assertEqual(host.brightness_ops, ["down", "up"])
        self.assertEqual(
            host.ops,
            [("adjust_brightness", "down"), ("adjust_brightness", "up")],
        )

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as ctx:
            host.adjust_brightness("up")
        self.assertEqual(str(ctx.exception), ACCESSIBILITY_ERROR_MSG)

        # FakeHostSystem (win32) + skeleton adapters: ValueError before NotImplementedError
        for adapter in (
            FakeHostSystem(platform="win32"),
            WinHostSystem(),
            LinuxHostSystem(),
            UnsupportedHostSystem("plan9"),
        ):
            with self.assertRaises(ValueError):
                adapter.adjust_brightness("invalid")
            with self.assertRaises(NotImplementedError):
                adapter.adjust_brightness("up")

        # MacHostSystem: validates direction, requires trusted, posts NX_KEYTYPE_BRIGHTNESS_UP(2) / DOWN(3)
        mac = MacHostSystem()
        with self.assertRaises(ValueError):
            mac.adjust_brightness("dim")

        posted: list[int] = []
        with (
            mock.patch.object(mac, "_require_trusted") as mock_trust,
            mock.patch.object(mac, "_post_system_media_key", side_effect=posted.append),
        ):
            mac.adjust_brightness("down")
            mac.adjust_brightness("up")
        self.assertEqual(mock_trust.call_count, 2)
        self.assertEqual(posted, [3, 2])

        # Pure CoreGraphics NX_SYSDEFINED brightness event construction (no AppKit)
        self.assertFalse(hasattr(mac, "_load_appkit_objc"))
        self.assertFalse(hasattr(mac, "_appkit"))
        if sys.platform == "darwin":
            app_svc, cf = mac._load_frameworks()
            for key_type in (2, 3):
                for is_down in (True, False):
                    cg_ev = mac._create_system_media_cgevent(key_type, is_down=is_down)
                    try:
                        expected_flags = (0x0A if is_down else 0x0B) << 8
                        expected_data1 = (key_type << 16) | expected_flags
                        self.assertEqual(int(app_svc.CGEventGetType(cg_ev)), 14)
                        self.assertEqual(int(app_svc.CGEventGetFlags(cg_ev)), expected_flags)
                        self.assertEqual(int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x53)), 8)
                        self.assertEqual(
                            int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x95)),
                            expected_data1,
                        )
                        self.assertEqual(int(app_svc.CGEventGetIntegerValueField(cg_ev, 0x96)), -1)
                    finally:
                        cf.CFRelease(cg_ev)

    def test_mac_symbolichotkeys_plist_parsing(self):
        from kb1hub.platform.darwin import SymbolicHotkey

        with tempfile.TemporaryDirectory() as td:
            plist_path = Path(td) / "com.apple.symbolichotkeys.plist"
            payload = {
                "AppleSymbolicHotKeys": {
                    "64": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [32, 49, 1048576]},
                    },
                    "164": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [32, 49, 786432]},
                    },
                    "175": {"enabled": False},
                    "200": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [65535, 63, 0]},
                    },
                    "201": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [65535, 65535, 1048576]},
                    },
                    "202": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [65535, 65535, 262144]},
                    },
                    "203": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [65535, 65535, 524288]},
                    },
                    "204": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [65535, 65535, 0]},
                    },
                }
            }
            with open(plist_path, "wb") as f:
                plistlib.dump(payload, f, fmt=plistlib.FMT_BINARY)

            mac = MacHostSystem(symbolic_hotkeys_path=plist_path)
            self.assertEqual(
                mac.read_symbolic_hotkey(64),
                SymbolicHotkey(
                    entry_id="64",
                    enabled=True,
                    kind="standard",
                    ascii_code=32,
                    keycode=49,
                    modifiers=0x00100000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey("164"),
                SymbolicHotkey(
                    entry_id="164",
                    enabled=True,
                    kind="standard",
                    ascii_code=32,
                    keycode=49,
                    modifiers=0x000C0000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(175),
                SymbolicHotkey(entry_id="175", enabled=False, kind="unconfigured"),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(200),
                SymbolicHotkey(
                    entry_id="200",
                    enabled=True,
                    kind="double_tap",
                    ascii_code=65535,
                    keycode=63,
                    modifiers=0x00800000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(201),
                SymbolicHotkey(
                    entry_id="201",
                    enabled=True,
                    kind="double_tap",
                    ascii_code=65535,
                    keycode=55,
                    modifiers=0x00100000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(202),
                SymbolicHotkey(
                    entry_id="202",
                    enabled=True,
                    kind="double_tap",
                    ascii_code=65535,
                    keycode=59,
                    modifiers=0x00040000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(203),
                SymbolicHotkey(
                    entry_id="203",
                    enabled=True,
                    kind="double_tap",
                    ascii_code=65535,
                    keycode=58,
                    modifiers=0x00080000,
                ),
            )
            self.assertEqual(
                mac.read_symbolic_hotkey(204),
                SymbolicHotkey(
                    entry_id="204",
                    enabled=True,
                    kind="unconfigured",
                    ascii_code=65535,
                    keycode=65535,
                    modifiers=0,
                ),
            )
            self.assertIsNone(mac.read_symbolic_hotkey(999))

            # Corrupt plist file -> graceful None
            plist_path.write_bytes(b"not a valid plist")
            self.assertIsNone(mac.read_symbolic_hotkey(164))

            # Missing plist file -> graceful None
            missing = MacHostSystem(symbolic_hotkeys_path=Path(td) / "missing.plist")
            self.assertIsNone(missing.read_symbolic_hotkey(164))

            # Unreadable (PermissionError) -> graceful None
            with mock.patch("builtins.open", side_effect=PermissionError("denied")):
                self.assertIsNone(mac.read_symbolic_hotkey(164))

    def test_trigger_dictation_across_host_adapters_and_mac_symbolichotkeys(self):
        # FakeHostSystem (darwin): records calls, checks trust & programmable dictation state/error
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        host.trigger_dictation()
        self.assertEqual(host.dictation_triggers, 1)
        self.assertEqual(host.ops, [("trigger_dictation", None)])

        host_disabled = FakeHostSystem(
            accessibility_trusted=True, platform="darwin", dictation_enabled=False
        )
        with self.assertRaises(RuntimeError) as dis_ctx:
            host_disabled.trigger_dictation()
        self.assertIn("系统设置 → 键盘 → 听写", str(dis_ctx.exception))
        self.assertEqual(host_disabled.dictation_triggers, 0)

        host_err = FakeHostSystem(
            accessibility_trusted=True, platform="darwin", dictation_error="听写初始化失败"
        )
        with self.assertRaises(RuntimeError) as err_ctx:
            host_err.trigger_dictation()
        self.assertEqual(str(err_ctx.exception), "听写初始化失败")

        host.accessibility_trusted = False
        with self.assertRaises(PermissionError) as perm_ctx:
            host.trigger_dictation()
        self.assertEqual(str(perm_ctx.exception), ACCESSIBILITY_ERROR_MSG)

        # FakeHostSystem (win32) + skeleton adapters: raise NotImplementedError & satisfy HostSystem
        for adapter in (
            FakeHostSystem(platform="win32"),
            WinHostSystem(),
            LinuxHostSystem(),
            UnsupportedHostSystem("plan9"),
        ):
            self.assertIsInstance(adapter, HostSystem)
            with self.assertRaises(NotImplementedError):
                adapter.trigger_dictation()

        # MacHostSystem: checks Accessibility trust first
        mac_untrusted = MacHostSystem()
        with mock.patch.object(mac_untrusted, "is_accessibility_trusted", return_value=False):
            with self.assertRaises(PermissionError) as mac_perm_ctx:
                mac_untrusted.trigger_dictation()
            self.assertEqual(str(mac_perm_ctx.exception), ACCESSIBILITY_ERROR_MSG)

        # MacHostSystem with isolated symbolichotkeys plist scenarios
        with tempfile.TemporaryDirectory() as td:
            plist_path = Path(td) / "com.apple.symbolichotkeys.plist"

            def write_entry_164(entry: dict | None) -> None:
                hotkeys = {} if entry is None else {"164": entry}
                with open(plist_path, "wb") as fh:
                    plistlib.dump({"AppleSymbolicHotKeys": hotkeys}, fh)

            assistant_path = Path(td) / "com.apple.assistant.support.plist"
            hitoolbox_path = Path(td) / "com.apple.HIToolbox.plist"
            runner_calls: list[list[str]] = []
            runner_result = types.SimpleNamespace(returncode=0, stdout="OK\n", stderr="")

            def fake_runner(cmd: list[str], *, timeout: float = 6):
                runner_calls.append(cmd)
                return runner_result

            mac = MacHostSystem(
                symbolic_hotkeys_path=plist_path,
                assistant_prefs_path=assistant_path,
                hitoolbox_prefs_path=hitoolbox_path,
                command_runner=fake_runner,
            )
            fake_app_svc = mock.MagicMock()
            fake_cf = mock.MagicMock()

            # 1) Disabled Entry 164 (with no dictation prefs) -> RuntimeError with System Settings guidance
            write_entry_164({"enabled": False})
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
            ):
                with self.assertRaises(RuntimeError) as mac_dis_ctx:
                    mac.trigger_dictation()
                self.assertIn("系统设置 → 键盘 → 听写", str(mac_dis_ctx.exception))
                mock_tap.assert_not_called()
                mock_dtap.assert_not_called()

            # 2) Custom standard shortcut (Ctrl+Opt+Space)
            write_entry_164(
                {
                    "enabled": True,
                    "value": {"type": "standard", "parameters": [32, 49, 786432]},
                }
            )
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
            ):
                mac.trigger_dictation()
                mock_tap.assert_called_once_with(fake_app_svc, fake_cf, 49, flags=0x000C0000)
                mock_dtap.assert_not_called()

            # 3) Custom modifier double-tap (Cmd twice)
            write_entry_164(
                {
                    "enabled": True,
                    "value": {"type": "standard", "parameters": [65535, 65535, 1048576]},
                }
            )
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
            ):
                mac.trigger_dictation()
                mock_tap.assert_not_called()
                mock_dtap.assert_called_once_with(fake_app_svc, fake_cf, 55, 0x00100000)

            # 3b) Right-side modifier double-tap entries (type == "modifier")
            for kc, flag in (
                (54, 0x00100000),  # Right Command
                (60, 0x00020000),  # Right Shift
                (61, 0x00080000),  # Right Option
                (62, 0x00040000),  # Right Control
            ):
                with self.subTest(right_modifier_keycode=kc):
                    write_entry_164(
                        {
                            "enabled": True,
                            "value": {"type": "modifier", "parameters": [65535, kc, flag]},
                        }
                    )
                    with (
                        mock.patch.object(
                            mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)
                        ),
                        mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                        mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
                    ):
                        mac.trigger_dictation()
                        mock_tap.assert_not_called()
                        mock_dtap.assert_called_once_with(fake_app_svc, fake_cf, kc, flag)

            # 4) Missing entry 164 & missing plist -> fallback to double-tap Fn (keycode 63)
            for setup_fn in (
                lambda: write_entry_164(None),
                lambda: plist_path.unlink(missing_ok=True),
            ):
                setup_fn()
                with (
                    mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                    mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                    mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
                ):
                    mac.trigger_dictation()
                    mock_tap.assert_not_called()
                    mock_dtap.assert_called_once_with(fake_app_svc, fake_cf, 63, 0x00800000)

            # 5) Apple Silicon F5 default: Entry 164 disabled+unconfigured + Dictation Enabled=1 -> menu trigger
            write_entry_164(
                {
                    "enabled": False,
                    "value": {"type": "standard", "parameters": [65535, 65535, 0]},
                }
            )
            with open(assistant_path, "wb") as fh:
                plistlib.dump({"Dictation Enabled": 1}, fh)
            runner_calls.clear()
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
            ):
                mac.trigger_dictation()
                mock_tap.assert_not_called()
                mock_dtap.assert_not_called()
            self.assertEqual(len(runner_calls), 1)
            self.assertEqual(runner_calls[0][:2], ["osascript", "-e"])

            # 6) Menu trigger failure guidance: NO_FOCUS, NO_MENU, -1743 permission
            for stdout_val, expected_substr, exc_cls in (
                ("NO_FOCUS\n", "未聚焦", RuntimeError),
                ("NO_MENU\n", "不支持", RuntimeError),
            ):
                runner_result = types.SimpleNamespace(returncode=0, stdout=stdout_val, stderr="")
                with mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)):
                    with self.assertRaises(exc_cls) as menu_ctx:
                        mac.trigger_dictation()
                    self.assertIn(expected_substr, str(menu_ctx.exception))

            runner_result = types.SimpleNamespace(
                returncode=1,
                stdout="",
                stderr="Not authorized to send Apple events to System Events. (-1743)",
            )
            with mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)):
                with self.assertRaises(PermissionError) as ae_ctx:
                    mac.trigger_dictation()
                self.assertIn("自动化", str(ae_ctx.exception))

            # 7) Explicitly disabled in system prefs -> raises guidance even when Entry 164 is missing
            write_entry_164(None)
            with open(assistant_path, "wb") as fh:
                plistlib.dump({"Dictation Enabled": 0}, fh)
            with open(hitoolbox_path, "wb") as fh:
                plistlib.dump({"AppleDictationAutoEnable": 0}, fh)
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_modifier_double_tap") as mock_dtap,
            ):
                with self.assertRaises(RuntimeError) as sys_dis_ctx:
                    mac.trigger_dictation()
                self.assertIn("系统设置 → 键盘 → 听写", str(sys_dis_ctx.exception))
                mock_dtap.assert_not_called()

        # Verify _post_modifier_double_tap explicitly sets kCGEventFlagsChanged (12)
        ev_types: list[int] = []
        mock_svc = mock.MagicMock()
        mock_svc.CGEventCreateKeyboardEvent.side_effect = ["ev1", "ev2", "ev3", "ev4"]
        mock_svc.CGEventSetType.side_effect = lambda _ev, typ: ev_types.append(typ)
        mock_cf = mock.MagicMock()
        MacHostSystem._post_modifier_double_tap(mock_svc, mock_cf, 63, 0x00800000, interval_s=0)
        self.assertEqual(ev_types, [12, 12, 12, 12])

        # Pure CoreGraphics modifier CGEvent construction (kCGEventFlagsChanged, no AppKit)
        if sys.platform == "darwin":
            mac_cg = MacHostSystem()
            app_svc, cf = mac_cg._load_frameworks()
            for kc, flag in ((63, 0x00800000), (55, 0x00100000)):
                for is_down in (True, False):
                    ev = app_svc.CGEventCreateKeyboardEvent(None, kc, is_down)
                    try:
                        app_svc.CGEventSetFlags(ev, flag if is_down else 0)
                        self.assertEqual(int(app_svc.CGEventGetType(ev)), 12)
                        self.assertEqual(int(app_svc.CGEventGetIntegerValueField(ev, 9)), kc)
                        self.assertEqual(int(app_svc.CGEventGetFlags(ev)), flag if is_down else 0)
                    finally:
                        cf.CFRelease(ev)

    def test_is_microphone_active_across_adapters_and_coreaudio_probe(self):
        # FakeHostSystem: bool, sequence, callable, and always False on non-darwin
        fake_bool = FakeHostSystem(platform="darwin", mic_active=True)
        self.assertTrue(fake_bool.is_microphone_active())
        fake_bool.mic_active = False
        self.assertFalse(fake_bool.is_microphone_active())

        fake_seq = FakeHostSystem(platform="darwin", mic_active=[False, True, True, False])
        self.assertEqual(
            [fake_seq.is_microphone_active() for _ in range(5)],
            [False, True, True, False, False],
        )

        calls = {"n": 0}

        def mic_fn() -> bool:
            calls["n"] += 1
            return calls["n"] == 2

        fake_cb = FakeHostSystem(platform="darwin", mic_active=mic_fn)
        self.assertFalse(fake_cb.is_microphone_active())
        self.assertTrue(fake_cb.is_microphone_active())
        self.assertFalse(fake_cb.is_microphone_active())

        # Non-darwin FakeHostSystem and skeleton adapters always return False
        for adapter in (
            FakeHostSystem(platform="win32", mic_active=True),
            FakeHostSystem(platform="linux", mic_active=True),
            WinHostSystem(),
            LinuxHostSystem(),
            UnsupportedHostSystem("plan9"),
        ):
            self.assertIsInstance(adapter, HostSystem)
            self.assertFalse(adapter.is_microphone_active())

        # MacHostSystem isolated CoreAudio property probe
        class _FakeCoreAudio:
            def __init__(
                self,
                *,
                dev_err: int = 0,
                dev_id: int = 42,
                has_prop: bool = True,
                gone_err: int = 0,
                gone_val: int = 1,
            ) -> None:
                self.dev_err = dev_err
                self.dev_id = dev_id
                self.has_prop = has_prop
                self.gone_err = gone_err
                self.gone_val = gone_val
                self.seen: list[tuple[int, int, int]] = []

            def AudioObjectHasProperty(self, obj_id: int, addr_ref) -> bool:
                addr = addr_ref._obj
                self.seen.append((obj_id, addr.mSelector, addr.mScope))
                return self.has_prop

            def AudioObjectGetPropertyData(
                self, obj_id: int, addr_ref, _qsize: int, _q: object, _size_ref, out_ref
            ) -> int:
                addr = addr_ref._obj
                self.seen.append((obj_id, addr.mSelector, addr.mScope))
                if addr.mSelector == 0x64496E20:  # 'dIn '
                    out_ref._obj.value = self.dev_id
                    return self.dev_err
                if addr.mSelector == 0x676F6E65:  # 'gone'
                    out_ref._obj.value = self.gone_val
                    return self.gone_err
                return -1

        mac = MacHostSystem()
        ca_active = _FakeCoreAudio(dev_id=77, gone_val=1)
        with mock.patch.object(mac, "_load_coreaudio", return_value=ca_active):
            self.assertTrue(mac.is_microphone_active())
        self.assertIn((1, 0x64496E20, 0x676C6F62), ca_active.seen)
        self.assertIn((77, 0x676F6E65, 0x676C6F62), ca_active.seen)

        for kwargs in (
            {"dev_id": 77, "gone_val": 0},
            {"dev_err": -50, "dev_id": 77, "gone_val": 1},
            {"dev_err": 0, "dev_id": 0, "gone_val": 1},
            {"dev_id": 77, "has_prop": False, "gone_val": 1},
            {"dev_id": 77, "gone_err": -50, "gone_val": 1},
        ):
            with self.subTest(kwargs=kwargs):
                ca_case = _FakeCoreAudio(**kwargs)
                with mock.patch.object(mac, "_load_coreaudio", return_value=ca_case):
                    self.assertFalse(mac.is_microphone_active())

        with mock.patch.object(mac, "_load_coreaudio", side_effect=OSError("missing")):
            self.assertFalse(mac.is_microphone_active())

        # Real darwin CoreAudio smoke probe (must return bool without raising or loading AppKit)
        if sys.platform == "darwin":
            self.assertIsInstance(MacHostSystem().is_microphone_active(), bool)
            self.assertNotIn("AppKit", sys.modules)

    def test_is_dictation_active_and_device_enum_microphone_probe(self):
        # FakeHostSystem: bool, sequence, callable, None, and always None on non-darwin
        fake_none = FakeHostSystem(platform="darwin")
        self.assertIsNone(fake_none.is_dictation_active())

        fake_bool = FakeHostSystem(platform="darwin", dictation_active=True)
        self.assertTrue(fake_bool.is_dictation_active())
        fake_bool.dictation_active = False
        self.assertFalse(fake_bool.is_dictation_active())

        fake_seq = FakeHostSystem(
            platform="darwin", dictation_active=[False, True, None, True]
        )
        self.assertEqual(
            [fake_seq.is_dictation_active() for _ in range(5)],
            [False, True, None, True, True],
        )

        cb_calls = {"n": 0}

        def dict_cb() -> bool | None:
            cb_calls["n"] += 1
            return True if cb_calls["n"] == 2 else False

        fake_cb = FakeHostSystem(platform="darwin", dictation_active=dict_cb)
        self.assertFalse(fake_cb.is_dictation_active())
        self.assertTrue(fake_cb.is_dictation_active())
        self.assertFalse(fake_cb.is_dictation_active())

        for adapter in (
            FakeHostSystem(platform="win32", dictation_active=True),
            FakeHostSystem(platform="linux", dictation_active=True),
            WinHostSystem(),
            LinuxHostSystem(),
            UnsupportedHostSystem("plan9"),
        ):
            self.assertIsInstance(adapter, HostSystem)
            self.assertIsNone(adapter.is_dictation_active())

        # Isolated CoreAudio + CoreFoundation mock for process objects and device enumeration
        class _FakeCF:
            def __init__(self, strings: dict[int, str]) -> None:
                self._strings = strings
                self.released: list[int] = []

            def CFStringGetCString(self, ptr, buf, buf_size: int, _encoding: int) -> bool:
                raw = self._strings.get(int(ptr.value or 0))
                if raw is None:
                    return False
                encoded = raw.encode("utf-8") + b"\x00"
                if len(encoded) > buf_size:
                    return False
                buf.value = encoded[:-1]
                return True

            def CFRelease(self, ptr) -> None:
                self.released.append(int(ptr.value or 0))

        class _FakeCoreAudioFull:
            def __init__(
                self,
                *,
                procs: list[tuple[int, int, int]] | None = None,
                prs_err: int = 0,
                devices: dict[int, tuple[int, int]] | None = None,
            ) -> None:
                # procs: list of (proc_id, bundle_ptr, piri)
                self.procs = procs or []
                self.prs_err = prs_err
                # devices: {dev_id: (input_stream_count, gone)}
                self.devices = devices or {}

            def AudioObjectHasProperty(self, obj_id: int, addr_ref) -> bool:
                return addr_ref._obj.mSelector == 0x676F6E65 and obj_id in self.devices

            def AudioObjectGetPropertyDataSize(
                self, obj_id: int, addr_ref, _qsize: int, _q: object, size_ref
            ) -> int:
                addr = addr_ref._obj
                if addr.mSelector == 0x70727323:  # 'prs#'
                    if self.prs_err != 0:
                        return self.prs_err
                    size_ref._obj.value = len(self.procs) * 4
                    return 0
                if addr.mSelector == 0x64657623:  # 'dev#'
                    size_ref._obj.value = len(self.devices) * 4
                    return 0
                if addr.mSelector == 0x73746D23 and addr.mScope == 0x696E7074:  # 'stm#'/'inpt'
                    if obj_id not in self.devices:
                        return -50
                    size_ref._obj.value = self.devices[obj_id][0] * 4
                    return 0
                return -50

            def AudioObjectGetPropertyData(
                self, obj_id: int, addr_ref, _qsize: int, _q: object, size_ref, out_ref
            ) -> int:
                addr = addr_ref._obj
                if addr.mSelector == 0x70727323:  # 'prs#'
                    if self.prs_err != 0:
                        return self.prs_err
                    arr = out_ref._obj
                    for i, (pid, _ptr, _piri) in enumerate(self.procs):
                        arr[i] = pid
                    size_ref._obj.value = len(self.procs) * 4
                    return 0
                if addr.mSelector == 0x70626964:  # 'pbid'
                    for pid, ptr, _piri in self.procs:
                        if pid == obj_id:
                            out_ref._obj.value = ptr
                            return 0
                    return -50
                if addr.mSelector == 0x70697269:  # 'piri'
                    for pid, _ptr, piri in self.procs:
                        if pid == obj_id:
                            out_ref._obj.value = piri
                            return 0
                    return -50
                if addr.mSelector == 0x64657623:  # 'dev#'
                    arr = out_ref._obj
                    for i, dev_id in enumerate(self.devices):
                        arr[i] = dev_id
                    size_ref._obj.value = len(self.devices) * 4
                    return 0
                if addr.mSelector == 0x676F6E65:  # 'gone'
                    if obj_id not in self.devices:
                        return -50
                    out_ref._obj.value = self.devices[obj_id][1]
                    return 0
                return -50

        mac = MacHostSystem()

        # 1) com.apple.CoreSpeech with piri=1 -> True, releases every non-null CFStringRef
        cf_1 = _FakeCF({101: "com.tencent.wemeet", 102: "com.apple.CoreSpeech"})
        ca_1 = _FakeCoreAudioFull(procs=[(1, 101, 1), (2, 102, 1)])
        with (
            mock.patch.object(mac, "_load_coreaudio", return_value=ca_1),
            mock.patch.object(mac, "_load_core_foundation", return_value=cf_1),
        ):
            self.assertTrue(mac.is_dictation_active())
        self.assertEqual(cf_1.released, [101, 102])

        # 2) com.apple.DictationIM with piri=1 -> True
        cf_2 = _FakeCF({201: "com.apple.DictationIM"})
        ca_2 = _FakeCoreAudioFull(procs=[(1, 201, 1)])
        with (
            mock.patch.object(mac, "_load_coreaudio", return_value=ca_2),
            mock.patch.object(mac, "_load_core_foundation", return_value=cf_2),
        ):
            self.assertTrue(mac.is_dictation_active())
        self.assertEqual(cf_2.released, [201])

        # 3) CoreSpeech piri=0 (output-only beep) + WeMeet piri=1 -> False
        cf_3 = _FakeCF({301: "com.apple.CoreSpeech", 302: "com.tencent.wemeet"})
        ca_3 = _FakeCoreAudioFull(procs=[(1, 301, 0), (2, 302, 1)])
        with (
            mock.patch.object(mac, "_load_coreaudio", return_value=ca_3),
            mock.patch.object(mac, "_load_core_foundation", return_value=cf_3),
        ):
            self.assertFalse(mac.is_dictation_active())
        self.assertEqual(cf_3.released, [301, 302])

        # 4) 'prs#' error (macOS < 14.2) or OSError -> None
        cf_4 = _FakeCF({})
        ca_4 = _FakeCoreAudioFull(prs_err=-50)
        with (
            mock.patch.object(mac, "_load_coreaudio", return_value=ca_4),
            mock.patch.object(mac, "_load_core_foundation", return_value=cf_4),
        ):
            self.assertIsNone(mac.is_dictation_active())
        with mock.patch.object(mac, "_load_coreaudio", side_effect=OSError("missing")):
            self.assertIsNone(mac.is_dictation_active())

        # 5) Device-level is_microphone_active(): non-default input active -> True; output-only active -> False
        ca_nondefault = _FakeCoreAudioFull(devices={94: (1, 0), 119: (1, 1)})
        with mock.patch.object(mac, "_load_coreaudio", return_value=ca_nondefault):
            self.assertTrue(mac.is_microphone_active())

        ca_output_only = _FakeCoreAudioFull(devices={94: (1, 0), 113: (0, 1)})
        with mock.patch.object(mac, "_load_coreaudio", return_value=ca_output_only):
            self.assertFalse(mac.is_microphone_active())

        # Real darwin smoke check: returns bool | None without raising or importing AppKit
        if sys.platform == "darwin":
            res = MacHostSystem().is_dictation_active()
            self.assertTrue(res is None or isinstance(res, bool))
            self.assertNotIn("AppKit", sys.modules)

    def test_mission_control_spotlight_and_dnd_across_host_adapters(self):
        from kb1hub.platform.base import DND_SETUP_GUIDANCE

        # FakeHostSystem (darwin): records calls, checks trust & configurable stubs
        host = FakeHostSystem(accessibility_trusted=True, platform="darwin")
        host.trigger_mission_control()
        host.trigger_spotlight()
        host.toggle_do_not_disturb()
        host.toggle_do_not_disturb("  Focus Work  ")
        host.toggle_do_not_disturb("")
        self.assertEqual(host.mission_control_triggers, 1)
        self.assertEqual(host.spotlight_triggers, 1)
        self.assertEqual(
            host.dnd_toggles,
            ["Toggle Do Not Disturb", "Focus Work", None],
        )
        self.assertEqual(
            host.ops,
            [
                ("trigger_mission_control", None),
                ("trigger_spotlight", None),
                ("toggle_do_not_disturb", "Toggle Do Not Disturb"),
                ("toggle_do_not_disturb", "Focus Work"),
                ("toggle_do_not_disturb", None),
            ],
        )

        with self.assertRaises(ValueError):
            host.toggle_do_not_disturb(123)  # type: ignore[arg-type]

        # Mission Control works even without Accessibility trust; Spotlight requires it
        host.accessibility_trusted = False
        host.trigger_mission_control()
        self.assertEqual(host.mission_control_triggers, 2)
        with self.assertRaises(PermissionError) as spot_perm_ctx:
            host.trigger_spotlight()
        self.assertEqual(str(spot_perm_ctx.exception), ACCESSIBILITY_ERROR_MSG)

        host.accessibility_trusted = True
        host_unconfigured_dnd = FakeHostSystem(platform="darwin", dnd_configured=False)
        with self.assertRaises(RuntimeError) as dnd_cfg_ctx:
            host_unconfigured_dnd.toggle_do_not_disturb()
        self.assertEqual(str(dnd_cfg_ctx.exception), DND_SETUP_GUIDANCE)

        host_disabled_spot = FakeHostSystem(platform="darwin", spotlight_enabled=False)
        with self.assertRaises(RuntimeError) as spot_dis_ctx:
            host_disabled_spot.trigger_spotlight()
        self.assertIn("系统设置 → 键盘", str(spot_dis_ctx.exception))

        # FakeHostSystem (win32) + skeleton adapters: ValueError before NotImplementedError
        for adapter in (
            FakeHostSystem(platform="win32"),
            WinHostSystem(),
            LinuxHostSystem(),
            UnsupportedHostSystem("plan9"),
        ):
            self.assertIsInstance(adapter, HostSystem)
            with self.assertRaises(ValueError):
                adapter.toggle_do_not_disturb(123)  # type: ignore[arg-type]
            with self.assertRaises(NotImplementedError):
                adapter.trigger_mission_control()
            with self.assertRaises(NotImplementedError):
                adapter.trigger_spotlight()
            with self.assertRaises(NotImplementedError):
                adapter.toggle_do_not_disturb()

    def test_mac_host_system_mission_control_spotlight_and_dnd_isolated(self):
        from kb1hub.platform.base import DND_SETUP_GUIDANCE

        # 1) Mission Control: invokes `open -a "Mission Control"` via injectable runner
        ran_cmds: list[list[str]] = []

        def fake_runner_ok(cmd: list[str], *, timeout: float = 6):
            ran_cmds.append(list(cmd))
            return mock.MagicMock(returncode=0, stdout="", stderr="")

        mac_mc = MacHostSystem(command_runner=fake_runner_ok)
        mac_mc.trigger_mission_control()
        self.assertEqual(ran_cmds, [["open", "-a", "Mission Control"]])

        def fake_runner_fail(cmd: list[str], *, timeout: float = 6):
            return mock.MagicMock(returncode=1, stdout="", stderr="Unable to find application")

        mac_mc_fail = MacHostSystem(command_runner=fake_runner_fail)
        with self.assertRaises(RuntimeError) as mc_err:
            mac_mc_fail.trigger_mission_control()
        self.assertIn("Unable to find application", str(mc_err.exception))

        for exc, expected_substr in (
            (FileNotFoundError("open"), "未找到"),
            (subprocess.TimeoutExpired(["open"], 6), "超时"),
        ):
            mac_mc_exc = MacHostSystem(
                command_runner=mock.MagicMock(side_effect=exc)
            )
            with self.assertRaises(RuntimeError) as exc_ctx:
                mac_mc_exc.trigger_mission_control()
            self.assertIn(expected_substr, str(exc_ctx.exception))

        # 2) Spotlight: checks Accessibility trust, reads Entry 64, falls back to Cmd+Space (49, 0x00100000)
        mac_untrusted = MacHostSystem()
        with mock.patch.object(mac_untrusted, "is_accessibility_trusted", return_value=False):
            with self.assertRaises(PermissionError) as mac_perm_ctx:
                mac_untrusted.trigger_spotlight()
            self.assertEqual(str(mac_perm_ctx.exception), ACCESSIBILITY_ERROR_MSG)

        with tempfile.TemporaryDirectory() as td:
            plist_path = Path(td) / "com.apple.symbolichotkeys.plist"

            def write_hotkeys(entries: dict) -> None:
                with open(plist_path, "wb") as fh:
                    plistlib.dump({"AppleSymbolicHotKeys": entries}, fh)

            fake_app_svc = mock.MagicMock()
            fake_cf = mock.MagicMock()
            mac = MacHostSystem(symbolic_hotkeys_path=plist_path)

            # 2a) Disabled Entry 64 -> RuntimeError with System Settings guidance
            write_hotkeys({"64": {"enabled": False}})
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
            ):
                with self.assertRaises(RuntimeError) as spot_dis_err:
                    mac.trigger_spotlight()
                self.assertIn("系统设置 → 键盘", str(spot_dis_err.exception))
                mock_tap.assert_not_called()

            # 2b) Custom Entry 64 (Opt+Space)
            write_hotkeys(
                {
                    "64": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [32, 49, 524288]},
                    }
                }
            )
            with (
                mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
            ):
                mac.trigger_spotlight()
                mock_tap.assert_called_once_with(fake_app_svc, fake_cf, 49, flags=0x00080000)

            # 2c) Missing Entry 64 & missing plist -> fallback Cmd+Space (49, 0x00100000)
            for setup_fn in (
                lambda: write_hotkeys({}),
                lambda: plist_path.unlink(missing_ok=True),
            ):
                setup_fn()
                with (
                    mock.patch.object(mac, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                    mock.patch.object(mac, "_post_keyboard_tap") as mock_tap,
                ):
                    mac.trigger_spotlight()
                    mock_tap.assert_called_once_with(
                        fake_app_svc, fake_cf, 49, flags=0x00100000
                    )

            # 3) Do Not Disturb: Entry 175 first -> Shortcuts fallback -> one-step guidance
            shortcut_cmds: list[list[str]] = []

            def fake_shortcut_runner(cmd: list[str], *, timeout: float = 6):
                shortcut_cmds.append(list(cmd))
                if cmd == ["shortcuts", "run", "Missing Shortcut"]:
                    return mock.MagicMock(
                        returncode=1, stdout="", stderr="Error: Couldn't find shortcut"
                    )
                return mock.MagicMock(returncode=0, stdout="", stderr="")

            mac_dnd = MacHostSystem(
                symbolic_hotkeys_path=plist_path,
                command_runner=fake_shortcut_runner,
            )

            # 3a) Entry 175 enabled -> CGEvent (requires trust), does NOT invoke shortcuts
            write_hotkeys(
                {
                    "175": {
                        "enabled": True,
                        "value": {"type": "standard", "parameters": [100, 2, 1310720]},
                    }
                }
            )
            with mock.patch.object(mac_dnd, "is_accessibility_trusted", return_value=False):
                with self.assertRaises(PermissionError) as dnd_perm_err:
                    mac_dnd.toggle_do_not_disturb()
                self.assertEqual(str(dnd_perm_err.exception), ACCESSIBILITY_ERROR_MSG)
            self.assertEqual(shortcut_cmds, [])

            with (
                mock.patch.object(mac_dnd, "_require_trusted", return_value=(fake_app_svc, fake_cf)),
                mock.patch.object(mac_dnd, "_post_keyboard_tap") as mock_tap,
            ):
                mac_dnd.toggle_do_not_disturb()
                mock_tap.assert_called_once_with(
                    fake_app_svc, fake_cf, 2, flags=0x00140000
                )
            self.assertEqual(shortcut_cmds, [])

            # 3b) Entry 175 disabled/missing + default/custom shortcut_name -> runs `shortcuts run`
            write_hotkeys({"175": {"enabled": False}})
            mac_dnd.toggle_do_not_disturb()
            mac_dnd.toggle_do_not_disturb("  My Focus  ")
            self.assertEqual(
                shortcut_cmds,
                [
                    ["shortcuts", "run", "Toggle Do Not Disturb"],
                    ["shortcuts", "run", "My Focus"],
                ],
            )

            # 3c) Entry 175 disabled + missing shortcut -> RuntimeError with one-step Chinese guidance
            with self.assertRaises(RuntimeError) as missing_sc_err:
                mac_dnd.toggle_do_not_disturb("Missing Shortcut")
            msg_missing = str(missing_sc_err.exception)
            self.assertIn("Missing Shortcut", msg_missing)
            self.assertIn("系统设置 → 键盘 → 键盘快捷键", msg_missing)
            self.assertIn("快捷指令", msg_missing)
            self.assertIn("Toggle Do Not Disturb", msg_missing)

            # 3d) Entry 175 missing + empty/None shortcut_name -> guidance without running subprocess
            plist_path.unlink(missing_ok=True)
            shortcut_cmds.clear()
            for empty_val in (None, "", "   "):
                with self.assertRaises(RuntimeError) as no_cfg_err:
                    mac_dnd.toggle_do_not_disturb(empty_val)
                self.assertEqual(str(no_cfg_err.exception), DND_SETUP_GUIDANCE)
            self.assertEqual(shortcut_cmds, [])

            # Never imports AppKit
            self.assertNotIn("AppKit", sys.modules)


if __name__ == "__main__":
    unittest.main()
