---
id: 0001
title: "路径 2：媒体动作拆分为每操作一个 Action ＋ 配置兼容迁移"
status: approved
---

# 计划：媒体动作拆分 + 兼容迁移

## 1. 背景与动机

当前 `media.control` 是一个**浅模块**（接口 ≈ 实现）：

- `params.cmd` 的枚举是 AppleScript 动词的直译（`next`→`"next track"`、`play_pause`→`"playpause"`），实现词汇泄漏成公共契约；后端一旦换实现（HID Consumer Key / SMTC）用户配置语义就会漂移。
- 一个 action 混杂两个关切：播放（面向目标应用、需要 `app`／默认 `settings.media.apps`）与系统音量（`app` 被静默忽略）——`media.control {cmd: volume.up, app: Spotify}` 的 `app` 悄悄失效，是坑。
- `volume.mute` 名不副实：`5fc602b` 把它从"硬静音"悄悄改成**翻转**，名字停留"静音"，既表达不了"仅静音"也表达不了"仅取消静音"。

本次按 **路径 2** 落地：每个媒体操作为一个独立 **Action**（各自的 schema 只含自己的参数），`cmd` 参数从公共 schema 中消失；通过**配置加载期规范化**保住 `version: 1` 老 YAML 兼容。

## 2. 目标

1. 媒体能力以"每操作一个 Action"暴露，界面看到「下一曲」「音量+」「静音切换」这类领域命名。
2. 静音三态可表达：`静音 / 取消静音 / 静音切换`，且旧 `volume.mute`(翻转) 语义不破坏。
3. 老 `version: 1` 配置（含 `media.control` 步骤）加载后自动规范化为新动作，无需手工迁移。
4. `app` 参数只存在于真正消费它的播放类动作。

## 3. 新动作契约（Phase 0 冻结产物 A）

### 3.1 播放类（`action <...>`，schema 仅 `app` 可选：`{"type":"string","title":"目标应用 (留空=默认)","optional":true}`）

| Action | Title | AppleScript verb | 旧 `cmd` |
|---|---|---|---|
| `media.play` | 播放 | `play` | `play` |
| `media.pause` | 暂停 | `pause` | `pause` |
| `media.play_pause` | 播放/暂停 | `playpause` | `play_pause` |
| `media.next` | 下一曲 | `next track` | `next` |
| `media.previous` | 上一曲 | `previous track` | `previous` |
| `media.stop` | 停止 | `stop` | `stop` |

执行：`tell application "<app or settings.media.apps[0]>" to <verb>`，沿用现有 `_run_osascript` 错误传递。

### 3.2 音量类（schema 空 `{}`，不继承 `app`）

| Action | Title | AppleScript 脚本 |
|---|---|---|
| `media.volume_up` | 音量+ | 现值 `+10`，钳制 `≤100` |
| `media.volume_down` | 音量− | 现值 `−10`，钳制 `≥0` |
| `media.volume_mute` | 静音 | `set volume output muted true` |
| `media.volume_unmute` | 取消静音 | `set volume output muted false` |
| `media.volume_mute_toggle` | 静音切换 | `set volume output muted (not (output muted of (get volume settings)))` |

注：新增 `volume_mute` / `volume_unmute` 是**明确置态**；`volume_mute_toggle` 承接旧 `volume.mute` 的翻转语义。

## 4. 迁移映射表（冻结产物 B）

`KeymapConfig` 加载期（`model_validate` 的 `mode="before"`）对每条 trigger 步骤规范化：

| 旧 `action` + `cmd` | 新 Action | 参数处理 |
|---|---|---|
| `media.control` cmd=`play` | `media.play` | `app` 保留 |
| cmd=`pause` | `media.pause` | `app` 保留 |
| cmd=`play_pause` | `media.play_pause` | `app` 保留 |
| cmd=`next` | `media.next` | `app` 保留 |
| cmd=`previous` | `media.previous` | `app` 保留 |
| cmd=`stop` | `media.stop` | `app` 保留 |
| cmd=`volume.up` | `media.volume_up` | 丢弃 `app`，丢弃 `cmd` |
| cmd=`volume.down` | `media.volume_down` | 同上 |
| cmd=`volume.mute` | `media.volume_mute_toggle` | 同上 |

规则：
- 规范化仅在识别到旧步骤时改变数据结构；`version` 字段不动（保持 `version: 1` 兼容承诺）。
- 旧 `cmd` 不在映射表内（如 `volume.bogus`）：**raise ValueError → ValidationError**，维持配置严格性（不静默放行）。
- 规范化后走既有 `KeyAction` 枚举/整数 schema 校验对新动作生效。

## 5. 兼容机制决策（冻结产物 C）

- **不保留运行时 shim**：`media.control` 从注册表删除。理由：配置迁移由加载期规范化全覆盖，shim 会永久残留一份"播放+音量"混合的旧契约，违背本次拆分意图（删除测试通过）。
- 明确的 **API 破坏**（本项目为本地 v1 工具，接受）：`GET /api/v1/actions` 不再含 `media.control`；`POST /api/v1/actions/test` 用旧名 → 未知动作。在 HANDOVER / SPEC / ADR 中记录。
- **不改** `kb1hub/events/sources/keyboard.py` 的 `CONSUMER_MAP`：`0xE2:"volume.mute"` 等是 **Control id**（HID Consumer Usage），不是 Action，领域不同（GLOSSARY「Consumer Key」），保持不动。
- 迁移日志：规范化命中时 `logging.info("keymap 迁移: %s → %s", old, new)`。

## 6. 实施阶段与验收门禁

> 每阶段完成即跑该阶段门禁；G1–G5 由我执行判定，G6 由用户真机判定。全部绿才进入下一阶段。

### Phase 0 — 契约冻结（无代码）

产物：本计划 3/4/5 节被用户确认；定稿 Action 名单、映射表、兼容机制。

- **Gate 0**：用户在本计划文档上确认（含 3.1/3.2 命名与第 5 节"API 破坏"决策）。

### Phase 1 — 后端动作拆分（`kb1hub/actions/builtin.py`）

实现 11 个新动作 + 共享 volume 脚本 helper；删除 `MediaControlAction`。

- **Gate 1**（本次新增的逐动作断言）：`source .venv/bin/activate && python -m pytest tests/test_engine.py -k Media -q`
  - 逐动作 mock `subprocess.run` 断言**精确脚本内容**：up 含 `+ 10` 与钳制、down 含 `− 10`、mute=`output muted true`、unmute=`output muted false`、toggle 含 `not (output muted ...)`；
  - 播放动作无 `app` 时目标回退 `settings.media.apps[0]`、有 `app` 时用显式 app；osascript 失败 → `ok=False` 且错误透传。

### Phase 2 — 配置兼容迁移（`kb1hub/config.py`）

`KeymapConfig` 增加 `mode="before"` 规范化器。

- **Gate 2**（`tests/test_config.py` 新增迁移用例）：老格式步骤加载后 action 名被改写、播放残留 `app` / 音量丢弃 `app` 与 `cmd`、未知旧 `cmd` 抛 `ValidationError`、迁移命中打日志。

### Phase 3 — API 回归 + 后端全量

更新 `tests/test_api.py` 对应用例。

- **Gate 3**：`python -m pytest -q` 全绿。
  - `/api/v1/actions` 含 11 个新动作、不含 `media.control`；音量动作 schema 为空 `{}`、播放动作仅 `app`；
  - `/api/v1/actions/test` 用新动作名逐个可试跑；
  - `PUT /api/v1/config/keymap` 老格式 `media.control` 载荷仍 200（被规范化）；坏旧 `cmd` → 400。

### Phase 4 — 前端 + 默认配置

更新 `config/keymap.yaml`（K01/K02/K03/knob.* 全部换新动作名）、`web/src/__tests__/validation.test.ts` 与 `web/src/__tests__/App.test.tsx` 的 mocks/断言。前端类型/渲染为 schema 驱动，**无需改 `types/api.ts` / `validation.ts` / `ActionEditor.tsx`**。

- **Gate 4**：`cd web && npm test` 全绿且 `npm run typecheck` 通过。
  - 动作下拉不再出现 `media.control`，能选中「音量+ (media.volume_up)」；
  - 选中音量类动作后**不渲染任何参数表单**；试跑 POST 载荷为 `{action:"media.volume_up", params:{}}`。

### Phase 5 — 文档同步

更新 `docs/specs/0001-…`（用户故事 6、决策、测试决策）、新增/追加 ADR 0005（或 0004 追加"拆分"决策与 API 破坏说明）、`GLOSSARY.md`（Action 词条/示例）、`HANDOVER.md`（动作计数与架构提及）、本计划的 `status: approved`。

- **Gate 5**：`rg -n "media.control" -g '!*.lock' -g '!node_modules'` 仅残留于：本计划文档、SPEC/ADR 的"旧格式/迁移"叙述、HANDOVER 迁移说明。`rg "volume\.mute|volume\.up|volume\.down"` 仅残留于 `kb1hub/events/sources/keyboard.py`（Control 领域）与迁移表/文档。

### Phase 6 — 真机冒烟（用户执行）

- 绑定 `media.volume_mute_toggle` 到 `knob.press`、`media.volume_mute`/`media.volume_unmute` 到两键：验证静音三命令行为正确、toggle 翻转；
- `media.volume_up/down` 绑旋钮验证音量步进与 0/100 钳制；
- 播放类动作对默认播放器生效，`app` 指定 Music/Safari 等各自生效。
- **Gate 6**：用户在真机上确认清单项全过。

## 7. 最终合并门禁（汇总）

- [x] Gate 0：契约确认
- [x] Gate 1：后端动作单测（脚本内容断言）
- [x] Gate 2：配置迁移单测
- [x] Gate 3：`pytest -q` 全绿（除外既有真机环境依赖项 `test_start_stop_mock`）
- [x] Gate 4：`npm test` + `typecheck` 全绿
- [x] Gate 5：旧格式无功能代码残留
- [x] Gate 6：真机冒烟确认（静音三态 / 音量±钳制 / 播放动作与 app 指定 / UI 分组顺序，2026-12-16 用户实机验证）

## 8. 改动文件清单

| 文件 | 改动 |
|---|---|
| `kb1hub/actions/builtin.py` | 删除 `MediaControlAction`；新增 11 个动作 + volume 脚本 helper |
| `kb1hub/config.py` | `KeymapConfig` 加载期规范化器 + 迁移日志 |
| `tests/test_engine.py` | `TestMediaControlVolume` → `TestMediaActions`（逐动作脚本断言） |
| `tests/test_config.py` | 迁移用例 + 原音量校验用例改新动作 |
| `tests/test_api.py` | actions 列表／test／PUT keymap 用例更新 |
| `config/keymap.yaml` | 全部 `media.control` 步骤换新动作 |
| `web/src/__tests__/validation.test.ts` | `SCHEMAS` mock 移除 `media.control`、更新用例 |
| `web/src/__tests__/App.test.tsx` | `ACTIONS_MOCK` 移除 `media.control`、重写音量选择/试跑用例、分组断言 |
| `web/src/types/api.ts` | `ActionSchema` 增加分组排序字段 `group`/`order` |
| `web/src/components/ui/select.tsx` | 导出 `SelectLabel` (基于 Radix) |
| `web/src/components/keymap/ActionEditor.tsx` | 动作下拉按 `group` 分组渲染组标签 |
| `kb1hub/actions/*.py` (base/registry/builtin) | Action 增加 `group`/`order` 元数据, 注册表按 组→order→name 排序返回 |
| `docs/specs/0001-*`、`docs/adr/0004-*`(`+` `docs/adr/0005`)、`GLOSSARY.md`、`HANDOVER.md` | 同步措辞与记录 API 破坏 |
| `docs/plans/0001-media-actions-split.md` | `status: approved` |

不改：`validation.ts`、`kb1hub/events/sources/keyboard.py`（Control 领域）。

## 9. 风险与回滚

- **风险**：老 YAML 中夹带未知 `cmd` 会在升级后抛 `ValidationError` 拒绝加载 —— 这是刻意收紧（原先 `KeyAction` 对未知 action 静默放行的路径已被 enum 校验覆盖）；迁移日志会在启动时打印命中的转换，便于排查。
- **回滚**：改动集中在动作层与加载层，`git revert` 即可完全还原；由于不写运行时 shim，无新旧动作并存造成的双路径状态。
