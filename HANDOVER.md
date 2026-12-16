# FiiO KB1 宿主控制器 — 交接文档 (HANDOVER)

> 写给下一任 agent / 维护者。本档案假设读者没有本文档之前的研究上下文与对话历史，
> 只要按本文档操作就能安全、高效地继续。
> 最近提交: `a50e6d3`（git 已在仓库根目录初始化）。

---

## 1. 项目一句话

用 **macOS 宿主端程序**（非刷固件）控制 FiiO/SayoDevice 贴牌的 **KB1 多媒体键盘**：
读取设备按键/旋钮 + 系统媒体状态，驱动 RGB 灯效（目标: 播放=绿 / 暂停=黄 / 停止=红），
并预置一套 **C/S + config 声明式 + REST API** 架构，供未来 UI（键位→动作配置）直接对接。

3 条必须记住的主线：
1. **不改固件**。走厂商 HID 厂商通道（SayoDevice API v2）。
2. **一切行为声明在 YAML**（`config/keymap.yaml`），UI 未来只是读写这些 YAML 的表单。
3. **UI 永不直连 HID**，只走 `loopback REST /api/v1`。

---

## 2. 研究结论速查（省得重新摸）

### 设备身份
| 项 | 值 | 备注 |
|---|---|---|
| VID / PID | `0x8089` / `0x0008` | Manufacturer 字符串 = "SayoDevice"，FiiO 贴牌 |
| 固件 | 9.03 (`0x0903`) | 与 system_profiler 一致 |
| model_code | `0x0058` | INFO 应答所得 |
| 通道 | HID Full Speed 12Mbps | UsagePage `0xFF11`/Usage `0x0002` (v2，64B，ReportID `0x21`)；另有 v1 通道 `0xFF00` |
| 屏幕 | 无（SYS_INFO width=height=0） | |

### USB 拓扑
- 设备**不是 USB Hub**（`bDeviceClass=0`，无子节点）→ **第二个 USB-C 口不能做通用"串接"**。
  更可能只是供电/特殊用途（双主机模式/DFU 待实机验证）。不影响本项目，勿再深挖。

### 厂商协议（API v2，已真机验证 ✅）
```
包头 (64B 报告, 补零):
  [0]  report_id = 0x21
  [1]  echo      = 0x03
  [2:4] uint16 LE checksum = 整包(把[2:4]清零, 含补零) 按 16 位小端字累加 取低16位
  [4:6] uint16 LE length   = 4 + len(data)
  [6]  cmd
  [7]  index
  [8:] data
```
命令常量: `kb1hub/device/protocol.py::Cmd`（INFO 0x00, KEY 0x10, LIGHT 0x11, PALETTE 0x12,
SAVE 0x0D, KEY_STATUS 0x1E, KEY_DATA 0x1F …）。

### 真机验证成果（重要证据，别丢）
用 `kb1hub.device` 发 INFO/SYS_INFO，设备**正常应答**，证明包头/校验和/命令表全对：
```
INFO(0x00) → cmds=[(0x00, 0, '5800 0309 0332 0016 0000 1010'
                          '010203050d0e101112161718191a1e1f')]
    model_code=0x0058  fw=0x0903  支持命令=01 02 03 05 0d 0e 10 11 12 16 17 18 19 1a 1e 1f
    ★ 0x11 LIGHT 与 0x12 PALETTE 在支持列表中 —— 灯效控制是官方开放能力
SYS_INFO(0x02)→ w=0 h=0 refresh=0  vid=0x8089 pid=0x0008 cpu_1m/5m
```

### 固件二次开发（已评估，建议不做）
- 平台 = 沁恒 CH32 系列 RISC-V（O3C 同族是 CH32V307）。
- 固件 AES-256-CBC 加密、跨产品独立密钥（KB1 密钥**未公开**），bootloader 有完整性校验。
- 结论: 宿主端方案已覆盖用户需求，刷固件事倍功半，除非用户明确要求再碰。

---

## 3. 代码地图

```
kb1hub/
  device/
    protocol.py      v2 报文 build/parse + Cmd 表 + checksum16（已支持 56B 载荷）
    hid.py           hidapi 封装: 枚举/打开/线程安全读写/query_cmd + macOS 权限错误分类
    lights.py        LedController: set_status(常驻色) / flash(临时色) / save（ACK 节流）
    led_profile.py   LED 载荷构建器（已支持 template / direct / palette）
    mock.py          FakeKb1 内存桩（无硬件测试）
  events/
    __init__.py      Event(kind,key,state,ts) + EventBus(线程安全)
    sources/
      media.py       osascript 轮询 Apple Music/Spotify player state
      keyboard.py    消费控制接口(HID 0x0C/0x01) + KEY_STATUS(0x1E) 6 位掩码轮询
  actions/
    base.py          Action ABC + ActionContext(白名单能力)
    registry.py      注册表 + action_schemas()（UI 表单 schema 源）
    builtin.py       内置动作: 媒体类 11 个独立动作(media.*) + launch_app/run_script/set_led/flash_led/delay/keyboard.hotkey/open_url/type_text/mouse.click/mouse.scroll/layer.cycle
  engine.py          事件→(动作|灯色) 中枢; Fn0-Fn4 层联动; 热重载与持久化
  api/
    server.py        薄 REST (/api/v1) + 静态 Web UI 托管
    web/             零构建可视化布局配置面板 (HTML/CSS/JS)
  main.py            CLI: info/run/serve/probe/sniff/actions/selftest
config/
  settings.yaml      全局(设备VID/PID/通道/媒体/API/日志; led.profile=kb1)
  keymap.yaml        键位→动作 + 状态→灯色规则【未来 UI 主战场】
  led_payload.yaml   LED 载荷校准表（已按实机 LIGHT 0x11 56B 模板校准 4 颗灯 × 5 层）
tests/               43 个单测 (协议/LED/键盘/手势/API/配置/引擎, 全部用 FakeKb1)
```

---

## 4. 运行与测试（照抄即可）

```bash
cd /Users/wuyax/Downloads/workcopy/airdrop
source .venv/bin/activate        # Python 3.15.2, 依赖已装 (hidapi/pydantic/PyYAML)
python -m pip install -e .       # 已做; 换机器需重做

kb1hub selftest       # 43 个单测, 无硬件依赖
kb1hub info           # 枚举 + v2 通道能否打开 + 权限提示
kb1hub serve          # 常驻守护 + API http://127.0.0.1:8765
kb1hub sniff          # 抓厂商通道报文 (加 --keys 实时看 KEY_STATUS 按键)
kb1hub probe #00FF00  # 一次性下发灯色 (默认不写 flash, 加 --save 才持久化)
```

**关键环境事实**：
- 用户已把 **iTerm2 加入「系统设置→隐私与安全性→输入监视」**，且授权会传到其子进程。
  现在 `kb1hub info` 显示 v2 通道**可真实打开**。若哪天又打不开 = 运行进程不在 iTerm2 授权树里。
- 媒体状态源当前用 osascript 轮询（默认 Apple Music → Spotify），无第三方依赖。

---

## 5. API 契约（未来 UI 的硬接口）

```
GET  /                          可视化 Web 配置面板 (零构建原生前端)
GET  /api/v1/health             {"ok":true, "device":"mock|real"}
GET  /api/v1/state              {device_mode, active_fn, active_profile, media, led_status_color, keymap_version, last_actions, started}
GET  /api/v1/layout             KB1 物理键位布局与 5 层列表
GET  /api/v1/config/keymap      KeymapConfig 的 JSON
PUT  /api/v1/config/keymap      改键位/规则 → 保存 config/keymap.yaml 并热重载
GET  /api/v1/config/settings    全局设置 JSON
GET  /api/v1/actions            [{name,title,description,params:{action-schema}}] → UI 表单渲染源
GET  /api/v1/devices            USB 枚举
POST /api/v1/led/preview        临时试灯 {color, duration_ms}
POST /api/v1/layer              切换当前层 {fn: 0..4}
（WebSocket /ws 已在注释中预留, 将来推实时事件）
```

兼容性提醒：`/api/v1/actions` 已不再返回 `media.control`（已拆分为 11 个每操作一个的
独立 **Action**，见 `docs/adr/0005-media-actions-per-operation.md`）；旧 `version:1` keymap
里的 `media.control{cmd}` 步骤会在 `KeymapConfig` 加载期自动迁移（配置无需手工改动），
若旧配置含未知 cmd 会拒绝加载。

---

## 6. 待办清单（按优先级）

### P0 — LED 载荷校准（已完成实机验证 ✅）
已通过实机查询 `LIGHT (0x11)` `index=0..3` 与 `SayoDevice API v2` O3C 模板还原 56 字节数据结构：
- `[0x00..0x0F]`: 每颗 LED 的 UI 几何头（`type, x, y, w, h, radius`），必须按 `index=0..3` 原样保留。
- `[0x10..0x11]`: 灯光模式/子模式，`00 00` = 静态直出 RGB（出厂 `idx=0..2` 为 `40 00` 预设动效）。
- `[0x12..0x13]`: 速度参数 `64 64` (100, 100)。
- `[0x14..0x16]`: `R, G, B`（RGB888）。
- `[0x17]`: 颜色标志，`00` = 静态纯色（出厂 `idx=0,2` 为 `03`，`idx=1,3` 为 `02`，已在 `config/led_payload.yaml` 注释保留）。
- `[0x18..0x37]`: 补零至 56 字节。

已完成并验证：
1. 修复 `protocol.py::build_v2_packet` 长度上限（`size - 8` → `size - 4`），使 56 字节载荷可合法装入 64 字节 v2 报文。
2. `led_profile.py` 新增 `mode: template` 与 `build_light_payloads()`，并在 `config/led_payload.yaml` 填入 4 颗灯模板、`config/settings.yaml` 切到 `profile: kb1`。
3. 修复 macOS `cython-hidapi` `set_nonblocking(True)` 下 `timeout_ms` 被忽略及连续写包丢包问题（`Kb1Hid.read` 轮询等待 + `LedController._send` 逐包等待 `query_cmd` ACK）。
4. 实机执行 `kb1hub probe '#00FF00'`（未传 `--save`）后回读 `LIGHT (0x11)` `idx=0..3`，4 颗灯均稳定返回 `len=56` 且 `0x10..0x17 = 00 00 64 64 00 ff 00 00`，用户肉眼确认 4 颗灯全部变绿。

### P1 — KB1 原生按键 ID 校准（已实现轮询，待用户按键实测）
- 实机查询 `KEY_STATUS (0x1E, index=0)` 返回 `3f 00 00 00`（6 位低电平有效位掩码，`0`=按下，`1`=松开）。
- 结合实机 `KEY (0x10, index=0..5)` 坐标（`x=1250/3150/5050` 与旋钮 `x=8000/8750/7250`）在 `KeyboardSource._poll_vendor()` 实现了 `VENDOR_KEY_BITS`（`bit 2->K01`, `bit 1->K02`, `bit 0->K03`, `bit 3->knob.press`, `bit 4->knob.cw`, `bit 5->knob.ccw`），并修复了 `dispatch_key()` 误触发松开事件、消费控制键松开事件 key 名为整数、以及 `find_interface("consumer")` 查找错误等问题。
- **待用户实测**：运行 `kb1hub sniff --keys` 并逐一按左/中/右键和旋转/按压旋钮，核对 `K01..K03` 物理左右顺序及 `knob.cw`/`knob.ccw` 方向；确认后在 `config/keymap.yaml` 启用 `K01..K03` 映射。

### P2 — 键盘源真机验证
- `KeyboardSource` 目前依赖消费控制接口（HID 0x0C/0x01）的 0xB5/0xB6/0xB7/0xCD 用法码。
- 真机跑 `serve` 后按键盘播放/暂停键，看 `last_actions` 是否有记录；无则反向抓包。

### P3 — 媒体状态源升级
- osascript 轮询只覆盖已适配应用。升级到 **MediaRemote**（系统级 Now Playing，
  连浏览器内播放都覆盖）——只改 `media.py` 的 `fetch_state()`/`_scan()` 即可，接口不变。

### P4 — UI（已内置 Web 控制台 ✅）
- 已在 `kb1hub serve` 挂载零依赖原生 Web 配置面板（`http://127.0.0.1:8765/`），支持：
  - Fn0–Fn4 + `default` 层切换与硬件层实时同步（`INFO` 字节 9 + 5 层 8B 灯槽同步写入）；
  - KB1 物理布局俯视图点选按键（`K01..K03`、图形化旋钮含按下/正反转/按下+正反转及消费键）动态生成动作表单，并支持宿主端短按(`on_press`)/长按(`on_long_press`)/双击(`on_double_press`)触发方式；
  - 媒体/层联动灯效规则编辑、在线试灯、保存到 `config/keymap.yaml` 并热重载。

---

## 7. 已知坑 & 环境限制（血泪）

1. **TCC 权限**：macOS 对键盘类 HID 一律要求「输入监视」授权；未授权时 hidapi `open_path` 报
   `OSError: open failed`（已归类为 `Kb1PermissionError`）。
2. **Content-Length 中文陷阱**：HTTP 响应必须用 UTF-8 **字节数**做 Content-Length，字符数会导致
   中文 JSON 被截断（此 bug 已修，别回退）。
3. **循环导入**：`events/sources/__init__.py` 的 `Source` 基类必须先定义、后 import 子模块；
   `from ..events import EventBus` 在 `events/sources` 包内是错的，应为 `from .. import EventBus`。
4. **GitHub 拉取限制**：
   - `SayoDevice_manual` 分支名是 `main`（不是 master）；
   - `git clone` / codeload / raw.githubusercontent 在我环境**超时或空响应**；
   - **稳定通道 = `api.github.com/repos/.../contents/...` 返回 base64**（未认证限 60 次/时，用前查
     `/rate_limit`）；个别文件（如 `main_vid_8.json`）**直接输出会被过滤器拦截**，见 §8。
   - 部分 `*.md` 是 GBK 编码，`cat` 会乱码；用 `xxd` 或 `iconv`/GBK 解码。
5. **无硬件测试**：所有单测走 `FakeKb1`；`kb1hub serve` 在无权限/无设备时自动降级 mock 模式
   （日志有 "使用模拟设备运行"），不会崩。
6. **macOS `hidapi` 默认独占打开拦截系统按键**：`hidapi 0.15.0` 在 macOS 默认 `hid_darwin_get_open_exclusive() == 1`（`kIOHIDOptionsTypeSeizeDevice`），直接打开 `iface 1` 下的 `0xFF11`/`0x000C` 会抢占整个接口，导致 macOS 收不到 KB1 原生消费控制多媒体键与音量旋钮。已在 `Kb1Hid.open()` 前自动调用 `hid_darwin_set_open_exclusive(0)` 关闭独占（此修复已验证，别回退）。
7. **macOS 锁屏/休眠导致 HID 句柄失效**：锁屏（Secure Input）或休眠唤醒会使已打开的 `IOHIDDeviceRef` 报 `OSError: read error` / `write error`。`Kb1Hid.read/write` 已统一将其转为 `Kb1Disconnected` 并关闭失效句柄；`KeyboardSource` 捕获后按 `reconnect_s` 自动重连并在厂商通道恢复时回调 `Engine` 重同步灯色，`LedController._send()` 也会安全跳过断开期间的灯效下发。

---

## 8. 参考资源

离线（本机 `/tmp`，可能已被清理，需要就重拉）：
- `/tmp/sayo_recon/SayoDeviceStreamingAssistant`（官方开源，C# 版协议实现，字段级参考）
- `/tmp/sayo_recon/sayodevice-o3c-fuckerr` + `/tmp/sayo_recon/o3cview` + `/tmp/sayo_recon/pySayo`
  （O3C 同协议族的社区工具，协议常量/报文构造可抄）
- `/tmp/sayo_protocol.md`（khang06 逆向文档: v1/v2 报文、命令表、CH32、加密结构）
- `/tmp/redact.py`（脱敏工具）

在线：
- 协议 gist: `https://gist.github.com/khang06/6186543b560548370ce7cc08cad7f710`
- 官方手册: `https://github.com/Sayobot/SayoDevice_manual`（含 `docs/format/*.json` = 官方表单定义）
- 官方代码: `https://github.com/SayoGroup/SayoDeviceStreamingAssistant`

---

## 9. 下一步行动清单

1. **用户肉眼/按键确认**：
   - 确认运行 `kb1hub probe '#00FF00'` 后 KB1 灯是否呈绿色；接着跑 `kb1hub serve` 播一首歌确认"播放=绿 / 暂停=黄 / 停止=红"。
   - 运行 `kb1hub sniff --keys` 按下 3 个实体键与旋钮，核对 `K01..K03` 及 `knob.cw`/`knob.ccw` 方向。
2. **补全 `config/keymap.yaml`**：按需为 `K01..K03` 绑定 `launch_app` / `run_script` / `flash_led` 等动作。
3. **P2–P4 推进**：消费控制按键实机联调 → MediaRemote 媒体源升级 → UI 对接 `/api/v1`。

---

_文档生成时间: 交接当天。所有"已验证 ✓"均为本机真实设备实测或单测佐证；"待办"均给出具体做法。_
