"""CLI 入口。

用法:
  kb1hub info            设备枚举/通道/权限检查
  kb1hub run             常驻守护 (引擎 + 可选 API, 依 settings)
  kb1hub serve           强制开启 API 的守护
  kb1hub probe #RRGGBB   一次性下发灯色 (校准后可用)
  kb1hub sniff [--raw]   抓取厂商通道/消费控制报文 (载荷校准工具)
  kb1hub actions         打印动作注册表+参数 schema (给未来 UI)
  kb1hub selftest        无硬件自检 (单元测试)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from . import __version__

logger = logging.getLogger("kb1hub")

CONFIG_DIR_DEFAULT = Path(__file__).resolve().parent.parent / "config"


def config_dir() -> Path:
    return Path(os.environ.get("KB1HUB_CONFIG", CONFIG_DIR_DEFAULT))


def load_settings() -> "Settings":
    from .config import Settings

    return Settings.from_yaml(config_dir() / "settings.yaml")


def load_keymap() -> "KeymapConfig":
    from .config import KeymapConfig

    return KeymapConfig.from_yaml(config_dir() / "keymap.yaml")


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


# ─────────────────────────── 子命令 ───────────────────────────


def cmd_info(_args) -> int:
    from .device import (
        Kb1Hid,
        Kb1PermissionError,
        enumerate_kb1,
        find_interface,
    )

    print(f"kb1hub {__version__}")
    its = enumerate_kb1()
    if not its:
        print("✗ 未找到 FiiO KB1 (VID 0x8089 / PID 0x0008)。请检查 USB 连接。")
        return 1
    print(f"✓ 检测到 {len(its)} 个顶层集合:")
    for it in sorted(its, key=lambda x: x.usage_page):
        print(f"   usage 0x{it.usage_page:04X}:0x{it.usage:04X}  (iface {it.interface_number})")
    v2 = find_interface(its, "v2")
    if v2 is None:
        print("✗ 未找到 v2 厂商通道 (0xFF11)")
        return 1
    dev = Kb1Hid(v2)
    try:
        dev.open()
        print("✓ v2 通道可打开。注意: macOS 授权仍须在『输入监视』确认。")
    except Kb1PermissionError as exc:
        print(f"✗ 权限不足:\n{exc.hint}")
    finally:
        dev.close()
    return 0


def cmd_run(args) -> int:
    from .engine import Engine
    from .api import ApiServer

    settings = load_settings()
    setup_logging(settings.log.level)
    engine = Engine(settings, load_keymap())
    api_on = settings.api.enabled or getattr(args, "serve", False)
    api_server = None
    if api_on:
        api_server = ApiServer(engine, settings.api.host, settings.api.port)
        api_server.start()
    try:
        engine.run_forever()
    finally:
        if api_server is not None:
            api_server.stop()
    return 0


def cmd_probe(args) -> int:
    from .device import (
        Kb1Hid,
        Kb1PermissionError,
        LedController,
        enumerate_kb1,
        find_interface,
        led_profile,
        parse_hex_color,
    )

    setup_logging("INFO")
    try:
        rgb = parse_hex_color(args.color)
    except ValueError as exc:
        print(f"参数错误: {exc}")
        return 2
    its = enumerate_kb1()
    v2 = find_interface(its, "v2")
    if v2 is None:
        print("未找到 v2 通道")
        return 1
    dev = Kb1Hid(v2)
    try:
        dev.open()
    except Kb1PermissionError as exc:
        print(f"权限不足:\n{exc.hint}")
        return 1
    led = LedController(dev, profile=led_profile.LedPayloadProfile.load())
    led.set_status(rgb)
    print(f"已下发 #{args.color} (若灯未变化 = 载荷待校准, 见 led_payload.yaml)")
    led.save()
    dev.close()
    return 0


def cmd_sniff(args) -> int:
    import time

    from .device import enumerate_kb1, find_interface
    from .device.hid import Kb1Hid

    setup_logging("INFO")
    its = enumerate_kb1()
    v2 = find_interface(its, "v2")
    if v2 is None:
        print("未找到 v2 通道, 无法抓包")
        return 1
    dev = Kb1Hid(v2)
    try:
        dev.open()
    except Kb1PermissionError as exc:
        print(f"权限不足:\n{exc.hint}")
        return 1
    print("开始抓包 (Ctrl+C 退出)。请操作官方配置工具或按键 / 旋钮…")
    try:
        while True:
            raw = dev.read(200)
            if raw is None:
                time.sleep(0.01)
                continue
            print(f"[v2 ] {raw.hex(' ')}")
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        dev.close()
    return 0


def cmd_actions(_args) -> int:
    from .actions import action_schemas

    print(json.dumps(action_schemas(), ensure_ascii=False, indent=2))
    return 0


def cmd_selftest(_args) -> int:
    import unittest

    suite = unittest.defaultTestLoader.discover("tests")
    runner = unittest.TextTestRunner(verbosity=2)
    return 0 if runner.run(suite).wasSuccessful() else 1


# ─────────────────────────── 主入口 ───────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kb1hub", description="FiiO KB1 宿主控制器")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="设备枚举/权限检查")
    sub.add_parser("run", help="常驻守护")
    sub.add_parser("serve", help="守护并开启 API").set_defaults(serve=True)
    p = sub.add_parser("probe", help="一次性下发灯色")
    p.add_argument("color", help='颜色, 如 #00FF00')
    p = sub.add_parser("sniff", help="抓取厂商报文")
    p.add_argument("--raw", action="store_true", help="同时打印不可解析原始数据")
    sub.add_parser("actions", help="打印动作 schema")
    sub.add_parser("selftest", help="无硬件单元测试")

    args = parser.parse_args(argv)
    route = {
        "info": cmd_info,
        "run": cmd_run,
        "serve": cmd_run,
        "probe": cmd_probe,
        "sniff": cmd_sniff,
        "actions": cmd_actions,
        "selftest": cmd_selftest,
    }
    return route[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
