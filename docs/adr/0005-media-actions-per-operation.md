# Split Media Control Into One Action Per Operation

We replace the single generic `media.control` **Action** (with a `cmd` enum mixing
playback verbs and system volume commands) with 11 per-operation **Action**s, and migrate
existing `version: 1` keymap configs at load time instead of keeping a runtime shim.

## Decision

1. **One **Action** per media operation.** Playback actions (`media.play`, `media.pause`,
   `media.play_pause`, `media.next`, `media.previous`, `media.stop`) expose only an
   optional `app` parameter (target app, defaulting to `settings.media.apps[0]`). Volume
   actions (`media.volume_up`, `media.volume_down`, `media.volume_mute`, `media.volume_unmute`,
   `media.volume_mute_toggle`) take no parameters and target the system output.
2. **Distinct mute semantics.** `media.volume_mute` sets muted, `media.volume_unmute`
   clears it, `media.volume_mute_toggle` flips it. The legacy `volume.mute` command mapped
   to `media.volume_mute_toggle`, preserving its historical toggle behaviour.
3. **Load-time migration, no runtime shim.** `KeymapConfig` normalizes old
   `media.control{cmd=…}` steps through a `mode="before"` validator; unknown legacy `cmd`
   values reject the config, and `version` stays `1`. `media.control` is removed from the
   action registry.
4. **Accepted API break.** `GET /api/v1/actions` no longer lists `media.control`, and
   `POST /api/v1/actions/test` with that name returns an unknown-action error. This is a
   local single-user v1 tool; documented in HANDOVER.

## Considered Options

- **Keep `media.control` with a `cmd` enum and just relabel/patch it**: preserves one
  action but keeps the shallow module (interface ≈ implementation) and the mixed playback
  + system-volume concerns; the `app` parameter silently ignored by volume commands stays.
- **Split actions but keep `media.control` as a runtime shim**: the split helps the UI/API,
  but a permanently registered hybrid legacy action contradicts the deep-module goal and
  re-introduces the mixed contract through a second path.
- **Split actions and migrate in the config loader (chosen)**: one source of truth for the
  public contract, `version: 1` YAML still loads untouched, and the deletion test passes —
  removing `media.control` removes a whole (misleading) vocabulary path.

## Consequences

- WebUI action dropdown now lists friendly per-operation entries such as「下一曲 (`media.next`)」
  and「音量+ (`media.volume_up`)」; volume actions render no parameter form.
- The registry exposes `group`/`order` metadata per action and returns the list sorted by
  (group priority, order, name) — media: play→pause→play_pause→previous→next→stop→volume… —
  so the WebUI picker renders grouped and sensibly ordered without hardcoding categories.
- Old keymaps load automatically; startup logs each migrated step via
  `keymap 迁移: media.control[cmd] → media.<…>`.
- `volume.mute` (HID consumer key `0xE2`) in `kb1hub/events/sources/keyboard.py` remains a
  **Control** id (Consumer Key), unaffected by this Action-level change.
- Configs crafted with an unknown legacy `cmd` now fail validation on load (intentional
  strictness); see plan `docs/plans/0001-media-actions-split.md` §9 for rollback.
