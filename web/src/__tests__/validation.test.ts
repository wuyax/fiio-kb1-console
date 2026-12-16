import { describe, expect, it } from "vitest";
import {
  isValidHexColor,
  isValidHttpUrl,
  validateActionStep,
  validateHotSettings,
  validateKeymapDraft,
} from "@/lib/validation";
import type { ActionSchema, KeymapConfig } from "@/types/api";

const SCHEMAS: ActionSchema[] = [
  {
    name: "flash_led",
    title: "闪一下灯",
    description: "闪灯",
    params: {
      color: { type: "color", title: "颜色", default: "#00BFFF" },
      duration_ms: { type: "integer", title: "时长", default: 600 },
    },
  },
  {
    name: "launch_app",
    title: "打开应用",
    description: "启动",
    params: {
      app: { type: "string", title: "应用名" },
    },
  },
  {
    name: "delay",
    title: "延时等待",
    description: "在动作步骤间等待指定毫秒数",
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
    name: "keyboard.hotkey",
    title: "键盘快捷键",
    description: "发送快捷键",
    params: {
      keys: { type: "string", title: "快捷键", format: "hotkey" },
    },
  },
  {
    name: "open_url",
    title: "打开网页",
    description: "使用默认或指定浏览器打开网页",
    params: {
      url: { type: "string", title: "网址", format: "url" },
      browser: { type: "string", title: "浏览器", optional: true },
    },
  },
  {
    name: "type_text",
    title: "输入文本",
    description: "粘贴或逐字键入文本",
    params: {
      text: { type: "string", title: "文本内容" },
      mode: {
        type: "string",
        title: "输入模式",
        enum: ["paste", "type"],
        default: "paste",
      },
    },
  },
  {
    name: "mouse.click",
    title: "鼠标点击",
    description: "模拟鼠标点击",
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
    description: "模拟鼠标滚轮滚动",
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
    name: "media.control",
    title: "媒体控制",
    description: "媒体和音量控制",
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
      app: { type: "string", title: "目标应用", optional: true },
    },
  },
];

const SCHEMA_MAP = new Map(SCHEMAS.map((s) => [s.name, s]));

describe("validation", () => {
  it("validates hex colors and action step parameters", () => {
    expect(isValidHexColor("#00ff00")).toBe(true);
    expect(isValidHexColor("00ff00")).toBe(false);

    const err = validateActionStep(
      { action: "flash_led", params: { color: "bad", duration_ms: -5 } },
      SCHEMA_MAP
    );
    expect(err.color).toBeTruthy();
    expect(err.duration_ms).toBeTruthy();

    const ok = validateActionStep(
      { action: "flash_led", params: { color: "#00BFFF", duration_ms: 500 } },
      SCHEMA_MAP
    );
    expect(ok).toEqual({});
  });

  it("validates full keymap draft and hot settings bounds", () => {
    const km: KeymapConfig = {
      version: 1,
      profiles: {
        fn0: {
          keys: {
            K01: {
              on_press: [{ action: "launch_app", params: { app: "" } }],
            },
          },
        },
      },
      led: [{ when: { media: "playing" }, color: "#ZZZ" }],
    };
    const issues = validateKeymapDraft(km, SCHEMA_MAP);
    expect(issues.length).toBe(2);

    const settingErrs = validateHotSettings({
      media: { apps: [], poll_interval_s: 0.05 },
      led: { idle_color: "red" },
      gestures: { long_press_ms: 50, double_press_ms: 3000 },
      log: { level: "INFO" },
    });
    expect(Object.keys(settingErrs)).toEqual(
      expect.arrayContaining([
        "apps",
        "poll_interval_s",
        "idle_color",
        "long_press_ms",
        "double_press_ms",
      ])
    );
  });

  it("enforces integer min/max bounds such as delay ms (10..10000)", () => {
    expect(
      validateActionStep({ action: "delay", params: { ms: 9 } }, SCHEMA_MAP).ms
    ).toBeTruthy();
    expect(
      validateActionStep({ action: "delay", params: { ms: 10001 } }, SCHEMA_MAP).ms
    ).toBeTruthy();
    expect(
      validateActionStep({ action: "delay", params: { ms: 12.5 } }, SCHEMA_MAP).ms
    ).toBeTruthy();
    expect(
      validateActionStep({ action: "delay", params: { ms: 10 } }, SCHEMA_MAP)
    ).toEqual({});
    expect(
      validateActionStep({ action: "delay", params: { ms: 10000 } }, SCHEMA_MAP)
    ).toEqual({});
  });

  it("validates keyboard.hotkey format and rejects empty or unknown keys", () => {
    for (const good of ["cmd+c", "Shift+Command+4", "ctrl+tab", "space", "f12", "esc"]) {
      expect(
        validateActionStep({ action: "keyboard.hotkey", params: { keys: good } }, SCHEMA_MAP)
      ).toEqual({});
    }

    for (const bad of ["", "cmd+", "cmd+bogus", "cmd+shift", "a+b"]) {
      const err = validateActionStep(
        { action: "keyboard.hotkey", params: { keys: bad } },
        SCHEMA_MAP
      );
      expect(err.keys).toBeTruthy();
    }
  });

  it("validates open_url http/https scheme and type_text non-empty/mode", () => {
    for (const good of ["https://example.com", "http://localhost:8765/a?b=1"]) {
      expect(isValidHttpUrl(good)).toBe(true);
      expect(
        validateActionStep({ action: "open_url", params: { url: good } }, SCHEMA_MAP)
      ).toEqual({});
      expect(
        validateActionStep(
          { action: "open_url", params: { url: good, browser: "Safari" } },
          SCHEMA_MAP
        )
      ).toEqual({});
    }

    for (const bad of [
      "",
      "file:///etc/passwd",
      "javascript:alert(1)",
      "ftp://example.com",
      "example.com",
      "https:///path",
      "https://exa mple.com",
    ]) {
      expect(isValidHttpUrl(bad)).toBe(false);
      expect(
        validateActionStep({ action: "open_url", params: { url: bad } }, SCHEMA_MAP).url
      ).toBeTruthy();
    }

    expect(
      validateActionStep({ action: "type_text", params: { text: "", mode: "paste" } }, SCHEMA_MAP).text
    ).toBeTruthy();
    expect(
      validateActionStep({ action: "type_text", params: { text: "   ", mode: "type" } }, SCHEMA_MAP).text
    ).toBeTruthy();
    expect(
      validateActionStep({ action: "type_text", params: { text: "hi", mode: "bad" } }, SCHEMA_MAP).mode
    ).toBeTruthy();
    expect(
      validateActionStep(
        { action: "type_text", params: { text: "你好 🌍\n第二行", mode: "paste" } },
        SCHEMA_MAP
      )
    ).toEqual({});
    expect(
      validateActionStep(
        { action: "type_text", params: { text: "hello", mode: "type" } },
        SCHEMA_MAP
      )
    ).toEqual({});
  });

  it("validates mouse.click clicks (1..2), mouse.scroll amount (1..50), and media.control volume commands", () => {
    expect(
      validateActionStep({ action: "mouse.click", params: {} }, SCHEMA_MAP)
    ).toEqual({});
    expect(
      validateActionStep({ action: "mouse.scroll", params: {} }, SCHEMA_MAP)
    ).toEqual({});
    expect(
      validateActionStep(
        { action: "mouse.click", params: { button: "right", clicks: 1 } },
        SCHEMA_MAP
      )
    ).toEqual({});
    expect(
      validateActionStep(
        { action: "mouse.click", params: { button: "middle", clicks: 2 } },
        SCHEMA_MAP
      )
    ).toEqual({});

    for (const badClicks of [0, 3, 1.5, ""]) {
      const err = validateActionStep(
        { action: "mouse.click", params: { button: "left", clicks: badClicks } },
        SCHEMA_MAP
      );
      expect(err.clicks).toBeTruthy();
    }
    expect(
      validateActionStep(
        { action: "mouse.click", params: { button: "left", clicks: 3 } },
        SCHEMA_MAP
      ).clicks
    ).toContain("1 ~ 2");
    expect(
      validateActionStep(
        { action: "mouse.click", params: { button: "side", clicks: 1 } },
        SCHEMA_MAP
      ).button
    ).toBeTruthy();

    expect(
      validateActionStep(
        { action: "mouse.scroll", params: { direction: "up", amount: 1 } },
        SCHEMA_MAP
      )
    ).toEqual({});
    expect(
      validateActionStep(
        { action: "mouse.scroll", params: { direction: "right", amount: 50 } },
        SCHEMA_MAP
      )
    ).toEqual({});

    for (const badAmt of [0, 51, -1, 2.5, ""]) {
      const err = validateActionStep(
        { action: "mouse.scroll", params: { direction: "down", amount: badAmt } },
        SCHEMA_MAP
      );
      expect(err.amount).toBeTruthy();
    }
    expect(
      validateActionStep(
        { action: "mouse.scroll", params: { direction: "down", amount: 51 } },
        SCHEMA_MAP
      ).amount
    ).toContain("1 ~ 50");
    expect(
      validateActionStep(
        { action: "mouse.scroll", params: { direction: "diagonal", amount: 3 } },
        SCHEMA_MAP
      ).direction
    ).toBeTruthy();

    for (const vcmd of ["volume.up", "volume.down", "volume.mute"]) {
      expect(
        validateActionStep({ action: "media.control", params: { cmd: vcmd } }, SCHEMA_MAP)
      ).toEqual({});
    }
  });
});
