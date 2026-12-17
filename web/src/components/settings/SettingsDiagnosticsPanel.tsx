import * as React from "react";
import {
  Activity,
  AlertCircle,
  ArrowDown,
  ArrowUp,
  Cpu,
  Plus,
  RefreshCw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Trash2,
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
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { validateHotSettings } from "@/lib/validation";
import { cn } from "@/lib/utils";
import type {
  DevicesResponse,
  HotSettingsPatch,
  RuntimeState,
  SettingsConfig,
} from "@/types/api";

interface SettingsDiagnosticsPanelProps {
  settings?: SettingsConfig;
  devices?: DevicesResponse;
  runtimeState?: RuntimeState;
  isSavingSettings: boolean;
  isReconnecting: boolean;
  onSaveSettings: (patch: HotSettingsPatch) => void;
  onReconnectDevice: () => void;
  onRefreshDevices: () => void;
}

export function SettingsDiagnosticsPanel({
  settings,
  devices,
  runtimeState,
  isSavingSettings,
  isReconnecting,
  onSaveSettings,
  onReconnectDevice,
  onRefreshDevices,
}: SettingsDiagnosticsPanelProps) {
  const [apps, setApps] = React.useState<string[]>(["Music", "Spotify"]);
  const [newAppName, setNewAppName] = React.useState("");
  const [pollInterval, setPollInterval] = React.useState("1.0");
  const [idleColor, setIdleColor] = React.useState("#000000");
  const [longPressMs, setLongPressMs] = React.useState("450");
  const [doublePressMs, setDoublePressMs] = React.useState("300");
  const [logLevel, setLogLevel] = React.useState<"DEBUG" | "INFO" | "WARNING" | "ERROR">("INFO");
  const [touchedFields, setTouchedFields] = React.useState<Record<string, boolean>>({});
  const [submitAttempted, setSubmitAttempted] = React.useState(false);

  React.useEffect(() => {
    if (!settings) return;
    setApps(settings.media.apps);
    setPollInterval(String(settings.media.poll_interval_s));
    setIdleColor(settings.led.idle_color);
    setLongPressMs(String(settings.gestures.long_press_ms));
    setDoublePressMs(String(settings.gestures.double_press_ms));
    setLogLevel(settings.log.level);
    setTouchedFields({});
    setSubmitAttempted(false);
  }, [settings]);

  const currentPatch: HotSettingsPatch = {
    media: {
      apps,
      poll_interval_s: Number(pollInterval),
    },
    led: {
      idle_color: idleColor,
    },
    gestures: {
      long_press_ms: Number(longPressMs),
      double_press_ms: Number(doublePressMs),
    },
    log: {
      level: logLevel,
    },
  };

  const errors = validateHotSettings(currentPatch);
  const showFieldError = (field: string) =>
    Boolean(errors[field]) && (Boolean(touchedFields[field]) || submitAttempted);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitAttempted(true);
    if (Object.keys(errors).length > 0) return;
    onSaveSettings(currentPatch);
  };

  const addApp = () => {
    const trimmed = newAppName.trim();
    if (!trimmed || apps.includes(trimmed)) {
      setNewAppName("");
      return;
    }
    setApps([...apps, trimmed]);
    setNewAppName("");
  };

  const moveApp = (idx: number, delta: -1 | 1) => {
    const target = idx + delta;
    if (target < 0 || target >= apps.length) return;
    const next = [...apps];
    const [item] = next.splice(idx, 1);
    next.splice(target, 0, item);
    setApps(next);
  };

  const recent = (runtimeState?.last_actions || []).slice().reverse();

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      <Card aria-labelledby="settings-heading">
        <CardHeader>
          <div>
            <CardTitle id="settings-heading">可调全局设置（热重载）</CardTitle>
            <CardDescription>
              保存后立即写入 settings.yaml 并在宿主引擎生效，无需重启守护进程。
            </CardDescription>
          </div>
        </CardHeader>

        <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <FieldLabel
              htmlFor="new-media-app"
              label="媒体状态监听应用优先级"
              help="排在最前的正在运行播放器优先"
            />
            <div className="flex flex-col gap-1.5">
              {apps.map((app, idx) => (
                <div
                  key={`${app}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5 text-sm"
                >
                  <span className="font-medium">{app}</span>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="xs"
                      aria-label={`上移 ${app}`}
                      disabled={idx === 0}
                      onClick={() => moveApp(idx, -1)}
                    >
                      <ArrowUp className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="xs"
                      aria-label={`下移 ${app}`}
                      disabled={idx === apps.length - 1}
                      onClick={() => moveApp(idx, 1)}
                    >
                      <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                    <Button
                      variant="danger"
                      size="xs"
                      aria-label={`移除 ${app}`}
                      disabled={apps.length <= 1}
                      onClick={() => setApps(apps.filter((_, i) => i !== idx))}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
            <div className="flex items-center gap-2 mt-1">
              <Input
                id="new-media-app"
                type="text"
                placeholder="添加播放器名称，例如 Music / Spotify"
                value={newAppName}
                onChange={(e) => setNewAppName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addApp();
                  }
                }}
              />
              <Button variant="secondary" size="sm" onClick={addApp}>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                添加
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 items-start gap-3">
            <div className="flex flex-col gap-1">
              <FieldLabel
                htmlFor="settings-poll-interval"
                label="媒体轮询间隔（秒）"
                help="范围: 0.2 ~ 30 秒"
              />
              <Input
                id="settings-poll-interval"
                type="number"
                step="0.1"
                min={0.2}
                max={30}
                required
                value={pollInterval}
                aria-invalid={showFieldError("poll_interval_s") ? "true" : "false"}
                aria-describedby={
                  showFieldError("poll_interval_s") ? "settings-poll-err" : undefined
                }
                className={cn(showFieldError("poll_interval_s") && "user-invalid-fallback")}
                onBlur={() => setTouchedFields((p) => ({ ...p, poll_interval_s: true }))}
                onChange={(e) => setPollInterval(e.target.value)}
              />
              {showFieldError("poll_interval_s") && (
                <div
                  id="settings-poll-err"
                  className="flex items-center gap-1 text-xs text-[var(--danger)]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
                  <span>{errors.poll_interval_s}</span>
                </div>
              )}
            </div>

            <div className="flex flex-col gap-1">
              <FieldLabel
                htmlFor="settings-log-level"
                label="日志级别"
                help="控制宿主守护日志详细度"
              />
              <Select
                value={logLevel}
                onValueChange={(v) =>
                  setLogLevel(v as "DEBUG" | "INFO" | "WARNING" | "ERROR")
                }
              >
                <SelectTrigger id="settings-log-level">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="DEBUG">DEBUG</SelectItem>
                  <SelectItem value="INFO">INFO</SelectItem>
                  <SelectItem value="WARNING">WARNING</SelectItem>
                  <SelectItem value="ERROR">ERROR</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="flex flex-col gap-1">
              <FieldLabel
                htmlFor="settings-long-press"
                label="长按判定阈值（ms）"
                help="范围: 100 ~ 5000 ms"
              />
              <Input
                id="settings-long-press"
                type="number"
                step={10}
                min={100}
                max={5000}
                required
                value={longPressMs}
                aria-invalid={showFieldError("long_press_ms") ? "true" : "false"}
                aria-describedby={
                  showFieldError("long_press_ms") ? "settings-long-err" : undefined
                }
                className={cn(showFieldError("long_press_ms") && "user-invalid-fallback")}
                onBlur={() => setTouchedFields((p) => ({ ...p, long_press_ms: true }))}
                onChange={(e) => setLongPressMs(e.target.value)}
              />
              {showFieldError("long_press_ms") && (
                <div
                  id="settings-long-err"
                  className="flex items-center gap-1 text-xs text-[var(--danger)]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
                  <span>{errors.long_press_ms}</span>
                </div>
              )}
            </div>

            <div className="flex flex-col gap-1">
              <FieldLabel
                htmlFor="settings-double-press"
                label="双击判定窗口（ms）"
                help="范围: 100 ~ 2000 ms"
              />
              <Input
                id="settings-double-press"
                type="number"
                step={10}
                min={100}
                max={2000}
                required
                value={doublePressMs}
                aria-invalid={showFieldError("double_press_ms") ? "true" : "false"}
                aria-describedby={
                  showFieldError("double_press_ms") ? "settings-double-err" : undefined
                }
                className={cn(showFieldError("double_press_ms") && "user-invalid-fallback")}
                onBlur={() => setTouchedFields((p) => ({ ...p, double_press_ms: true }))}
                onChange={(e) => setDoublePressMs(e.target.value)}
              />
              {showFieldError("double_press_ms") && (
                <div
                  id="settings-double-err"
                  className="flex items-center gap-1 text-xs text-[var(--danger)]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-label="错误" />
                  <span>{errors.double_press_ms}</span>
                </div>
              )}
            </div>
          </div>

          <ColorField
            id="settings-idle-color"
            label="空闲默认灯色 (idle_color)"
            hint="无灯效规则命中时使用的底色，格式 #RRGGBB"
            value={idleColor}
            forceShowError={submitAttempted}
            onChange={setIdleColor}
          />

          <div className="flex justify-end">
            <Button type="submit" variant="default" disabled={isSavingSettings}>
              <Save className="h-3.5 w-3.5" aria-hidden="true" />
              {isSavingSettings ? "保存中…" : "保存全局设置"}
            </Button>
          </div>
        </form>
      </Card>

      <div className="flex flex-col gap-4">
        <Card aria-labelledby="diag-device-heading">
          <CardHeader>
            <div>
              <CardTitle id="diag-device-heading">硬件通道与只读配置</CardTitle>
              <CardDescription>
                设备 VID/PID、API 监听地址与 LED 校准模板为只读项（防断连保护）
              </CardDescription>
            </div>
            <div className="flex items-center gap-1.5">
              <Button variant="outline" size="xs" onClick={onRefreshDevices}>
                刷新枚举
              </Button>
              <Button
                variant="secondary"
                size="xs"
                disabled={isReconnecting}
                onClick={onReconnectDevice}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", isReconnecting && "animate-spin")}
                  aria-hidden="true"
                />
                {isReconnecting ? "重连中…" : "重新连接设备"}
              </Button>
            </div>
          </CardHeader>

          {settings && (
            <div className="grid grid-cols-2 gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface-2)] p-3 text-xs">
              <div>
                <span className="text-[var(--muted)]">设备 VID / PID：</span>
                <span className="font-mono font-semibold">
                  0x{settings.device.vid.toString(16).toUpperCase()} / 0x
                  {settings.device.pid.toString(16).padStart(4, "0").toUpperCase()}
                </span>
              </div>
              <div>
                <span className="text-[var(--muted)]">厂商通道：</span>
                <span className="font-mono font-semibold">{settings.device.interface}</span>
              </div>
              <div>
                <span className="text-[var(--muted)]">LED 模板：</span>
                <span className="font-mono font-semibold">{settings.led.profile}</span>
              </div>
              <div>
                <span className="text-[var(--muted)]">API 地址：</span>
                <span className="font-mono font-semibold">
                  {settings.api.host}:{settings.api.port}
                </span>
              </div>
            </div>
          )}

          {(() => {
            const host = runtimeState?.host;
            const permRequired = host ? host.input_permission_required : true;
            const permGranted = host
              ? host.input_permission_granted
              : runtimeState?.accessibility_trusted;
            const permLabel = host
              ? host.platform === "darwin"
                ? "macOS 辅助功能权限"
                : `${host.display_name} 输入权限`
              : "macOS 辅助功能权限";
            const permHint = host
              ? host.input_permission_hint || "请检查当前操作系统的输入模拟权限设置后重试。"
              : "请前往「系统设置 → 隐私与安全性 → 辅助功能」，勾选运行 kb1hub 的终端或应用后重试，否则键盘快捷键、鼠标控制、音量键与粘贴文本动作将无法生效。";
            const hidEmptyHint = host?.hid_permission_hint
              ? `未检测到 KB1 HID 接口。\n${host.hid_permission_hint}`
              : "未检测到 KB1 HID 接口（请确认 USB 连接及 macOS「输入监视」权限）。";

            return (
              <>
                {host && (
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[var(--text)]">宿主系统</span>
                    <Badge variant="muted">{host.display_name}</Badge>
                  </div>
                )}

                <div className="flex flex-col gap-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[var(--text)]">
                      USB HID 顶层集合 ({devices?.count ?? 0})
                    </span>
                    <Badge variant={devices?.device_mode === "real" ? "success" : "muted"}>
                      <Cpu className="h-3 w-3" aria-hidden="true" />
                      {devices?.device_mode === "real" ? "真实硬件" : "模拟模式"}
                    </Badge>
                  </div>
                  {!devices?.interfaces?.length ? (
                    <p className="m-0 whitespace-pre-line text-xs leading-relaxed text-[var(--muted)]">
                      {hidEmptyHint}
                    </p>
                  ) : (
                    <ul className="m-0 list-none p-0 flex flex-col gap-1">
                      {devices.interfaces.map((it, idx) => (
                        <li
                          key={`${it.usage_page}-${it.usage}-${idx}`}
                          className="flex items-center justify-between rounded-lg border border-[var(--border)] bg-[var(--surface-2)] px-2.5 py-1.5 font-mono text-xs"
                        >
                          <span>
                            Usage {it.usage_page}:{it.usage}
                          </span>
                          <span className="text-[var(--muted)]">
                            iface {it.interface_number}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="flex flex-col gap-2 border-t border-[var(--border)] pt-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-[var(--text)]">{permLabel}</span>
                    {!permRequired ? (
                      <Badge variant="success">
                        <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                        无需额外授权
                      </Badge>
                    ) : permGranted === true ? (
                      <Badge variant="success">
                        <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                        已授权
                      </Badge>
                    ) : permGranted === false ? (
                      <Badge variant="warning">
                        <ShieldAlert className="h-3 w-3" aria-hidden="true" />
                        未授权
                      </Badge>
                    ) : (
                      <Badge variant="muted">检测中</Badge>
                    )}
                  </div>
                  {permRequired && permGranted === false && (
                    <p
                      role="status"
                      className="m-0 rounded-xl border border-[color-mix(in_srgb,var(--warning)_45%,var(--border))] bg-[color-mix(in_srgb,var(--warning)_10%,var(--surface-2))] p-2.5 text-xs leading-relaxed text-[var(--text)]"
                    >
                      {permHint}
                    </p>
                  )}
                </div>
              </>
            );
          })()}
        </Card>

        <Card aria-labelledby="diag-activity-heading">
          <CardHeader>
            <div>
              <CardTitle id="diag-activity-heading">最近触发动作流</CardTitle>
              <CardDescription>通过 SSE 实时更新最近 20 条动作执行记录</CardDescription>
            </div>
            <Activity className="h-4 w-4 text-[var(--muted)]" aria-hidden="true" />
          </CardHeader>

          {recent.length === 0 ? (
            <p className="m-0 text-xs text-[var(--muted)]">暂无已触发动作</p>
          ) : (
            <ul className="m-0 list-none p-0 flex max-h-56 flex-col gap-1.5 overflow-y-auto">
              {recent.map((item, idx) => (
                <li
                  key={`${item.ts}-${item.action}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg bg-[var(--surface-2)] px-2.5 py-1.5 text-xs"
                >
                  <span className="font-medium">
                    {item.action}{" "}
                    <span className={item.ok ? "text-[var(--success)]" : "text-[var(--danger)]"}>
                      ({item.ok ? "成功" : "失败"})
                    </span>
                  </span>
                  <span className="text-[var(--muted)]">
                    {new Date(item.ts * 1000).toLocaleTimeString()}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
