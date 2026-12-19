"""跨平台纯校验与规范化函数 (零操作系统依赖)。"""

from __future__ import annotations

from urllib.parse import urlsplit

_MODIFIER_ORDER: tuple[str, ...] = ("mod", "cmd", "ctrl", "alt", "shift")
_RESOLVED_MODIFIER_ORDER: tuple[str, ...] = ("cmd", "ctrl", "alt", "shift")

_MODIFIER_ALIASES: dict[str, str] = {
    "mod": "mod",
    "primary": "mod",
    "accel": "mod",
    "cmdorctrl": "mod",
    "cmd": "cmd",
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "win": "cmd",
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "alt",
    "option": "alt",
    "opt": "alt",
    "shift": "shift",
}

_KEY_ALIASES: dict[str, str] = {
    "return": "enter",
    "enter": "enter",
    "esc": "escape",
    "escape": "escape",
    "bs": "backspace",
    "backspace": "backspace",
    "del": "delete",
    "delete": "delete",
    "forwarddelete": "delete",
    "space": "space",
    "spacebar": "space",
    "tab": "tab",
    "up": "up",
    "arrowup": "up",
    "down": "down",
    "arrowdown": "down",
    "left": "left",
    "arrowleft": "left",
    "right": "right",
    "arrowright": "right",
    "home": "home",
    "end": "end",
    "pageup": "pageup",
    "pgup": "pageup",
    "pagedown": "pagedown",
    "pgdn": "pagedown",
    "pgdown": "pagedown",
    "minus": "-",
    "equal": "=",
    "plus": "=",
    "leftbracket": "[",
    "bracketleft": "[",
    "rightbracket": "]",
    "bracketright": "]",
    "semicolon": ";",
    "quote": "'",
    "backslash": "\\",
    "comma": ",",
    "period": ".",
    "slash": "/",
    "grave": "`",
    "backtick": "`",
}

_CANONICAL_KEYS: frozenset[str] = frozenset(
    {
        *("abcdefghijklmnopqrstuvwxyz"),
        *("0123456789"),
        *(f"f{i}" for i in range(1, 21)),
        "enter",
        "tab",
        "space",
        "backspace",
        "escape",
        "delete",
        "home",
        "end",
        "pageup",
        "pagedown",
        "left",
        "right",
        "up",
        "down",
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
    }
)

_MOUSE_BUTTONS: frozenset[str] = frozenset({"left", "right", "middle"})
_SCROLL_DIRECTION_NAMES: frozenset[str] = frozenset({"up", "down", "left", "right"})
_VOLUME_OPS: frozenset[str] = frozenset({"up", "down", "mute", "unmute", "toggle"})
_BRIGHTNESS_DIRECTIONS: frozenset[str] = frozenset({"up", "down"})
_MEDIA_VERBS: frozenset[str] = frozenset(
    {"play", "pause", "play_pause", "previous", "next", "stop"}
)


def validate_mouse_click(button: str, clicks: int) -> tuple[str, int]:
    """校验并返回规范化的 `(button, clicks)` 参数。"""
    if not isinstance(button, str) or button not in _MOUSE_BUTTONS:
        raise ValueError(f"不支持的鼠标按键: {button!r} (应为 left/right/middle)")
    if isinstance(clicks, bool) or not isinstance(clicks, int) or not 1 <= clicks <= 2:
        raise ValueError(f"clicks 必须是 1 或 2 之间的整数: {clicks!r}")
    return button, clicks


def validate_mouse_scroll(direction: str, amount: int) -> tuple[str, int]:
    """校验并返回规范化的 `(direction, amount)` 参数。"""
    if not isinstance(direction, str) or direction not in _SCROLL_DIRECTION_NAMES:
        raise ValueError(
            f"不支持的滚动方向: {direction!r} (应为 up/down/left/right)"
        )
    if isinstance(amount, bool) or not isinstance(amount, int) or not 1 <= amount <= 50:
        raise ValueError(f"amount 必须是 1..50 之间的整数: {amount!r}")
    return direction, amount


def validate_volume_op(kind: str) -> str:
    """校验并返回规范化的音量操作类型。"""
    if not isinstance(kind, str) or kind not in _VOLUME_OPS:
        raise ValueError(
            f"不支持的音量操作: {kind!r} (应为 up/down/mute/unmute/toggle)"
        )
    return kind


def validate_brightness_direction(direction: str) -> str:
    """校验并返回规范化的屏幕亮度调节方向。"""
    if not isinstance(direction, str) or direction not in _BRIGHTNESS_DIRECTIONS:
        raise ValueError(
            f"不支持的亮度调节方向: {direction!r} (应为 up/down)"
        )
    return direction


def validate_media_verb(verb: str) -> str:
    """校验并返回规范化的媒体播放控制动词。"""
    if not isinstance(verb, str) or verb not in _MEDIA_VERBS:
        raise ValueError(
            f"不支持的媒体播放动作: {verb!r} "
            "(应为 play/pause/play_pause/previous/next/stop)"
        )
    return verb


def normalize_hotkey(raw: str) -> tuple[list[str], str]:
    """解析并规范化快捷键字符串, 返回 `(modifiers, key)`。

    modifiers 按固定顺序 `mod`, `cmd`, `ctrl`, `alt`, `shift` 去重排列。
    遇到空串、缺少主键、多主键或未知键名时抛出 `ValueError`。
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("快捷键不能为空")

    parts = [p.strip().lower() for p in raw.split("+")]
    if any(not p for p in parts):
        raise ValueError(f"快捷键格式无效: {raw!r}")

    mods_set: set[str] = set()
    main_key: str | None = None

    for token in parts:
        mod = _MODIFIER_ALIASES.get(token)
        if mod is not None:
            mods_set.add(mod)
            continue
        canonical_key = _KEY_ALIASES.get(token, token)
        if canonical_key not in _CANONICAL_KEYS:
            raise ValueError(f"不支持的键名: {token!r}")
        if main_key is not None:
            raise ValueError(f"快捷键只能包含一个非修饰键: {raw!r}")
        main_key = canonical_key

    if main_key is None:
        raise ValueError(f"快捷键缺少主键 (不能只有修饰键): {raw!r}")

    ordered_mods = [m for m in _MODIFIER_ORDER if m in mods_set]
    return ordered_mods, main_key


def format_hotkey(modifiers: list[str], key: str) -> str:
    """将规范化后的修饰键列表与主键格式化为 `cmd+shift+4` 形式。"""
    return "+".join([*modifiers, key])


def resolve_hotkey_modifiers(modifiers: list[str], platform: str) -> list[str]:
    """将逻辑修饰键 `mod` 解析为具体平台修饰键并按固定顺序去重排列。"""
    plat = platform.lower()
    mod_target = "cmd" if plat == "darwin" else "ctrl"
    resolved: set[str] = set()
    for mod in modifiers:
        resolved.add(mod_target if mod == "mod" else mod)
    return [m for m in _RESOLVED_MODIFIER_ORDER if m in resolved]


def resolve_hotkey_for_platform(raw: str, platform: str) -> tuple[list[str], str]:
    """解析快捷键并把其中的 `mod` 按目标平台展开为 `cmd` 或 `ctrl`。"""
    mods, key = normalize_hotkey(raw)
    return resolve_hotkey_modifiers(mods, platform), key


def clean_optional_str(value: str | None) -> str | None:
    """去除可选字符串参数的首尾空白；空串或 None 返回 None。"""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def validate_shortcut_name(shortcut_name: str | None) -> str | None:
    """校验并返回去空白后的可选快捷指令名称；空串或 None 返回 None。"""
    if shortcut_name is not None and not isinstance(shortcut_name, str):
        raise ValueError("shortcut_name 参数必须是字符串")
    return clean_optional_str(shortcut_name)


def validate_app_name(app: str) -> str:
    """校验并返回去空白后的非空应用名。"""
    clean_app = clean_optional_str(app)
    if clean_app is None:
        raise ValueError("缺少 app 参数")
    return clean_app


def validate_clipboard_text(text: str) -> str:
    """校验系统剪贴板写入内容必须为字符串。"""
    if not isinstance(text, str):
        raise ValueError("剪贴板内容必须是字符串")
    return text


def validate_type_text(text: str) -> str:
    """校验直接文本输入内容非空。"""
    if not isinstance(text, str) or not text:
        raise ValueError("输入文本不能为空")
    return text


def validate_http_url(url: str) -> str:
    """校验并规范化 URL，严格仅允许 `http://` 与 `https://` 协议且 host 非空。"""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("网址不能为空")
    cleaned = url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("网址不能包含空白字符")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("仅允许 http:// 或 https:// 协议的网址")
    return cleaned
