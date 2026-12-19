export type LayerId = "fn0" | "fn1" | "fn2" | "fn3" | "fn4";
export type ProfileId = LayerId | "default";
export type TriggerId = "on_press" | "on_long_press" | "on_double_press";
export type MediaPlayState = "playing" | "paused" | "stopped";

export interface LayoutControlMeta {
  id: string;
  label: string;
  kind?: "key" | "knob" | "knob_turn" | "knob_press_turn" | "chord";
  x?: number;
  led_index?: number;
  supports_gestures: boolean;
}

export interface LayoutResponse {
  model: string;
  layers: LayerId[];
  gestures: {
    long_press_ms: number;
    double_press_ms: number;
  };
  keys: LayoutControlMeta[];
  consumer_keys: LayoutControlMeta[];
}

export interface ActionParamSpec {
  type: "string" | "integer" | "color";
  title?: string;
  description?: string;
  enum?: string[];
  default?: string | number;
  optional?: boolean;
  placeholder?: string;
  format?: "hotkey" | "url";
  min?: number;
  max?: number;
}

export interface ActionSchema {
  name: string;
  title: string;
  description: string;
  /** UI 分组名（如「媒体」）；空字符串表示未分组 */
  group?: string;
  /** 组内显示顺序，数字越小越靠前 */
  order?: number;
  /** 允许的宿主平台列表；空数组表示全平台支持 */
  platforms?: string[];
  /** 当前运行宿主是否支持此动作 */
  supported?: boolean;
  params: Record<string, ActionParamSpec>;
}

export interface ActionStep {
  action: string;
  params: Record<string, string | number>;
}

export interface KeyBinding {
  on_press?: ActionStep[];
  on_long_press?: ActionStep[];
  on_double_press?: ActionStep[];
}

export interface ProfileConfig {
  keys: Record<string, KeyBinding>;
}

export interface LedRule {
  when: {
    media?: MediaPlayState;
    layer?: LayerId;
  };
  color: string;
}

export interface DictationLedConfig {
  enabled: boolean;
  active_color: string;
  end_flash_enabled: boolean;
  end_flash_color: string;
  end_flash_ms: number;
}

export interface KeymapConfig {
  version: number;
  profiles: Record<string, ProfileConfig>;
  led: LedRule[];
  dictation_led?: DictationLedConfig;
}

export interface RecentActionItem {
  action: string;
  ok: boolean;
  ts: number;
}

export type HostPlatform = "darwin" | "win32" | "linux" | "other";

export interface HostRuntimeInfo {
  platform: HostPlatform;
  display_name: string;
  input_permission_required: boolean;
  input_permission_granted: boolean;
  input_permission_hint: string;
  hid_permission_hint: string;
}

export interface RuntimeState {
  device_mode: "real" | "mock";
  active_fn: number;
  active_profile: LayerId;
  media: {
    state?: MediaPlayState;
    app?: string | null;
  };
  led_status_color: [number, number, number] | null;
  dictation?: {
    active: boolean;
  };
  keymap_version: number;
  gestures: {
    long_press_ms: number;
    double_press_ms: number;
  };
  last_actions: RecentActionItem[];
  started: boolean;
  accessibility_trusted?: boolean;
  host?: HostRuntimeInfo;
}

export interface SettingsConfig {
  device: {
    vid: number;
    pid: number;
    interface: "v2" | "v1";
  };
  media: {
    apps: string[];
    poll_interval_s: number;
  };
  led: {
    profile: string;
    idle_color: string;
  };
  gestures: {
    long_press_ms: number;
    double_press_ms: number;
  };
  api: {
    enabled: boolean;
    host: string;
    port: number;
  };
  log: {
    level: "DEBUG" | "INFO" | "WARNING" | "ERROR";
  };
}

export interface HotSettingsPatch {
  media: {
    apps: string[];
    poll_interval_s: number;
  };
  led: {
    idle_color: string;
  };
  gestures: {
    long_press_ms: number;
    double_press_ms: number;
  };
  log: {
    level: "DEBUG" | "INFO" | "WARNING" | "ERROR";
  };
}

export interface DevicesResponse {
  device_mode: "real" | "mock";
  count: number;
  interfaces: Array<{
    usage_page: string;
    usage: string;
    interface_number: number;
  }>;
}

export interface KeyActivityEvent {
  key: string;
  down: boolean;
  ts: number;
}
