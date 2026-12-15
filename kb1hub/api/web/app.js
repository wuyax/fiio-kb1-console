(() => {
  "use strict";

  const LAYER_LABELS = {
    fn0: "Fn0",
    fn1: "Fn1",
    fn2: "Fn2",
    fn3: "Fn3",
    fn4: "Fn4",
    default: "默认回退",
  };

  const MEDIA_LABELS = {
    playing: "播放中",
    paused: "已暂停",
    stopped: "已停止",
  };

  const TRIGGER_SPECS = [
    { id: "on_press", label: "短按", badge: "短" },
    { id: "on_long_press", label: "长按", badge: "长" },
    { id: "on_double_press", label: "双击", badge: "双" },
  ];

  const SVG_NS = "http://www.w3.org/2000/svg";

  const state = {
    layout: null,
    actions: [],
    actionMap: new Map(),
    keymap: null,
    savedSnapshotJson: "",
    selectedLayer: "fn0",
    selectedKey: "K01",
    selectedTrigger: "on_press",
    hwFn: 0,
    dirty: false,
    editingForm: false,
  };

  const els = {
    pillDevice: document.getElementById("pill-device"),
    pillLayer: document.getElementById("pill-layer"),
    pillMedia: document.getElementById("pill-media"),
    liveLedDot: document.getElementById("live-led-dot"),
    liveMediaText: document.getElementById("live-media-text"),
    pillDirty: document.getElementById("pill-dirty"),
    layerTabs: document.getElementById("layer-tabs"),
    btnActivateLayer: document.getElementById("btn-activate-layer"),
    deckLayerNote: document.getElementById("deck-layer-note"),
    kb1KeysRow: document.getElementById("kb1-keys-row"),
    kb1KnobZone: document.getElementById("kb1-knob-zone"),
    consumerStrip: document.getElementById("consumer-strip"),
    selectedKeyNote: document.getElementById("selected-key-note"),
    triggerTabs: document.getElementById("trigger-tabs"),
    gestureHint: document.getElementById("gesture-hint"),
    actionList: document.getElementById("action-list"),
    keyEditorForm: document.getElementById("key-editor-form"),
    ledRulesList: document.getElementById("led-rules-list"),
    ledRulesForm: document.getElementById("led-rules-form"),
    recentActions: document.getElementById("recent-actions"),
    btnAddAction: document.getElementById("btn-add-action"),
    btnAddLedRule: document.getElementById("btn-add-led-rule"),
    btnSave: document.getElementById("btn-save"),
    btnDiscard: document.getElementById("btn-discard"),
    toastRegion: document.getElementById("toast-region"),
    srAnnouncer: document.getElementById("sr-announcer"),
  };

  // ── 可访问性校验同步 (validate-input-after-interaction) ──
  const ValidationSync = (() => {
    const dirtyState = new WeakMap();
    const supportsUserInvalid =
      typeof CSS !== "undefined" && CSS.supports("selector(:user-invalid)");
    const flagged = new WeakSet();

    const linkError = (el, shown) => {
      const errorId = el.dataset.error;
      if (!errorId) return;
      const ids = (el.getAttribute("aria-describedby") || "")
        .split(/\s+/)
        .filter((id) => id && id !== errorId);
      if (shown) ids.push(errorId);
      if (ids.length) el.setAttribute("aria-describedby", ids.join(" "));
      else el.removeAttribute("aria-describedby");
    };

    const syncField = (el) => {
      if (!el?.matches?.("input, select, textarea")) return;
      let invalid = false;
      if (supportsUserInvalid) {
        invalid = el.matches(":user-invalid");
      } else {
        const st = dirtyState.get(el);
        invalid = Boolean(st && st.hasBlurred && !el.validity.valid);
        el.classList.toggle("user-invalid-fallback", invalid);
      }
      if (invalid) {
        el.setAttribute("aria-invalid", "true");
        linkError(el, true);
        flagged.add(el);
      } else if (flagged.has(el) || el.getAttribute("aria-invalid") !== "true") {
        el.setAttribute("aria-invalid", "false");
        linkError(el, false);
        flagged.delete(el);
      }
    };

    const attach = (root) => {
      root.addEventListener(
        "blur",
        (e) => {
          const t = e.target;
          if (!t?.checkValidity) return;
          const st = dirtyState.get(t) || { hasInteracted: false, hasBlurred: false };
          st.hasBlurred = true;
          dirtyState.set(t, st);
          syncField(t);
        },
        true
      );
      root.addEventListener("input", (e) => {
        const t = e.target;
        if (!t?.checkValidity) return;
        const st = dirtyState.get(t) || { hasInteracted: false, hasBlurred: false };
        st.hasInteracted = true;
        dirtyState.set(t, st);
        if (t.hasAttribute("aria-invalid")) syncField(t);
      });
      root.addEventListener(
        "invalid",
        (e) => {
          const t = e.target;
          if (!t?.checkValidity) return;
          dirtyState.set(t, { hasInteracted: true, hasBlurred: true });
          syncField(t);
        },
        true
      );
    };

    return { attach, syncField };
  })();

  // ── Toast 通知 (persistent-toast-notifications: popover="manual") ──
  const supportsPopover = Object.hasOwn(HTMLElement.prototype, "popover");
  let toastSeq = 0;

  function announce(text) {
    if (typeof document.ariaNotify === "function") {
      document.ariaNotify(text);
      return;
    }
    els.srAnnouncer.textContent = "";
    setTimeout(() => {
      els.srAnnouncer.textContent = text;
    }, 50);
  }

  function showToast(message, tone = "info", durationMs = 4000) {
    const toast = document.createElement("div");
    const id = `toast-${++toastSeq}`;
    toast.id = id;
    toast.className = "toast";
    toast.dataset.tone = tone;
    if (supportsPopover) {
      toast.setAttribute("popover", "manual");
    }

    const msgSpan = document.createElement("span");
    msgSpan.textContent = message;

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn btn-ghost";
    closeBtn.textContent = "关闭";
    closeBtn.setAttribute("aria-label", "关闭通知");
    if (supportsPopover) {
      closeBtn.setAttribute("popovertarget", id);
      closeBtn.setAttribute("popovertargetaction", "hide");
    }

    toast.append(msgSpan, closeBtn);
    els.toastRegion.append(toast);

    let timer = null;
    const dismiss = () => {
      clearTimeout(timer);
      if (supportsPopover && toast.matches(":popover-open")) {
        toast.hidePopover();
      }
      toast.remove();
    };

    closeBtn.addEventListener("click", dismiss);

    const scheduleDismiss = () => {
      clearTimeout(timer);
      if (durationMs > 0) {
        timer = setTimeout(() => {
          if (toast.contains(document.activeElement)) return;
          dismiss();
        }, durationMs);
      }
    };

    toast.addEventListener("focusin", () => clearTimeout(timer));
    toast.addEventListener("focusout", scheduleDismiss);

    if (supportsPopover) {
      toast.showPopover();
    }
    announce(message);
    scheduleDismiss();
  }

  // ── API 请求 ──
  async function apiJson(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    });
    const text = await res.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { error: text };
    }
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function ensureProfile(layer) {
    if (!state.keymap.profiles) state.keymap.profiles = {};
    if (!state.keymap.profiles[layer]) {
      state.keymap.profiles[layer] = { keys: {} };
    }
    if (!state.keymap.profiles[layer].keys) {
      state.keymap.profiles[layer].keys = {};
    }
    return state.keymap.profiles[layer];
  }

  function markDirty() {
    const current = JSON.stringify(state.keymap);
    state.dirty = current !== state.savedSnapshotJson;
    els.pillDirty.textContent = state.dirty ? "有未保存修改" : "已同步";
    els.pillDirty.dataset.dirty = state.dirty ? "true" : "false";
  }

  function getKeyMeta(keyId) {
    const all = [
      ...(state.layout?.keys || []),
      ...(state.layout?.consumer_keys || []),
    ];
    return all.find((k) => k.id === keyId) || null;
  }

  function hasAnyBinding(binding) {
    if (!binding) return false;
    return TRIGGER_SPECS.some((t) => (binding[t.id] || []).length > 0);
  }

  function formatKeySummary(keyId) {
    const prof = state.keymap?.profiles?.[state.selectedLayer];
    const binding = prof?.keys?.[keyId];
    if (binding) {
      for (const spec of TRIGGER_SPECS) {
        const list = binding[spec.id] || [];
        if (list.length) {
          const first = state.actionMap.get(list[0].action);
          const title = first ? first.title : list[0].action;
          const total = TRIGGER_SPECS.reduce((acc, s) => acc + (binding[s.id]?.length || 0), 0);
          return total > 1 ? `${title} (+${total - 1})` : title;
        }
      }
    }
    if (state.selectedLayer !== "default") {
      const defBinding = state.keymap?.profiles?.default?.keys?.[keyId];
      if (hasAnyBinding(defBinding)) {
        return "继承默认";
      }
    }
    return "未绑定";
  }

  function keyLabel(keyId) {
    const found = getKeyMeta(keyId);
    return found ? `${found.label} (${keyId})` : keyId;
  }

  function createIconSvg(paths) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    for (const item of paths) {
      const el = document.createElementNS(SVG_NS, item.tag || "path");
      for (const [attr, val] of Object.entries(item)) {
        if (attr !== "tag") el.setAttribute(attr, String(val));
      }
      svg.append(el);
    }
    return svg;
  }

  const KNOB_ICONS = {
    "knob.ccw": () =>
      createIconSvg([
        { d: "M4 8v5h5" },
        { d: "M4.5 13A8 8 0 1 1 8 19" },
      ]),
    "knob.cw": () =>
      createIconSvg([
        { d: "M20 8v5h-5" },
        { d: "M19.5 13A8 8 0 1 0 16 19" },
      ]),
    "knob.press": () =>
      createIconSvg([
        { d: "M12 4v10" },
        { d: "M8.5 10.5 12 14l3.5-3.5" },
        { tag: "circle", cx: "12", cy: "18.5", r: "2" },
      ]),
    "knob.press_ccw": () =>
      createIconSvg([
        { d: "M12 3v7" },
        { d: "M9.5 7.5 12 10l2.5-2.5" },
        { d: "M5 12v4h4" },
        { d: "M5.5 16a7 7 0 0 0 13 0" },
      ]),
    "knob.press_cw": () =>
      createIconSvg([
        { d: "M12 3v7" },
        { d: "M9.5 7.5 12 10l2.5-2.5" },
        { d: "M19 12v4h-4" },
        { d: "M18.5 16a7 7 0 0 1-13 0" },
      ]),
  };

  function wireTablistArrows(tablistEl) {
    tablistEl.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      const tabs = [...tablistEl.querySelectorAll('[role="tab"]')];
      const idx = tabs.indexOf(document.activeElement);
      if (idx < 0 || !tabs.length) return;
      e.preventDefault();
      const next =
        e.key === "ArrowRight"
          ? tabs[(idx + 1) % tabs.length]
          : tabs[(idx - 1 + tabs.length) % tabs.length];
      next.focus();
      next.click();
    });
  }

  // ── 渲染: 层切换栏 ──
  function renderLayers() {
    const layers = [...(state.layout?.layers || []), "default"];
    els.layerTabs.textContent = "";
    for (const layer of layers) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "layer-tab";
      btn.setAttribute("role", "tab");
      btn.setAttribute("aria-selected", layer === state.selectedLayer ? "true" : "false");

      const title = document.createElement("span");
      title.textContent = LAYER_LABELS[layer] || layer;
      btn.append(title);

      const keyCount = Object.keys(state.keymap?.profiles?.[layer]?.keys || {}).length;
      if (keyCount > 0) {
        const cnt = document.createElement("span");
        cnt.className = "count-badge";
        cnt.textContent = String(keyCount);
        btn.append(cnt);
      }

      if (layer === `fn${state.hwFn}`) {
        const hw = document.createElement("span");
        hw.className = "hw-badge";
        hw.textContent = "当前";
        btn.append(hw);
      }

      btn.addEventListener("click", () => {
        state.selectedLayer = layer;
        renderAll();
      });
      els.layerTabs.append(btn);
    }

    const isFn = state.selectedLayer.startsWith("fn");
    els.btnActivateLayer.disabled = !isFn;
    els.deckLayerNote.textContent = `正在编辑: ${LAYER_LABELS[state.selectedLayer] || state.selectedLayer}`;
  }

  // ── 渲染: 实物俯视图 ──
  function renderDeck() {
    const keys = state.layout?.keys || [];
    els.kb1KeysRow.textContent = "";
    els.kb1KnobZone.textContent = "";
    els.consumerStrip.textContent = "";

    for (const k of keys.filter((item) => item.kind === "key")) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "kb-keycap";
      btn.setAttribute("aria-pressed", k.id === state.selectedKey ? "true" : "false");

      const idSpan = document.createElement("span");
      idSpan.className = "kb-keycap-id";
      idSpan.textContent = k.id;

      const sumSpan = document.createElement("span");
      sumSpan.className = "kb-keycap-summary";
      sumSpan.textContent = formatKeySummary(k.id);

      const badges = document.createElement("span");
      badges.className = "kb-keycap-badges";
      const binding = state.keymap?.profiles?.[state.selectedLayer]?.keys?.[k.id];
      for (const spec of TRIGGER_SPECS) {
        if (binding?.[spec.id]?.length) {
          const pill = document.createElement("span");
          pill.className = "gesture-pill";
          pill.textContent = spec.badge;
          badges.append(pill);
        }
      }

      btn.append(idSpan, sumSpan, badges);
      btn.addEventListener("click", () => {
        state.selectedKey = k.id;
        renderDeck();
        renderKeyEditor();
      });
      els.kb1KeysRow.append(btn);
    }

    const knobWidget = document.createElement("div");
    knobWidget.className = "knob-widget";

    const ringGuide = document.createElement("div");
    ringGuide.className = "knob-ring-guide";
    ringGuide.setAttribute("aria-hidden", "true");
    knobWidget.append(ringGuide);

    const caption = document.createElement("div");
    caption.className = "knob-caption";
    const selectedMeta = getKeyMeta(state.selectedKey);
    const defaultCaption =
      selectedMeta && selectedMeta.id.startsWith("knob.")
        ? `${selectedMeta.label} · ${formatKeySummary(selectedMeta.id)}`
        : "点击图标选择旋钮操作";
    caption.textContent = defaultCaption;

    const knobSlots = [
      { id: "knob.ccw", pos: "tl" },
      { id: "knob.cw", pos: "tr" },
      { id: "knob.press_ccw", pos: "bl" },
      { id: "knob.press_cw", pos: "br" },
    ];

    for (const slot of knobSlots) {
      const meta = getKeyMeta(slot.id);
      if (!meta) continue;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "knob-sat-btn";
      btn.dataset.pos = slot.pos;
      btn.setAttribute("aria-label", meta.label);
      btn.setAttribute("aria-pressed", slot.id === state.selectedKey ? "true" : "false");
      if (hasAnyBinding(state.keymap?.profiles?.[state.selectedLayer]?.keys?.[slot.id])) {
        btn.classList.add("has-binding");
      }
      btn.append(KNOB_ICONS[slot.id]());
      const showCap = () => {
        caption.textContent = `${meta.label} · ${formatKeySummary(slot.id)}`;
      };
      const resetCap = () => {
        caption.textContent = defaultCaption;
      };
      btn.addEventListener("mouseenter", showCap);
      btn.addEventListener("focus", showCap);
      btn.addEventListener("mouseleave", resetCap);
      btn.addEventListener("blur", resetCap);
      btn.addEventListener("click", () => {
        state.selectedKey = slot.id;
        renderDeck();
        renderKeyEditor();
      });
      knobWidget.append(btn);
    }

    const knobPress = getKeyMeta("knob.press");
    if (knobPress) {
      const disc = document.createElement("button");
      disc.type = "button";
      disc.className = "knob-disc";
      disc.setAttribute("aria-label", knobPress.label);
      disc.setAttribute(
        "aria-pressed",
        knobPress.id === state.selectedKey ? "true" : "false"
      );
      if (hasAnyBinding(state.keymap?.profiles?.[state.selectedLayer]?.keys?.[knobPress.id])) {
        disc.classList.add("has-binding");
      }
      disc.append(KNOB_ICONS["knob.press"]());
      const showPressCap = () => {
        caption.textContent = `${knobPress.label} · ${formatKeySummary(knobPress.id)}`;
      };
      const resetPressCap = () => {
        caption.textContent = defaultCaption;
      };
      disc.addEventListener("mouseenter", showPressCap);
      disc.addEventListener("focus", showPressCap);
      disc.addEventListener("mouseleave", resetPressCap);
      disc.addEventListener("blur", resetPressCap);
      disc.addEventListener("click", () => {
        state.selectedKey = knobPress.id;
        renderDeck();
        renderKeyEditor();
      });
      knobWidget.append(disc);
    }

    els.kb1KnobZone.append(knobWidget, caption);

    for (const ck of state.layout?.consumer_keys || []) {
      const cbtn = document.createElement("button");
      cbtn.type = "button";
      cbtn.className = "consumer-btn";
      cbtn.setAttribute("aria-pressed", ck.id === state.selectedKey ? "true" : "false");
      cbtn.textContent = `${ck.label} · ${formatKeySummary(ck.id)}`;
      cbtn.addEventListener("click", () => {
        state.selectedKey = ck.id;
        renderDeck();
        renderKeyEditor();
      });
      els.consumerStrip.append(cbtn);
    }
  }

  // ── 渲染: 按键动作表单 ──
  function createColorInputPair(initialValue, inputId, errorId, onChange) {
    const wrap = document.createElement("div");
    wrap.className = "color-pair";

    const validHex = /^#[0-9A-Fa-f]{6}$/.test(initialValue)
      ? initialValue
      : "#00FF00";

    const picker = document.createElement("input");
    picker.type = "color";
    picker.value = validHex;
    picker.setAttribute("aria-label", "选择颜色");

    const text = document.createElement("input");
    text.type = "text";
    text.id = inputId;
    text.value = initialValue || "";
    text.required = true;
    text.pattern = "#[0-9A-Fa-f]{6}";
    text.placeholder = "#00FF00";
    text.setAttribute("aria-invalid", "false");
    text.dataset.error = errorId;

    picker.addEventListener("input", () => {
      text.value = picker.value.toUpperCase();
      ValidationSync.syncField(text);
      onChange(text.value);
    });

    text.addEventListener("input", () => {
      if (/^#[0-9A-Fa-f]{6}$/.test(text.value)) {
        picker.value = text.value;
      }
      onChange(text.value);
    });

    wrap.append(picker, text);
    return wrap;
  }

  function renderTriggerTabs(binding) {
    const meta = getKeyMeta(state.selectedKey);
    const supportsGestures = meta ? meta.supports_gestures !== false : false;
    els.triggerTabs.textContent = "";

    if (!supportsGestures) {
      state.selectedTrigger = "on_press";
      els.triggerTabs.hidden = true;
      els.gestureHint.textContent =
        state.selectedKey.startsWith("knob.press_")
          ? "按下旋钮并旋转由宿主端实时识别（不会触发旋钮按下动作）。"
          : "此输入为瞬时脉冲事件，仅支持单次触发。";
      return;
    }

    els.triggerTabs.hidden = false;
    const g = state.layout?.gestures || { long_press_ms: 450, double_press_ms: 300 };
    els.gestureHint.textContent = `宿主端手势识别：长按 ≥ ${g.long_press_ms}ms · 双击间隔 ≤ ${g.double_press_ms}ms（不写硬件）`;

    for (const spec of TRIGGER_SPECS) {
      const tab = document.createElement("button");
      tab.type = "button";
      tab.className = "trigger-tab";
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-selected", spec.id === state.selectedTrigger ? "true" : "false");

      const lbl = document.createElement("span");
      lbl.textContent = spec.label;
      tab.append(lbl);

      const cnt = (binding?.[spec.id] || []).length;
      if (cnt > 0) {
        const badge = document.createElement("span");
        badge.className = "count-badge";
        badge.textContent = String(cnt);
        tab.append(badge);
      }

      tab.addEventListener("click", () => {
        state.selectedTrigger = spec.id;
        renderKeyEditor();
      });
      els.triggerTabs.append(tab);
    }
  }

  function renderKeyEditor() {
    els.selectedKeyNote.textContent = `${LAYER_LABELS[state.selectedLayer] || state.selectedLayer} / ${keyLabel(state.selectedKey)}`;
    els.actionList.textContent = "";

    const prof = state.keymap?.profiles?.[state.selectedLayer];
    const binding = prof?.keys?.[state.selectedKey];
    renderTriggerTabs(binding);
    const triggerKey = state.selectedTrigger;
    const actions = binding?.[triggerKey] || [];

    if (!actions.length) {
      const p = document.createElement("p");
      p.className = "empty-hint";
      p.textContent =
        state.selectedLayer !== "default" &&
        state.keymap?.profiles?.default?.keys?.[state.selectedKey]?.[triggerKey]?.length
          ? "当前层此触发方式未单独配置，将继承“默认回退”层。点击“+ 添加动作”可覆盖。"
          : "当前触发方式暂无宿主动作。点击“+ 添加动作”即可配置。";
      els.actionList.append(p);
      return;
    }

    actions.forEach((ka, idx) => {
      const card = document.createElement("div");
      card.className = "action-card";

      const head = document.createElement("div");
      head.className = "card-header";

      const select = document.createElement("select");
      select.setAttribute("aria-label", `动作 ${idx + 1} 类型`);
      for (const act of state.actions) {
        const opt = document.createElement("option");
        opt.value = act.name;
        opt.textContent = `${act.title} (${act.name})`;
        opt.selected = act.name === ka.action;
        select.append(opt);
      }

      select.addEventListener("change", () => {
        ka.action = select.value;
        ka.params = {};
        const def = state.actionMap.get(ka.action);
        if (def?.params) {
          for (const [pname, pspec] of Object.entries(def.params)) {
            if (pspec.default !== undefined) ka.params[pname] = pspec.default;
            else if (pspec.enum?.length) ka.params[pname] = pspec.enum[0];
          }
        }
        markDirty();
        renderDeck();
        renderKeyEditor();
      });

      const ctrls = document.createElement("div");
      ctrls.className = "card-controls";
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-danger";
      removeBtn.textContent = "删除";
      removeBtn.addEventListener("click", () => {
        actions.splice(idx, 1);
        if (!hasAnyBinding(prof.keys[state.selectedKey])) {
          delete prof.keys[state.selectedKey];
        }
        markDirty();
        renderLayers();
        renderDeck();
        renderKeyEditor();
      });
      ctrls.append(removeBtn);

      head.append(select, ctrls);
      card.append(head);

      const schema = state.actionMap.get(ka.action)?.params || {};
      const paramsGrid = document.createElement("div");
      paramsGrid.className = "params-grid";

      for (const [pname, pspec] of Object.entries(schema)) {
        const field = document.createElement("div");
        field.className = "field";
        const inputId = `act-${idx}-${pname}`;
        const errorId = `act-${idx}-${pname}-err`;

        const lbl = document.createElement("label");
        lbl.setAttribute("for", inputId);
        lbl.textContent = pspec.title || pname;
        field.append(lbl);

        const curVal = ka.params?.[pname] ?? pspec.default ?? "";

        if (pspec.enum) {
          const sel = document.createElement("select");
          sel.id = inputId;
          for (const item of pspec.enum) {
            const opt = document.createElement("option");
            opt.value = item;
            opt.textContent = item;
            opt.selected = item === curVal;
            sel.append(opt);
          }
          sel.addEventListener("change", () => {
            ka.params[pname] = sel.value;
            markDirty();
          });
          field.append(sel);
        } else if (pspec.type === "color") {
          const hint = document.createElement("span");
          hint.className = "hint";
          hint.textContent = "格式: #RRGGBB (例如 #00BFFF)";
          field.append(hint);

          const pair = createColorInputPair(String(curVal || "#00BFFF"), inputId, errorId, (val) => {
            ka.params[pname] = val;
            markDirty();
          });
          field.append(pair);

          const err = document.createElement("div");
          err.id = errorId;
          err.className = "error-msg";
          err.textContent = "请输入 #RRGGBB 六位十六进制颜色。";
          field.append(err);
        } else if (pspec.type === "integer") {
          const inp = document.createElement("input");
          inp.type = "number";
          inp.id = inputId;
          inp.min = "0";
          inp.value = String(curVal);
          if (!pspec.optional) inp.required = true;
          inp.setAttribute("aria-invalid", "false");
          inp.dataset.error = errorId;
          inp.addEventListener("input", () => {
            const n = Number(inp.value);
            if (inp.value === "") delete ka.params[pname];
            else if (!Number.isNaN(n)) ka.params[pname] = Math.trunc(n);
            markDirty();
          });
          field.append(inp);

          const err = document.createElement("div");
          err.id = errorId;
          err.className = "error-msg";
          err.textContent = "请输入有效非负整数。";
          field.append(err);
        } else {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.id = inputId;
          inp.value = String(curVal);
          if (pspec.placeholder) inp.placeholder = pspec.placeholder;
          if (!pspec.optional) inp.required = true;
          inp.setAttribute("aria-invalid", "false");
          inp.dataset.error = errorId;
          inp.addEventListener("input", () => {
            if (pspec.optional && inp.value === "") delete ka.params[pname];
            else ka.params[pname] = inp.value;
            markDirty();
          });
          field.append(inp);

          const err = document.createElement("div");
          err.id = errorId;
          err.className = "error-msg";
          err.textContent = "此参数不能为空。";
          field.append(err);
        }

        paramsGrid.append(field);
      }

      card.append(paramsGrid);
      els.actionList.append(card);
    });
  }

  // ── 渲染: 灯效规则 ──
  function renderLedRules() {
    els.ledRulesList.textContent = "";
    const rules = state.keymap?.led || [];
    if (!rules.length) {
      const p = document.createElement("p");
      p.className = "empty-hint";
      p.textContent = "暂无灯效规则，将使用全局 idle_color。";
      els.ledRulesList.append(p);
      return;
    }

    rules.forEach((rule, idx) => {
      const card = document.createElement("div");
      card.className = "led-rule-card";

      const row = document.createElement("div");
      row.className = "led-rule-row";

      // 媒体状态
      const fMedia = document.createElement("div");
      fMedia.className = "field";
      const lblMedia = document.createElement("label");
      lblMedia.setAttribute("for", `led-media-${idx}`);
      lblMedia.textContent = "媒体状态";
      const selMedia = document.createElement("select");
      selMedia.id = `led-media-${idx}`;
      for (const m of ["playing", "paused", "stopped"]) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = `${MEDIA_LABELS[m]} (${m})`;
        opt.selected = rule.when?.media === m;
        selMedia.append(opt);
      }
      selMedia.addEventListener("change", () => {
        rule.when = { ...(rule.when || {}), media: selMedia.value };
        markDirty();
      });
      fMedia.append(lblMedia, selMedia);

      // 层条件 (可选)
      const fLayer = document.createElement("div");
      fLayer.className = "field";
      const lblLayer = document.createElement("label");
      lblLayer.setAttribute("for", `led-layer-${idx}`);
      lblLayer.textContent = "限定 Fn 层";
      const selLayer = document.createElement("select");
      selLayer.id = `led-layer-${idx}`;
      const allOpt = document.createElement("option");
      allOpt.value = "";
      allOpt.textContent = "全部层";
      selLayer.append(allOpt);
      for (const l of state.layout?.layers || []) {
        const opt = document.createElement("option");
        opt.value = l;
        opt.textContent = LAYER_LABELS[l] || l;
        opt.selected = rule.when?.layer === l;
        selLayer.append(opt);
      }
      selLayer.addEventListener("change", () => {
        if (selLayer.value) rule.when = { ...(rule.when || {}), layer: selLayer.value };
        else if (rule.when) delete rule.when.layer;
        markDirty();
      });
      fLayer.append(lblLayer, selLayer);

      // 颜色输入 + 校验
      const fColor = document.createElement("div");
      fColor.className = "field";
      const colorId = `led-color-${idx}`;
      const errId = `led-color-err-${idx}`;
      const lblColor = document.createElement("label");
      lblColor.setAttribute("for", colorId);
      lblColor.textContent = "灯色 (#RRGGBB)";
      const pair = createColorInputPair(rule.color || "#00FF00", colorId, errId, (val) => {
        rule.color = val;
        markDirty();
      });
      const err = document.createElement("div");
      err.id = errId;
      err.className = "error-msg";
      err.textContent = "请输入 #RRGGBB 格式颜色。";
      fColor.append(lblColor, pair, err);

      // 试灯 + 删除
      const ops = document.createElement("div");
      ops.className = "toolbar-buttons";
      const previewBtn = document.createElement("button");
      previewBtn.type = "button";
      previewBtn.className = "btn btn-secondary";
      previewBtn.textContent = "试灯";
      previewBtn.addEventListener("click", async () => {
        try {
          await apiJson("/api/v1/led/preview", {
            method: "POST",
            body: JSON.stringify({ color: rule.color, duration_ms: 1500 }),
          });
          showToast(`已发送试灯 ${rule.color} (1.5s)`);
        } catch (err) {
          showToast(`试灯失败: ${err.message}`, "error");
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-danger";
      delBtn.textContent = "删除";
      delBtn.addEventListener("click", () => {
        state.keymap.led.splice(idx, 1);
        markDirty();
        renderLedRules();
      });
      ops.append(previewBtn, delBtn);

      row.append(fMedia, fLayer, fColor, ops);
      card.append(row);
      els.ledRulesList.append(card);
    });
  }

  function renderAll() {
    renderLayers();
    renderDeck();
    renderKeyEditor();
    renderLedRules();
    markDirty();
  }

  function updateRuntimeState(snap) {
    state.hwFn = typeof snap.active_fn === "number" ? snap.active_fn : 0;
    els.pillDevice.textContent = `设备: ${snap.device_mode === "real" ? "KB1 已连接" : "模拟设备"}`;
    els.pillLayer.textContent = `硬件层: Fn${state.hwFn}`;

    const mediaState = snap.media?.state || "stopped";
    els.liveMediaText.textContent = `媒体: ${MEDIA_LABELS[mediaState] || mediaState}`;

    const rgb = snap.led_status_color;
    if (Array.isArray(rgb) && rgb.length === 3) {
      const cssColor = `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`;
      document.documentElement.style.setProperty("--kb-led-color", cssColor);
      els.liveLedDot.style.backgroundColor = cssColor;
    }

    els.recentActions.textContent = "";
    const list = (snap.last_actions || []).slice().reverse();
    if (!list.length) {
      const li = document.createElement("li");
      li.textContent = "暂无已触发动作";
      els.recentActions.append(li);
    } else {
      for (const item of list) {
        const li = document.createElement("li");
        const left = document.createElement("span");
        left.textContent = `${item.action} (${item.ok ? "成功" : "失败"})`;
        const right = document.createElement("span");
        right.className = "panel-note";
        right.textContent = new Date(item.ts * 1000).toLocaleTimeString();
        li.append(left, right);
        els.recentActions.append(li);
      }
    }
    renderLayers();
  }

  // ── 按钮事件 ──
  els.btnAddAction.addEventListener("click", () => {
    const prof = ensureProfile(state.selectedLayer);
    if (!prof.keys[state.selectedKey]) {
      prof.keys[state.selectedKey] = {
        on_press: [],
        on_long_press: [],
        on_double_press: [],
      };
    }
    const targetList = (prof.keys[state.selectedKey][state.selectedTrigger] ||= []);
    const firstAct = state.actions[0];
    const params = {};
    if (firstAct?.params) {
      for (const [pname, pspec] of Object.entries(firstAct.params)) {
        if (pspec.default !== undefined) params[pname] = pspec.default;
        else if (pspec.enum?.length) params[pname] = pspec.enum[0];
      }
    }
    targetList.push({
      action: firstAct ? firstAct.name : "launch_app",
      params,
    });
    markDirty();
    renderLayers();
    renderDeck();
    renderKeyEditor();
  });

  els.btnAddLedRule.addEventListener("click", () => {
    if (!Array.isArray(state.keymap.led)) state.keymap.led = [];
    state.keymap.led.push({
      when: { media: "playing", layer: state.selectedLayer.startsWith("fn") ? state.selectedLayer : "fn0" },
      color: "#00FF00",
    });
    markDirty();
    renderLedRules();
  });

  els.btnActivateLayer.addEventListener("click", async () => {
    if (!state.selectedLayer.startsWith("fn")) return;
    const fn = Number(state.selectedLayer.slice(2));
    try {
      await apiJson("/api/v1/layer", {
        method: "POST",
        body: JSON.stringify({ fn }),
      });
      const snap = await apiJson("/api/v1/state");
      updateRuntimeState(snap);
      showToast(`已切换当前层到 Fn${fn}`);
    } catch (err) {
      showToast(`切换失败: ${err.message}`, "error");
    }
  });

  els.btnDiscard.addEventListener("click", () => {
    if (!state.savedSnapshotJson) return;
    state.keymap = JSON.parse(state.savedSnapshotJson);
    renderAll();
    showToast("已恢复到上次保存的配置");
  });

  els.btnSave.addEventListener("click", async () => {
    const forms = [els.keyEditorForm, els.ledRulesForm];
    for (const f of forms) {
      if (!f.reportValidity()) {
        showToast("请先修正标红的无效输入项", "error");
        return;
      }
    }
    try {
      await apiJson("/api/v1/config/keymap", {
        method: "PUT",
        body: JSON.stringify(state.keymap),
      });
      state.savedSnapshotJson = JSON.stringify(state.keymap);
      markDirty();
      showToast("配置已保存到 keymap.yaml 并热重载");
    } catch (err) {
      showToast(`保存失败: ${err.message}`, "error");
    }
  });

  async function init() {
    ValidationSync.attach(els.keyEditorForm);
    ValidationSync.attach(els.ledRulesForm);
    wireTablistArrows(els.layerTabs);
    wireTablistArrows(els.triggerTabs);
    try {
      const [layout, actions, keymap, snap] = await Promise.all([
        apiJson("/api/v1/layout"),
        apiJson("/api/v1/actions"),
        apiJson("/api/v1/config/keymap"),
        apiJson("/api/v1/state"),
      ]);
      state.layout = layout;
      state.actions = actions;
      state.actionMap = new Map(actions.map((a) => [a.name, a]));
      state.keymap = keymap;
      state.savedSnapshotJson = JSON.stringify(keymap);
      if (typeof snap.active_fn === "number") {
        state.selectedLayer = `fn${snap.active_fn}`;
      }
      renderAll();
      updateRuntimeState(snap);
    } catch (err) {
      showToast(`加载失败: ${err.message}`, "error");
    }

    setInterval(async () => {
      try {
        const snap = await apiJson("/api/v1/state");
        updateRuntimeState(snap);
      } catch {
        // 静默等待下次轮询
      }
    }, 1500);
  }

  init();
})();
