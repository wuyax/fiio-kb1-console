import {
  Laptop,
  Moon,
  Radio,
  Sun,
  Usb,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
} from "@/components/ui/select";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { StreamStatus } from "@/hooks/useEventStream";
import type { ThemePreference } from "@/hooks/useTheme";
import type { RuntimeState } from "@/types/api";

interface TopbarProps {
  runtimeState?: RuntimeState;
  streamStatus: StreamStatus;
  themePreference: ThemePreference;
  systemDark: boolean;
  onThemeChange: (pref: ThemePreference) => void;
}

export function Topbar({
  runtimeState,
  streamStatus,
  themePreference,
  systemDark,
  onThemeChange,
}: TopbarProps) {
  const themeOptions: Array<{
    id: ThemePreference;
    label: string;
    icon: typeof Sun;
    tooltip: string;
  }> = [
    {
      id: "system",
      label: "跟随系统",
      icon: Laptop,
      tooltip: `跟随系统（当前${systemDark ? "深色" : "浅色"}）`,
    },
    {
      id: "light",
      label: "浅色",
      icon: Sun,
      tooltip: "固定浅色外观",
    },
    {
      id: "dark",
      label: "深色",
      icon: Moon,
      tooltip: "固定深色外观",
    },
  ];

  const currentTheme =
    themeOptions.find((opt) => opt.id === themePreference) || themeOptions[0];
  const CurrentThemeIcon = currentTheme.icon;

  return (
    <header className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] px-4 py-3 shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="m-0 text-lg font-bold tracking-tight text-[var(--text)]">
            FiiO KB1 控制台
          </h1>
          <p className="m-0 text-xs text-[var(--muted)]">
            宿主端控制器 · Fn0–Fn4 硬件层 · SSE 实时联动
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2" aria-label="设备与运行状态">
          <Badge variant={runtimeState?.device_mode === "real" ? "success" : "muted"}>
            <Usb className="h-3.5 w-3.5" aria-hidden="true" />
            {runtimeState
              ? runtimeState.device_mode === "real"
                ? "KB1 已连接"
                : "模拟设备"
              : "连接中"}
          </Badge>

          {streamStatus === "reconnecting" && (
            <Badge variant="warning">
              <Radio className="h-3.5 w-3.5" aria-hidden="true" />
              重连中
            </Badge>
          )}

          <Select
            value={themePreference}
            onValueChange={(v) => onThemeChange(v as ThemePreference)}
          >
            <Tooltip>
              <TooltipTrigger asChild>
                <SelectTrigger
                  aria-label="外观主题"
                  className="h-8 w-auto gap-1 rounded-lg bg-[var(--surface-2)] px-2 text-xs"
                >
                  <span className="inline-flex items-center">
                    <CurrentThemeIcon className="h-3.5 w-3.5" aria-hidden="true" />
                  </span>
                </SelectTrigger>
              </TooltipTrigger>
              <TooltipContent>{currentTheme.tooltip}</TooltipContent>
            </Tooltip>
            <SelectContent align="end" className="min-w-[8.5rem]">
              {themeOptions.map((opt) => {
                const Icon = opt.icon;
                return (
                  <SelectItem key={opt.id} value={opt.id}>
                    <span className="inline-flex items-center gap-2">
                      <Icon className="h-3.5 w-3.5 text-[var(--muted)]" aria-hidden="true" />
                      <span>{opt.label}</span>
                    </span>
                  </SelectItem>
                );
              })}
            </SelectContent>
          </Select>
        </div>
      </div>
    </header>
  );
}
