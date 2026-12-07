# kb1hub — FiiO KB1 / SayoDevice 宿主端控制器

> 交接/续开发必读: **[HANDOVER.md](./HANDOVER.md)**（含协议已验证证据、待办、坑、安全约定）

C/S 架构：核心守护进程（本项目）持有设备与状态，未来 UI 经
`/api/v1` REST（loopback）接入。**UI 永不直连 HID。**

## 快速开始

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/kb1hub selftest     # 无硬件自检
.venv/bin/kb1hub info         # 设备枚举 / 权限检查
.venv/bin/kb1hub run          # 常驻守护 (媒体状态 → 三色灯)
.venv/bin/kb1hub serve        # 守护 + 开启 /api/v1
```

## 权限 (macOS)

键盘类 HID 需要「输入监视」授权：
**系统设置 → 隐私与安全性 → 输入监视**，把运行终端（或打包后的 App）加入。

## 结构

```
config/      settings.yaml(全局) + keymap.yaml(键位/灯规) + led_payload.yaml(载荷校准)
kb1hub/
  device/    hid.h(设备)   protocol.h(v2报文)   lights.h(灯控)
             led_profile.h(载荷校准表)   mock.h(无硬件测试桩)
  events/    事件总线 + sources(media/keyboard)
  actions/   base/registry/builtin: launch_app/run_script/media/led
  engine.h   事件→动作/灯色 调度中枢
  api/       REST (未来 UI 接入)
  main.h     CLI: info/run/serve/probe/sniff/actions/selftest
```

## 待校准项

- **LED 载荷**：`kb1hub sniff` 抓官方工具报文 → 填 `config/led_payload.yaml`
- **KB1 原生按键 ID**：抓包校验后在 `keymap.yaml` 补充 `K01..` 映射

## 未来 UI 的 API 契约

```
GET  /api/v1/state           # 运行时快照
GET  /api/v1/config/keymap   # 键位/规则 (JSON)
PUT  /api/v1/config/keymap   # 热重载
GET  /api/v1/actions         # 动作注册表 + 参数 schema (表单渲染源)
```
