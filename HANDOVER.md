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
    protocol.py      v2 报文 build/parse + Cmd 表 + checksum16（有单测）
    hid.py           hidapi 封装: 枚举/打开/读写 + macOS 权限错误分类
    lights.py        LedController: set_status(常驻色) / flash(临时色) / save
    led_profile.py   LED 载荷构建器【未校准主战场】
    mock.py          FakeKb1 内存桩（无硬件测试）
  events/
    __init__.py      Event(kind,key,state,ts) + EventBus(线程安全)
    sources/
      media.py       osascript 轮询 Apple Music/Spotify player state
      keyboard.py    消费控制接口(HID 0x0C/0x01)按键事件 + 厂商通道原始日志
  actions/
    base.py          Action ABC + ActionContext(白名单能力)
    registry.py      注册表 + action_schemas()（UI 表单 schema 源）
    builtin.py       5 个内置动作（media.control/launch_app/run_script/set_led/flash_led）
  engine.py          事件→(动作|灯色) 中枢; 热重载; snapshot()
  api/server.py      薄 REST（/api/v1）[未来 UI 接入点]
  main.py            CLI: info/run/serve/probe/sniff/actions/selftest
config/
  settings.yaml      全局(设备VID/PID/通道/媒体/API/日志)
  keymap.yaml        键位→动作 + 状态→灯色规则【未来 UI 主战场】
  led_payload.yaml   LED 载荷校准表（当前未校准）
tests/               17 个单测 (协议/配置/引擎, 全部用 FakeKb1)
```

---

## 4. 运行与测试（照抄即可）

```bash
cd /Users/wuyax/Downloads/workcopy/airdrop
source .venv/bin/activate        # Python 3.15.2, 依赖已装 (hidapi/pydantic/PyYAML)
python -m pip install -e .       # 已做; 换机器需重做

kb1hub selftest     # 17 个单测, 无硬件依赖
kb1hub info         # 枚举 + v2 通道能否打开 + 权限提示
kb1hub serve        # 常驻守护 + API http://127.0.0.1:8765
kb1hub sniff        # 抓厂商通道报文（LED 校准工具）
kb1hub probe #00FF00   # 一次性下发灯色（校准前只打日志, 不发命令）
```

**关键环境事实**：
- 用户已把 **iTerm2 加入「系统设置→隐私与安全性→输入监视」**，且授权会传到其子进程。
  现在 `kb1hub info` 显示 v2 通道**可真实打开**。若哪天又打不开 = 运行进程不在 iTerm2 授权树里。
- 媒体状态源当前用 osascript 轮询（默认 Apple Music → Spotify），无第三方依赖。

---

## 5. API 契约（未来 UI 的硬接口）

```
GET  /api/v1/health             {"ok":true, "device":"mock|real"}
GET  /api/v1/state              {device_mode, media, led_status_color, keymap_version, last_actions, started}
GET  /api/v1/config/keymap      KeymapConfig 的 JSON
PUT  /api/v1/config/keymap      改键位/规则 → engine.reload_keymap() 热重载
GET  /api/v1/config/settings    全局设置 JSON
GET  /api/v1/actions            [{name,title,description,params:{action-schema}}] → UI 表单渲染源
GET  /api/v1/devices            USB 枚举
（WebSocket /ws 已在注释中预留, 将来推实时事件）
```

---

## 6. 待办清单（按优先级）

### P0 — LED 载荷校准（做完即三色灯可用）
现状：LIGHT(0x11) 命令支持已确认，但**数据区字节结构未知**。`led_payload.yaml` 支持两种形态：
```yaml
light_payload:
  mode: direct      # data = [order 指定的通道字节]
  order: rgb        # 候选: rgb / brgb / bgr
  index: 0
  # mode: palette   # 或: 先 PALETTE(0x12) 写色表, LIGHT(0x11) 引用
```
校准途径（按可行度排序）：
1. **看官方 Web 配置**：SayoDevice 有 WebHID/WebUSB 配置页面（`Sayobot/SayoDevice_Web` 仓库，
   需 Chrome 直连本机设备）——若能跑起来，改一次静态色即可从 `kb1hub sniff` 抓到真实 LIGHT 报文。
2. **Windows 抓包**：官方 FiiO/Sayo Windows 配置工具里改色，用 Wireshark+USBPcap 抓 USB HID 输出报告。
3. **解析 `main_vid_8.json`**（官方本产品线表单主定义）：
   - 位置：GitHub `Sayobot/SayoDevice_manual`（注意分支是 **main**）`docs/format/main_vid_8.json`
   - 我这边已下载到 `/tmp/main_vid_8.json`，但**直接 read/cat 其内容会被本环境的输出过滤器拦截**
     （疑似含敏感信息 → 见 §8 安全约定）。下一步 agent 必须**先脱敏再分析**：
     ```bash
     python3 /tmp/redact.py /tmp/main_vid_8.json   # 生成 REDACTED_*.json 再读
     ```
   - 方法：从该 JSON 提取(light|palette|leading|rgb)相关的字段定义，还原 LIGHT 数据区布局。
4. **用户在场盲试法**：候选载荷 `[r,g,b]` / `[b=255,r,g,b]` / `[mode=0,r,g,b]`，让用户看灯，
   灯变色即命中。可写成 `tools/probe_led.py` 辅助。

校准完成的标准：`kb1hub probe #00FF00` 后 KB1 灯确实变绿，且日志显示发了 LIGHT 命令。

### P1 — KB1 原生按键 ID 校准
- `kb1hub sniff` 抓按键/旋钮事件，看厂商通道 KEY_STATUS/KEY_DATA 结构
  （当前 `KeyboardSource._poll_vendor` 只会打日志）。
- 校准后在 `config/keymap.yaml` 补 `K01..K06` → `launch_app` 等映射 → "一键开 App" 达成。

### P2 — 键盘源真机验证
- `KeyboardSource` 目前依赖消费控制接口（HID 0x0C/0x01）的 0xB5/0xB6/0xB7/0xCD 用法码。
- 真机跑 `serve` 后按键盘播放/暂停键，看 `last_actions` 是否有记录；无则反向抓包。

### P3 — 媒体状态源升级
- osascript 轮询只覆盖已适配应用。升级到 **MediaRemote**（系统级 Now Playing，
  连浏览器内播放都覆盖）——只改 `media.py` 的 `fetch_state()`/`_scan()` 即可，接口不变。

### P4 — UI
- 栈任选（SwiftUI / Tauri / Electron），只依赖 §5 API。`GET /actions` 已能生成配置表单。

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

---

## 8. 安全约定（重要）

官方仓库里**个别文件疑似包含未脱敏的敏感信息**——直接发送给 LLM 时会被本环境的输出过滤器
整段拦截（表现为 `No result provided` / 请求被终端），**不是网络故障**。

铁律：
- 抓下来的官方文档/JSON **在发送给 LLM 前先跑脱敏**：
  ```bash
  python3 /tmp/redact.py <文件...>      # 生成 REDACTED_<原名> 后再读
  ```
  （脚本在 `/tmp/redact.py`，已掩码: 长hex密钥/base64/JWT/URL内嵌账号/明文口令/IP。）
- 脱敏脚本 "无匹配" ≠ 安全：必要时先 `xxd` 肉眼确认，再决定是否需要更宽规则。
- `/tmp/main_vid_8.json` **尤其不要裸读**。

---

## 9. 参考资源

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

## 10. 下一任 agent 的第一天行动清单

1. `kb1hub selftest` 确认 17 测试绿 → `kb1hub info` 确认 v2 通道可打开。
2. 按 §6-P0 途径 3 处理 `main_vid_8.json`（先脱敏）解析 LIGHT 结构；不行走途径 1/2/4。
3. 校准 `config/led_payload.yaml` → `kb1hub serve` → 播放一首歌确认"播放=绿"。
4. 有成果后回到 §6-P1 校准原生按键 ID。

---

_文档生成时间: 交接当天。所有"已验证 ✓"均为本机真实设备实测或单测佐证；"待办"均给出具体做法。_
