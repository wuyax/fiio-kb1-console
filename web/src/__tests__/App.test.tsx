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
    name: "media.next",
    title: "下一曲",
    description: "向目标应用发送下一曲命令",
    group: "媒体",
    order: 40,
    params: {
      app: { type: "string", title: "目标应用 (留空=默认)", optional: true },
    },
  },
  {
    name: "media.volume_up",
    title: "音量+",
    description: "控制系统输出音量",
    group: "媒体",
    order: 60,
    params: {},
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
    localStorage.removeItem("color-scheme");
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
    expect(screen.getByText(/当前系统映射：/)).toBeInTheDocument();

    await user.clear(input);
    await user.type(input, "c+mod");
    expect(input.value).toBe("c+mod");
    expect(screen.getByText("⌘ + C")).toBeInTheDocument();
    expect(screen.getByText("(跨平台主修饰)")).toBeInTheDocument();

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

  it("renders Windows host metadata, no-extra-auth badge, and Windows hotkey mapping preview", async () => {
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
                  ? {
                      ...STATE_MOCK,
                      accessibility_trusted: true,
                      host: {
                        platform: "win32",
                        display_name: "Windows",
                        input_permission_required: false,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint:
                          "Windows 无法打开 KB1 HID 接口。请确认未运行官方配置工具占用设备。",
                      },
                    }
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
    expect(
      await screen.findByText("消费控制键（默认由 Windows 直接处理）")
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^K02/ }));
    const input = screen.getByLabelText("快捷键") as HTMLInputElement;
    await user.clear(input);
    await user.type(input, "mod+c");
    expect(screen.getByText("Ctrl + C")).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /设置与诊断/ }));
    expect(screen.getByText("宿主系统")).toBeInTheDocument();
    expect(screen.getByText("Windows")).toBeInTheDocument();
    expect(screen.getByText("Windows 输入权限")).toBeInTheDocument();
    expect(screen.getByText("无需额外授权")).toBeInTheDocument();
    const hidHint = screen.getByText(/未运行官方配置工具占用设备/);
    expect(hidHint).toBeInTheDocument();
    expect(hidHint.textContent).not.toContain("。）。");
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

  it("allows selecting a media volume action (no params) and testing it", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/actions/test" && init?.method === "POST") {
        const parsed = JSON.parse(String(init.body || "{}"));
        return new Response(
          JSON.stringify({ ok: true, message: String(parsed?.action ?? "ok") }),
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
    // 分组下拉: 媒体组标题可见
    const listbox = await screen.findByRole("listbox");
    expect(within(listbox).getByText("媒体")).toBeInTheDocument();
    await user.click(await screen.findByRole("option", { name: /音量\+ \(media\.volume_up\)/ }));

    // 音量动作 schema 为空: 不渲染任何参数表单
    expect(screen.queryByRole("combobox", { name: "命令" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /试跑/ }));

    await waitFor(() => {
      const testCall = fetchMock.mock.calls.find(
        ([url, init]) => url === "/api/v1/actions/test" && init?.method === "POST"
      );
      expect(testCall).toBeTruthy();
      expect(JSON.parse(String(testCall?.[1]?.body))).toEqual({
        action: "media.volume_up",
        params: {},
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

  it("syncs Kb1Deck and LayerBar on SSE active_fn changes without overriding manual selection or dirty draft", async () => {
    const keymapWithFn1 = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn1: {
          keys: {
            K01: {
              on_press: [{ action: "launch_app", params: { app: "Safari" } }],
            },
          },
        },
      },
    };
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
                ? keymapWithFn1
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

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });
    expect(screen.getByText("正在编辑: Fn0")).toBeInTheDocument();

    // 1) 按住 K01 + 旋转旋钮触发切层到 Fn1，SSE 推送 key_activity 与 state
    act(() => {
      MockEventSource.latest?.emit("key_activity", {
        key: "K01",
        down: true,
        ts: Date.now(),
      });
      MockEventSource.latest?.emit("key_activity", {
        key: "K01+knob.cw",
        down: true,
        ts: Date.now(),
      });
      MockEventSource.latest?.emit("state", {
        ...STATE_MOCK,
        active_fn: 1,
        active_profile: "fn1",
      });
    });

    const layerTablist = screen.getByRole("tablist", { name: "硬件层" });
    await waitFor(() => {
      expect(screen.getByText("正在编辑: Fn1")).toBeInTheDocument();
    });
    expect(within(layerTablist).getByRole("tab", { name: /^Fn1\b/ })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    const keysGroup = screen.getByRole("group", { name: "实体按键" });
    expect(
      within(within(keysGroup).getByRole("button", { name: /^K01/ })).getByText("打开应用")
    ).toBeInTheDocument();

    // 继续切层到 Fn2
    act(() => {
      MockEventSource.latest?.emit("state", {
        ...STATE_MOCK,
        active_fn: 2,
        active_profile: "fn2",
      });
    });
    await waitFor(() => {
      expect(screen.getByText("正在编辑: Fn2")).toBeInTheDocument();
    });

    // 2) 手动切换到全局默认后，同层媒体状态 SSE 更新不应抢回 selectedProfile
    await user.click(screen.getByRole("button", { name: /^全局默认(\s+\d+)?$/ }));
    expect(screen.getByText("正在编辑: 全局默认")).toBeInTheDocument();

    act(() => {
      MockEventSource.latest?.emit("state", {
        ...STATE_MOCK,
        active_fn: 2,
        active_profile: "fn2",
        media: { state: "playing", app: "Music" },
      });
    });
    expect(screen.getByText("正在编辑: 全局默认")).toBeInTheDocument();

    // 3) 存在未保存草稿时发生硬件层切换，切换视图同时保留脏草稿状态
    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    expect(screen.getByText(/有未保存修改/)).toBeInTheDocument();

    act(() => {
      MockEventSource.latest?.emit("state", {
        ...STATE_MOCK,
        active_fn: 1,
        active_profile: "fn1",
      });
    });
    await waitFor(() => {
      expect(screen.getByText("正在编辑: Fn1")).toBeInTheDocument();
    });
    expect(screen.getByText(/有未保存修改/)).toBeInTheDocument();
  });

  it("syncs initial active_fn when /api/v1/state resolves after /api/v1/config/keymap", async () => {
    let resolveState!: (res: Response) => void;
    const deferredState = new Promise<Response>((resolve) => {
      resolveState = resolve;
    });

    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url === "/api/v1/state") {
          return deferredState;
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? ACTIONS_MOCK
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/config/settings"
                  ? SETTINGS_MOCK
                  : url === "/api/v1/devices"
                    ? DEVICES_MOCK
                    : { ok: true };
        return Promise.resolve(
          new Response(JSON.stringify(body), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          })
        );
      })
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });
    expect(screen.getByText("正在编辑: Fn0")).toBeInTheDocument();

    act(() => {
      resolveState(
        new Response(
          JSON.stringify({ ...STATE_MOCK, active_fn: 2, active_profile: "fn2" }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    });

    await waitFor(() => {
      expect(screen.getByText("正在编辑: Fn2")).toBeInTheDocument();
    });
  });

  it("renders concise absolute-positioned knob caption without duplicate labels", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    const knobGroup = screen.getByRole("group", { name: "多功能旋钮" });
    const idleCaption = within(knobGroup).getByText("旋钮");
    expect(idleCaption.className).toContain("absolute");
    expect(screen.queryByText("点击旋钮或四角图标配置操作")).not.toBeInTheDocument();

    await user.click(within(knobGroup).getByRole("button", { name: /左旋（逆时针）/ }));
    const ccwCaption = within(knobGroup).getByText("左旋 · 未绑定");
    expect(ccwCaption.className).toContain("absolute");
    expect(within(knobGroup).queryByText(/旋钮 · /)).not.toBeInTheDocument();
    expect(within(knobGroup).queryByText(/（逆时针）/)).not.toBeInTheDocument();

    await user.click(within(knobGroup).getByRole("button", { name: /旋钮 · 按压$/ }));
    expect(within(knobGroup).getByText("按压 · 未绑定")).toBeInTheDocument();
  });

  it("removes redundant header badges and collapses theme switcher into dropdown", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    const statusBar = screen.getByLabelText("设备与运行状态");
    expect(within(statusBar).getByText("模拟设备")).toBeInTheDocument();
    expect(within(statusBar).queryByText(/硬件层:/)).not.toBeInTheDocument();
    expect(within(statusBar).queryByText(/媒体:/)).not.toBeInTheDocument();
    expect(within(statusBar).queryByText("实时已连")).not.toBeInTheDocument();
    expect(within(statusBar).queryByText("连接中")).not.toBeInTheDocument();
    expect(within(statusBar).queryByText("重连中")).not.toBeInTheDocument();

    act(() => {
      MockEventSource.latest?.onerror?.();
    });
    expect(within(statusBar).getByText("重连中")).toBeInTheDocument();

    act(() => {
      MockEventSource.latest?.onopen?.();
    });
    expect(within(statusBar).queryByText("重连中")).not.toBeInTheDocument();

    expect(within(statusBar).queryByRole("radiogroup", { name: "外观主题" })).not.toBeInTheDocument();
    expect(within(statusBar).queryByText("浅色")).not.toBeInTheDocument();
    expect(within(statusBar).queryByText("深色")).not.toBeInTheDocument();

    const themeTrigger = within(statusBar).getByRole("combobox", { name: "外观主题" });
    await user.click(themeTrigger);

    expect(await screen.findByRole("option", { name: "跟随系统" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "浅色" })).toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "深色" }));

    expect(localStorage.getItem("color-scheme")).toBe("dark");
  });

  it("renders save-and-reload bar as a fixed bottom overlay instead of shifting header", async () => {
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    const header = screen.getByRole("banner");
    expect(screen.queryByRole("button", { name: /保存并热重载/ })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));

    expect(within(header).queryByRole("button", { name: /保存并热重载/ })).not.toBeInTheDocument();
    expect(within(header).queryByText(/有未保存修改/)).not.toBeInTheDocument();

    const saveStatus = screen.getByText("有未保存修改").closest('[role="status"]');
    expect(saveStatus).not.toBeNull();
    expect(saveStatus?.className).toContain("fixed");
    expect(screen.getByRole("button", { name: /保存并热重载/ })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /放弃修改/ }));
    await user.click(await screen.findByRole("button", { name: /确认放弃/ }));

    expect(screen.queryByText("有未保存修改")).not.toBeInTheDocument();
  });

  it("keeps two-column action fields aligned by omitting redundant hints and folding help into tooltip buttons", async () => {
    const actionsWithScriptAndLed = [
      ...ACTIONS_MOCK,
      {
        name: "run_script",
        title: "运行脚本/命令",
        description: "执行 shell 命令 (高阶玩法)",
        params: {
          cmd: { type: "string", title: "命令" },
          timeout_s: { type: "integer", title: "超时(秒)", optional: true },
        },
      },
      {
        name: "flash_led",
        title: "闪一下灯",
        description: "短暂显示颜色后恢复状态色",
        params: {
          color: { type: "color", title: "颜色", default: "#00BFFF" },
          duration_ms: { type: "integer", title: "时长(ms)", default: 600 },
        },
      },
    ];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? actionsWithScriptAndLed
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

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("KB1 实物俯视图")).toBeInTheDocument();
    });

    // K03 包含 open_url（两列：网址 + 浏览器 (留空=默认)）：不渲染冗余“可选参数”说明或重复问号按钮
    await user.click(screen.getByRole("button", { name: /^K03/ }));
    expect(screen.queryByText("可选参数，留空则使用默认行为")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "浏览器 (留空=默认)说明" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "打开网页说明" })).toBeInTheDocument();
    expect(screen.queryByText("使用系统默认或指定浏览器打开 http:// / https:// 网址")).not.toBeInTheDocument();

    // K02 包含 keyboard.hotkey：快捷键提示收起至问号按钮，不再内联占用高度
    await user.click(screen.getByRole("button", { name: /^K02/ }));
    expect(screen.getByRole("button", { name: "快捷键说明" })).toBeInTheDocument();
    expect(screen.queryByText(/点击「录制快捷键」后直接按下键盘组合键/)).not.toBeInTheDocument();

    // K01 添加 run_script：可选参数 timeout_s 提示收起至问号按钮，不导致双列输入框错位
    await user.click(screen.getByRole("button", { name: /^K01/ }));
    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    await user.click(screen.getByRole("combobox", { name: "第 1 步动作类型" }));
    await user.click(await screen.findByRole("option", { name: /运行脚本\/命令 \(run_script\)/ }));
    expect(screen.getByRole("button", { name: "超时(秒)说明" })).toBeInTheDocument();
    expect(screen.queryByText("可选参数，留空则使用默认行为")).not.toBeInTheDocument();

    // 切换为 flash_led：颜色字段不再内联渲染“格式: #RRGGBB”导致与 duration_ms 错位
    await user.click(screen.getByRole("combobox", { name: "第 1 步动作类型" }));
    await user.click(await screen.findByRole("option", { name: /闪一下灯 \(flash_led\)/ }));
    expect(screen.queryByText(/格式: #RRGGBB/)).not.toBeInTheDocument();
  });

  it("shows macOS brightness actions without param inputs and tests them on darwin", async () => {
    const macActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.brightness_down",
        title: "屏幕亮度−",
        description: "降低屏幕亮度",
        group: "macOS 系统",
        order: 0,
        platforms: ["darwin"],
        supported: true,
        params: {},
      },
      {
        name: "macos.brightness_up",
        title: "屏幕亮度+",
        description: "升高屏幕亮度",
        group: "macOS 系统",
        order: 10,
        platforms: ["darwin"],
        supported: true,
        params: {},
      },
    ];
    const testCalls: Array<{ action: string; params: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/actions/test" && init?.method === "POST") {
          const parsed = JSON.parse(String(init.body || "{}"));
          testCalls.push(parsed);
          return new Response(JSON.stringify({ ok: true, message: parsed.action }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? macActions
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "darwin",
                        display_name: "macOS",
                        input_permission_required: true,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    const stepCombo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    await user.click(stepCombo);

    expect(await screen.findByText("macOS 系统")).toBeInTheDocument();
    const downOpt = screen.getByRole("option", { name: /屏幕亮度− \(macos\.brightness_down\)/ });
    const upOpt = screen.getByRole("option", { name: /屏幕亮度\+ \(macos\.brightness_up\)/ });
    expect(downOpt).toBeInTheDocument();
    expect(upOpt).toBeInTheDocument();

    await user.click(upOpt);
    const stepCard = stepCombo.closest(".rounded-xl") as HTMLElement;
    expect(within(stepCard).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(stepCard).queryByRole("spinbutton")).not.toBeInTheDocument();
    expect(screen.queryByText("仅 macOS 可用")).not.toBeInTheDocument();

    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    await waitFor(() => {
      expect(testCalls).toEqual([{ action: "macos.brightness_up", params: {} }]);
    });
  });

  it("hides macOS picker options on win32 while preserving existing macOS steps with badge and delete/save", async () => {
    const winActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.brightness_down",
        title: "屏幕亮度−",
        description: "降低屏幕亮度",
        group: "macOS 系统",
        order: 0,
        platforms: ["darwin"],
        supported: false,
        params: {},
      },
      {
        name: "macos.brightness_up",
        title: "屏幕亮度+",
        description: "升高屏幕亮度",
        group: "macOS 系统",
        order: 10,
        platforms: ["darwin"],
        supported: false,
        params: {},
      },
    ];
    const winKeymap = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn0: {
          ...KEYMAP_MOCK.profiles.fn0,
          keys: {
            ...KEYMAP_MOCK.profiles.fn0.keys,
            K01: {
              on_press: [{ action: "macos.brightness_down", params: {} }],
            },
            K02: {
              on_press: [{ action: "keyboard.hotkey", params: { keys: "mod+c" } }],
            },
          },
        },
      },
    };
    const savedBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/config/keymap" && init?.method === "PUT") {
          savedBodies.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? winActions
              : url === "/api/v1/config/keymap"
                ? winKeymap
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "win32",
                        display_name: "Windows",
                        input_permission_required: false,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    // K01 has existing macos.brightness_down: displays friendly title and prominent badge
    const stepCombo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    expect(stepCombo).toHaveTextContent("屏幕亮度− (macos.brightness_down)");
    expect(screen.getByText("仅 macOS 可用")).toBeInTheDocument();

    // Picker hides "macOS 系统" group & unsupported macOS actions
    await user.click(stepCombo);
    expect(screen.queryByText("macOS 系统")).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.brightness_down/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.brightness_up/ })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    // User can add another cross-platform step while keeping the unsupported macOS step, then save
    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    const step2Combo = screen.getByRole("combobox", { name: "第 2 步动作类型" });
    expect(step2Combo).not.toHaveTextContent("macos.");

    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(savedBodies.length).toBe(1);
    });
    const saved = savedBodies[0] as typeof winKeymap;
    expect(saved.profiles.fn0.keys.K01.on_press[0].action).toBe("macos.brightness_down");

    // User can also delete the unsupported step and save cleanly
    await user.click(screen.getByRole("button", { name: "删除第 1 步" }));
    expect(screen.queryByText("仅 macOS 可用")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(savedBodies.length).toBe(2);
    });
  });

  it("supports macos.dictation selection, zero-param form, test run, and guidance toast on darwin", async () => {
    const macActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.dictation",
        title: "语音听写",
        description: "开关 macOS 语音听写",
        group: "macOS 系统",
        order: 40,
        platforms: ["darwin"],
        supported: true,
        params: {},
      },
    ];
    let returnDisabledGuidance = false;
    const testCalls: Array<{ action: string; params: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/actions/test" && init?.method === "POST") {
          const parsed = JSON.parse(String(init.body || "{}"));
          testCalls.push(parsed);
          if (returnDisabledGuidance) {
            return new Response(
              JSON.stringify({
                ok: false,
                message: "macOS 听写未开启或快捷键已禁用，请在「系统设置 → 键盘 → 听写」中启用后重试。",
              }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            );
          }
          return new Response(JSON.stringify({ ok: true, message: parsed.action }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? macActions
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "darwin",
                        display_name: "macOS",
                        input_permission_required: true,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    const stepCombo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    await user.click(stepCombo);

    const dictationOpt = await screen.findByRole("option", {
      name: /语音听写 \(macos\.dictation\)/,
    });
    await user.click(dictationOpt);

    const stepCard = stepCombo.closest(".rounded-xl") as HTMLElement;
    expect(within(stepCard).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(stepCard).queryByRole("spinbutton")).not.toBeInTheDocument();
    expect(screen.queryByText("仅 macOS 可用")).not.toBeInTheDocument();

    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    await waitFor(() => {
      expect(testCalls).toEqual([{ action: "macos.dictation", params: {} }]);
    });

    returnDisabledGuidance = true;
    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    expect(
      await screen.findByText(/请在「系统设置 → 键盘 → 听写」中启用后重试/)
    ).toBeInTheDocument();
  });

  it("hides macos.dictation in win32 picker while flagging existing step with macOS badge", async () => {
    const winActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.dictation",
        title: "语音听写",
        description: "开关 macOS 语音听写",
        group: "macOS 系统",
        order: 40,
        platforms: ["darwin"],
        supported: false,
        params: {},
      },
    ];
    const winKeymap = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn0: {
          ...KEYMAP_MOCK.profiles.fn0,
          keys: {
            ...KEYMAP_MOCK.profiles.fn0.keys,
            K01: {
              on_press: [{ action: "macos.dictation", params: {} }],
            },
            K02: {
              on_press: [{ action: "keyboard.hotkey", params: { keys: "mod+c" } }],
            },
          },
        },
      },
    };
    const savedBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/config/keymap" && init?.method === "PUT") {
          savedBodies.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? winActions
              : url === "/api/v1/config/keymap"
                ? winKeymap
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "win32",
                        display_name: "Windows",
                        input_permission_required: false,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    const stepCombo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    expect(stepCombo).toHaveTextContent("语音听写 (macos.dictation)");
    expect(screen.getByText("仅 macOS 可用")).toBeInTheDocument();

    await user.click(stepCombo);
    expect(screen.queryByText("macOS 系统")).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.dictation/ })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    await user.click(screen.getByRole("button", { name: "删除第 1 步" }));
    expect(screen.queryByText("仅 macOS 可用")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(savedBodies.length).toBe(1);
    });
  });

  it("renders dictation lighting card on darwin and supports preview, SSE status, validation, and save", async () => {
    const savedBodies: Array<Record<string, unknown>> = [];
    const previewCalls: Array<{ color: string; duration_ms: number }> = [];
    const darwinKeymap = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn0: {
          ...KEYMAP_MOCK.profiles.fn0,
          keys: {
            ...KEYMAP_MOCK.profiles.fn0.keys,
            K02: {
              on_press: [{ action: "keyboard.hotkey", params: { keys: "mod+c" } }],
            },
          },
        },
      },
      dictation_led: {
        enabled: false,
        active_color: "#FF3B30",
        end_flash_enabled: false,
        end_flash_color: "#34C759",
        end_flash_ms: 400,
      },
    };
    const darwinState = {
      ...STATE_MOCK,
      dictation: { active: false },
      host: {
        platform: "darwin",
        display_name: "macOS",
        input_permission_required: true,
        input_permission_granted: true,
        input_permission_hint: "",
        hid_permission_hint: "",
      },
    };

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/led/preview" && init?.method === "POST") {
          previewCalls.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        if (url === "/api/v1/config/keymap" && init?.method === "PUT") {
          savedBodies.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? ACTIONS_MOCK
              : url === "/api/v1/config/keymap"
                ? darwinKeymap
                : url === "/api/v1/state"
                  ? darwinState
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

    await user.click(screen.getByRole("tab", { name: /灯效规则/ }));
    const dictationCard = await screen.findByRole("region", {
      name: "语音输入灯光（仅 macOS）",
    });
    expect(dictationCard).toBeInTheDocument();

    expect(within(dictationCard).getByText("听写空闲")).toBeInTheDocument();

    // SSE pushes active dictation state + active color
    act(() => {
      MockEventSource.latest?.emit("state", {
        ...darwinState,
        led_status_color: [255, 59, 48],
        dictation: { active: true },
      });
    });
    expect(await within(dictationCard).findByText("听写进行中")).toBeInTheDocument();
    expect(screen.getByText("当前灯色 #FF3B30")).toBeInTheDocument();

    // Preview active color
    await user.click(within(dictationCard).getByRole("button", { name: /试灯/ }));
    await waitFor(() => {
      expect(previewCalls).toEqual([{ color: "#FF3B30", duration_ms: 1500 }]);
    });

    // Toggle switches & edit values, verify validation blocks invalid ms, then save valid
    const enableSwitch = within(dictationCard).getByRole("switch", { name: /启用听写进行中灯色/ });
    const flashSwitch = within(dictationCard).getByRole("switch", { name: /启用结束提示闪灯/ });
    await user.click(enableSwitch);
    await user.click(flashSwitch);
    expect(enableSwitch).toHaveAttribute("aria-checked", "true");
    expect(flashSwitch).toHaveAttribute("aria-checked", "true");

    const msInput = within(dictationCard).getByLabelText(/结束闪灯时长/, {
      selector: "input",
    });
    await user.clear(msInput);
    expect(msInput).toHaveValue(null);
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    expect(savedBodies.length).toBe(0);
    expect(await within(dictationCard).findByText(/100 ~ 5000/)).toBeInTheDocument();

    await user.type(msInput, "50");
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    expect(savedBodies.length).toBe(0);
    expect(await within(dictationCard).findByText(/100 ~ 5000/)).toBeInTheDocument();

    await user.clear(msInput);
    await user.type(msInput, "600");
    const activeColorInput = within(dictationCard).getByLabelText("进行中灯色") as HTMLInputElement;
    await user.clear(activeColorInput);
    await user.type(activeColorInput, "#FF453A");

    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(savedBodies.length).toBe(1);
    });
    expect(savedBodies[0].dictation_led).toEqual({
      enabled: true,
      active_color: "#FF453A",
      end_flash_enabled: true,
      end_flash_color: "#34C759",
      end_flash_ms: 600,
    });
  });

  it("hides dictation lighting card on win32 while preserving dictation_led when saving LED rules", async () => {
    const winSaved: Array<Record<string, unknown>> = [];
    const winKeymap = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn0: {
          ...KEYMAP_MOCK.profiles.fn0,
          keys: {
            ...KEYMAP_MOCK.profiles.fn0.keys,
            K02: {
              on_press: [{ action: "keyboard.hotkey", params: { keys: "mod+c" } }],
            },
          },
        },
      },
      dictation_led: {
        enabled: true,
        active_color: "#FF3B30",
        end_flash_enabled: false,
        end_flash_color: "#34C759",
        end_flash_ms: 400,
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/config/keymap" && init?.method === "PUT") {
          winSaved.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? ACTIONS_MOCK
              : url === "/api/v1/config/keymap"
                ? winKeymap
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      dictation: { active: false },
                      host: {
                        platform: "win32",
                        display_name: "Windows",
                        input_permission_required: false,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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
    await user.click(screen.getByRole("tab", { name: /灯效规则/ }));
    expect(screen.getByText("媒体 / 层灯效规则")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /语音输入灯光/ })).not.toBeInTheDocument();
    expect(screen.queryByText("语音输入灯光（仅 macOS）")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /添加灯效规则/ }));
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(winSaved.length).toBe(1);
    });
    expect((winSaved[0].dictation_led as Record<string, unknown>).enabled).toBe(true);
  });

  it("supports macos.mission_control, macos.spotlight, and macos.do_not_disturb (incl. optional shortcut_name) on darwin", async () => {
    const macActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.mission_control",
        title: "调度中心",
        description: "打开或退出 macOS 调度中心",
        group: "macOS 系统",
        order: 20,
        platforms: ["darwin"],
        supported: true,
        params: {},
      },
      {
        name: "macos.spotlight",
        title: "聚焦搜索",
        description: "打开或关闭 macOS 聚焦搜索",
        group: "macOS 系统",
        order: 30,
        platforms: ["darwin"],
        supported: true,
        params: {},
      },
      {
        name: "macos.do_not_disturb",
        title: "勿扰模式",
        description: "切换 macOS 勿扰/专注模式",
        group: "macOS 系统",
        order: 50,
        platforms: ["darwin"],
        supported: true,
        params: {
          shortcut_name: {
            type: "string",
            title: "快捷指令名称 (留空=仅用系统快捷键)",
            optional: true,
            default: "Toggle Do Not Disturb",
            placeholder: "Toggle Do Not Disturb",
          },
        },
      },
    ];
    let returnDndGuidance = false;
    const testCalls: Array<{ action: string; params: Record<string, unknown> }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/actions/test" && init?.method === "POST") {
          const parsed = JSON.parse(String(init.body || "{}"));
          testCalls.push(parsed);
          if (returnDndGuidance) {
            return new Response(
              JSON.stringify({
                ok: false,
                message:
                  "未配置 macOS 勿扰模式触发方式。请在「系统设置 → 键盘 → 键盘快捷键」设置快捷键或在「快捷指令」App 创建「Toggle Do Not Disturb」。",
              }),
              { status: 200, headers: { "Content-Type": "application/json" } }
            );
          }
          return new Response(JSON.stringify({ ok: true, message: parsed.action }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? macActions
              : url === "/api/v1/config/keymap"
                ? KEYMAP_MOCK
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "darwin",
                        display_name: "macOS",
                        input_permission_required: true,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    await user.click(screen.getByRole("button", { name: /添加动作步骤/ }));
    const stepCombo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    const stepCard = stepCombo.closest(".rounded-xl") as HTMLElement;

    // 1) Mission Control: zero params & test run
    await user.click(stepCombo);
    await user.click(await screen.findByRole("option", { name: /调度中心 \(macos\.mission_control\)/ }));
    expect(within(stepCard).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(stepCard).queryByRole("spinbutton")).not.toBeInTheDocument();
    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    await waitFor(() => {
      expect(testCalls).toEqual([{ action: "macos.mission_control", params: {} }]);
    });

    // 2) Spotlight: zero params & test run
    await user.click(stepCombo);
    await user.click(await screen.findByRole("option", { name: /聚焦搜索 \(macos\.spotlight\)/ }));
    expect(within(stepCard).queryByRole("textbox")).not.toBeInTheDocument();
    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    await waitFor(() => {
      expect(testCalls[1]).toEqual({ action: "macos.spotlight", params: {} });
    });

    // 3) Do Not Disturb: optional shortcut_name defaults to "Toggle Do Not Disturb", editable & clearable
    await user.click(stepCombo);
    await user.click(await screen.findByRole("option", { name: /勿扰模式 \(macos\.do_not_disturb\)/ }));
    const shortcutInput = within(stepCard).getByLabelText("快捷指令名称 (留空=仅用系统快捷键)") as HTMLInputElement;
    expect(shortcutInput.value).toBe("Toggle Do Not Disturb");
    expect(
      within(stepCard).queryByRole("button", { name: /快捷指令名称.*说明/ })
    ).not.toBeInTheDocument();

    await user.clear(shortcutInput);
    expect(shortcutInput.value).toBe("");
    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    await waitFor(() => {
      expect(testCalls[2]).toEqual({
        action: "macos.do_not_disturb",
        params: { shortcut_name: "" },
      });
    });

    await user.type(shortcutInput, "Focus Work");
    expect(shortcutInput.value).toBe("Focus Work");
    returnDndGuidance = true;
    await user.click(within(stepCard).getByRole("button", { name: /试跑/ }));
    expect(
      await screen.findByText(/未配置 macOS 勿扰模式触发方式/)
    ).toBeInTheDocument();
  });

  it("hides mission_control, spotlight, and do_not_disturb in win32 picker while flagging existing steps", async () => {
    const winActions = [
      ...ACTIONS_MOCK.map((a) => ({ ...a, platforms: [] as string[], supported: true })),
      {
        name: "macos.mission_control",
        title: "调度中心",
        description: "打开或退出 macOS 调度中心",
        group: "macOS 系统",
        order: 20,
        platforms: ["darwin"],
        supported: false,
        params: {},
      },
      {
        name: "macos.spotlight",
        title: "聚焦搜索",
        description: "打开或关闭 macOS 聚焦搜索",
        group: "macOS 系统",
        order: 30,
        platforms: ["darwin"],
        supported: false,
        params: {},
      },
      {
        name: "macos.do_not_disturb",
        title: "勿扰模式",
        description: "切换 macOS 勿扰/专注模式",
        group: "macOS 系统",
        order: 50,
        platforms: ["darwin"],
        supported: false,
        params: {
          shortcut_name: {
            type: "string",
            title: "快捷指令名称 (留空=仅用系统快捷键)",
            optional: true,
            default: "Toggle Do Not Disturb",
          },
        },
      },
    ];
    const winKeymap = {
      ...KEYMAP_MOCK,
      profiles: {
        ...KEYMAP_MOCK.profiles,
        fn0: {
          ...KEYMAP_MOCK.profiles.fn0,
          keys: {
            ...KEYMAP_MOCK.profiles.fn0.keys,
            K01: {
              on_press: [
                { action: "macos.mission_control", params: {} },
                { action: "macos.spotlight", params: {} },
                { action: "macos.do_not_disturb", params: { shortcut_name: "Focus Work" } },
              ],
            },
            K02: {
              on_press: [{ action: "keyboard.hotkey", params: { keys: "mod+c" } }],
            },
          },
        },
      },
    };
    const savedBodies: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url === "/api/v1/config/keymap" && init?.method === "PUT") {
          savedBodies.push(JSON.parse(String(init.body || "{}")));
          return new Response(JSON.stringify({ ok: true }), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          });
        }
        const body =
          url === "/api/v1/layout"
            ? LAYOUT_MOCK
            : url === "/api/v1/actions"
              ? winActions
              : url === "/api/v1/config/keymap"
                ? winKeymap
                : url === "/api/v1/state"
                  ? {
                      ...STATE_MOCK,
                      host: {
                        platform: "win32",
                        display_name: "Windows",
                        input_permission_required: false,
                        input_permission_granted: true,
                        input_permission_hint: "",
                        hid_permission_hint: "",
                      },
                    }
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

    const step1Combo = screen.getByRole("combobox", { name: "第 1 步动作类型" });
    const step2Combo = screen.getByRole("combobox", { name: "第 2 步动作类型" });
    const step3Combo = screen.getByRole("combobox", { name: "第 3 步动作类型" });
    expect(step1Combo).toHaveTextContent("调度中心 (macos.mission_control)");
    expect(step2Combo).toHaveTextContent("聚焦搜索 (macos.spotlight)");
    expect(step3Combo).toHaveTextContent("勿扰模式 (macos.do_not_disturb)");
    expect(screen.getAllByText("仅 macOS 可用")).toHaveLength(3);

    await user.click(step1Combo);
    expect(screen.queryByText("macOS 系统")).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.mission_control/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.spotlight/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /macos\.do_not_disturb/ })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");

    // Delete 1st step (mission_control), keep spotlight & do_not_disturb, then save cleanly
    await user.click(screen.getByRole("button", { name: "删除第 1 步" }));
    expect(screen.getAllByText("仅 macOS 可用")).toHaveLength(2);
    await user.click(screen.getByRole("button", { name: /保存并热重载/ }));
    await waitFor(() => {
      expect(savedBodies.length).toBe(1);
    });
    const saved = savedBodies[0] as typeof winKeymap;
    expect(saved.profiles.fn0.keys.K01.on_press.map((s) => s.action)).toEqual([
      "macos.spotlight",
      "macos.do_not_disturb",
    ]);
  });
});
