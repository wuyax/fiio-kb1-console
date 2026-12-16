---
id: 0001
title: Host-Side SayoDevice Actions, Chord Controls, and Layer Gauge
status: ready-for-agent
---

## Problem Statement

FiiO KB1 仅配备 3 颗机械按键（`K01`–`K03`）、1 颗可按压旋转的旋钮以及 4 颗 RGB 背光灯，机身无屏幕。当前 `kb1hub` 宿主控制器仅内置媒体控制、启动应用、运行命令和整机设色/闪灯 5 类基础能力，缺少桌面效率键盘最核心的快捷键发送、鼠标点击与滚轮控制、一键打开网页、一键输入文本片段以及步骤间延时等能力；同时在无屏幕硬件上，用户也缺乏无需打开浏览器即可直观切换 **Layer** 并通过机身灯光立即感知当前层级的物理交互方式，也无法通过“按住实体键 + 旋转旋钮”实现更丰富的组合控制。另一方面，SayoDevice 官方下拉菜单将 23 种按键模式做成互斥单选，且混杂了磁轴、蓝牙等 KB1 硬件并不支持的特性，直接照搬既受限于硬件约束，又会破坏 `kb1hub` 现有的正交手势与多步组合体验。

## Solution

在保持 `kb1hub` 纯 macOS 宿主端执行与 **Trigger** × 有序 **Action Step** 列表正交架构的前提下，从 SayoDevice 按键模式中精选高价值且硬件适配的能力进行宿主端集成：

1. **新增与补全 7 项核心宿主 **Action** 并拆分媒体控制**：新增键盘快捷键（`keyboard.hotkey`）、鼠标点击（`mouse.click`）、鼠标滚轮（`mouse.scroll`）、一键打开网页（`open_url`）、一键输入文本（`type_text`）、步骤间延时（`delay`）以及循环切换 **Layer**（`layer.cycle`）；将原先以 `cmd` 枚举混合播放/音量的 `media.control` 拆分为 11 个每操作一个的独立 **Action**（`media.play`、`media.pause`、`media.play_pause`、`media.next`、`media.previous`、`media.stop`、`media.volume_up`、`media.volume_down`、`media.volume_mute`、`media.volume_unmute`、`media.volume_mute_toggle`），音量类动作不再接收目标应用参数。
2. **泛化 6 个可配置的 **Chord Control****：把现有的 `knob.press_cw` / `knob.press_ccw` 按住并旋转机制泛化为 `K01+knob.cw`、`K01+knob.ccw`、`K02+knob.cw`、`K02+knob.ccw`、`K03+knob.cw`、`K03+knob.ccw` 6 个显式 **Control**；仅当某颗 **Physical Key** 当前存在有效组合绑定时，自动将该键的 `on_press` 推迟到松手执行并在旋转发生时抑制独立按压与单独旋钮事件，避免误触。
3. **提供 0–4 颗独立 LED 的 **Layer Gauge****：执行 `layer.cycle` 时，在 KB1 从左到右 4 颗物理 LED（`K01`、`K02`、`K03`、旋钮）上以 `#00BFFF` 依次点亮 0–4 颗灯珠以对应 `Fn0`–`Fn4`（`Fn0` 全灭、`Fn4` 全亮）；由 **Chord Control** 触发时在按键按住期间常亮跟随，松手后保持 1.2 秒再恢复当前 **LED Rule** 颜色。
4. **完善宿主端运行时与 WebUI 体验**：确立 **Layer** 的宿主主导权（USB 重连或锁屏唤醒不回退为 `Fn0`），将 **Action Step** 执行与 HID 轮询解耦以防止 `delay` 阻塞按键响应，增加 macOS 辅助功能权限实时检测与诊断提示，并在 WebUI 中支持 **Chord Control** 绑定编辑与交互式快捷键录制。

## User Stories

1. 作为 KB1 用户，我希望通过 `keyboard.hotkey` **Action** 将单键或修饰键组合（如 `cmd+c`、`cmd+shift+4`、`ctrl+tab`）绑定到任意 **Control**，以便快速触发系统与应用快捷键。
2. 作为 KB1 用户，我希望在 WebUI 编辑 `keyboard.hotkey` 参数时能直接点击快捷键录制框并在电脑键盘上按下组合键完成录入，以便无需记忆键名拼写，同时仍支持清空或手动修改。
3. 作为 KB1 用户，我希望当 `keyboard.hotkey` 输入了空值或非法键名时得到清晰的校验提示，以便在保存配置前及时发现错误。
4. 作为 KB1 用户，我希望通过 `mouse.click` **Action** 触发鼠标左键、右键或中键的单击或双击，以便配合旋钮按压或实体按键完成鼠标点击操作。
5. 作为 KB1 用户，我希望通过 `mouse.scroll` **Action** 指定滚动方向（上下左右）与步数（默认 3），以便绑定到 **Knob Input** 或 **Chord Control** 上流畅滚动网页、文档或横向时间轴。
6. 作为 KB1 用户，我希望在 WebUI 动作下拉中直接选择「下一曲 (`media.next`)」「音量+ (`media.volume_up`)」「静音 (`media.volume_mute`)」等每操作一个的独立媒体 **Action**，以便将播放/音量/静音三态与旋钮或按键自由组合，且每个动作只暴露与其相关的参数。
7. 作为 KB1 用户，我希望通过 `open_url` **Action** 直接用系统默认浏览器或指定的浏览器（如 `Safari`、`Google Chrome`、`Arc`）打开常用网址，以便无需像硬件原生模式那样先将光标点进浏览器地址栏。
8. 作为 KB1 用户，我希望 `open_url` 严格限制仅允许 `http://` 与 `https://` 协议并在 UI 与服务端给出校验错误，以便防止误配置危险协议链接。
9. 作为 KB1 用户，我希望通过 `type_text` **Action** 默认使用剪贴板粘贴模式输出包含中文、Emoji 或多行内容的常用文本片段，以便不受当前输入法中英文状态影响。
10. 作为 KB1 用户，我希望 `type_text` 在粘贴模式下发送粘贴快捷键并短暂等待后自动恢复原剪贴板内容，以便不丢失触发动作前已经复制的内容。
11. 作为 KB1 用户，我希望 `type_text` 提供可选的逐字键入模式（`type`），以便应对禁止粘贴的特殊输入框场景。
12. 作为 KB1 用户，我希望通过 `delay` **Action** 在有序 **Action Step** 列表中添加 10–10000 毫秒的等待间隔，以便复现 SayoDevice 的多步连发快捷键（如 `快捷键*3`）或跨步等待场景。
13. 作为 KB1 用户，我希望包含 `delay` 或耗时脚本的 **Action Step** 列表不会阻塞其他按键、旋钮事件或 **Layer** 切换的实时响应，以便多键操作互不卡顿。
14. 作为 KB1 用户，我希望能够在任意 **Layer** 或 **Default Profile** 中为 `K01+knob.cw`、`K01+knob.ccw`、`K02+knob.cw`、`K02+knob.ccw`、`K03+knob.cw`、`K03+knob.ccw` 6 个 **Chord Control** 配置动作，并在各硬件层上遵循整 **Control** 粒度的 **Default Profile** 继承与覆盖规则。
15. 作为 KB1 用户，我希望当某颗 **Physical Key** 存在有效的 **Chord Control** 绑定时，按住该键并旋转旋钮能够触发对应的组合动作、取消尚未触发的 `on_long_press`、并在松手时抑制 `on_press` 与单独的 `knob.cw` / `knob.ccw` 动作，以便防止组合操作误触单键或普通旋钮功能。
16. 作为 KB1 用户，我希望当某颗 **Physical Key** 在当前生效配置中没有任何 **Chord Control** 绑定且仅配置了 `on_press` 时，依然在按下瞬间立即触发 `on_press`，以便保留无组合配置时的零延迟敲击手感。
17. 作为 KB1 用户，我希望当某颗 **Physical Key** 存在有效的 **Chord Control** 绑定时，单纯短按（不转动旋钮）能在松手时正常执行 `on_press`，长按超过阈值且未转动旋钮时仍能正常触发 `on_long_press`，以便单键手势与组合操作自然共存。
18. 作为 KB1 用户，我希望在按住某颗 **Physical Key** 的过程中连续拧动旋钮多格时，每次旋转都能连续触发对应的 **Chord Control**（例如连续切换多层或连续缩放），且整个按住周期只抑制一次最终松手时的单键动作。
19. 作为 KB1 用户，我希望通过 `layer.cycle` **Action**（支持 `next` / `prev` 循环方向）在 `Fn0`–`Fn4` 之间循环切换当前 **Layer**，并能自由把它绑在 `K01..K03+knob.cw/ccw`、其他 **Knob Input** 或 **Physical Key** 上，以便实现纯配置驱动的盲操切层。
20. 作为 KB1 用户，我希望在触发 `layer.cycle` 时 KB1 从左到右 4 颗灯按 0–4 颗 `#00BFFF` 亮灭显示 **Layer Gauge**（`Fn0` 全灭、`Fn1` 亮 1 颗、`Fn2` 亮 2 颗、`Fn3` 亮 3 颗、`Fn4` 亮 4 颗），以便无需电脑屏幕即可一眼确认当前所在层。
21. 作为 KB1 用户，我希望在按住 **Chord Control** 按键旋转选层期间，**Layer Gauge** 持续保持点亮并随每次旋转实时更新亮灯颗数，松开按键后继续保持 1.2 秒再自动恢复当前 **LED Rule** 对应的常驻灯色，以便从容确认目标层后再切回媒体状态指示。
22. 作为 KB1 用户，我希望将 `layer.cycle` 绑在非按住型单独 **Control** 上时，触发后 **Layer Gauge** 立即显示目标层 1.2 秒后自动恢复 **LED Rule** 常驻灯色，且连续触发时刷新计时器。
23. 作为 KB1 用户，我希望在 KB1 经历 USB 拔插重连、macOS 锁屏或休眠唤醒后，宿主端保留我之前选定的活动 **Layer** 而不会因硬件重启默认回报 `Fn0` 而被覆盖；仅当硬件物理层选择器真实从已知层跳变到另一层时才跟随同步。
24. 作为 KB1 用户，我希望在运行时状态接口与 WebUI 设置与诊断页面清晰看到 macOS「辅助功能（Accessibility）」权限的授权状态；当未授权时尝试执行键盘、鼠标或粘贴动作能够得到明确的中文错误提示与系统设置指引，而不是静默失效。
25. 作为 KB1 用户，我希望升级后既有的 `version: 1` 键位与灯效规则 YAML 配置文件无需手工迁移即可继续正常工作，原有 `knob.press_cw` / `knob.press_ccw` 与 **Consumer Key** 行为保持完全兼容。

## Implementation Decisions

- **宿主端正交模型扩展**：所有新增能力均以标准 **Action** 注册于动作注册表，并在 **Key Binding** 的 **Trigger** 列表内自由编排，不引入与现有模型冲突的互斥模式字段，也不向硬件写入 `Cmd.KEY (0x10)` 报文。
- **动作定义与参数 schema 契约**：
  - `keyboard.hotkey`：参数 `keys`（规范化快捷键字符串，如 `cmd+shift+4`、`ctrl+tab`、`space`、`f12`，标记专用快捷键输入渲染提示以供 WebUI 提供按键录制交互）。
  - `mouse.click`：参数 `button`（`left`、`right`、`middle`，默认 `left`）与 `clicks`（整数 `1` 或 `2`，默认 `1`）。
  - `mouse.scroll`：参数 `direction`（`up`、`down`、`left`、`right`，默认 `down`）与 `amount`（整数 `1..50`，默认 `3`）。
  - 媒体控制：拆分为 11 个每操作一个的独立 **Action**——播放类（`media.play`/`media.pause`/`media.play_pause`/`media.next`/`media.previous`/`media.stop`）仅暴露可选参数 `app`（目标应用，留空回退 `settings.media.apps[0]`），音量类（`media.volume_up`/`media.volume_down`/`media.volume_mute`/`media.volume_unmute`/`media.volume_mute_toggle`）schema 为空、作用于系统输出。旧 `media.control{cmd=…}` 配置由 `KeymapConfig` 加载期规范化迁移（`volume.mute` → `media.volume_mute_toggle` 保持翻转语义），未知旧 `cmd` 拒绝加载。
  - `open_url`：参数 `url`（校验仅允许 `http://` 与 `https://` 协议的非空网址）与可选参数 `browser`（目标浏览器应用名，留空使用系统默认浏览器）。
  - `type_text`：参数 `text`（非空文本）与 `mode`（`paste` 或 `type`，默认 `paste`）。`paste` 模式在执行前读取并暂存当前系统剪贴板文本，写入目标文本后发送粘贴快捷键并短暂等待，再恢复原剪贴板内容；`type` 模式直接通过输入事件逐字符键入，不修改剪贴板。
  - `delay`：参数 `ms`（整数 `10..10000`，默认 `100`）。
  - `layer.cycle`：参数 `direction`（`next` 或 `prev`，默认 `next`），在 `0..4` 之间循环步进当前活动 **Layer** 并请求触发 **Layer Gauge**。
- **macOS 宿主系统边界适配器**：新增单一的操作系统边界适配器模块，通过系统自带框架（`ApplicationServices` / CoreGraphics 键盘鼠标滚轮事件与 `AXIsProcessTrusted()` 检测）及标准系统工具（剪贴板读写与 `open` 打开链接）实现全部桌面副作用，不引入任何新的第三方 Python 运行时依赖。执行需要输入合成的 **Action** 前先校验辅助功能权限，未授权时返回结构化失败结果并给出「系统设置 → 隐私与安全性 → 辅助功能」指引。
- **动作链异步调度**：在引擎中将 **Action Step** 列表的执行从 HID 事件轮询线程解耦到后台工作线程（如专用单/多任务执行器），保证 `delay` 等待或耗时动作绝不阻塞物理按键状态轮询、长按/双击计时器与后续键位响应，并确保最近动作历史与 UI 状态推送的线程安全。
- **通用 **Chord Control** 识别与按需防误触**：
  - 将 `K01+knob.cw`、`K01+knob.ccw`、`K02+knob.cw`、`K02+knob.ccw`、`K03+knob.cw`、`K03+knob.ccw` 纳入设备布局元数据与键盘事件源识别逻辑，与既有 `knob.press_cw` / `knob.press_ccw` 机制保持一致。
  - 当检测到一颗或多颗 **Physical Key**（`K01`–`K03`）处于按下状态同时旋钮发生正/反转时，优先解析并派发对应的 **Chord Control** 事件（携带触发组合的主体键标识 `chord_key`）；若存在多键同时按住，按确定性顺序（优先当前有效绑定或最近按下的键）选取并抑制已参与组合的所有按下键。
  - 当派发 **Chord Control** 且该组合在当前配置中有有效绑定时，抑制当次独立的 `knob.cw` / `knob.ccw` 派发，取消对应主体键尚未触发的 `on_long_press` 计时器，并标记该键已发生组合操作以便松手时抑制 `on_press`；若组合控件在当前层及 **Default Profile** 均未绑定任何步骤，则不干扰普通 `knob.cw` / `knob.ccw` 行为。
  - **按需延迟**：引擎仅在目标 **Physical Key** 当前有效配置（当前 **Layer** 或 **Default Profile**）中为其 `K0x+knob.cw` 或 `K0x+knob.ccw` 配置了非空动作时，才把该键纯 `on_press` 的触发时机自动延后至松手瞬间；未配置组合动作的按键保持按下即触发的低延迟行为。
- **独立 4 颗 LED 的 **Layer Gauge** 渲染与保持期**：
  - 扩展 LED 载荷构建器与灯控控制器，支持按每颗 LED 索引分别填充目标 RGB 颜色（复用既有 56 字节模板头的每灯独立载荷结构）。
  - **Layer Gauge** 按物理从左到右索引顺序 `[2, 1, 0, 3]`（依次对应 `K01`、`K02`、`K03`、旋钮）针对目标 **Layer** `n`（`0..4`）点亮前 `n` 颗灯为 `#00BFFF`、其余置为 `#000000`。
  - 当 `layer.cycle` 由处于按住状态的 **Chord Control** 触发时，引擎使 **Layer Gauge** 保持常亮直至该组合主体键松开，再启动 1.2 秒恢复计时器回到当前 **LED Rule** 状态灯色；若由非组合按键或测试接口单独触发，则立即启动 1.2 秒恢复计时器；若期间发生连续切层，刷新当前 **Layer Gauge** 显示并重置恢复计时器。
- **宿主主导 **Layer** 持久化重连策略**：引擎为活动 **Layer** 的唯一状态权威；键盘事件源在首次连接或断开重连后，仅把第一次观测到的硬件层号记为基线而不再主动覆写宿主活动层，仅当后续轮询到硬件物理层号相对于已记录基线发生真实跳变时，才发出层切换事件同步宿主层。
- **REST API 与 WebUI 扩展**：
  - 布局查询接口返回新增的 6 个 **Chord Control** 元数据（标记不支持长按/双击手势）；状态快照与实时事件流新增布尔字段 `accessibility_trusted`。
  - WebUI 键位工作台支持选中并编辑 6 个 **Chord Control**（含实时高亮与 **Default Profile** 继承/覆盖提示），为 `keyboard.hotkey` 提供基于浏览器键盘事件的交互式快捷键录制器及手动编辑能力，更新表单参数校验以覆盖网址协议、延时范围、滚轮步数与快捷键格式，并在设置与诊断标签页展示 macOS 辅助功能权限状态 badge 与授权指引。
  - 保持配置文件 `version: 1` 向下兼容，现有 YAML 无需变更字段结构即可加载。

## Testing Decisions

- **测试原则**：全部测试均以模块外部可观测行为（输入报文、API 响应、UI 交互与 DOM 状态、动作对边界适配器产生的副作用）为断言目标，不耦合内部私有方法、线程或计时器实现细节。
- **接缝 1 — HID 硬件传输接缝（复用 `FakeKb1`）**：从原始 `KEY_STATUS (0x1E)` 6 位低电平掩码和 `INFO (0x00)` 层号报文驱动键盘事件源、事件总线、引擎与灯控器，端到端验证 6 个 **Chord Control** 的触发、按需延迟与防误触抑制、USB 重连后活动 **Layer** 保持不回退，以及 **Layer Gauge** 下发给硬件的 4 帧每灯独立载荷和松手 1.2 秒后的灯色恢复。参考现有引擎、键盘与灯控单元测试模式。
- **接缝 2 — macOS 宿主系统边界接缝（新增内存桩适配器 `FakeHostSystem`）**：作为本次唯一新增的测试接缝，注入到动作执行上下文中验证 `keyboard.hotkey`、`mouse.click`、`mouse.scroll`、`type_text`（`paste` 模式下暂存/恢复剪贴板与 `type` 模式逐字输入）、`open_url`（协议拦截与默认/指定浏览器调用）、`delay` 异步不阻塞其他按键响应，以及在 `accessibility_trusted = false` 时返回明确可操作错误。
- **接缝 3 — REST API 路由接缝（复用 HTTP 路由测试入口）**：验证布局接口返回 6 个 **Chord Control**、动作列表返回独立媒体动作（不再含 `media.control`，音量动作 schema 为空、播放动作仅 `app`）、状态接口包含 `accessibility_trusted`、键位配置保存与校验（含旧 `media.control` 载荷经加载期迁移仍可保存）、以及动作试跑接口。参考现有 API 单元测试模式。
- **接缝 4 — WebUI 集成接缝（复用 Vitest + 模拟 `fetch` / `EventSource`）**：验证在工作台界面中选择并绑定 **Chord Control**、使用快捷键录制器录入组合键、触发新增动作参数校验错误提示，以及在设置与诊断面板中渲染辅助功能权限状态与提示。参考现有前端工作台集成测试模式。

## Out of Scope

- **硬件不支持的 SayoDevice 模式**：`#18 轴`（KB1 为常规机械轴，无磁轴/霍尔行程传感器）、`#23 切换蓝牙`（KB1 为纯 USB-C 有线设备，实机 `INFO` 命令表不含蓝牙通道 `0x04`）。
- **平台不适用或已有替代的模式**：`#12 Numlock虚拟多层`（macOS 无标准 NumLock 切层语义且已被 `Fn0`–`Fn4` 覆盖）、`#16 游戏控制器按键`（macOS 用户态无免驱虚拟手柄能力且偏离桌面效率定位）。
- **本批暂不纳入的有状态与边缘模式**：`#7 键盘二步操作`（`on_release` 触发）、`#8 按键+指示灯`（除 **Layer Gauge** 外的通用单灯独立常驻指示）、`#9 一键密码`（明文或 Keychain 引用）、`#11 循环按键`及 `#10 ABCD`（按次步进循环动作组）、`#13 自锁模式`（Toggle 开关态）、`#19 设备选项`（全局硬件/系统选项）。
- **硬件烧录与额外契约**：向 KB1 板载 Flash 写入 `Cmd.KEY (0x10)` 按键配置报文、引入通配符组合控件（如 `any_key+knob.*`）、以及新增单独的 `layer.set` 按键动作（定点选层继续由 WebUI 直接操作）。

## Further Notes

- 因当前仓库尚未接入外部 Issue Tracker（未配置标签工作流），本规格书先落盘于本地并标注 `status: ready-for-agent`；若后续需要将规格书同步发布至外部 Issue Tracker，可先运行 `/setup-matt-pocock-skills` 完成配置。
- 本功能涉及系统级输入合成（快捷键、鼠标、粘贴），运行时除了原有的 macOS「输入监视」权限外，还需在「系统设置 → 隐私与安全性 → 辅助功能」中授权运行终端或宿主应用；此外由于非独占打开 HID 接口，建议用户在硬件端清除或避让与宿主绑定的冲突出厂键值。
- 相关领域术语定义与架构权衡已同步沉淀至领域词汇表及 ADR 0004 中。
