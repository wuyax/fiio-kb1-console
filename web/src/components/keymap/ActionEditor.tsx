import * as React from "react";
import {
  AlertCircle,
  ArrowDown,
  ArrowUp,
  HelpCircle,
  Keyboard,
  Play,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ColorField } from "@/components/ui/color-field";
import { FieldLabel } from "@/components/ui/field-label";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  formatHotkeyForPlatform,
  hotkeyFromKeyboardEvent,
  usesCrossPlatformMod,
} from "@/lib/hotkey";
import { validateActionStep } from "@/lib/validation";
import { cn } from "@/lib/utils";
import {
  defaultParamsForSchema,
  hasAnyBinding,
  LAYER_LABELS,
  TRIGGER_SPECS,
  useWorkbenchStore,
} from "@/store/workbenchStore";
import type {
  ActionParamSpec,
  ActionSchema,
  ActionStep,
  HostPlatform,
  KeymapConfig,
  LayoutResponse,
  ProfileId,
  TriggerId,
} from "@/types/api";

interface ActionEditorProps {
  layout: LayoutResponse;
  actions: ActionSchema[];
  actionMap: Map<string, ActionSchema>;
  keymap: KeymapConfig;
  selectedProfile: ProfileId;
  selectedControlId: string;
  selectedTrigger: TriggerId;
  gesturesTiming: { long_press_ms: number; double_press_ms: number };
  hostPlatform?: HostPlatform;
  forceShowErrors: boolean;
  onTestStep: (step: ActionStep) => void;
  testingStepKey: string | null;
}

function ParamInputField({
  id,
  pname,
  pspec,
  value,
  errorText,
  forceShowError,
  hostPlatform,
  onChange,
}: {
  id: string;
  pname: string;
  pspec: ActionParamSpec;
  value: string | number | undefined;
  errorText?: string;
  forceShowError: boolean;
  hostPlatform?: HostPlatform;
  onChange: (val: string | number | undefined) => void;
}) {
  const [hasBlurred, setHasBlurred] = React.useState(false);
  const [recording, setRecording] = React.useState(false);
  const suppressSpaceClickRef = React.useRef(false);
  const suppressTimerRef = React.useRef<number | null>(null);

  React.useEffect(() => {
    return () => {
      if (suppressTimerRef.current !== null) {
        window.clearTimeout(suppressTimerRef.current);
      }
    };
  }, []);

  const label = pspec.title || pname;
  const helpText =
    pspec.format === "hotkey"
      ? pspec.description ||
        "点击「录制快捷键」后直接按下键盘组合键，也可手动输入或清空（支持 mod 跨平台主修饰，如 mod+c、cmd+shift+4、ctrl+tab）"
      : pspec.description ||
        (pspec.optional && !/可选|留空/.test(label)
          ? "可选参数，留空则使用默认行为"
          : undefined);

  if (pspec.type === "color") {
    return (
      <ColorField
        id={id}
        label={label}
        value={String(value ?? pspec.default ?? "#00BFFF")}
        forceShowError={forceShowError}
        hint={helpText}
        onChange={(hex) => onChange(hex)}
      />
    );
  }

  if (pspec.enum?.length) {
    const cur = String(value ?? pspec.default ?? pspec.enum[0]);
    return (
      <div className="flex flex-col gap-1">
        <FieldLabel htmlFor={id} label={label} help={helpText} />
        <Select value={cur} onValueChange={(v) => onChange(v)}>
          <SelectTrigger id={id}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {pspec.enum.map((opt) => (
              <SelectItem key={opt} value={opt}>
                {opt}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
    );
  }

  const errorId = `${id}-err`;
  const showError = Boolean(errorText) && (hasBlurred || forceShowError);
  const describedBy = showError ? errorId : undefined;

  if (pspec.type === "integer") {
    return (
      <div className="flex flex-col gap-1">
        <FieldLabel htmlFor={id} label={label} help={helpText} />
        <Input
          id={id}
          type="number"
          min={pspec.min ?? 0}
          max={pspec.max}
          step={1}
          required={!pspec.optional}
          value={value === undefined ? "" : String(value)}
          aria-invalid={showError ? "true" : "false"}
          aria-describedby={describedBy}
          className={cn(showError && "user-invalid-fallback")}
          onBlur={() => setHasBlurred(true)}
          onChange={(e) => {
            const raw = e.target.value;
            if (raw === "") onChange(pspec.optional ? undefined : "");
            else {
              const n = Number(raw);
              if (!Number.isNaN(n)) onChange(Math.trunc(n));
            }
          }}
        />
        {showError && (
          <div
            id={errorId}
            className="flex items-center gap-1 text-xs text-[var(--danger)]"
          >
            <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
            <span>{errorText}</span>
          </div>
        )}
      </div>
    );
  }

  if (pspec.format === "hotkey") {
    const rawStr = value === undefined ? "" : String(value);
    const activePlatform: HostPlatform = hostPlatform ?? "darwin";
    const platformPreview = formatHotkeyForPlatform(rawStr, activePlatform);
    const hasCrossPlatformMod = usesCrossPlatformMod(rawStr);

    return (
      <div className="flex flex-col gap-1 sm:col-span-2">
        <FieldLabel htmlFor={id} label={label} help={helpText} />
        <div className="flex flex-wrap items-center gap-2">
          <div className="min-w-[180px] flex-1">
            <Input
              id={id}
              type="text"
              required={!pspec.optional}
              placeholder={pspec.placeholder || "例如 mod+c / cmd+shift+4"}
              value={rawStr}
              aria-invalid={showError ? "true" : "false"}
              aria-describedby={describedBy}
              className={cn(showError && "user-invalid-fallback")}
              onBlur={() => setHasBlurred(true)}
              onChange={(e) => {
                const val = e.target.value;
                onChange(pspec.optional && val === "" ? undefined : val);
              }}
            />
          </div>
          <Button
            type="button"
            variant={recording ? "default" : "secondary"}
            size="sm"
            aria-pressed={recording}
            onClick={() => {
              if (suppressSpaceClickRef.current) {
                suppressSpaceClickRef.current = false;
                return;
              }
              setRecording((prev) => !prev);
            }}
            onBlur={() => {
              suppressSpaceClickRef.current = false;
              setRecording(false);
            }}
            onKeyDown={(e) => {
              if (!recording) return;
              e.preventDefault();
              e.stopPropagation();
              const combo = hotkeyFromKeyboardEvent(e);
              if (combo) {
                if (e.key === " " || e.code === "Space") {
                  suppressSpaceClickRef.current = true;
                }
                onChange(combo);
                setRecording(false);
                setHasBlurred(true);
              }
            }}
            onKeyUp={(e) => {
              if (suppressSpaceClickRef.current && (e.key === " " || e.code === "Space")) {
                e.preventDefault();
                e.stopPropagation();
                if (suppressTimerRef.current !== null) {
                  window.clearTimeout(suppressTimerRef.current);
                }
                suppressTimerRef.current = window.setTimeout(() => {
                  suppressSpaceClickRef.current = false;
                  suppressTimerRef.current = null;
                }, 0);
              }
            }}
          >
            <Keyboard className="h-3.5 w-3.5" aria-hidden="true" />
            {recording ? "请按下组合键…" : "录制快捷键"}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="清空快捷键"
            onClick={() => {
              onChange(pspec.optional ? undefined : "");
              setRecording(false);
              setHasBlurred(true);
            }}
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            清空
          </Button>
        </div>
        {platformPreview && (
          <div className="flex items-center gap-1.5 text-[11px] text-[var(--muted)]">
            <span>当前系统映射：</span>
            <code className="rounded bg-[var(--surface-2)] px-1.5 py-0.5 font-mono text-[var(--text)]">
              {platformPreview}
            </code>
            {hasCrossPlatformMod && <span>(跨平台主修饰)</span>}
          </div>
        )}
        {showError && (
          <div
            id={errorId}
            className="flex items-center gap-1 text-xs text-[var(--danger)]"
          >
            <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
            <span>{errorText}</span>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-1">
      <FieldLabel htmlFor={id} label={label} help={helpText} />
      <Input
        id={id}
        type={pspec.format === "url" ? "url" : "text"}
        required={!pspec.optional}
        placeholder={pspec.placeholder}
        value={value === undefined ? "" : String(value)}
        aria-invalid={showError ? "true" : "false"}
        aria-describedby={describedBy}
        className={cn(showError && "user-invalid-fallback")}
        onBlur={() => setHasBlurred(true)}
        onChange={(e) => {
          const val = e.target.value;
          onChange(
            pspec.optional && val === "" && pspec.default === undefined ? undefined : val
          );
        }}
      />
      {showError && (
        <div
          id={errorId}
          className="flex items-center gap-1 text-xs text-[var(--danger)]"
        >
          <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
          <span>{errorText}</span>
        </div>
      )}
    </div>
  );
}

export function ActionEditor({
  layout,
  actions,
  actionMap,
  keymap,
  selectedProfile,
  selectedControlId,
  selectedTrigger,
  gesturesTiming,
  hostPlatform,
  forceShowErrors,
  onTestStep,
  testingStepKey,
}: ActionEditorProps) {
  const {
    setSelectedTrigger,
    addActionStep,
    updateActionStep,
    removeActionStep,
    moveActionStep,
    restoreInheritedControl,
  } = useWorkbenchStore();

  const allControls = [...(layout.keys || []), ...(layout.consumer_keys || [])];
  const controlMeta = allControls.find((c) => c.id === selectedControlId);
  const controlLabel = controlMeta
    ? `${controlMeta.label} (${controlMeta.id})`
    : selectedControlId;
  const supportsGestures = controlMeta ? controlMeta.supports_gestures : false;

  const activeTrigger: TriggerId = supportsGestures ? selectedTrigger : "on_press";
  const binding = keymap.profiles?.[selectedProfile]?.keys?.[selectedControlId];
  const defaultBinding = keymap.profiles?.default?.keys?.[selectedControlId];
  const hasOwnBinding = hasAnyBinding(binding);
  const hasDefaultBinding = hasAnyBinding(defaultBinding);
  const isOverridingDefault =
    selectedProfile !== "default" && hasOwnBinding && hasDefaultBinding;

  const steps = binding?.[activeTrigger] || [];

  const supportedActions = React.useMemo(
    () => actions.filter((act) => act.supported !== false),
    [actions]
  );

  // 按 group 保序分组 (后端已按 组→order→name 排好), 同组连续, 空组归为未分组。
  const actionGroups = React.useMemo(() => {
    const groups = new Map<string, ActionSchema[]>();
    for (const act of supportedActions) {
      const label = act.group ?? "";
      const list = groups.get(label);
      if (list) list.push(act);
      else groups.set(label, [act]);
    }
    return Array.from(groups.entries());
  }, [supportedActions]);
  return (
    <Card aria-labelledby="editor-heading">
      <CardHeader>
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle id="editor-heading">控件动作步骤</CardTitle>
            {isOverridingDefault && (
              <Badge variant="accent">已覆盖全局默认</Badge>
            )}
          </div>
          <CardDescription>
            {LAYER_LABELS[selectedProfile] || selectedProfile} / {controlLabel}
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {selectedProfile !== "default" && hasOwnBinding && (
            <Button
              variant="outline"
              size="sm"
              onClick={() => restoreInheritedControl(selectedProfile, selectedControlId)}
            >
              <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
              {hasDefaultBinding ? "恢复继承默认" : "清空此控件"}
            </Button>
          )}
          <Button
            variant="default"
            size="sm"
            onClick={() => {
              if (!supportsGestures && selectedTrigger !== "on_press") {
                setSelectedTrigger("on_press");
              }
              addActionStep(supportedActions[0]);
            }}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            添加动作步骤
          </Button>
        </div>
      </CardHeader>

      <div className="flex flex-col gap-1.5">
        {supportsGestures ? (
          <>
            <div
              role="tablist"
              aria-label="触发手势"
              className="flex flex-wrap items-center gap-1.5"
            >
              {TRIGGER_SPECS.map((spec) => {
                const selected = spec.id === activeTrigger;
                const cnt = binding?.[spec.id]?.length || 0;
                return (
                  <button
                    key={spec.id}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    onClick={() => setSelectedTrigger(spec.id)}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]",
                      selected
                        ? "border-[var(--accent)] bg-[var(--accent)] text-[var(--accent-text)] font-semibold"
                        : "border-[var(--border)] bg-[var(--surface-2)] text-[var(--text)] hover:border-[var(--accent)]"
                    )}
                  >
                    <span>{spec.label}</span>
                    {cnt > 0 && (
                      <span className="rounded-full bg-black/15 px-1.5 py-0.2 text-[11px]">
                        {cnt}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            <p className="m-0 text-xs text-[var(--muted)]">
              宿主端手势识别：长按 ≥ {gesturesTiming.long_press_ms}ms · 双击间隔 ≤{" "}
              {gesturesTiming.double_press_ms}ms（整控件粒度覆盖全局默认）
            </p>
          </>
        ) : (
          <p className="m-0 text-xs text-[var(--muted)]">
            {controlMeta?.kind === "chord"
              ? "按住实体按键并旋转旋钮触发（自动抑制该键短/长按与普通旋钮输入；按住期间该键的短按将自动延后至松手触发）。"
              : selectedControlId.startsWith("knob.press_")
                ? "按压并旋转由宿主端实时识别，触发时将自动抑制旋钮按压的短/长按动作。"
                : "此输入控件为瞬时脉冲事件，仅支持单次触发。"}
          </p>
        )}
      </div>

      <div className="flex flex-col gap-3">
        {steps.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--border)] bg-[var(--surface-2)]/60 p-4 text-xs text-[var(--muted)]">
            {selectedProfile !== "default" &&
            !hasOwnBinding &&
            defaultBinding?.[activeTrigger]?.length ? (
              <span>
                当前层未对该控件配置绑定，正在继承「全局默认」中的{" "}
                <strong>{defaultBinding[activeTrigger]?.length}</strong>{" "}
                条动作步骤。点击右上角「+ 添加动作步骤」将在当前层完整覆盖此控件。
              </span>
            ) : (
              <span>当前触发手势暂无动作步骤，点击「+ 添加动作步骤」即可配置。</span>
            )}
          </div>
        ) : (
          steps.map((step, idx) => {
            const schema = actionMap.get(step.action);
            const isUnsupported = schema?.supported === false;
            const paramEntries = Object.entries(schema?.params || {});
            const paramErrors = validateActionStep(step, actionMap);
            const stepKey = `${selectedProfile}-${selectedControlId}-${activeTrigger}-${idx}`;

            return (
              <div
                key={stepKey}
                className="flex flex-col gap-3 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-[200px] flex-1 flex-nowarp items-center gap-1.5">
                    <Select
                      value={step.action}
                      onValueChange={(nextAction) => {
                        const def = actionMap.get(nextAction);
                        updateActionStep(idx, () => ({
                          action: nextAction,
                          params: defaultParamsForSchema(def),
                        }));
                      }}
                    >
                      <SelectTrigger aria-label={`第 ${idx + 1} 步动作类型`}>
                        {isUnsupported ? (
                          <SelectValue>
                            {schema ? `${schema.title} (${schema.name})` : step.action}
                          </SelectValue>
                        ) : (
                          <SelectValue />
                        )}
                      </SelectTrigger>
                      <SelectContent>
                        {actionGroups.map(([label, items], gi) => (
                          <SelectGroup key={label || ("ungrouped-" + items[0]?.name) || ""}>
                            {gi > 0 && (
                              <SelectSeparator className="mx-2 my-1 h-px shrink-0 bg-[var(--border)]" />
                            )}
                            {label && (
                              <SelectLabel className="px-2.5 py-1.5 text-xs font-semibold text-[var(--muted)]">
                                {label}
                              </SelectLabel>
                            )}
                            {items.map((act) => (
                              <SelectItem key={act.name} value={act.name}>
                                {act.title} ({act.name})
                              </SelectItem>
                            ))}
                          </SelectGroup>
                        ))}
                      </SelectContent>
                    </Select>
                    {isUnsupported && (
                      <Badge variant="warning" className="shrink-0">
                        仅 macOS 可用
                      </Badge>
                    )}
                    {schema?.description && (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <button
                            type="button"
                            aria-label={`${schema.title}说明`}
                            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-[var(--muted)] hover:bg-[var(--surface)] hover:text-[var(--text)] cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[var(--accent)]"
                          >
                            <HelpCircle className="h-4 w-4" aria-hidden="true" />
                          </button>
                        </TooltipTrigger>
                        <TooltipContent>{schema.description}</TooltipContent>
                      </Tooltip>
                    )}
                  </div>

                  <div className="flex items-center gap-1">
                    <Button
                      variant="outline"
                      size="xs"
                      aria-label={`上移第 ${idx + 1} 步`}
                      disabled={idx === 0}
                      onClick={() => moveActionStep(idx, -1)}
                    >
                      <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="outline"
                      size="xs"
                      aria-label={`下移第 ${idx + 1} 步`}
                      disabled={idx === steps.length - 1}
                      onClick={() => moveActionStep(idx, 1)}
                    >
                      <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="secondary"
                      size="xs"
                      disabled={testingStepKey === stepKey}
                      onClick={() => onTestStep(step)}
                    >
                      <Play className="h-3 w-3" aria-hidden="true" />
                      {testingStepKey === stepKey ? "执行中" : "试跑"}
                    </Button>
                    <Button
                      variant="danger"
                      size="xs"
                      aria-label={`删除第 ${idx + 1} 步`}
                      onClick={() => removeActionStep(idx)}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      删除
                    </Button>
                  </div>
                </div>

                {paramEntries.length > 0 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 items-start gap-2.5">
                    {paramEntries.map(([pname, pspec]) => (
                      <ParamInputField
                        key={pname}
                        id={`act-${idx}-${pname}`}
                        pname={pname}
                        pspec={pspec}
                        value={step.params?.[pname] ?? pspec.default}
                        errorText={paramErrors[pname]}
                        forceShowError={forceShowErrors}
                        hostPlatform={hostPlatform}
                        onChange={(nextVal) => {
                          updateActionStep(idx, (cur) => {
                            const nextParams = { ...(cur.params || {}) };
                            if (nextVal === undefined) delete nextParams[pname];
                            else nextParams[pname] = nextVal;
                            return { ...cur, params: nextParams };
                          });
                        }}
                      />
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </Card>
  );
}
