import * as React from "react";
import {
  ArrowDown,
  CornerDownLeft,
  CornerDownRight,
  RotateCcw,
  RotateCw,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import {
  hasAnyBinding,
  LAYER_LABELS,
  TRIGGER_SPECS,
} from "@/store/workbenchStore";
import type {
  ActionSchema,
  KeymapConfig,
  LayoutControlMeta,
  LayoutResponse,
  ProfileId,
} from "@/types/api";

interface Kb1DeckProps {
  layout: LayoutResponse;
  keymap: KeymapConfig;
  actionMap: Map<string, ActionSchema>;
  selectedProfile: ProfileId;
  selectedControlId: string;
  livePressedControls: Record<string, number>;
  hostDisplayName?: string;
  onSelectControl: (controlId: string) => void;
}

const KNOB_SHORT_LABELS: Record<string, string> = {
  "knob.ccw": "左旋",
  "knob.cw": "右旋",
  "knob.press": "按压",
  "knob.press_ccw": "按压+左旋",
  "knob.press_cw": "按压+右旋",
};

const KNOB_SLOTS: Array<{
  id: string;
  posClass: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: "knob.ccw", posClass: "top-0.5 left-0.5", icon: RotateCcw },
  { id: "knob.cw", posClass: "top-0.5 right-0.5", icon: RotateCw },
  {
    id: "knob.press_ccw",
    posClass: "bottom-0.5 left-0.5",
    icon: CornerDownLeft,
  },
  {
    id: "knob.press_cw",
    posClass: "bottom-0.5 right-0.5",
    icon: CornerDownRight,
  },
];

export function Kb1Deck({
  layout,
  keymap,
  actionMap,
  selectedProfile,
  selectedControlId,
  livePressedControls,
  hostDisplayName,
  onSelectControl,
}: Kb1DeckProps) {
  const [hoveredControlId, setHoveredControlId] = React.useState<string | null>(null);

  const allControls: LayoutControlMeta[] = [
    ...(layout.keys || []),
    ...(layout.consumer_keys || []),
  ];

  const getControlMeta = (id: string) =>
    allControls.find((item) => item.id === id) || null;

  const formatSummary = (controlId: string) => {
    const binding = keymap.profiles?.[selectedProfile]?.keys?.[controlId];
    if (binding) {
      for (const spec of TRIGGER_SPECS) {
        const list = binding[spec.id] || [];
        if (list.length > 0) {
          const def = actionMap.get(list[0].action);
          const title = def ? def.title : list[0].action;
          const total = TRIGGER_SPECS.reduce(
            (sum, s) => sum + (binding[s.id]?.length || 0),
            0
          );
          return total > 1 ? `${title} (+${total - 1})` : title;
        }
      }
    }
    if (selectedProfile !== "default") {
      const defBinding = keymap.profiles?.default?.keys?.[controlId];
      if (hasAnyBinding(defBinding)) {
        return "继承全局默认";
      }
    }
    return "未绑定";
  };

  const isInherited = (controlId: string) => {
    if (selectedProfile === "default") return false;
    const own = keymap.profiles?.[selectedProfile]?.keys?.[controlId];
    if (hasAnyBinding(own)) return false;
    return hasAnyBinding(keymap.profiles?.default?.keys?.[controlId]);
  };

  const isOverriding = (controlId: string) => {
    if (selectedProfile === "default") return false;
    const own = keymap.profiles?.[selectedProfile]?.keys?.[controlId];
    if (!hasAnyBinding(own)) return false;
    return hasAnyBinding(keymap.profiles?.default?.keys?.[controlId]);
  };

  const physicalKeys = (layout.keys || []).filter((k) => k.kind === "key");
  const chordControls = (layout.keys || []).filter((k) => k.kind === "chord");
  const knobPressMeta = getControlMeta("knob.press");

  const activeKnobMeta = hoveredControlId?.startsWith("knob.")
    ? getControlMeta(hoveredControlId)
    : selectedControlId.startsWith("knob.")
      ? getControlMeta(selectedControlId)
      : null;

  const knobCaption = activeKnobMeta
    ? `${KNOB_SHORT_LABELS[activeKnobMeta.id] || activeKnobMeta.label} · ${formatSummary(activeKnobMeta.id)}`
    : "旋钮";

  return (
    <Card aria-labelledby="deck-heading">
      <CardHeader>
        <div>
          <CardTitle id="deck-heading">KB1 实物俯视图</CardTitle>
          <CardDescription>
            点击按键、旋钮或消费控制键进行编辑（物理按键按下时将实时高亮）
          </CardDescription>
        </div>
        <Badge variant="muted">
          正在编辑: {LAYER_LABELS[selectedProfile] || selectedProfile}
        </Badge>
      </CardHeader>

      <div className="kb1-chassis-surface rounded-[22px] border border-[var(--border)] px-4 py-7 sm:px-5 sm:py-7 grid grid-cols-1 sm:grid-cols-[3fr_1.6fr] gap-4 items-center shadow-[inset_0_1px_0_rgba(255,255,255,0.16),0_10px_24px_rgba(0,0,0,0.12)]">
        <div
          role="group"
          aria-label="实体按键"
          className="grid grid-cols-3 gap-2.5"
        >
          {physicalKeys.map((k) => {
            const pressed = Boolean(livePressedControls[k.id]);
            const selected = k.id === selectedControlId;
            const binding = keymap.profiles?.[selectedProfile]?.keys?.[k.id];
            const inherited = isInherited(k.id);

            return (
              <button
                key={k.id}
                type="button"
                aria-pressed={selected}
                onClick={() => onSelectControl(k.id)}
                style={{
                  borderColor: selected
                    ? "var(--accent)"
                    : "color-mix(in srgb, var(--kb-led-color) 65%, var(--border))",
                  boxShadow: pressed
                    ? "0 0 20px var(--accent)"
                    : "0 0 14px color-mix(in srgb, var(--kb-led-color) 28%, transparent)",
                }}
                className={cn(
                  "relative flex min-h-24 flex-col items-center justify-between rounded-2xl border-2 bg-[var(--keycap)] px-2 py-2.5 text-center text-[var(--text)] cursor-pointer transition-transform focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
                  selected && "outline-2 outline-offset-2 outline-[var(--accent)]",
                  pressed && "scale-[0.96] bg-[color-mix(in_srgb,var(--accent)_16%,var(--keycap))]"
                )}
              >
                <span className="text-sm font-bold">{k.id}</span>
                <span
                  className={cn(
                    "text-[11px] leading-tight break-words",
                    inherited ? "text-[var(--accent)]" : "text-[var(--muted)]"
                  )}
                >
                  {formatSummary(k.id)}
                </span>
                <span className="flex min-h-4 flex-wrap items-center justify-center gap-1">
                  {TRIGGER_SPECS.map((spec) =>
                    binding?.[spec.id]?.length ? (
                      <span
                        key={spec.id}
                        className="rounded-full bg-[color-mix(in_srgb,var(--accent)_18%,var(--surface-2))] px-1.5 py-0.2 text-[10px] font-semibold text-[var(--accent)]"
                      >
                        {spec.badge}
                      </span>
                    ) : null
                  )}
                </span>
              </button>
            );
          })}
        </div>

        <div
          role="group"
          aria-label="多功能旋钮"
          className="relative flex items-center justify-center"
        >
          <div className="relative grid h-36 w-36 place-items-center">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-6 rounded-full border border-dashed border-[color-mix(in_srgb,var(--muted)_38%,transparent)]"
            />

            {KNOB_SLOTS.map((slot) => {
              const meta = getControlMeta(slot.id);
              if (!meta) return null;
              const Icon = slot.icon;
              const selected = slot.id === selectedControlId;
              const active = Boolean(livePressedControls[slot.id]);
              const bound = hasAnyBinding(
                keymap.profiles?.[selectedProfile]?.keys?.[slot.id]
              );
              return (
                <button
                  key={slot.id}
                  type="button"
                  title={meta.label}
                  aria-label={meta.label}
                  aria-pressed={selected}
                  onMouseEnter={() => setHoveredControlId(slot.id)}
                  onMouseLeave={() => setHoveredControlId(null)}
                  onFocus={() => setHoveredControlId(slot.id)}
                  onBlur={() => setHoveredControlId(null)}
                  onClick={() => onSelectControl(slot.id)}
                  className={cn(
                    "absolute grid h-9 w-9 place-items-center rounded-full border border-[var(--border)] bg-[var(--surface)] text-[var(--text)] shadow-md cursor-pointer transition-transform hover:border-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
                    slot.posClass,
                    selected && "border-[var(--accent)] outline-2 outline-offset-2 outline-[var(--accent)]",
                    active && "scale-110 border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_20%,var(--surface))]"
                  )}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  {bound && (
                    <span
                      aria-hidden="true"
                      className="absolute top-0.5 right-0.5 h-2 w-2 rounded-full bg-[var(--accent)] ring-2 ring-[var(--surface)]"
                    />
                  )}
                </button>
              );
            })}

            {knobPressMeta && (
              <button
                type="button"
                aria-label={knobPressMeta.label}
                aria-pressed={knobPressMeta.id === selectedControlId}
                onMouseEnter={() => setHoveredControlId(knobPressMeta.id)}
                onMouseLeave={() => setHoveredControlId(null)}
                onFocus={() => setHoveredControlId(knobPressMeta.id)}
                onBlur={() => setHoveredControlId(null)}
                onClick={() => onSelectControl(knobPressMeta.id)}
                style={{
                  borderColor:
                    knobPressMeta.id === selectedControlId
                      ? "var(--accent)"
                      : "color-mix(in srgb, var(--kb-led-color) 75%, var(--border))",
                  boxShadow: livePressedControls[knobPressMeta.id]
                    ? "0 0 22px var(--accent)"
                    : "0 0 18px color-mix(in srgb, var(--kb-led-color) 34%, transparent)",
                }}
                className={cn(
                  "kb1-knob-disc relative grid h-[72px] w-[72px] place-items-center rounded-full border-[3px] text-[var(--text)] cursor-pointer transition-transform focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--accent)]",
                  knobPressMeta.id === selectedControlId &&
                    "outline-2 outline-offset-2 outline-[var(--accent)]",
                  livePressedControls[knobPressMeta.id] && "scale-95"
                )}
              >
                <ArrowDown className="h-5 w-5" aria-hidden="true" />
                {hasAnyBinding(
                  keymap.profiles?.[selectedProfile]?.keys?.[knobPressMeta.id]
                ) && (
                  <span
                    aria-hidden="true"
                    className="absolute top-1 right-1 h-2 w-2 rounded-full bg-[var(--accent)] ring-2 ring-[var(--surface)]"
                  />
                )}
              </button>
            )}
          </div>

          <p
            title={knobCaption}
            className="pointer-events-none absolute top-full left-1/2 mt-1 max-w-full -translate-x-1/2 truncate m-0 text-center text-[11px] leading-4 text-[var(--muted)]"
          >
            {knobCaption}
          </p>
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <h3 className="m-0 text-xs font-semibold text-[var(--muted)]">
          组合控制（按住实体键 + 旋转旋钮）
        </h3>
        <div
          role="group"
          aria-label="组合控制"
          className="grid grid-cols-1 sm:grid-cols-2 gap-1.5"
        >
          {chordControls.map((chord) => {
            const selected = chord.id === selectedControlId;
            const active = Boolean(livePressedControls[chord.id]);
            const inherited = isInherited(chord.id);
            const overriding = isOverriding(chord.id);
            const isCw = chord.id.endsWith(".cw");
            const Icon = isCw ? RotateCw : RotateCcw;
            return (
              <button
                key={chord.id}
                type="button"
                aria-label={chord.label}
                aria-pressed={selected}
                onClick={() => onSelectControl(chord.id)}
                className={cn(
                  "flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-2 text-left text-xs text-[var(--text)] cursor-pointer transition-all hover:border-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]",
                  selected &&
                    "border-[var(--accent)] outline-2 outline-offset-1 outline-[var(--accent)]",
                  active &&
                    "scale-[0.98] border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_18%,var(--surface-2))] shadow-[0_0_12px_color-mix(in_srgb,var(--accent)_45%,transparent)]"
                )}
              >
                <span className="flex items-center gap-1.5 font-semibold">
                  <Icon className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" aria-hidden="true" />
                  <span>{chord.id}</span>
                </span>
                <span className="flex items-center gap-1.5 truncate">
                  {overriding && (
                    <span className="rounded-full bg-[color-mix(in_srgb,var(--accent)_18%,var(--surface))] px-1.5 py-0.2 text-[10px] font-semibold text-[var(--accent)]">
                      已覆盖
                    </span>
                  )}
                  <span
                    className={cn(
                      "truncate text-[11px]",
                      inherited ? "text-[var(--accent)]" : "text-[var(--muted)]"
                    )}
                  >
                    {formatSummary(chord.id)}
                  </span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-col gap-1.5">
        <h3 className="m-0 text-xs font-semibold text-[var(--muted)]">
          消费控制键（默认由 {hostDisplayName || "系统"} 直接处理）
        </h3>
        <div
          role="group"
          aria-label="消费控制按键"
          className="flex flex-wrap gap-1.5"
        >
          {(layout.consumer_keys || []).map((ck) => {
            const selected = ck.id === selectedControlId;
            const active = Boolean(livePressedControls[ck.id]);
            return (
              <button
                key={ck.id}
                type="button"
                aria-pressed={selected}
                onClick={() => onSelectControl(ck.id)}
                className={cn(
                  "rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5 text-xs text-[var(--text)] cursor-pointer transition-colors hover:border-[var(--accent)] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]",
                  selected &&
                    "border-[var(--accent)] outline-2 outline-offset-1 outline-[var(--accent)] font-semibold",
                  active && "bg-[color-mix(in_srgb,var(--accent)_18%,var(--surface-2))]"
                )}
              >
                {ck.label} · {formatSummary(ck.id)}
              </button>
            );
          })}
        </div>
      </div>
    </Card>
  );
}
