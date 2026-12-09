"""Custom emoji with caller-supplied fallbacks.

Application emoji can be uploaded with `scripts/upload_emojis.py`. The `custom`,
`custom_prefix`, and `emoji` helpers retain their Unicode fallbacks when no emoji
map is present. Legacy `md`, `prefix`, and `spark` helpers keep ASCII fallbacks.
"""

from __future__ import annotations

import json
import os
from typing import Any

MAP_PATH = os.getenv("EMOJI_MAP", "data/emoji_map.json")
ASCII = {
    "arrow_right": "->",
    "arrow_left": "<-",
    "dots": "...",
    "bullet": "-",
    "cursor": "|",
    "minus": "-",
}
SPARK_ASCII = "_.-:=+*#"  # eight levels, lowest to highest
_map: dict[str, str] = {}


def load(path=None) -> int:
    """Read a name-to-emoji map. Returns the number of custom emoji loaded."""
    global _map
    try:
        with open(path or MAP_PATH, encoding="utf8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("emoji map must contain a JSON object")
        _map = {
            str(k): str(v)
            for k, v in data.items()
            if isinstance(v, str) and v.startswith("<")
        }
    except (OSError, ValueError, TypeError):
        _map = {}
    return len(_map)


def md(name: str) -> str:
    """Return custom emoji markup, an ASCII fallback, or an empty string."""
    return _map.get(name) or ASCII.get(name, "")


def custom(name: str, fallback: str = "") -> str:
    """Return uploaded custom emoji markup, or `fallback` when unavailable."""
    return _map.get(name) or fallback


def emoji(name: str, fallback: str = ""):
    """Return uploaded custom emoji, or `fallback`, for Discord components."""
    return partial(name) or fallback or None


def has(name: str) -> bool:
    """Return whether custom emoji `name` has been loaded from the emoji map."""
    return name in _map


def custom_prefix(name: str, fallback: str = "") -> str:
    """Return uploaded custom emoji or `fallback`, plus a trailing space."""
    markup = custom(name, fallback)
    return markup + " " if markup else ""


def prefix(name: str) -> str:
    """Return `md(name)` plus a trailing space, or an empty string."""
    markup = md(name)
    return markup + " " if markup else ""


def partial(name: str):
    """Return a `discord.PartialEmoji`, or `None` when not uploaded."""
    markup = _map.get(name)
    if not markup:
        return None
    import discord

    return discord.PartialEmoji.from_str(markup)


def spark(values) -> str:
    """Render a small bar chart with custom emoji or ASCII levels."""
    if not values:
        return ""
    hi = max(values)
    levels = [0 if hi <= 0 else min(7, int(v / hi * 7 + 0.5)) for v in values]
    if all(f"bar_{i}" in _map for i in range(1, 9)):
        return "".join(_map[f"bar_{level + 1}"] for level in levels)
    return "".join(SPARK_ASCII[level] for level in levels)


def markup(emoji: dict[str, Any]) -> str:
    """Convert a Discord emoji object to `<:name:id>` or `<a:name:id>`."""
    prefix = "a" if emoji.get("animated") else ""
    return f"<{prefix}:{emoji['name']}:{emoji['id']}>"
