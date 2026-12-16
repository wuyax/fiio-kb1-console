import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
    { id: "K01+knob.ccw", label: "组合 · K01 + 旋钮左旋", kind: "chord", supports_gestures: false },
    { id: "K01+knob.cw", label: "组合 · K01 + 旋钮右旋", kind: "chord", supports_gestures: false },
    { id: "K02+knob.ccw", label: "组合 · K02 + 旋钮左旋", kind: "chord", supports_gestures: false },
    { id: "K02+knob.cw", label: "组合 · K02 + 旋钮右旋", kind: "chord", supports_gestures: false },
    { id: "K03+knob.ccw", label: "组合 · K03 + 旋钮左旋", kind: "chord", supports_gestures: false },
    { id: "K03+knob.cw", label: "组合 · K03 + 旋钮右旋", kind: "chord", supports_gestures: false },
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
  {
    name: "open_url",
    title: "打开网页",
    description: "使用系统默认或指定浏览器打开 http:// / https:// 网址",
    params: {
      url: {
        type: "string",
        title: "网址",
        format: "url",
        placeholder: "https://example.com",
      },
      browser: {
        type: "string",
        title: "浏览器 (留空=默认)",
        optional: true,
        placeholder: "例如 Safari / Google Chrome / Arc",
      },
    },
  },
  {
    name: "type_text",
    title: "输入文本",
    description: "默认经剪贴板粘贴输出中文/Emoji/多行并恢复原剪贴板，或选 type 逐字键入",
    params: {
      text: {
        type: "string",
        title: "文本内容",
        placeholder: "例如 你好世界",
      },
      mode: {
        type: "string",
        title: "输入模式",
        enum: ["paste", "type"],
        default: "paste",
      },
    },
  },
  {
    name: "media.control",
    title: "媒体控制",
    description: "控制默认播放器 (播放/暂停/上下曲/停止/音量)",
    params: {
      cmd: {
        type: "string",
        title: "命令",
        enum: [
          "play",
          "pause",
          "play_pause",
          "next",
          "previous",
          "stop",
          "volume.up",
          "volume.down",
          "volume.mute",
        ],
      },
      app: { type: "string", title: "目标应用 (留空=默认)", optional: true },
    },
  },
  {
    name: "mouse.click",
    title: "鼠标点击",
    description: "模拟鼠标左/右/中键单击或双击",
    params: {
      button: {
        type: "string",
        title: "按键",
        enum: ["left", "right", "middle"],
        default: "left",
      },
      clicks: {
        type: "integer",
        title: "点击次数",
        default: 1,
        min: 1,
        max: 2,
      },
    },
  },
  {
    name: "mouse.scroll",
    title: "鼠标滚轮",
    description: "按指定方向与步数模拟鼠标滚轮滚动",
    params: {
      direction: {
        type: "string",
        title: "滚动方向",
        enum: ["up", "down", "left", "right"],
        default: "down",
      },
      amount: {
        type: "integer",
        title: "滚动步数",
        default: 3,
        min: 1,
        max: 50,
      },
    },
  },
  {
    name: "layer.cycle",
    title: "循环切换层",
    description: "在 Fn0–Fn4 间循环切换活动层",
    params: {
      direction: { type: "string", title: "切换方向", enum: ["next", "prev"], default: "next" },
    },
  },
];

const KEYMAP_MOCK = {
  version: 1,
  profiles: {
    default: {
      keys: {
        "K01+knob.cw": {
          on_press: [{ action: "layer.cycle", params: { direction: "next" } }],
        },
      },
    },
    fn0: {
      keys: {
        K02: {
          on_press: [{ action: "keyboard.hotkey", params: { keys: "" } }],
        },
        K03: {
          on_press: [
            { action: "open_url", params: { url: "https://example.com" } },
            { action: "type_text", params: { text: "你好 🌍", mode: "paste" } },
          ],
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
  static latest: MockEventSource | null = null;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners: Record<string, Array<(evt: MessageEvent) => void>> = {};
  addEventListener = vi.fn((type: string, cb: (evt: MessageEvent) => void) => {
    (this.listeners[type] ||= []).push(cb);
  });
  removeEventListener = vi.fn();
  close = vi.fn();

  constructor() {
    MockEventSource.latest = this;
  }

  emit(type: string, data: unknown) {
    const evt = new MessageEvent(type, { data: JSON.stringify(data) });
    for (const cb of this.listeners[type] || []) {
      cb(evt);
    }
  }
}

describe("App workbench integration", () => {
  beforeEach(() => {
    if (!Element.prototype.hasPointerCapture) {
      Element.prototype.hasPointerCapture = () => false;
    }
    if (!Element.prototype.scrollIntoView) {
      Element.prototype.scrollIntoView = () => {};
    }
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

    expect(screen.getByRole("button", { name: /^全局默认(\s+\d+)?$/ })).toBeInTheDocument();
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

  it("captures standalone Space during hotkey recording without keyup re-arming recording", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^K02/ }));

    const recordBtn = screen.getByRole("button", { name: /录制快捷键/ });
    const input = screen.getByLabelText("快捷键") as HTMLInputElement;

    // 1) 通过 userEvent 真实键盘流程点击录制并按下 Space
    await user.click(recordBtn);
    expect(recordBtn).toHaveAttribute("aria-pressed", "true");
    await user.keyboard(" ");
    expect(input.value).toBe("space");
    expect(recordBtn).toHaveAttribute("aria-pressed", "false");
    expect(recordBtn).toHaveTextContent("录制快捷键");

    // 2) 模拟浏览器 Space keyup 后同步派发 click 的场景：不应重新进入录制状态
    await user.click(recordBtn);
    expect(recordBtn).toHaveAttribute("aria-pressed", "true");
    fireEvent.keyDown(recordBtn, { key: " ", code: "Space" });
    fireEvent.keyUp(recordBtn, { key: " ", code: "Space" });
    fireEvent.click(recordBtn);
    expect(input.value).toBe("space");
    expect(recordBtn).toHaveAttribute("aria-pressed", "false");

    // 3) 之后正常鼠标点击仍可重新开启录制
    await user.click(recordBtn);
    expect(recordBtn).toHaveAttribute("aria-pressed", "true");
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

  it("validates open_url scheme and supports type_text mode switching and non-empty validation", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /^K03/ }));

    const urlInput = screen.getByLabelText("网址") as HTMLInputElement;
    expect(urlInput.value).toBe("https://example.com");

    await user.clear(urlInput);
    await user.type(urlInput, "javascript:alert(1)");
    fireEvent.blur(urlInput);
    expect(screen.getByText(/http:\/\/ 或 https:\/\//)).toBeInTheDocument();

    await user.clear(urlInput);
    await user.type(urlInput, "https://arc.net");
    fireEvent.blur(urlInput);
    expect(screen.queryByText(/http:\/\/ 或 https:\/\//)).not.toBeInTheDocument();

    const browserInput = screen.getByLabelText("浏览器 (留空=默认)") as HTMLInputElement;
    await user.type(browserInput, "Arc");
    expect(browserInput.value).toBe("Arc");

    const textInput = screen.getByLabelText("文本内容") as HTMLInputElement;
    expect(textInput.value).toBe("你好 🌍");
    await user.clear(textInput);
    fireEvent.blur(textInput);
    expect(screen.getByText("此参数不能为空。")).toBeInTheDocument();

    await user.type(textInput, "hello");
    expect(screen.queryByText("此参数不能为空。")).not.toBeInTheDocument();

    const modeTrigger = screen.getByRole("combobox", { name: "输入模式" });
    expect(modeTrigger).toHaveTextContent("paste");
    fireEvent.keyDown(modeTrigger, { key: "ArrowDown" });
    const typeOption = await screen.findByRole("option", { name: "type" });
    await user.click(typeOption);
    expect(modeTrigger).toHaveTextContent("type");
  });

  it("allows selecting media.control volume options and testing them", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/actions/test" && init?.method === "POST") {
        const parsed = JSON.parse(String(init.body || "{}"));
        return new Response(
          JSON.stringify({ ok: true, message: parsed?.params?.cmd || "ok" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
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
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));

    await user.click(screen.getByRole("combobox", { name: "第 1 步动作类型" }));
    await user.click(await screen.findByRole("option", { name: /媒体控制 \(media\.control\)/ }));

    await user.click(screen.getByRole("combobox", { name: "命令" }));
    expect(await screen.findByRole("option", { name: "volume.down" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "volume.mute" })).toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "volume.up" }));

    await user.click(screen.getByRole("button", { name: /试跑/ }));

    await waitFor(() => {
      const testCall = fetchMock.mock.calls.find(
        ([url, init]) => url === "/api/v1/actions/test" && init?.method === "POST"
      );
      expect(testCall).toBeTruthy();
      expect(JSON.parse(String(testCall?.[1]?.body))).toEqual({
        action: "media.control",
        params: { cmd: "volume.up" },
      });
    });
  });

  it("enforces mouse.scroll amount (1..50) and mouse.click clicks (1..2) bounds and blocks save", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => {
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
    });
    vi.stubGlobal("fetch", fetchMock);

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    await user.click(screen.getByRole("combobox", { name: "第 1 步动作类型" }));
    await user.click(await screen.findByRole("option", { name: /鼠标滚轮 \(mouse\.scroll\)/ }));

    const amountInput = screen.getByLabelText("滚动步数") as HTMLInputElement;
    expect(amountInput).toHaveAttribute("min", "1");
    expect(amountInput).toHaveAttribute("max", "50");
    expect(amountInput.value).toBe("3");

    await user.clear(amountInput);
    await user.type(amountInput, "55");
    await user.tab();
    expect(screen.getByText(/1 ~ 50/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    const putCalls = fetchMock.mock.calls.filter(
      ([url, init]) => url === "/api/v1/config/keymap" && init?.method === "PUT"
    );
    expect(putCalls).toHaveLength(0);

    await user.click(screen.getByRole("combobox", { name: "第 1 步动作类型" }));
    await user.click(await screen.findByRole("option", { name: /鼠标点击 \(mouse\.click\)/ }));

    const clicksInput = screen.getByLabelText("点击次数") as HTMLInputElement;
    expect(clicksInput).toHaveAttribute("min", "1");
    expect(clicksInput).toHaveAttribute("max", "2");
    expect(clicksInput.value).toBe("1");

    await user.clear(clicksInput);
    await user.type(clicksInput, "3");
    await user.tab();
    expect(screen.getByText(/1 ~ 2/)).toBeInTheDocument();
  });

  it("renders 6 chord controls with inheritance, live highlight, override editing, and restore default", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("group", { name: "组合控制" })).toBeInTheDocument();
    });

    const chordGroup = screen.getByRole("group", { name: "组合控制" });
    const chordButtons = within(chordGroup).getAllByRole("button");
    expect(chordButtons).toHaveLength(6);

    const k01CwBtn = within(chordGroup).getByRole("button", { name: /K01 \+ 旋钮右旋/ });
    expect(within(k01CwBtn).getByText("继承全局默认")).toBeInTheDocument();

    // SSE 实时高亮 K01+knob.cw
    act(() => {
      MockEventSource.latest?.emit("key_activity", {
        key: "K01+knob.cw",
        down: true,
        ts: Date.now(),
      });
    });
    expect(k01CwBtn.className).toContain("border-[var(--accent)]");

    // 选中 K01+knob.cw，显示组合提示文本与继承说明
    await user.click(k01CwBtn);
    expect(k01CwBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/按住实体按键并旋转旋钮触发.*普通旋钮输入/)).toBeInTheDocument();
    expect(screen.getByText(/正在继承「全局默认」/)).toBeInTheDocument();

    // 在 fn0 添加步骤覆盖全局默认，显示“已覆盖全局默认”与“恢复继承默认”
    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    expect(screen.getByText("已覆盖全局默认")).toBeInTheDocument();
    expect(within(k01CwBtn).getByText("已覆盖")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /恢复继承默认/ }));
    expect(screen.queryByText("已覆盖全局默认")).not.toBeInTheDocument();
    expect(within(k01CwBtn).getByText("继承全局默认")).toBeInTheDocument();
  });
});
