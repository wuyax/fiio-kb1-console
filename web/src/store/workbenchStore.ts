import { create } from "zustand";
import { DEFAULT_DICTATION_LED } from "@/lib/validation";
import type {
  ActionSchema,
  ActionStep,
  DictationLedConfig,
  KeyBinding,
  KeymapConfig,
  LedRule,
  ProfileId,
  TriggerId,
} from "@/types/api";

export type WorkbenchTab = "keymap" | "led" | "settings";

export const TRIGGER_SPECS: Array<{
  id: TriggerId;
  label: string;
  badge: string;
}> = [
  { id: "on_press", label: "短按", badge: "短" },
  { id: "on_long_press", label: "长按", badge: "长" },
  { id: "on_double_press", label: "双击", badge: "双" },
];

export const LAYER_LABELS: Record<string, string> = {
  fn0: "Fn0",
  fn1: "Fn1",
  fn2: "Fn2",
  fn3: "Fn3",
  fn4: "Fn4",
  default: "全局默认",
};

function cloneKeymap(km: KeymapConfig): KeymapConfig {
  return JSON.parse(JSON.stringify(km)) as KeymapConfig;
}

export function hasAnyBinding(binding?: KeyBinding | null): boolean {
  if (!binding) return false;
  return TRIGGER_SPECS.some((t) => (binding[t.id] || []).length > 0);
}

export function defaultParamsForSchema(schema?: ActionSchema): Record<string, string | number> {
  const params: Record<string, string | number> = {};
  if (!schema?.params) return params;
  for (const [pname, pspec] of Object.entries(schema.params)) {
    if (pspec.default !== undefined) params[pname] = pspec.default;
    else if (pspec.enum?.length) params[pname] = pspec.enum[0];
  }
  return params;
}

function cleanupControlIfEmpty(km: KeymapConfig, profileId: ProfileId, controlId: string) {
  const prof = km.profiles?.[profileId];
  if (!prof?.keys?.[controlId]) return;
  if (!hasAnyBinding(prof.keys[controlId])) {
    delete prof.keys[controlId];
  }
}

export interface WorkbenchState {
  activeTab: WorkbenchTab;
  keymapDraft: KeymapConfig | null;
  savedKeymapJson: string;
  dirty: boolean;
  selectedProfile: ProfileId;
  selectedControlId: string;
  selectedTrigger: TriggerId;
  livePressedControls: Record<string, number>;

  setActiveTab: (tab: WorkbenchTab) => void;
  setSelectedProfile: (profile: ProfileId) => void;
  setSelectedControlId: (controlId: string) => void;
  setSelectedTrigger: (trigger: TriggerId) => void;

  hydrateKeymap: (km: KeymapConfig, initialLayer?: ProfileId) => void;
  markSaved: () => void;
  discardDraft: () => void;

  addActionStep: (defaultAction?: ActionSchema) => void;
  updateActionStep: (
    index: number,
    updater: (step: ActionStep) => ActionStep
  ) => void;
  removeActionStep: (index: number) => void;
  moveActionStep: (index: number, delta: -1 | 1) => void;
  restoreInheritedControl: (profileId?: ProfileId, controlId?: string) => void;

  addLedRule: () => void;
  updateLedRule: (index: number, updater: (rule: LedRule) => LedRule) => void;
  removeLedRule: (index: number) => void;
  updateDictationLed: (
    updater: (cur: DictationLedConfig) => DictationLedConfig
  ) => void;

  setKeyActivity: (key: string, down: boolean, ts?: number) => void;
  clearStaleKeyActivity: (nowMs: number, ttlMs?: number) => void;
}

export const useWorkbenchStore = create<WorkbenchState>((set, get) => ({
  activeTab: "keymap",
  keymapDraft: null,
  savedKeymapJson: "",
  dirty: false,
  selectedProfile: "fn0",
  selectedControlId: "K01",
  selectedTrigger: "on_press",
  livePressedControls: {},

  setActiveTab: (tab) => set({ activeTab: tab }),
  setSelectedProfile: (profile) => set({ selectedProfile: profile }),
  setSelectedControlId: (controlId) => set({ selectedControlId: controlId }),
  setSelectedTrigger: (trigger) => set({ selectedTrigger: trigger }),

  hydrateKeymap: (km, initialLayer) => {
    const serialized = JSON.stringify(km);
    const current = get();
    // Do not overwrite user's unsaved edits if background query refreshes
    if (current.dirty && current.keymapDraft) {
      set({ savedKeymapJson: serialized });
      return;
    }
    set({
      keymapDraft: cloneKeymap(km),
      savedKeymapJson: serialized,
      dirty: false,
      ...(initialLayer && !current.keymapDraft ? { selectedProfile: initialLayer } : {}),
    });
  },

  markSaved: () => {
    const draft = get().keymapDraft;
    if (!draft) return;
    set({
      savedKeymapJson: JSON.stringify(draft),
      dirty: false,
    });
  },

  discardDraft: () => {
    const raw = get().savedKeymapJson;
    if (!raw) return;
    set({
      keymapDraft: JSON.parse(raw) as KeymapConfig,
      dirty: false,
    });
  },

  addActionStep: (defaultAction) => {
    const { keymapDraft, selectedProfile, selectedControlId, selectedTrigger, savedKeymapJson } =
      get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    next.profiles ||= {};
    next.profiles[selectedProfile] ||= { keys: {} };
    next.profiles[selectedProfile].keys ||= {};
    next.profiles[selectedProfile].keys[selectedControlId] ||= {
      on_press: [],
      on_long_press: [],
      on_double_press: [],
    };
    const list = (next.profiles[selectedProfile].keys[selectedControlId][selectedTrigger] ||= []);
    list.push({
      action: defaultAction ? defaultAction.name : "launch_app",
      params: defaultParamsForSchema(defaultAction),
    });
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  updateActionStep: (index, updater) => {
    const { keymapDraft, selectedProfile, selectedControlId, selectedTrigger, savedKeymapJson } =
      get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    const list = next.profiles?.[selectedProfile]?.keys?.[selectedControlId]?.[selectedTrigger];
    if (!list || !list[index]) return;
    list[index] = updater(list[index]);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  removeActionStep: (index) => {
    const { keymapDraft, selectedProfile, selectedControlId, selectedTrigger, savedKeymapJson } =
      get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    const list = next.profiles?.[selectedProfile]?.keys?.[selectedControlId]?.[selectedTrigger];
    if (!list) return;
    list.splice(index, 1);
    cleanupControlIfEmpty(next, selectedProfile, selectedControlId);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  moveActionStep: (index, delta) => {
    const { keymapDraft, selectedProfile, selectedControlId, selectedTrigger, savedKeymapJson } =
      get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    const list = next.profiles?.[selectedProfile]?.keys?.[selectedControlId]?.[selectedTrigger];
    if (!list) return;
    const targetIdx = index + delta;
    if (targetIdx < 0 || targetIdx >= list.length) return;
    const [item] = list.splice(index, 1);
    list.splice(targetIdx, 0, item);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  restoreInheritedControl: (profileId, controlId) => {
    const { keymapDraft, selectedProfile, selectedControlId, savedKeymapJson } = get();
    if (!keymapDraft) return;
    const profId = profileId || selectedProfile;
    const ctrlId = controlId || selectedControlId;
    if (profId === "default") return;
    const next = cloneKeymap(keymapDraft);
    if (next.profiles?.[profId]?.keys?.[ctrlId]) {
      delete next.profiles[profId].keys[ctrlId];
    }
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  addLedRule: () => {
    const { keymapDraft, selectedProfile, savedKeymapJson } = get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    next.led ||= [];
    next.led.push({
      when: {
        media: "playing",
        ...(selectedProfile !== "default" ? { layer: selectedProfile } : {}),
      },
      color: "#00FF00",
    });
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  updateLedRule: (index, updater) => {
    const { keymapDraft, savedKeymapJson } = get();
    if (!keymapDraft?.led?.[index]) return;
    const next = cloneKeymap(keymapDraft);
    next.led[index] = updater(next.led[index]);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  removeLedRule: (index) => {
    const { keymapDraft, savedKeymapJson } = get();
    if (!keymapDraft?.led) return;
    const next = cloneKeymap(keymapDraft);
    next.led.splice(index, 1);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  updateDictationLed: (updater) => {
    const { keymapDraft, savedKeymapJson } = get();
    if (!keymapDraft) return;
    const next = cloneKeymap(keymapDraft);
    const current: DictationLedConfig = {
      ...DEFAULT_DICTATION_LED,
      ...(next.dictation_led || {}),
    };
    next.dictation_led = updater(current);
    set({
      keymapDraft: next,
      dirty: JSON.stringify(next) !== savedKeymapJson,
    });
  },

  setKeyActivity: (key, down, ts = Date.now()) => {
    set((state) => {
      const next = { ...state.livePressedControls };
      if (down) {
        next[key] = ts;
      } else {
        delete next[key];
      }
      return { livePressedControls: next };
    });
  },

  clearStaleKeyActivity: (nowMs, ttlMs = 350) => {
    set((state) => {
      const impulseKeys = new Set([
        "knob.cw",
        "knob.ccw",
        "knob.press_cw",
        "knob.press_ccw",
        "K01+knob.ccw",
        "K01+knob.cw",
        "K02+knob.ccw",
        "K02+knob.cw",
        "K03+knob.ccw",
        "K03+knob.cw",
      ]);
      let changed = false;
      const next = { ...state.livePressedControls };
      for (const [k, at] of Object.entries(next)) {
        if ((impulseKeys.has(k) || k.startsWith("media.")) && nowMs - at >= ttlMs) {
          delete next[k];
          changed = true;
        }
      }
      return changed ? { livePressedControls: next } : state;
    });
  },
}));
