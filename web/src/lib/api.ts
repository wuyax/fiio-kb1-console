import type {
  ActionSchema,
  DevicesResponse,
  HotSettingsPatch,
  KeymapConfig,
  LayoutResponse,
  RuntimeState,
  SettingsConfig,
} from "@/types/api";

async function apiJson<T>(url: string, opts: RequestInit = {}): Promise<T> {
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...(opts.headers || {}),
    },
    ...opts,
  });
  const text = await res.text();
  let data: unknown = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { error: text };
  }
  if (!res.ok) {
    const errObj = data as { error?: string };
    throw new Error(errObj?.error || `HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  getLayout: () => apiJson<LayoutResponse>("/api/v1/layout"),
  getActions: () => apiJson<ActionSchema[]>("/api/v1/actions"),
  getKeymap: () => apiJson<KeymapConfig>("/api/v1/config/keymap"),
  putKeymap: (keymap: KeymapConfig) =>
    apiJson<{ ok: boolean }>("/api/v1/config/keymap", {
      method: "PUT",
      body: JSON.stringify(keymap),
    }),
  getState: () => apiJson<RuntimeState>("/api/v1/state"),
  getSettings: () => apiJson<SettingsConfig>("/api/v1/config/settings"),
  putSettings: (patch: HotSettingsPatch) =>
    apiJson<SettingsConfig>("/api/v1/config/settings", {
      method: "PUT",
      body: JSON.stringify(patch),
    }),
  getDevices: () => apiJson<DevicesResponse>("/api/v1/devices"),
  reconnectDevice: () =>
    apiJson<{ ok: boolean; device_mode: "real" | "mock"; warnings: string[] }>(
      "/api/v1/device/reconnect",
      { method: "POST" }
    ),
  previewLed: (color: string, duration_ms = 1500) =>
    apiJson<{ ok: boolean }>("/api/v1/led/preview", {
      method: "POST",
      body: JSON.stringify({ color, duration_ms }),
    }),
  switchLayer: (fn: number) =>
    apiJson<{ ok: boolean; active_fn: number; active_profile: string }>(
      "/api/v1/layer",
      {
        method: "POST",
        body: JSON.stringify({ fn }),
      }
    ),
  testAction: (action: string, params: Record<string, string | number>) =>
    apiJson<{ ok: boolean; message: string }>("/api/v1/actions/test", {
      method: "POST",
      body: JSON.stringify({ action, params }),
    }),
};
