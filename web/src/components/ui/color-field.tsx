import * as React from "react";
import { AlertCircle } from "lucide-react";
import { HEX_COLOR_RE, isValidHexColor } from "@/lib/validation";
import { cn } from "@/lib/utils";
import { Input } from "./input";

interface ColorFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  forceShowError?: boolean;
  hint?: string;
}

export function ColorField({
  id,
  label,
  value,
  onChange,
  forceShowError = false,
  hint = "格式: #RRGGBB（例如 #00FF00）",
}: ColorFieldProps) {
  const [hasBlurred, setHasBlurred] = React.useState(false);
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;

  const valid = isValidHexColor(value);
  const showError = !valid && (hasBlurred || forceShowError);
  const pickerHex = valid ? value : "#00FF00";

  const describedBy = showError ? `${hintId} ${errorId}` : hintId;

  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-semibold text-[var(--text)]">
        {label}
      </label>
      <span id={hintId} className="text-xs text-[var(--muted)]">
        {hint}
      </span>
      <div className="grid grid-cols-[2.5rem_minmax(0,1fr)] items-center gap-1.5">
        <input
          type="color"
          aria-label={`${label} 颜色选择器`}
          value={pickerHex}
          onChange={(e) => {
            onChange(e.target.value.toUpperCase());
          }}
          className="h-9 w-10 cursor-pointer rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5"
        />
        <Input
          id={id}
          type="text"
          required
          pattern={HEX_COLOR_RE.source}
          placeholder="#00FF00"
          value={value}
          aria-invalid={showError ? "true" : "false"}
          aria-describedby={describedBy}
          className={cn(showError && "user-invalid-fallback")}
          onBlur={() => setHasBlurred(true)}
          onChange={(e) => onChange(e.target.value)}
        />
      </div>
      {showError && (
        <div
          id={errorId}
          className="flex items-center gap-1 text-xs text-[var(--danger)]"
        >
          <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
          <span>请输入 #RRGGBB 六位十六进制颜色。</span>
        </div>
      )}
    </div>
  );
}
