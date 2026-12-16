# Separate Default Profile and Hardware Layers with Control-Level Override

We kept `default` as a standalone fallback profile separate from the five hardware layers (`Fn0`–`Fn4`), with override resolution occurring at the whole-`Control` (`KeyBinding`) level rather than merging `Fn0` with `default` or merging individual `Trigger` lists across layers. This preserves full backwards compatibility with `config/keymap.yaml` and prevents `Fn0`-specific bindings from unexpectedly leaking into `Fn1`–`Fn4`.

## Considered Options

- **Alias `default` to `Fn0`**: Matches a mental model where layer 0 is the base layer, but would cause bindings meant only for `Fn0` to fire on `Fn1`–`Fn4` and break existing `keymap.yaml` files that distinguish `default` and `fn0`.
- **Per-Trigger merging across layers**: Allows overriding only `on_long_press` on `Fn1` while inheriting `on_press` from `default`, but makes effective bindings harder to reason about and complicates clearing a control on a specific layer.

## Consequences

- The WebUI visually separates `Fn0`–`Fn4` (`LayerBar`) from `全局默认` (`default`) and shows an explicit override indicator with a one-click "恢复继承默认" action when a hardware layer shadows the default binding.
