import { isValidHotkey } from "@/lib/hotkey";
import type {
  ActionSchema,
  ActionStep,
  DictationLedConfig,
  HotSettingsPatch,
  KeymapConfig,
  TriggerId,
} from "@/types/api";

export const DEFAULT_DICTATION_LED: DictationLedConfig = {
  enabled: false,
  active_color: "#FF3B30",
  end_flash_enabled: false,
  end_flash_color: "#34C759",
  end_flash_ms: 400,
};

export const HEX_COLOR_RE = /^#[0-9A-Fa-f]{6}$/;

export function isValidHexColor(value: string): boolean {
  return HEX_COLOR_RE.test(value);
}

export function isValidHttpUrl(value: string): boolean {
  const trimmed = value.trim();
  if (!trimmed || /\s/.test(trimmed) || /^https?:\/\/\//i.test(trimmed)) {
    return false;
  }
  try {
    const parsed = new URL(trimmed);
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      Boolean(parsed.hostname)
    );
  } catch {
    return false;
  }
}

export function validateActionStep(
  step: ActionStep,
  schemaMap: Map<string, ActionSchema>
): Record<string, string> {
  const errors: Record<string, string> = {};
  const def = schemaMap.get(step.action);
  if (!def) {
    errors._action = `未知动作: ${step.action}`;
    return errors;
  }

  for (const [pname, pspec] of Object.entries(def.params || {})) {
    const rawVal = step.params?.[pname];
    const raw = rawVal === undefined ? pspec.default : rawVal;
    const strVal = raw === undefined || raw === null ? "" : String(raw).trim();

    if (!pspec.optional && strVal === "") {
      errors[pname] = "此参数不能为空。";
      continue;
    }
    if (strVal === "" && pspec.optional) {
      continue;
    }
    if (pspec.type === "color" && !isValidHexColor(strVal)) {
      errors[pname] = "请输入 #RRGGBB 六位十六进制颜色。";
    } else if (pspec.type === "integer") {
      const n = Number(raw);
      if (typeof raw === "boolean" || !Number.isInteger(n)) {
        errors[pname] = "请输入有效整数。";
      } else if (pspec.min !== undefined && n < pspec.min) {
        errors[pname] =
          pspec.max !== undefined
            ? `请输入 ${pspec.min} ~ ${pspec.max} 之间的整数。`
            : `不能小于 ${pspec.min}。`;
      } else if (pspec.max !== undefined && n > pspec.max) {
        errors[pname] =
          pspec.min !== undefined
            ? `请输入 ${pspec.min} ~ ${pspec.max} 之间的整数。`
            : `不能大于 ${pspec.max}。`;
      } else if (pspec.min === undefined && n < 0) {
        errors[pname] = "请输入有效非负整数。";
      }
    } else if (pspec.enum && !pspec.enum.includes(strVal)) {
      errors[pname] = "请选择有效枚举值。";
    } else if (pspec.format === "hotkey" && !isValidHotkey(strVal)) {
      errors[pname] = "请输入有效快捷键（如 mod+c、cmd+shift+4、ctrl+tab、space、f12）。";
    } else if (pspec.format === "url" && !isValidHttpUrl(strVal)) {
      errors[pname] = "请输入有效的 http:// 或 https:// 网址。";
    }
  }
  return errors;
}

export function validateDictationLed(
  cfg?: DictationLedConfig
): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!cfg) return errors;
  if (!isValidHexColor(cfg.active_color || "")) {
    errors.active_color = "请输入 #RRGGBB 六位十六进制颜色。";
  }
  if (!isValidHexColor(cfg.end_flash_color || "")) {
    errors.end_flash_color = "请输入 #RRGGBB 六位十六进制颜色。";
  }
  if (
    typeof cfg.end_flash_ms !== "number" ||
    !Number.isInteger(cfg.end_flash_ms) ||
    cfg.end_flash_ms < 100 ||
    cfg.end_flash_ms > 5000
  ) {
    errors.end_flash_ms = "请输入 100 ~ 5000 之间的整数。";
  }
  return errors;
}

export function validateKeymapDraft(
  keymap: KeymapConfig,
  schemaMap: Map<string, ActionSchema>
): string[] {
  const issues: string[] = [];
  const triggers: TriggerId[] = ["on_press", "on_long_press", "on_double_press"];

  for (const [profileId, profile] of Object.entries(keymap.profiles || {})) {
    for (const [controlId, binding] of Object.entries(profile.keys || {})) {
      for (const trig of triggers) {
        const list = binding[trig] || [];
        list.forEach((step, idx) => {
          const errs = validateActionStep(step, schemaMap);
          if (Object.keys(errs).length > 0) {
            issues.push(
              `${profileId} / ${controlId} / ${trig} 第 ${idx + 1} 步参数无效`
            );
          }
        });
      }
    }
  }

  (keymap.led || []).forEach((rule, idx) => {
    if (!isValidHexColor(rule.color || "")) {
      issues.push(`灯效规则第 ${idx + 1} 条颜色无效（需要 #RRGGBB）`);
    }
  });

  const dictationErrs = validateDictationLed(keymap.dictation_led);
  if (dictationErrs.active_color) {
    issues.push("语音输入灯光：进行中灯色无效（需要 #RRGGBB）");
  }
  if (dictationErrs.end_flash_color) {
    issues.push("语音输入灯光：结束闪灯颜色无效（需要 #RRGGBB）");
  }
  if (dictationErrs.end_flash_ms) {
    issues.push("语音输入灯光：结束闪灯时长需为 100 ~ 5000 之间的整数");
  }

  return issues;
}

export function validateHotSettings(patch: HotSettingsPatch): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!patch.media.apps.length) {
    errors.apps = "至少保留一个媒体应用名称。";
  }
  if (
    Number.isNaN(patch.media.poll_interval_s) ||
    patch.media.poll_interval_s < 0.2 ||
    patch.media.poll_interval_s > 30
  ) {
    errors.poll_interval_s = "轮询间隔需在 0.2 ~ 30 秒之间。";
  }
  if (!isValidHexColor(patch.led.idle_color)) {
    errors.idle_color = "请输入 #RRGGBB 六位十六进制颜色。";
  }
  if (
    !Number.isInteger(patch.gestures.long_press_ms) ||
    patch.gestures.long_press_ms < 100 ||
    patch.gestures.long_press_ms > 5000
  ) {
    errors.long_press_ms = "长按阈值需为 100 ~ 5000 之间的整数。";
  }
  if (
    !Number.isInteger(patch.gestures.double_press_ms) ||
    patch.gestures.double_press_ms < 100 ||
    patch.gestures.double_press_ms > 2000
  ) {
    errors.double_press_ms = "双击窗口需为 100 ~ 2000 之间的整数。";
  }
  return errors;
}
