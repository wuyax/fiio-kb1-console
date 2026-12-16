import {
  Laptop,
  Moon,
  Radio,
  RotateCcw,
  Save,
  Sun,
  Usb,
} from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import type { StreamStatus } from "@/hooks/useEventStream";
import type { ThemePreference } from "@/hooks/useTheme";
import { cn } from "@/lib/utils";
import type { RuntimeState } from "@/types/api";

const MEDIA_LABELS: Record<string, string> = {
  playing: "播放中",
  paused: "已暂停",
  stopped: "已停止",
};

interface TopbarProps {
  runtimeState?: RuntimeState;
  streamStatus: StreamStatus;
  dirty: boolean;
  isSaving: boolean;
  onSave: () => void;
  onDiscard: () => void;
  themePreference: ThemePreference;
  systemDark: boolean;
  onThemeChange: (pref: ThemePreference) => void;
}

export function Topbar({
  runtimeState,
  streamStatus,
  dirty,
  isSaving,
  onSave,
  onDiscard,
  themePreference,
  systemDark,
  onThemeChange,
}: TopbarProps) {
  const mediaState = runtimeState?.media?.state || "stopped";
  const rgb = runtimeState?.led_status_color;
  const ledCss =
    Array.isArray(rgb) && rgb.length === 3
      ? `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`
      : "var(--kb-led-color)";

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

  return (
    <header className="flex flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--surface)] px-4 py-3 shadow-xs">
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

          <Badge variant="neutral">
            硬件层: Fn{runtimeState?.active_fn ?? 0}
          </Badge>

          <Badge variant="neutral">
            <span
              className="inline-block h-2.5 w-2.5 rounded-full border border-black/20"
              style={{
                backgroundColor: ledCss,
                boxShadow: `0 0 8px ${ledCss}`,
              }}
              aria-hidden="true"
            />
            媒体: {MEDIA_LABELS[mediaState] || mediaState}
            {runtimeState?.media?.app ? ` (${runtimeState.media.app})` : ""}
          </Badge>

          <Badge variant={streamStatus === "connected" ? "success" : "warning"}>
            <Radio className="h-3.5 w-3.5" aria-hidden="true" />
            {streamStatus === "connected"
              ? "实时已连"
              : streamStatus === "connecting"
                ? "连接中"
                : "重连中"}
          </Badge>

          <div
            role="radiogroup"
            aria-label="外观主题"
            className="inline-flex items-center rounded-lg border border-[var(--border)] bg-[var(--surface-2)] p-0.5"
          >
            {themeOptions.map((opt) => {
              const Icon = opt.icon;
              const selected = themePreference === opt.id;
              return (
                <Tooltip key={opt.id}>
                  <TooltipTrigger asChild>
                    <button
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      aria-label={opt.tooltip}
                      onClick={() => onThemeChange(opt.id)}
                      className={cn(
                        "inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium cursor-pointer transition-colors focus-visible:outline-2 focus-visible:outline-[var(--accent)]",
                        selected
                          ? "bg-[var(--surface)] text-[var(--text)] shadow-xs"
                          : "text-[var(--muted)] hover:text-[var(--text)]"
                      )}
                    >
                      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                      <span className="hidden sm:inline">{opt.label}</span>
                    </button>
                  </TooltipTrigger>
                  <TooltipContent>{opt.tooltip}</TooltipContent>
                </Tooltip>
              );
            })}
          </div>
        </div>
      </div>

      {dirty && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_10%,var(--surface))] px-3 py-2"
        >
          <span className="text-xs font-medium text-[var(--accent)]">
            键位或灯效规则有未保存修改，保存后将写入 keymap.yaml 并立即热重载。
          </span>
          <div className="flex items-center gap-2">
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button variant="ghost" size="sm">
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  放弃修改
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogTitle>确认放弃未保存的修改？</AlertDialogTitle>
                <AlertDialogDescription>
                  将恢复到上次保存到 keymap.yaml 的配置，当前未保存的键位与灯效更改会丢失。
                </AlertDialogDescription>
                <AlertDialogFooter>
                  <AlertDialogCancel>继续编辑</AlertDialogCancel>
                  <AlertDialogAction onClick={onDiscard}>
                    确认放弃
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>

            <Button
              variant="default"
              size="sm"
              disabled={isSaving}
              onClick={onSave}
            >
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              {isSaving ? "保存中…" : "保存并热重载"}
            </Button>
          </div>
        </div>
      )}
    </header>
  );
}
