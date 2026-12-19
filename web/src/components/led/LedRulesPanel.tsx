import * as React from "react";
import { AlertCircle, Lightbulb, Mic, Plus, Sparkles, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ColorField } from "@/components/ui/color-field";
import { FieldLabel } from "@/components/ui/field-label";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { DEFAULT_DICTATION_LED, validateDictationLed } from "@/lib/validation";
import { LAYER_LABELS, useWorkbenchStore } from "@/store/workbenchStore";
import type { KeymapConfig, LayerId, MediaPlayState, RuntimeState } from "@/types/api";

const MEDIA_OPTIONS: Array<{ value: MediaPlayState; label: string }> = [
  { value: "playing", label: "播放中 (playing)" },
  { value: "paused", label: "已暂停 (paused)" },
  { value: "stopped", label: "已停止 (stopped)" },
];

interface ToggleSwitchProps {
  id: string;
  label: string;
  description?: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
}

function ToggleSwitch({
  id,
  label,
  description,
  checked,
  onCheckedChange,
}: ToggleSwitchProps) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] px-3 py-2.5">
      <div className="flex flex-col gap-0.5">
        <label htmlFor={id} className="text-sm font-medium text-[var(--text)] cursor-pointer">
          {label}
        </label>
        {description && <span className="text-xs text-[var(--muted)]">{description}</span>}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onCheckedChange(!checked)}
        className={cn(
          "relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]",
          checked
            ? "border-[var(--accent)] bg-[var(--accent)]"
            : "border-[var(--border)] bg-[var(--surface)]"
        )}
      >
        <span
          className={cn(
            "pointer-events-none inline-block h-4 w-4 rounded-full bg-white shadow-xs transition-transform",
            checked ? "translate-x-5" : "translate-x-1"
          )}
        />
      </button>
    </div>
  );
}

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
  const { addLedRule, updateLedRule, removeLedRule, updateDictationLed } =
    useWorkbenchStore();
  const [msBlurred, setMsBlurred] = React.useState(false);
  const rules = keymap.led || [];

  const rgb = runtimeState?.led_status_color;
  const currentHex =
    Array.isArray(rgb) && rgb.length === 3
      ? `#${rgb.map((v) => v.toString(16).padStart(2, "0")).join("").toUpperCase()}`
      : "#000000";

  const isDarwin = runtimeState?.host?.platform === "darwin";
  const dictationCfg = {
    ...DEFAULT_DICTATION_LED,
    ...(keymap.dictation_led || {}),
  };
  const dictationErrors = validateDictationLed(dictationCfg);
  const showMsError = Boolean(dictationErrors.end_flash_ms) && (msBlurred || forceShowErrors);
  const dictationActive = Boolean(runtimeState?.dictation?.active);

  return (
    <div className="flex flex-col gap-4">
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
                className="grid grid-cols-1 md:grid-cols-[1fr_1fr_1.4fr_auto] items-start gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"
              >
                <div className="flex flex-col gap-1">
                  <FieldLabel htmlFor={`led-media-${idx}`} label="媒体播放状态" />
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
                  <FieldLabel htmlFor={`led-layer-${idx}`} label="限定硬件层（可选）" />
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

                <div className="flex items-center gap-1.5 md:mt-5">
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
            修改灯效规则后请点击底部「保存并热重载」，「试灯」会向 KB1 下发 1.5 秒临时闪灯预览。
          </span>
        </div>
      </Card>

      {isDarwin && (
        <Card aria-labelledby="dictation-led-heading">
          <CardHeader>
            <div>
              <CardTitle id="dictation-led-heading" className="flex items-center gap-2">
                <Mic className="h-4 w-4 text-[var(--accent)]" aria-hidden="true" />
                语音输入灯光（仅 macOS）
              </CardTitle>
              <CardDescription>
                触发 macos.dictation 后立即点亮听写灯色，并结合 CoreAudio 麦克风状态在听写结束时自动恢复常规灯效；优先级高于媒体 / 层规则。
              </CardDescription>
            </div>
            <Badge variant={dictationActive ? "accent" : "muted"}>
              <span
                className={cn(
                  "inline-block h-2 w-2 rounded-full",
                  dictationActive ? "bg-[var(--accent)]" : "bg-[var(--muted)]/50"
                )}
                aria-hidden="true"
              />
              {dictationActive ? "听写进行中" : "听写空闲"}
            </Badge>
          </CardHeader>

          <div className="flex flex-col gap-3">
            <ToggleSwitch
              id="dictation-led-enabled"
              label="启用听写进行中灯色"
              description="开启后，触发语音听写期间小键盘保持亮起下方设置的进行中灯色"
              checked={dictationCfg.enabled}
              onCheckedChange={(enabled) =>
                updateDictationLed((cur) => ({ ...cur, enabled }))
              }
            />

            <div className="grid grid-cols-1 md:grid-cols-[1fr_auto] items-start gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3">
              <ColorField
                id="dictation-active-color"
                label="进行中灯色"
                value={dictationCfg.active_color}
                forceShowError={forceShowErrors}
                onChange={(active_color) =>
                  updateDictationLed((cur) => ({ ...cur, active_color }))
                }
              />
              <div className="flex items-center md:mt-5">
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => onPreviewLed(dictationCfg.active_color)}
                >
                  <Lightbulb className="h-3.5 w-3.5" aria-hidden="true" />
                  试灯
                </Button>
              </div>
            </div>

            <ToggleSwitch
              id="dictation-end-flash-enabled"
              label="启用结束提示闪灯"
              description="听写确认收音后结束时，先闪一次结束提示色再恢复原有灯效"
              checked={dictationCfg.end_flash_enabled}
              onCheckedChange={(end_flash_enabled) =>
                updateDictationLed((cur) => ({ ...cur, end_flash_enabled }))
              }
            />

            <div className="grid grid-cols-1 md:grid-cols-2 items-start gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3">
              <ColorField
                id="dictation-end-flash-color"
                label="结束闪灯颜色"
                value={dictationCfg.end_flash_color}
                forceShowError={forceShowErrors}
                onChange={(end_flash_color) =>
                  updateDictationLed((cur) => ({ ...cur, end_flash_color }))
                }
              />
              <div className="flex flex-col gap-1">
                <FieldLabel
                  htmlFor="dictation-end-flash-ms"
                  label="结束闪灯时长 (ms)"
                  help="范围 100 ~ 5000 毫秒"
                />
                <Input
                  id="dictation-end-flash-ms"
                  type="number"
                  min={100}
                  max={5000}
                  step={1}
                  required
                  value={
                    dictationCfg.end_flash_ms === undefined
                      ? ""
                      : String(dictationCfg.end_flash_ms)
                  }
                  aria-invalid={showMsError ? "true" : "false"}
                  aria-describedby={showMsError ? "dictation-end-flash-ms-error" : undefined}
                  className={cn(showMsError && "user-invalid-fallback")}
                  onBlur={() => setMsBlurred(true)}
                  onChange={(e) => {
                    const raw = e.target.value;
                    updateDictationLed((cur) => ({
                      ...cur,
                      end_flash_ms:
                        raw === "" ? ("" as unknown as number) : Number(raw),
                    }));
                  }}
                />
                {showMsError && (
                  <div
                    id="dictation-end-flash-ms-error"
                    className="flex items-center gap-1 text-xs text-[var(--danger)]"
                  >
                    <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
                    <span>{dictationErrors.end_flash_ms}</span>
                  </div>
                )}
              </div>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
