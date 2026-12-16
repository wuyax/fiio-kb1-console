import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "@/App";
import { useWorkbenchStore } from "@/store/workbenchStore";

const LAYOUT_MOCK = {
  model: "FiiO KB1",
  layers: ["fn0", "fn1", "fn2", "fn3", "fn4"],
  gestures: { long_press_ms: 450, double_press_ms: 300 },
  keys: [
    { id: "K01", label: "左键 K01", kind: "key", supports_gestures: true },
    { id: "K02", label: "中键 K02", kind: "key", supports_gestures: true },
    { id: "K03", label: "右键 K03", kind: "key", supports_gestures: true },
    { id: "knob.ccw", label: "旋钮 · 左旋（逆时针）", kind: "knob_turn", supports_gestures: false },
    { id: "knob.press", label: "旋钮 · 按压", kind: "knob", supports_gestures: true },
    { id: "knob.cw", label: "旋钮 · 右旋（顺时针）", kind: "knob_turn", supports_gestures: false },
    { id: "knob.press_ccw", label: "旋钮 · 按压 + 左旋", kind: "knob_press_turn", supports_gestures: false },
    { id: "knob.press_cw", label: "旋钮 · 按压 + 右旋", kind: "knob_press_turn", supports_gestures: false },
  ],
  consumer_keys: [
    { id: "media.prev", label: "上一曲", supports_gestures: false },
    { id: "media.play_pause", label: "播放/暂停", supports_gestures: false },
  ],
};

const ACTIONS_MOCK = [
  {
    name: "delay",
    title: "延时等待",
    description: "在动作步骤间等待指定毫秒数 (10–10000ms)",
    params: {
      ms: {
        type: "integer",
        title: "延时 (ms)",
        default: 100,
        min: 10,
        max: 10000,
      },
    },
  },
  {
    name: "launch_app",
    title: "打开应用",
    description: "一键启动 App",
    params: {
      app: { type: "string", title: "应用名", placeholder: "Music" },
    },
  },
  {
    name: "keyboard.hotkey",
    title: "键盘快捷键",
    description: "发送快捷键",
    params: {
      keys: {
        type: "string",
        title: "快捷键",
        format: "hotkey",
        placeholder: "例如 cmd+shift+4",
      },
    },
  },
];

const KEYMAP_MOCK = {
  version: 1,
  profiles: {
    default: { keys: {} },
    fn0: {
      keys: {
        K02: {
          on_press: [{ action: "keyboard.hotkey", params: { keys: "" } }],
        },
      },
    },
  },
  led: [{ when: { media: "playing" }, color: "#00FF00" }],
};

const STATE_MOCK = {
  device_mode: "mock",
  active_fn: 0,
  active_profile: "fn0",
  media: { state: "stopped", app: null },
  led_status_color: [255, 0, 0],
  keymap_version: 1,
  gestures: { long_press_ms: 450, double_press_ms: 300 },
  last_actions: [],
  started: true,
  accessibility_trusted: true,
};

const SETTINGS_MOCK = {
  device: { vid: 0x8089, pid: 0x0008, interface: "v2" },
  media: { apps: ["Music", "Spotify"], poll_interval_s: 1.0 },
  led: { profile: "kb1", idle_color: "#000000" },
  gestures: { long_press_ms: 450, double_press_ms: 300 },
  api: { enabled: true, host: "127.0.0.1", port: 8765 },
  log: { level: "INFO" },
};

const DEVICES_MOCK = {
  device_mode: "mock",
  count: 0,
  interfaces: [],
};

class MockEventSource {
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  addEventListener = vi.fn();
  removeEventListener = vi.fn();
  close = vi.fn();
}

describe("App workbench integration", () => {
  beforeEach(() => {
    useWorkbenchStore.setState({
      activeTab: "keymap",
      keymapDraft: null,
      savedKeymapJson: "",
      dirty: false,
      selectedProfile: "fn0",
      selectedControlId: "K01",
      selectedTrigger: "on_press",
      livePressedControls: {},
    });
    vi.stubGlobal("EventSource", MockEventSource);
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? ACTIONS_MOCK
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/state"
                  ? STATE_MOCK
                  : url === "/api/v1/config/settings"
                    ? SETTINGS_MOCK
                    : url === "/api/v1/devices"
                      ? DEVICES_MOCK
                      : { ok: true };
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("renders three-tab workbench, adds an action step, and switches tabs", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    expect(screen.getByRole("button", { name: "全局默认" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /左旋（逆时针）/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    expect(screen.getByText(/有未保存修改/)).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /灯效规则/ }));
    expect(screen.getByText("媒体 / 层灯效规则")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /设置与诊断/ }));
    expect(screen.getByText("可调全局设置（热重载）")).toBeInTheDocument();
    expect(screen.getByText("已授权")).toBeInTheDocument();
  });

  it("supports interactive hotkey recording, clearing, manual editing, and validation", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^K02/ }));

    const recordBtn = screen.getByRole("button", { name: /录制快捷键/ });
    const input = screen.getByLabelText("快捷键") as HTMLInputElement;

    await user.click(recordBtn);
    expect(screen.getByText(/请按下组合键/)).toBeInTheDocument();

    fireEvent.keyDown(recordBtn, {
      key: "Meta",
      code: "MetaLeft",
      metaKey: true,
    });
    expect(screen.getByText(/请按下组合键/)).toBeInTheDocument();

    fireEvent.keyDown(recordBtn, {
      key: "$",
      code: "Digit4",
      metaKey: true,
      shiftKey: true,
    });
    expect(input.value).toBe("cmd+shift+4");

    await user.click(screen.getByRole("button", { name: /清空快捷键/ }));
    expect(input.value).toBe("");

    await user.type(input, "ctrl+tab");
    expect(input.value).toBe("ctrl+tab");

    await user.clear(input);
    await user.type(input, "cmd+unknownkey");
    fireEvent.blur(input);
    expect(screen.getByText(/请输入有效快捷键/)).toBeInTheDocument();
  });

  it("renders macOS accessibility status and guidance in diagnostics panel", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? ACTIONS_MOCK
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/state"
                  ? { ...STATE_MOCK, accessibility_trusted: false }
                  : url === "/api/v1/config/settings"
                    ? SETTINGS_MOCK
                    : url === "/api/v1/devices"
                      ? DEVICES_MOCK
                      : { ok: true };
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      })
    );

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("tab", { name: /设置与诊断/ }));
    expect(screen.getByText("macOS 辅助功能权限")).toBeInTheDocument();
    expect(screen.getByText("未授权")).toBeInTheDocument();
    expect(screen.getByText(/系统设置 → 隐私与安全性 → 辅助功能/)).toBeInTheDocument();
  });

  it("passes min/max attributes and shows bound validation errors for delay ms", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    const msInput = screen.getByLabelText("延时 (ms)") as HTMLInputElement;
    expect(msInput).toHaveAttribute("type", "number");
    expect(msInput).toHaveAttribute("min", "10");
    expect(msInput).toHaveAttribute("max", "10000");
    expect(msInput.value).toBe("100");

    await user.clear(msInput);
    await user.type(msInput, "5");
    await user.tab();

    expect(screen.getByText(/10 ~ 10000/)).toBeInTheDocument();
  });
});
