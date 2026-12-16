import { Lightbulb, Plus, Sparkles, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ColorField } from "@/components/ui/color-field";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { LAYER_LABELS, useWorkbenchStore } from "@/store/workbenchStore";
import type { KeymapConfig, LayerId, MediaPlayState, RuntimeState } from "@/types/api";

const MEDIA_OPTIONS: Array<{ value: MediaPlayState; label: string }> = [
  { value: "playing", label: "播放中 (playing)" },
  { value: "paused", label: "已暂停 (paused)" },
  { value: "stopped", label: "已停止 (stopped)" },
];

interface LedRulesPanelProps {
  keymap: KeymapConfig;
  layers: LayerId[];
  runtimeState?: RuntimeState;
  forceShowErrors: boolean;
  onPreviewLed: (color: string) => void;
}

export function LedRulesPanel({
  keymap,
  layers,
  runtimeState,
  forceShowErrors,
  onPreviewLed,
}: LedRulesPanelProps) {
  const { addLedRule, updateLedRule, removeLedRule } = useWorkbenchStore();
  const rules = keymap.led || [];

  const rgb = runtimeState?.led_status_color;
  const currentHex =
    Array.isArray(rgb) && rgb.length === 3
      ? `#${rgb.map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase()}`
      : "#000000";

  return (
    <Card aria-labelledby="led-heading">
      <CardHeader>
        <div>
          <CardTitle id="led-heading">媒体 / 层灯效规则</CardTitle>
          <CardDescription>
            按播放状态与当前 Fn 层匹配常驻背光；同时指定媒体状态与 Fn 层的规则优先级更高。
          </CardDescription>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="neutral">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full border border-black/20"
              style={{ backgroundColor: currentHex }}
              aria-hidden="true"
            />
            当前灯色 {currentHex}
          </Badge>
          <Button variant="secondary" size="sm" onClick={addLedRule}>
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            添加灯效规则
          </Button>
        </div>
      </CardHeader>

      {rules.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--surface-2)]/60 p-4 text-xs text-[var(--muted)]">
          暂无灯效规则，将始终使用全局设置中的 idle_color。
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {rules.map((rule, idx) => (
            <div
              key={idx}
              className="grid grid-cols-1 md:grid-cols-[1fr_1fr_1.4fr_auto] items-end gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"
            >
              <div className="flex flex-col gap-1">
                <label
                  htmlFor={`led-media-${idx}`}
                  className="text-xs font-semibold text-[var(--text)]"
                >
                  媒体播放状态
                </label>
                <Select
                  value={rule.when?.media || "playing"}
                  onValueChange={(val) =>
                    updateLedRule(idx, (cur) => ({
                      ...cur,
                      when: { ...(cur.when || {}), media: val as MediaPlayState },
                    }))
                  }
                >
                  <SelectTrigger id={`led-media-${idx}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {MEDIA_OPTIONS.map((opt) => (
                      <SelectItem key={opt.value} value={opt.value}>
                        {opt.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <div className="flex flex-col gap-1">
                <label
                  htmlFor={`led-layer-${idx}`}
                  className="text-xs font-semibold text-[var(--text)]"
                >
                  限定硬件层（可选）
                </label>
                <Select
                  value={rule.when?.layer || "__all__"}
                  onValueChange={(val) =>
                    updateLedRule(idx, (cur) => {
                      const nextWhen = { ...(cur.when || {}) };
                      if (val === "__all__") delete nextWhen.layer;
                      else nextWhen.layer = val as LayerId;
                      return { ...cur, when: nextWhen };
                    })
                  }
                >
                  <SelectTrigger id={`led-layer-${idx}`}>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__all__">全部硬件层</SelectItem>
                    {layers.map((layer) => (
                      <SelectItem key={layer} value={layer}>
                        {LAYER_LABELS[layer] || layer}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              <ColorField
                id={`led-color-${idx}`}
                label="目标灯色"
                value={rule.color || "#00FF00"}
                forceShowError={forceShowErrors}
                onChange={(color) =>
                  updateLedRule(idx, (cur) => ({ ...cur, color }))
                }
              />

              <div className="flex items-center gap-1.5">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => onPreviewLed(rule.color)}
                >
                  <Lightbulb className="h-3.5 w-3.5" aria-hidden="true" />
                  试灯
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  aria-label={`删除第 ${idx + 1} 条灯效规则`}
                  onClick={() => removeLedRule(idx)}
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                  删除
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="flex items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)]/60 px-3 py-2 text-xs text-[var(--muted)]">
        <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" aria-hidden="true" />
        <span>
          修改灯效规则后请点击顶部「保存并热重载」，「试灯」会向 KB1 下发 1.5 秒临时闪灯预览。
        </span>
      </div>
    </Card>
  );
}
