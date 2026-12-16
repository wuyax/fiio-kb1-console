# Host-Side Orthogonal Actions and Configurable Chord Controls Over Hardware Key Modes

When integrating selected capabilities from SayoDevice's 23 key modes into `kb1hub`, we execute them purely on the macOS host as orthogonal **Action**s plus six explicit configurable **Chord Control**s (`K01+knob.cw`, `K01+knob.ccw`, `K02+knob.cw`, `K02+knob.ccw`, `K03+knob.cw`, `K03+knob.ccw`) and a `layer.cycle` **Action** with **Layer Gauge** feedback, rather than flashing hardware `Cmd.KEY (0x10)` payloads or mirroring SayoDevice's mutually-exclusive Key Mode dropdown. This preserves free composition across **Trigger**s and multi-step **Action Step** lists, enables macOS-native Unicode pasting and browser-independent URL opening, unlocks general-purpose hold-key plus rotary workflows beyond layer switching, and avoids uncalibrated onboard Flash writes.

## Considered Options

- **Write hardware `Cmd.KEY (0x10)` to KB1 Flash (hardware-first or hybrid)**: Provides offline portability and can silence factory bindings, but requires calibrating `0x10` payloads on hardware and cannot execute host-native actions like IME-safe Unicode pasting, direct URL launching, or arbitrary multi-step host workflows.
- **Mirror SayoDevice's mutually-exclusive Key Mode dropdown**: Matches `app.sayodevice.com` UI conventions, but prevents combining gestures (`on_press`, `on_long_press`, `on_double_press`) with arbitrary actions and LED feedback on the same **Control**.
- **Hardcode a dedicated global `K01..K03 + knob` layer-switching mode (or wildcard `any_key+knob` control)**: Guarantees layer switching out of the box, but couples input recognition to layer semantics and prevents repurposing individual key-plus-rotary chords (such as zoom or horizontal scroll), or introduces wildcard override ambiguity.

## Consequences

- Synthesizing keyboard shortcuts, mouse clicks/scrolling, and pasted/typed text on macOS requires **Accessibility** TCC permission (detected at runtime via `AXIsProcessTrusted()` and surfaced in `/api/v1/state` and WebUI diagnostics).
- Because `kb1hub` opens HID interfaces non-exclusively on macOS, users must clear or avoid conflicting hardware onboard bindings on the KB1 to prevent double-triggering.
- Active **Layer** state is owned by the host and preserved across USB disconnects and sleep/wake unless the device's physical layer selector genuinely transitions.
- Any **Physical Key** participating in an effective **Chord Control** binding automatically defers its `on_press` **Trigger** until key release so rotating the knob while holding the key never triggers accidental clicks.
