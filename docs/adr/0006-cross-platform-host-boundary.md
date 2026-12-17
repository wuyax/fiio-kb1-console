# Cross-Platform Host Boundary, OS Skeletons, and Logical `mod` Hotkey Semantics

We split the monolithic `kb1hub/host_system.py` into a dedicated `kb1hub/platform/` package, move every remaining OS-coupled action and state probe behind the `HostSystem` boundary, introduce logical `mod` hotkey modifiers, and add reserved `Windows`/`Linux` adapter skeletons while keeping `macOS` as the verified runtime implementation.

## Decision

1. **Split `kb1hub/platform/` with a compatibility shim.**
   - `kb1hub/platform/validators.py` holds pure platform-independent validators (`normalize_hotkey`, `resolve_hotkey_for_platform`, URL/mouse/volume/media validators) and decouples `_CANONICAL_KEYS` from macOS virtual keycodes (`_MAC_KEYCODES`).
   - `kb1hub/platform/base.py` defines `PlatformInfo`, `PermissionStatus`, `hid_permission_hint()`, the `HostSystem` protocol, and `FakeHostSystem`.
   - `kb1hub/platform/darwin.py` implements `MacHostSystem`; `windows.py` (`WinHostSystem`), `linux.py` (`LinuxHostSystem`), and `unsupported.py` (`UnsupportedHostSystem`) provide protocol-compliant skeletons with safe `get_media_state()` fallbacks and explicit `NotImplementedError` stubs for Phase 2/3.
   - `kb1hub/platform/__init__.py` exposes `create_host_system()` (used by `Engine` instead of hardcoding `MacHostSystem()`).
   - `kb1hub/host_system.py` remains as a thin re-export module so existing imports stay intact.
2. **Complete `HostSystem` encapsulation of OS side effects.**
   - `launch_app`, `control_media`, `get_media_state`, `platform_info`, and `input_permission_status` are part of `HostSystem`. `kb1hub/actions/builtin.py` and `kb1hub/events/sources/media.py` no longer invoke `osascript` or `open -a` directly, and `RunScriptAction` sets `shlex.split(..., posix=(os.name != "nt"))`.
   - `LedPayloadProfile.load()` and `cmd_selftest` resolve paths via `KB1HUB_CONFIG` and package-relative roots so daemon startup is independent of CWD.
3. **Logical `mod` modifier for cross-platform hotkeys.**
   - `normalize_hotkey` preserves `"mod"` (aliases: `primary`, `accel`, `cmdorctrl`) in canonical config storage (`"mod+c"`).
   - At dispatch time, `resolve_hotkey_for_platform()` maps `"mod"` to `"cmd"` on `darwin` and `"ctrl"` on `win32`/`linux`, deduplicating overlapping modifiers. `TypeTextAction` paste mode now dispatches `"mod+v"`.
4. **Runtime `host` snapshot & synchronized WebUI.**
   - `Engine.snapshot()` exposes `host` (`platform`, `display_name`, `input_permission_required`, `input_permission_granted`, `input_permission_hint`, `hid_permission_hint`) alongside legacy `accessibility_trusted`.
   - The WebUI (`ActionEditor`, `Kb1Deck`, `SettingsDiagnosticsPanel`, `lib/hotkey.ts`) renders platform-aware permission diagnostics, HID hints, and live hotkey platform mapping previews.

## Considered Options

- **Keep adding `if sys.platform == ...` branches in `builtin.py` and `media.py`**: fast for a single feature, but scatters OS conditionals across action classes and breaks deep-module isolation.
- **Keep `cmd` as an implicit alias without `mod`**: would let `"cmd+v"` silently become `Win+V` on Windows instead of `Ctrl+V`. Introducing an explicit `mod` token preserves unambiguous explicit `cmd`/`win`/`ctrl` bindings while enabling portable configs.

## Consequences

- macOS behavior, native volume OSD, and existing `keymap.yaml` / `host_system` / `accessibility_trusted` API contracts remain 100% backward-compatible.
- Phase 2 (Windows) and Phase 3 (Linux) can be implemented independently inside `kb1hub/platform/windows.py` and `kb1hub/platform/linux.py` without modifying `Engine`, `builtin.py`, `ApiServer`, or the WebUI.
