const MODIFIER_ORDER = ["cmd", "ctrl", "alt", "shift"] as const;

const MODIFIER_ALIASES: Record<string, (typeof MODIFIER_ORDER)[number]> = {
  cmd: "cmd",
  command: "cmd",
  meta: "cmd",
  super: "cmd",
  win: "cmd",
  ctrl: "ctrl",
  control: "ctrl",
  alt: "alt",
  option: "alt",
  opt: "alt",
  shift: "shift",
};

const KEY_ALIASES: Record<string, string> = {
  return: "enter",
  enter: "enter",
  esc: "escape",
  escape: "escape",
  bs: "backspace",
  backspace: "backspace",
  del: "delete",
  delete: "delete",
  forwarddelete: "delete",
  space: "space",
  spacebar: "space",
  tab: "tab",
  up: "up",
  arrowup: "up",
  down: "down",
  arrowdown: "down",
  left: "left",
  arrowleft: "left",
  right: "right",
  arrowright: "right",
  home: "home",
  end: "end",
  pageup: "pageup",
  pgup: "pageup",
  pagedown: "pagedown",
  pgdn: "pagedown",
  pgdown: "pagedown",
  minus: "-",
  equal: "=",
  plus: "=",
  leftbracket: "[",
  bracketleft: "[",
  rightbracket: "]",
  bracketright: "]",
  semicolon: ";",
  quote: "'",
  backslash: "\\",
  comma: ",",
  period: ".",
  slash: "/",
  grave: "`",
  backtick: "`",
};

const VALID_MAIN_KEYS = new Set<string>([
  ..."abcdefghijklmnopqrstuvwxyz".split(""),
  ..."0123456789".split(""),
  ...Array.from({ length: 20 }, (_, i) => `f${i + 1}`),
  "space",
  "tab",
  "enter",
  "escape",
  "backspace",
  "delete",
  "up",
  "down",
  "left",
  "right",
  "home",
  "end",
  "pageup",
  "pagedown",
  "-",
  "=",
  "[",
  "]",
  ";",
  "'",
  "\\",
  ",",
  ".",
  "/",
  "`",
]);

const CODE_TO_KEY: Record<string, string> = {
  Space: "space",
  Enter: "enter",
  NumpadEnter: "enter",
  Tab: "tab",
  Escape: "escape",
  Backspace: "backspace",
  Delete: "delete",
  ArrowUp: "up",
  ArrowDown: "down",
  ArrowLeft: "left",
  ArrowRight: "right",
  Home: "home",
  End: "end",
  PageUp: "pageup",
  PageDown: "pagedown",
  Minus: "-",
  Equal: "=",
  BracketLeft: "[",
  BracketRight: "]",
  Semicolon: ";",
  Quote: "'",
  Backslash: "\\",
  Comma: ",",
  Period: ".",
  Slash: "/",
  Backquote: "`",
};

const MODIFIER_ONLY_KEYS = new Set([
  "meta",
  "control",
  "alt",
  "shift",
  "capslock",
  "os",
  "super",
]);

/**
 * 解析并规范化快捷键字符串（例如 "Shift+Command+4" -> "cmd+shift+4"）。
 * 格式非法或包含未知键名时返回 null。
 */
export function normalizeHotkey(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  const parts = trimmed.split("+").map((p) => p.trim().toLowerCase());
  if (parts.some((p) => !p)) return null;

  const mods = new Set<(typeof MODIFIER_ORDER)[number]>();
  let mainKey: string | null = null;

  for (const token of parts) {
    const mod = MODIFIER_ALIASES[token];
    if (mod) {
      mods.add(mod);
      continue;
    }
    const canonical = KEY_ALIASES[token] ?? token;
    if (!VALID_MAIN_KEYS.has(canonical)) {
      return null;
    }
    if (mainKey !== null) {
      return null;
    }
    mainKey = canonical;
  }

  if (!mainKey) return null;

  const orderedMods = MODIFIER_ORDER.filter((m) => mods.has(m));
  return [...orderedMods, mainKey].join("+");
}

export function isValidHotkey(raw: string): boolean {
  return normalizeHotkey(raw) !== null;
}

/**
 * 从浏览器 KeyboardEvent 提取规范化快捷键字符串；纯修饰键按下返回 null。
 */
export function hotkeyFromKeyboardEvent(e: {
  key: string;
  code?: string;
  metaKey: boolean;
  ctrlKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
}): string | null {
  const keyLower = (e.key || "").toLowerCase();
  if (MODIFIER_ONLY_KEYS.has(keyLower)) {
    return null;
  }

  let mainKey: string | null = null;
  const code = e.code || "";

  if (code.startsWith("Key") && code.length === 4) {
    mainKey = code.slice(3).toLowerCase();
  } else if (code.startsWith("Digit") && code.length === 6) {
    mainKey = code.slice(5);
  } else if (/^F([1-9]|1\d|20)$/.test(code)) {
    mainKey = code.toLowerCase();
  } else if (CODE_TO_KEY[code]) {
    mainKey = CODE_TO_KEY[code];
  } else {
    const rawKey = e.key === " " ? "space" : keyLower;
    const canonical = KEY_ALIASES[rawKey] ?? rawKey;
    if (VALID_MAIN_KEYS.has(canonical)) {
      mainKey = canonical;
    }
  }

  if (!mainKey) return null;

  const mods: string[] = [];
  if (e.metaKey) mods.push("cmd");
  if (e.ctrlKey) mods.push("ctrl");
  if (e.altKey) mods.push("alt");
  if (e.shiftKey) mods.push("shift");

  return [...mods, mainKey].join("+");
}
