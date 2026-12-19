---
id: 0002
title: Platform-Scoped macOS System Actions and Dictation Lighting
status: ready-for-agent
---

## Problem Statement

FiiO KB1 作为桌面的外接效率小键盘，虽然 `kb1hub` 已经通过跨平台 `media.*` **Action** 覆盖了 macOS 键盘顶部 F7–F12 对应的播放与系统音量调节，但 Mac 顶部功能区其余高频系统功能——特别是 **F1/F2 屏幕亮度调节**、**F3 调度中心（Mission Control）**、**F4 聚焦搜索（Spotlight）**、**F5 听写/语音输入（Dictation）** 以及 **F6 勿扰模式（Do Not Disturb）**——目前仍无法直接在 KB1 上一键配置。由于这些能力高度绑定 macOS 系统机制，在 Windows 或 Linux 等其他宿主机上运行 `kb1hub` 时不应把它们作为有效选项误导用户；同时，当用户把已经在 Mac 上编排好的键位配置文件带到其他平台查看或复用时，也不能因为包含 Mac 独占动作而无法启动或报错损坏。此外，由于 KB1 机身没有屏幕，用户在按下小键盘触发语音听写后，缺乏直观的键盘背光状态反馈来确认「当前是否正在听写」以及「听写何时结束并恢复常态灯效」。

## Solution

在保持 `kb1hub` 纯宿主机侧执行架构（不向 KB1 固件写入按键码）与 **Control** × **Trigger** × 有序 **Action Step** 列表正交模型的前提下，引入平台作用域能力、6 个 macOS 独占系统控制 **Action** 与独立可配的 **Dictation Lighting**：

1. **新增 6 个独立 `macos.*` 系统控制 **Action**（归入「macOS 系统」分组）**：遵循「一操作一 **Action**」原则，提供 `macos.brightness_down`（屏幕亮度-）、`macos.brightness_up`（屏幕亮度+）、`macos.mission_control`（调度中心）、`macos.spotlight`（聚焦搜索）、`macos.dictation`（听写/语音输入开关）与 `macos.do_not_disturb`（勿扰模式开关）。其中 `macos.dictation` 复用现有 **Trigger**（短按/长按/双击）单次触发切换，无需引入按住说话的硬件释放模型；亮度调节对接 macOS 原生亮度通道。
2. **引入平台限定 **Action** 元数据与跨平台宽容降级**：为注册表与接口补充平台作用域与当前宿主支持标记。在非 macOS 平台上，WebUI 动作选择器自动隐藏不可用的 `macos.*` 选项；同时对已包含 Mac 独占 **Action Step** 的配置文件保持宽容加载与保存，在 UI 上醒目标注「仅 macOS 可用」，并在实际触发或测试时返回清晰的失败提示而非崩溃。
3. **新增 macOS 专属 **Dictation Lighting**（语音输入灯光）与混合状态追踪**：在键位配置与 WebUI 灯光面板中新增独立的「语音输入灯光（仅 macOS）」配置区块，支持开启/关闭**听写进行中灯色**及可选的**听写结束提示闪灯**；优先级高于常规 **LED Rule**、仅让位于瞬时 **Layer Gauge** 与 `flash_led`。运行时结合 `macos.dictation` 触发与 CoreAudio 默认麦克风活跃状态进行混合追踪，确保自动结束或手动退出听写后灯光及时恢复原有 **LED Rule** 或 `idle_color`。

## User Stories

1. 作为 macOS 用户，我希望通过 `macos.brightness_down` 和 `macos.brightness_up` **Action**（零参数）将降低/升高屏幕亮度绑定到 KB1 的 **Physical Key**、**Knob Input** 或 **Chord Control**，以便直接用小键盘旋钮或按键调节屏幕亮度并看到系统原生亮度 OSD。
2. 作为 macOS 外接显示器用户，我希望屏幕亮度 **Action** 通过 macOS 原生亮度通道派发事件，以便在使用 MacBook 内置屏、Apple 显示器或配合 MonitorControl / BetterDisplay 接管的第三方外接显示器时均能正常响应。
3. 作为 macOS 用户，我希望通过 `macos.mission_control` **Action**（零参数）一键打开或退出调度中心（Mission Control），以便快速切换桌面与窗口。
4. 作为 macOS 用户，我希望通过 `macos.spotlight` **Action**（零参数）一键唤起或关闭聚焦搜索（Spotlight），以便随时快速启动应用或搜索文件。
5. 作为 macOS 用户，我希望通过 `macos.dictation` **Action**（零参数）将 F5 语音听写功能绑定到 KB1 任意 **Control** 的 `on_press`、`on_long_press` 或 `on_double_press` **Trigger**，以便单次按键开启语音输入，再次按键或按系统方式结束听写。
6. 作为 macOS 用户，我希望 `macos.dictation` 自动读取并适配我在「系统设置 → 键盘 → 听写」中设置的快捷键（未自定义时自动回退至双击 `Fn` 键），以便无需在 `kb1hub` 内重复配置触发快捷键。
7. 作为 macOS 用户，我希望当系统尚未开启听写、听写快捷键被禁用或缺少「辅助功能（Accessibility）」权限时，触发或测试 `macos.dictation` 能返回明确可读的中文引导提示，以便我快速完成系统授权或设置。
8. 作为 macOS 用户，我希望通过 `macos.do_not_disturb` **Action** 一键切换系统勿扰/专注模式，优先触发我在系统快捷键中绑定的勿扰快捷键，若未配置则支持回退到指定的 macOS 快捷指令（默认 `"Toggle Do Not Disturb"`）。
9. 作为 macOS 用户，我希望在系统快捷键和快捷指令均未配置时，触发 `macos.do_not_disturb` 能返回一步到位的设置指引，以便我知道如何启用该能力而不至于静默失效。
10. 作为 macOS 用户，我希望将 `macos.*` **Action Step** 与 `delay`、`type_text`、`set_led` 等其他步骤自由编排在同一个 **Trigger** 序列中，以便构建组合自动化工作流。
11. 作为 macOS WebUI 用户，我希望在编辑 **Key Binding** 的动作选择器中看到独立的「macOS 系统」分组及上述 6 个动作，且前 5 个零参数动作切换后不渲染冗余参数表单，以便配置直观高效。
12. 作为 macOS WebUI 用户，我希望在动作编辑区点击试跑测试这些 `macos.*` 动作时能立即在当前 Mac 上生效并返回执行反馈，以便在保存前验证效果。
13. 作为 Windows 或 Linux 用户，我希望在 WebUI 新增或切换 **Action Step** 时，下拉选择器中完全隐藏「macOS 系统」分组及所有仅 macOS 支持的动作，以便不被当前系统无法使用的选项干扰。
14. 作为跨平台用户，我希望把在 Mac 上配置的包含 `macos.*` **Action Step** 的 `keymap.yaml` 带到 Windows 或 Linux 上启动 `kb1hub` 时能够正常加载与保存其他跨平台键位，以便多设备同步配置不会启动报错或丢失原有绑定。
15. 作为 Windows 或 Linux WebUI 用户，当打开一份原本包含 `macos.*` 步骤的配置文件时，我希望在对应 **Action Step** 上仍能看到清晰的动作名称与「仅 macOS 可用」提示徽标，并能自由删除、替换或保留它，以便安全管理跨平台配置。
16. 作为 Windows 或 Linux 用户，当在非 macOS 平台上意外触发已绑定的 `macos.*` **Action Step** 或在 UI 上点击试跑时，我希望引擎明确返回「仅支持 macOS」的失败结果而不影响同 **Trigger** 或其他按键的稳定运行。
17. 作为 macOS WebUI 用户，我希望在灯光标签页中看到独立的「语音输入灯光（仅 macOS）」配置区块，可以分别启用并设置**听写进行中灯色**（及试灯预览）和**听写结束提示闪灯**（开关、颜色及持续毫秒数），以便根据桌面氛围定制语音输入视觉反馈。
18. 作为 Windows 或 Linux WebUI 用户，我希望灯光标签页自动隐藏「语音输入灯光（仅 macOS）」配置区块，且引擎在非 macOS 运行时忽略配置中的 `dictation_led` 字段，以便界面简洁且多端配置互不干扰。
19. 作为 macOS 用户，当我通过 KB1 触发 `macos.dictation` 开启语音听写且启用了 **Dictation Lighting** 时，我希望小键盘立即亮起配置的听写灯色，以便第一时间收到已触发的硬件视觉反馈。
20. 作为 macOS 用户，如果因为当前光标不在文本输入框、系统听写未开启等原因导致 macOS 麦克风在 2 秒启动确认窗内并未实际进入收音状态，我希望小键盘在 2 秒后自动撤回听写灯并恢复常规状态灯，以便灯光不会卡死在虚假激活状态。
21. 作为 macOS 用户，当我通过回车键、静音超时、点击听写浮窗完成按钮、Mac 物理键或再次按 KB1 结束听写（麦克风释放）时，我希望小键盘自动退出听写灯色；若配置了结束提示闪灯，则先闪烁指定颜色与时长，再自动恢复当前生效的 **LED Rule** 或 `idle_color`。
22. 作为 macOS 用户，如果我在开启视频会议（系统麦克风原本已被占用）时仍通过 KB1 使用 `macos.dictation`，我希望能够通过再次按小键盘切换退出听写灯态，且若忘记手动关闭则在 60 秒兜底超时后自动归位恢复常规灯色。
23. 作为 macOS 用户，当音乐正在播放（命中媒体 **LED Rule**）的同时我开启语音听写，我希望 **Dictation Lighting** 的进行中灯色覆盖常规媒体与层级灯色；若听写期间切层触发 **Layer Gauge** 或执行 `flash_led`，我希望瞬时覆盖结束时优先恢复为听写灯色直至听写结束。
24. 作为 WebUI 用户，我希望通过实时状态快照与 SSE 状态流，在启用听写灯光期间看到界面上的当前灯色指示同步切换为听写灯色，并在听写结束后同步恢复，以便软硬件状态一致。
25. 作为已有用户，我希望旧版不包含 `dictation_led` 字段的 `version: 1` `keymap.yaml` 配置文件在升级后无需手工修改即可直接加载，默认关闭听写灯光且现有 **LED Rule** 与 **Layer Gauge** 行为保持不变。

## Implementation Decisions

- **Action 平台作用域元数据与注册表契约**：
  - 在基础 **Action** 抽象上新增可选的平台声明属性（为空元组表示全平台通用；`macos.*` 统一声明为仅限 macOS）。
  - 在动作注册表的分组优先级表中新增 `"macOS 系统"` 分组，使 6 个系统控制动作按统一顺序排列。
  - 动作列表查询接口继续返回全量已注册 **Action**，同时在每条元数据中附带允许平台列表与由当前运行宿主计算出的布尔支持标识，从而兼顾新动作筛选与旧配置友好展示。
- **6 个 `macos.*` Action 契约与 `HostSystem` 跨平台边界**：
  - 延续跨平台宿主边界设计，将全部新增桌面系统能力与麦克风检测纳入 `HostSystem` 协议：
    - `macos.brightness_down` / `macos.brightness_up`：零参数，调用宿主亮度调节接口（步进向下/向上）。
    - `macos.mission_control`：零参数，调用宿主调度中心触发接口。
    - `macos.spotlight`：零参数，调用宿主聚焦搜索触发接口。
    - `macos.dictation`：零参数，调用宿主听写开关接口；执行成功后通知引擎进入听写灯光追踪生命周期。
    - `macos.do_not_disturb`：仅保留可选字符串参数 `shortcut_name`（默认 `"Toggle Do Not Disturb"`），调用宿主勿扰模式切换接口。
  - Windows、Linux 与未知平台适配器对以上 6 个系统控制方法显式抛出未实现异常，对麦克风活跃探测返回 `False`；动作执行入口与引擎试跑在调度前先检查平台支持性，不支持时直接返回结构化失败 `ActionResult` 与中文说明，不触发异常崩溃。
- **macOS 宿主实现细节（零新增第三方运行时依赖）**：
  - 继续仅依赖系统原生框架与标准系统命令行工具实现 `MacHostSystem` 新增方法，并复用现有辅助功能权限校验机制（合成输入前检查授权，未授权时返回含「系统设置 → 隐私与安全性 → 辅助功能」路径的明确错误）：
    - **屏幕亮度**：通过纯 CoreGraphics `NX_SYSDEFINED` 辅助控制事件构造与投递系统亮度增/减键类型，走 macOS 原生亮度通道并触发系统 OSD（原生支持内置屏、Apple 显示器及 MonitorControl/BetterDisplay 等外接屏拦截，不自研 DDC/CI）。
    - **调度中心与聚焦搜索**：Mission Control 通过原生系统服务/组合事件触发；Spotlight 优先读取用户系统符号热键配置（Entry 64），未自定义时回退到默认聚焦搜索组合键派发。
    - **听写切换**：读取用户系统符号热键配置中的听写条目（Entry 164）；若条目显式禁用则返回开启听写指引，若未自定义则回退到 CoreGraphics 双击 `Fn`（虚拟键码 63）派发。
    - **勿扰模式切换**：优先读取并派发系统符号热键配置中的勿扰条目（Entry 175）；若未启用，则当配置了非空 `shortcut_name` 时尝试通过系统快捷指令命令行工具运行对应快捷指令；若两者皆未配置或快捷指令不存在，返回包含系统快捷键设置与创建 `"Toggle Do Not Disturb"` 快捷指令的一步指引。
    - **麦克风活跃检测**：通过 `CoreAudio` 查询系统默认音频输入设备的运行属性（`kAudioDevicePropertyDeviceIsRunningSomewhere`），以无录音权限弹窗的方式读取系统是否存在活跃采集流。
- **跨平台配置模型与 `dictation_led` Schema**：
  - 保持 `KeymapConfig` `version: 1` 向下兼容。允许任意平台加载与保存包含 `macos.*` **Action Step** 的键位配置，仅校验各动作自身声明的参数类型与范围，不在配置验证阶段因运行平台非 macOS 而拒绝加载。
  - 在 `KeymapConfig` 顶层新增可选的 `dictation_led` 配置对象，默认关闭听写灯光，包含 5 个字段：
    - `enabled`（布尔，默认 `false`）：是否启用语音输入进行中灯色；
    - `active_color`（`#RRGGBB` 十六进制颜色，默认 `#FF3B30`）：语音输入进行中的常驻灯色；
    - `end_flash_enabled`（布尔，默认 `false`）：是否在确认激活的听写结束时触发瞬时闪灯；
    - `end_flash_color`（`#RRGGBB` 十六进制颜色，默认 `#34C759`）：结束提示闪灯颜色；
    - `end_flash_ms`（整数 `100..5000`，默认 `400`）：结束提示闪灯持续时间。
  - 后端配置模型与前端草稿校验均对上述颜色格式与时长边界执行严格校验。
- **引擎混合听写状态机与统一灯色裁决**：
  - 仅当运行宿主为 `darwin` 时启用混合听写状态机；在非 macOS 平台上完全忽略 `dictation_led` 并不启动任何轮询计时器。
  - 状态机包含「空闲（`idle`）」、「启动确认中（`starting`）」、「已确认收音（`active`）」与「麦克风预占激活（`preoccupied`）」四种语义状态：
    1. 成功执行 `macos.dictation` 且当前处于 `idle` 时：先采样触发前麦克风状态。若此前麦克风空闲，进入 `starting` 并立即激活听写灯色（若 `dictation_led.enabled` 为真），以约 250ms 间隔轮询麦克风；若在 2 秒启动确认窗内检测到麦克风变为活跃，则流转为 `active`；若超时 2 秒仍未检测到麦克风活跃，则判定听写未成功启动，静默回退至 `idle` 并恢复常规状态灯（不触发结束闪灯）。
    2. 处于 `active` 时：一旦轮询检测到麦克风释放为非活跃，自动退出回 `idle`；若配置开启了 `end_flash_enabled`，先触发一次指定颜色与时长的瞬时闪灯，再恢复底层状态灯。
    3. 若触发前麦克风已被其他程序占用，则直接进入 `preoccupied` 激活听写灯色，同时启动 60 秒安全兜底计时器；到达 60 秒时自动退出回 `idle`（按配置决定是否触发结束闪灯）并恢复常规灯色。
    4. 在 `starting`、`active` 或 `preoccupied` 期间再次触发 `macos.dictation` 时：主动结束本次听写灯态并回到 `idle`（仅当已处于 `active` 或 `preoccupied` 且启用结束闪灯时触发结束闪灯）。
  - 统一引擎状态灯计算顺序：**Dictation Lighting**（当宿主为 macOS、听写灯态激活且 `dictation_led.enabled` 为真时生效） > 匹配的 **LED Rule** > `idle_color`；当 **Layer Gauge** 或 `flash_led`（含听写结束提示闪灯）在灯控器上处于覆盖期时，照常优先显示瞬时覆盖，期满后自动恢复上述裁决出的最新常驻状态灯色。
  - 运行时配置重载、灯光面板参数更新或引擎停止时，安全清理追踪线程/计时器并重算灯色；运行时状态快照与 SSE 推送同步暴露当前听写灯态激活状态。
- **WebUI 平台感知渲染与交互**：
  - 动作选择器仅列出当前宿主支持的 **Action**（在非 macOS 下过滤后，「macOS 系统」分组自动不显示）。针对已存在于草稿中的 **Action Step**，若查表得知当前宿主不支持该动作，保留其友好标题展示并附带醒目的「仅 macOS 可用」状态标签，允许用户照常编辑序列、删除或替换步骤及保存整份配置。
  - 灯光配置面板在运行平台为 `darwin` 时渲染独立的「语音输入灯光（仅 macOS）」配置卡片，提供启用开关、进行中灯色选择与试灯、结束提示闪灯开关/灯色/时长输入，并纳入草稿脏状态追踪与保存前校验；在非 macOS 平台上整块隐藏该卡片。

## Testing Decisions

- **测试原则**：全部测试仅针对各模块对外可观测的行为契约（输入事件/HTTP 请求/用户 UI 交互及输出状态、硬件灯光帧、宿主副作用与校验错误）进行断言，不耦合内部私有方法名、线程调度细节或轮询实现。
- **接缝 1 — 引擎与宿主边界接缝（复用 `FakeHostSystem` + `FakeKb1`，及 `MacHostSystem` 隔离单测）**：
  - 扩展内存宿主桩以记录 6 个 `macos.*` 动作调用并支持注入运行平台标识、辅助功能授权状态与可控麦克风活跃序列，配合 `FakeKb1` 端到端验证：
    - 6 个 `macos.*` **Action** 的正常派发、参数默认值/可选参数、未授权与未配置时的报错提示、以及在非 macOS 宿主下的安全失败降级；
    - **Dictation Lighting** 的完整状态迁移（触发即亮、2 秒未起麦静默撤回、麦克风释放自动退出并触发结束闪灯、麦克风预占下的二次按键关闭与 60 秒兜底归位、引擎停止与配置重载清理）；
    - 灯光优先级裁决（听写进行中覆盖播放/层级 **LED Rule**，切层 **Layer Gauge** 与 `flash_led` 覆盖期结束后正确恢复听写灯色，非 macOS 忽略 `dictation_led`）；
    - 对 macOS 宿主适配层做隔离验证，覆盖系统符号热键 plist 解析与默认兜底、Shortcuts 回退逻辑及 CoreAudio 麦克风属性读取解析。
  - 参考现有引擎、灯控与宿主适配器单元测试模式。
- **接缝 2 — REST API 路由接缝（复用 HTTP 路由测试入口）**：
  - 分别使用 `darwin` 与 `win32` 宿主桩驱动路由测试，验证动作清单接口始终返回完整列表并附带准确的 `platforms` 与 `supported` 标记；验证含 `macos.*` 与 `dictation_led` 的 `version: 1` 键位配置在双平台下均能通过加载、校验与保存；验证动作测试接口在 macOS 成功派发而在非 macOS 返回清晰的不支持提示；验证状态快照接口正确反映听写灯态与 `dictation` 状态。
  - 参考现有 API 与配置单元测试模式。
- **接缝 3 — WebUI 集成接缝（复用 Vitest + Testing Library + 模拟 `fetch` / `EventSource`）**：
  - 在工作台完整组件树中分别注入 `darwin` 与 `win32` 运行时状态与动作清单，验证 macOS 下显示「macOS 系统」动作分组、5 个零参数动作无多余表单以及灯光面板的「语音输入灯光（仅 macOS）」完整编辑/试灯/校验保存链路；验证非 macOS 下选择器隐藏 Mac 独占选项、灯光面板隐藏听写灯光卡片，且已有 Mac 动作步骤渲染「仅 macOS 可用」标识并支持正常删改保存。
  - 参考现有前端工作台集成与校验单元测试模式。

## Out of Scope

- 向 KB1 板载 Flash 烧录 USB HID Consumer Page（如 `0x0C:0xCF`、`0x006F`、`0x0070`）或其他硬件键码（`Cmd.KEY 0x10`）。
- 在 `kb1hub` 内实现第三方外接显示器的 I2C / DDC/CI 亮度控制协议。
- 为语音输入新增「按住说话 / 松开结束（`on_release`）」硬件按键状态机。
- 首期 6 个动作以外的 macOS 系统功能（如启动台 Launchpad、锁屏、键盘背光调节、Emoji 面板等）。
- 基于 AppleScript 操作控制中心或菜单栏 UI 的脆弱式勿扰模式切换方案。
- 不区分是否触发听写的「全局任意应用开麦即亮灯」模式，以及将听写条件混入 `LED Rule` 实现按 **Layer** 区分听写灯色。
- Windows 与 Linux 宿主机上的常规键盘/鼠标/媒体动作具体平台实现（仍属跨平台边界后续阶段工作）。

## Further Notes

- 因当前仓库尚未配置外部 Issue Tracker，本规格书按仓库既定惯例落盘于本地并标注 `status: ready-for-agent`；如需后续接入外部 Issue Tracker 同步状态与标签，可先运行 `/setup-matt-pocock-skills`。
- **macOS 用户使用前置条件**：
  1. 需在「系统设置 → 隐私与安全性 → 辅助功能」中授予运行宿主权限（与现有快捷键/鼠标动作一致）；
  2. 使用 `macos.dictation` 需已在「系统设置 → 键盘 → 听写」中开启听写功能；
  3. 使用 `macos.do_not_disturb` 需已在「系统设置 → 键盘快捷键」配置勿扰模式快捷键，或在「快捷指令」App 中创建名为 `Toggle Do Not Disturb`（或动作参数指定名称）的切换快捷指令；
  4. 如需使用屏幕亮度动作控制非 Apple 第三方外接显示器，需配合 MonitorControl 或 BetterDisplay 等工具接管原生亮度键事件。
- 相关领域词汇与架构决策见项目领域词汇表与 ADR 0004、ADR 0005、ADR 0006 及 ADR 0007。
