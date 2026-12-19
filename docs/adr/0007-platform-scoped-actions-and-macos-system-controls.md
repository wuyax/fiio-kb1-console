# Platform-Scoped Actions, macOS System Controls, and Dictation Lighting

We introduce platform-scoped **Action** metadata so host-exclusive capabilities (`macos.*`) can be hidden from non-matching OS pickers while keeping cross-platform `keymap.yaml` files permissive, add six macOS top-row system **Action**s behind `HostSystem`, and model macOS voice-input status feedback as a dedicated **Dictation Lighting** (`dictation_led`) configuration backed by hybrid CoreAudio tracking.

## Decision

1. **Platform-scoped **Action** metadata & permissive cross-platform degradation.**
   - Registered **Action**s declare optional `platforms` metadata (e.g. `("darwin",)` for `macos.*`; omitted/empty means cross-platform). `GET /api/v1/actions` still returns the full catalog with `platforms` and a host-evaluated `supported: bool` flag.
   - On non-macOS hosts, the WebUI hides unsupported **Action**s in add/switch pickers so Windows/Linux users are not offered unusable options.
   - Existing `keymap.yaml` configs containing unsupported **Action Step**s still load and save without error; the WebUI renders their friendly title with a macOS-only indicator, and runtime dispatch or `POST /api/v1/actions/test` fails explicitly (`ActionResult(ok=False)`).
2. **Six per-operation `macos.*` **Action**s under the `"macOS 系统"` group.**
   - Routed behind `HostSystem` (per ADR 0006) with one **Action** per operation (per ADR 0005):
     - `macos.brightness_down` and `macos.brightness_up` (zero params): target the native macOS brightness channel only (built-in/Apple displays, plus third-party displays intercepted by tools such as MonitorControl/BetterDisplay); `kb1hub` does not implement DDC/CI directly.
     - `macos.mission_control` and `macos.spotlight` (zero params): trigger native Mission Control and Spotlight.
     - `macos.dictation` (zero params): single-trigger toggle reusing existing `on_press` / `on_long_press` / `on_double_press` **Trigger**s (no press-and-hold hardware release model). Reads `~/Library/Preferences/com.apple.symbolichotkeys.plist` entry `164` and falls back to double-tapping `Fn` (virtual keycode `63`) via `CGEvent`, returning actionable setup guidance when Dictation or Accessibility is unavailable.
     - `macos.do_not_disturb` (optional `shortcut_name` param, default `"Toggle Do Not Disturb"`): checks `symbolichotkeys` entry `175` first, falls back to macOS Shortcuts (`shortcuts run`), and returns one-step setup guidance when neither is configured.
3. **Dedicated macOS-only **Dictation Lighting** (`dictation_led`) and hybrid CoreAudio tracking.**
   - Stored as an optional `dictation_led` block in `keymap.yaml` (active-state enable + color, plus optional completion flash enable + color + duration); hidden in the WebUI and ignored at runtime on non-macOS hosts.
   - Lighting precedence is: `flash_led` / **Layer Gauge** > **Dictation Lighting** active color > **LED Rule** > `idle_color`.
   - Because macOS exposes no public notification for native dictation state, `Engine` uses hybrid tracking: invoking `macos.dictation` activates **Dictation Lighting** immediately, verifies default microphone capture via CoreAudio `kAudioDevicePropertyDeviceIsRunningSomewhere` within a 2-second grace window (reverting if mic capture never starts), auto-restores (with optional completion flash) when the microphone releases, and falls back to re-toggle plus a 60-second safety timeout if the microphone was already active before triggering.

## Considered Options

- **Omitting unsupported **Action**s from `/api/v1/actions` or rejecting Mac-authored `keymap.yaml` on Windows/Linux**: would strip metadata needed to render friendly labels for existing steps or break shared configs moved across machines.
- **Flashing USB HID Consumer usages (`0x0C:0xCF`, `0x006F`, `0x0070`) to KB1 hardware or adding press-and-hold release triggers**: contradicts ADR 0004's host-side execution architecture, loses **Chord Control**/**Trigger** flexibility, and requires invasive firmware/state-machine changes for hold-to-talk when macOS dictation itself behaves as a toggle.
- **Extending `LED Rule.when` with a `dictation` field instead of `dictation_led`**: forces users to combine a "media: any" filter with dictation rules and cannot cleanly express a transient completion flash on exit, nor hide as a self-contained macOS block.
- **Pure software toggle or unconditional global mic-active lighting**: a software-only toggle drifts out of sync whenever dictation ends via Enter, silence timeout, or the built-in keyboard, while an unconditional global mic indicator lights up for video calls even when dictation was never triggered.
- **AppleScript Control Center UI scripting for Do Not Disturb or custom DDC/CI for external monitors**: UI scripting breaks across macOS locales and layout updates, and DDC/CI adds heavy I2C/display-driver complexity outside `kb1hub`'s scope.

## Consequences

- `keymap.yaml` stays `version: 1` with an optional `dictation_led` block, preserving full backward compatibility.
- `HostSystem` gains the macOS system-control and mic-activity methods: `MacHostSystem` implements them, while `WinHostSystem`, `LinuxHostSystem`, and `UnsupportedHostSystem` keep safe defaults / `NotImplementedError` stubs per ADR 0006.
- On non-macOS hosts, the WebUI hides the `"macOS 系统"` picker group and the **Dictation Lighting** section while keeping existing cross-platform bindings intact and visibly flagged.
