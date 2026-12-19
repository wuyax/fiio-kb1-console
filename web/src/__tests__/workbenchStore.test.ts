import { beforeEach, describe, expect, it } from "vitest";
import { useWorkbenchStore } from "@/store/workbenchStore";
import type { ActionSchema, KeymapConfig } from "@/types/api";

const SAMPLE_KEYMAP: KeymapConfig = {
  version: 1,
  profiles: {
    default: {
      keys: {
        K01: {
          on_press: [{ action: "launch_app", params: { app: "Music" } }],
        },
      },
    },
    fn0: {
      keys: {},
    },
  },
  led: [{ when: { media: "playing" }, color: "#00FF00" }],
};

const SAMPLE_ACTION: ActionSchema = {
  name: "launch_app",
  title: "打开应用",
  description: "启动应用",
  params: {
    app: { type: "string", title: "应用名" },
  },
};

describe("workbenchStore", () => {
  beforeEach(() => {
    useWorkbenchStore.setState({
      activeTab: "keymap",
      keymapDraft: null,
      savedKeymapJson: "",
      dirty: false,
      selectedProfile: "fn0",
      selectedControlId: "K01",
      selectedTrigger: "on_press",
      livePressedControls: {},
    });
  });

  it("tracks dirty state across add, reorder, restore, and discard", () => {
    const store = useWorkbenchStore.getState();
    store.hydrateKeymap(SAMPLE_KEYMAP, "fn0");
    expect(useWorkbenchStore.getState().dirty).toBe(false);

    store.addActionStep(SAMPLE_ACTION);
    store.addActionStep({
      name: "flash_led",
      title: "闪灯",
      description: "闪灯",
      params: { color: { type: "color", default: "#00BFFF" } },
    });

    let state = useWorkbenchStore.getState();
    expect(state.dirty).toBe(true);
    expect(state.keymapDraft?.profiles.fn0.keys.K01.on_press?.length).toBe(2);

    store.moveActionStep(0, 1);
    state = useWorkbenchStore.getState();
    expect(state.keymapDraft?.profiles.fn0.keys.K01.on_press?.[0].action).toBe(
      "flash_led"
    );

    store.restoreInheritedControl("fn0", "K01");
    state = useWorkbenchStore.getState();
    expect(state.keymapDraft?.profiles.fn0.keys.K01).toBeUndefined();
    expect(state.dirty).toBe(false);

    store.addActionStep(SAMPLE_ACTION);
    expect(useWorkbenchStore.getState().dirty).toBe(true);
    store.discardDraft();
    expect(useWorkbenchStore.getState().dirty).toBe(false);
  });

  it("clears stale impulse key activity for chord controls while keeping held physical keys", () => {
    const store = useWorkbenchStore.getState();
    const t0 = 1000;
    store.setKeyActivity("K01", true, t0);
    store.setKeyActivity("K01+knob.cw", true, t0);
    store.setKeyActivity("K02+knob.ccw", true, t0);
    store.setKeyActivity("K03+knob.cw", true, t0);

    store.clearStaleKeyActivity(t0 + 400, 350);
    const pressed = useWorkbenchStore.getState().livePressedControls;
    expect(pressed["K01"]).toBe(t0);
    expect(pressed["K01+knob.cw"]).toBeUndefined();
    expect(pressed["K02+knob.ccw"]).toBeUndefined();
    expect(pressed["K03+knob.cw"]).toBeUndefined();
  });

  it("updates dictation_led with default hydration when omitted and tracks dirty/discard", () => {
    const store = useWorkbenchStore.getState();
    store.hydrateKeymap(SAMPLE_KEYMAP, "fn0");
    expect(useWorkbenchStore.getState().keymapDraft?.dictation_led).toBeUndefined();
    expect(useWorkbenchStore.getState().dirty).toBe(false);

    store.updateDictationLed((cur) => ({
      ...cur,
      enabled: true,
      active_color: "#FF453A",
    }));

    const next = useWorkbenchStore.getState();
    expect(next.dirty).toBe(true);
    expect(next.keymapDraft?.dictation_led).toEqual({
      enabled: true,
      active_color: "#FF453A",
      end_flash_enabled: false,
      end_flash_color: "#34C759",
      end_flash_ms: 400,
    });

    store.discardDraft();
    const discarded = useWorkbenchStore.getState();
    expect(discarded.dirty).toBe(false);
    expect(discarded.keymapDraft?.dictation_led).toBeUndefined();
  });
});
