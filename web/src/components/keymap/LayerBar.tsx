import { ArrowRightLeft, HelpCircle, Layers } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { LAYER_LABELS } from "@/store/workbenchStore";
import type { KeymapConfig, LayerId, ProfileId } from "@/types/api";

interface LayerBarProps {
  layers: LayerId[];
  selectedProfile: ProfileId;
  activeFn: number;
  keymap: KeymapConfig;
  isSwitchingLayer: boolean;
  onSelectProfile: (profile: ProfileId) => void;
  onActivateLayer: (fn: number) => void;
}

export function LayerBar({
  layers,
  selectedProfile,
  activeFn,
  keymap,
  isSwitchingLayer,
  onSelectProfile,
  onActivateLayer,
}: LayerBarProps) {
  const isHardwareLayer = selectedProfile !== "default";
  const selectedFn = isHardwareLayer ? Number(selectedProfile.slice(2)) : null;
  const isAlreadyActive = selectedFn === activeFn;

  return (
    <section
      aria-label="硬件层与全局默认配置选择"
      className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--border)] bg-[var(--surface)] px-3.5 py-2.5"
    >
      <div className="flex flex-wrap items-center gap-2">
        <div
          role="tablist"
          aria-label="硬件层"
          className="flex flex-wrap items-center gap-1.5"
        >
          {layers.map((layer) => {
            const selected = selectedProfile === layer;
            const count = Object.keys(keymap.profiles?.[layer]?.keys || {}).length;
            const isHwActive = layer === `fn${activeFn}`;
            return (
              <button
                key={layer}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => onSelectProfile(layer)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]",
                  selected
                    ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-text)] font-semibold"
                    : "border-[var(--border)] bg-[var(--surface-2)] text-[var(--text)] hover:border-[var(--accent)]"
                )}
              >
                <span>{LAYER_LABELS[layer] || layer}</span>
                {count > 0 && (
                  <span className="rounded-full bg-black/15 px-1.5 py-0.2 text-[11px]">
                    {count}
                  </span>
                )}
                {isHwActive && (
                  <span
                    className={cn(
                      "rounded-full px-1.5 py-0.2 text-[11px] font-semibold",
                      selected
                        ? "bg-white/25 text-inherit"
                        : "bg-[color-mix(in_srgb,var(--success)_18%,transparent)] text-[var(--success)]"
                    )}
                  >
                    当前
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <span
          className="hidden h-5 w-px bg-[var(--border)] sm:inline-block"
          aria-hidden="true"
        />

        <div className="flex items-center gap-1">
          <button
            type="button"
            aria-pressed={selectedProfile === "default"}
            onClick={() => onSelectProfile("default")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]",
              selectedProfile === "default"
                ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-text)] font-semibold"
                : "border-dashed border-[var(--border)] bg-[var(--surface)] text-[var(--text)] hover:border-[var(--accent)]"
            )}
          >
            <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            <span>全局默认</span>
            {Object.keys(keymap.profiles?.default?.keys || {}).length > 0 && (
              <span className="rounded-full bg-black/15 px-1.5 py-0.2 text-[11px]">
                {Object.keys(keymap.profiles?.default?.keys || {}).length}
              </span>
            )}
          </button>

          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                aria-label="全局默认说明"
                className="inline-flex h-7 w-7 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] cursor-pointer"
              >
                <HelpCircle className="h-4 w-4" aria-hidden="true" />
              </button>
            </TooltipTrigger>
            <TooltipContent>
              全局默认（Default Profile）独立于 Fn0：当 Fn0–Fn4
              任意层未单独配置某个控件时，将自动回退执行全局默认里的绑定。
            </TooltipContent>
          </Tooltip>
        </div>
      </div>

      <div className="flex items-center gap-2">
        {isHardwareLayer && selectedFn !== null ? (
          <Button
            variant={isAlreadyActive ? "outline" : "secondary"}
            size="sm"
            disabled={isSwitchingLayer || isAlreadyActive}
            onClick={() => onActivateLayer(selectedFn)}
          >
            <ArrowRightLeft className="h-3.5 w-3.5" aria-hidden="true" />
            {isAlreadyActive
              ? `当前已处于 Fn${selectedFn}`
              : `切换实时层到 Fn${selectedFn}`}
          </Button>
        ) : (
          <Badge variant="muted">兜底配置（不对应硬件层）</Badge>
        )}
      </div>
    </section>
  );
}
