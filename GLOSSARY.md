# kb1hub Domain Glossary

Host-side controller domain for the FiiO KB1 / SayoDevice macro keypad, covering hardware input mapping, layer resolution, host actions, and status lighting.

## Language

### Layers & Profiles

**Layer**:
One of the five host-managed keymap layers (`Fn0` through `Fn4`) governing active **Key Binding** resolution and **LED Rule** matching. The active **Layer** is controlled on the host (via WebUI or an **Action**), preserved across device reconnects, and synced from the KB1 only when the device's physical layer selector genuinely changes.
_Avoid_: Page, bank, mode

**Default Profile**:
The standalone fallback profile (`default` / 全局默认) used when the active **Layer** does not define a **Key Binding** for a given **Control**. It is separate from `Fn0`.
_Avoid_: Base layer, Fn0 alias

### Inputs & Triggers

**Control**:
Any addressable input element on the KB1 managed by the host, encompassing a **Physical Key**, a **Knob Input**, a **Chord Control**, or a **Consumer Key**.
_Avoid_: Button, widget, key (when referring to knob rotations)

**Physical Key**:
One of the three mechanical switches on the KB1 (`K01`, `K02`, `K03`), supporting host-side gesture detection.
_Avoid_: Macro button, switch

**Knob Input**:
One of the five logical inputs produced by the KB1 rotary encoder: 左旋 (`knob.ccw`), 右旋 (`knob.cw`), 按压 (`knob.press`), 按压+左旋 (`knob.press_ccw`), and 按压+右旋 (`knob.press_cw`).
_Avoid_: Dial action, wheel event

**Chord Control**:
A composite input produced by holding a **Physical Key** (`K01`, `K02`, or `K03`) while rotating the KB1 rotary encoder (`K01+knob.cw`, `K01+knob.ccw`, `K02+knob.cw`, `K02+knob.ccw`, `K03+knob.cw`, `K03+knob.ccw`). When bound, it suppresses the held key's standalone **Trigger**s and normal rotary events.
_Avoid_: Layer chord, macro combo, modifier mode

**Consumer Key**:
One of the standard USB HID consumer media controls exposed by the KB1 (`media.prev`, `media.play_pause`, `media.next`, `media.stop`), normally handled directly by macOS unless bound to a host **Action**.
_Avoid_: System key, media key

**Trigger**:
The host-side press gesture that activates a list of **Action Steps** on a **Control**: 短按 (`on_press`), 长按 (`on_long_press`), or 双击 (`on_double_press`).
_Avoid_: Event type, hook

### Actions & Lighting

**Key Binding**:
The complete set of **Trigger**-to-**Action Step** lists assigned to a single **Control** within a **Layer** or the **Default Profile**. Override resolution applies at the **Key Binding** granularity: defining any **Trigger** on a **Layer** replaces the entire **Default Profile** binding for that **Control**.
_Avoid_: Shortcut, macro

**Action**:
A named, parameter-schema-defined host capability registered in the controller (such as keyboard shortcuts, mouse input, URLs, text insertion, cycling **Layer**s, delays, app launch, commands, per-operation media control, LED feedback, or platform-scoped OS controls like macOS brightness and dictation). Media and platform-scoped system controls follow one **Action** per operation (`media.next`, `macos.dictation`, …), and an **Action** may declare a restricted target platform so it is only selectable and executable on matching hosts.
_Avoid_: Plugin, handler, key mode

**Action Step**:
A single configured invocation of an **Action** with concrete parameter values inside a **Trigger**'s ordered execution list.
_Avoid_: Command item, task

**LED Rule**:
A declarative condition-to-color mapping matching runtime media playback state and optional active **Layer** to drive the KB1 status backlight.
_Avoid_: Theme, light preset

**Layer Gauge**:
A temporary per-LED visual overlay across the KB1's four physical LEDs from left to right (`K01`, `K02`, `K03`, knob) that lights 0 through 4 LEDs to indicate `Fn0` through `Fn4` before restoring the active **LED Rule** color.
_Avoid_: Layer color, progress bar

**Dictation Lighting**:
A macOS-only lighting configuration that drives the KB1 status backlight while host voice dictation is active and optionally flashes a completion cue before restoring the underlying **LED Rule** or idle color. It takes priority over steady **LED Rule** colors while yielding to transient **Layer Gauge** and flash overlays.
_Avoid_: Mic theme, voice LED rule
