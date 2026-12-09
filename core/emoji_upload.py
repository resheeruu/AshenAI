"""Upload the bundled AshenAI emoji as Discord application emoji.

`sync()` is the one-shot self-setup used at bot startup: when the emoji map is
missing it lists the application's existing `ai_*` emoji, uploads anything
absent from `bot/assets/discord-emoji`, writes the name-to-markup map, and
reloads `core.icons` so the running bot renders custom emoji immediately.
`scripts/upload_emojis.py` reuses the same code for manual runs.

Every failure path logs only status codes or exception types, never the
token, and leaves the original Unicode fallbacks in place.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
from pathlib import Path
from typing import Any

import aiohttp

from core import icons

log = logging.getLogger("ashen.emoji")

API = "https://discord.com/api/v10"
ASSETS = Path(__file__).resolve().parent.parent / "bot" / "assets" / "discord-emoji"
MIME_TYPES = {
    ".png": "image/png",
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
ESSENTIALS = [
    "check",
    "x",
    "warn",
    "info",
    "key",
    "lock",
    "shield",
    "refresh",
    "shorter",
    "plus",
    "trash",
    "chat",
    "chart",
    "compare",
    "users",
    "model",
    "sliders",
    "bolt",
    "eye",
    "eyeoff",
    "arrow_right",
    "arrow_left",
    "bullet",
    "cursor",
    "dots",
    "check_circle",
    "x_circle",
    "logo_flame",
    *[f"bar_{i}" for i in range(1, 9)],
]
MAX_ATTEMPTS = 5


def markup(emoji: dict[str, Any]) -> str:
    """Convert a Discord emoji object to `<:name:id>` or `<a:name:id>`."""
    prefix = "a" if emoji.get("animated") else ""
    return f"<{prefix}:{emoji['name']}:{emoji['id']}>"


def key_for_filename(filename: str) -> str:
    """`ai_check_circle.png` -> `check_circle`."""
    name = Path(filename).stem
    return name[3:] if name.startswith("ai_") else name


def payload_for_file(path: Path) -> dict[str, str]:
    """Build the Create Application Emoji body without logging its contents."""
    suffix = path.suffix.lower()
    mime_type = MIME_TYPES.get(suffix)
    if mime_type is None:
        supported = ", ".join(sorted(MIME_TYPES))
        raise ValueError(f"Unsupported emoji format {suffix!r}; use {supported}")
    image = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"name": path.stem, "image": f"data:{mime_type};base64,{image}"}


def wanted(filename: str, essentials: bool, already_uploaded: set[str]) -> bool:
    """Whether a file still needs uploading."""
    key = key_for_filename(filename)
    return (
        Path(filename).suffix.lower() in MIME_TYPES
        and key not in already_uploaded
        and (not essentials or key in ESSENTIALS)
    )


async def _create(
    session: aiohttp.ClientSession,
    url: str,
    payload: dict[str, str],
    headers: dict[str, str],
) -> dict[str, Any] | None:
    """POST one emoji with rate-limit retries. Returns the created emoji."""
    for _ in range(MAX_ATTEMPTS):
        async with session.post(url, json=payload, headers=headers) as resp:
            if resp.status == 429:
                try:
                    body = await resp.json(content_type=None)
                except ValueError:
                    body = {}
                await asyncio.sleep(float(body.get("retry_after", 2)) + 0.5)
                continue
            if resp.status in (200, 201):
                return await resp.json()
            log.warning(
                "app emoji create failed name=%s status=%s",
                payload.get("name"),
                resp.status,
            )
            return None
    log.warning(
        "app emoji create failed name=%s rate-limit retries exhausted",
        payload.get("name"),
    )
    return None


async def sync(
    *,
    session: aiohttp.ClientSession | None = None,
    app_id: str | None = None,
    token: str | None = None,
    folder: str | Path | None = None,
    out: str | Path | None = None,
    essentials: bool = False,
    force: bool = False,
) -> int:
    """Upload missing `ai_*` emoji and activate the map. Returns map size.

    Skips immediately when the map already exists unless `force` is set.
    Never raises: token, network, and API problems are logged and the caller
    keeps the Unicode fallbacks. An empty result never overwrites the map.
    """
    out_path = Path(out) if out else Path(icons.MAP_PATH)
    if out_path.exists() and not force:
        return icons.load(out_path)
    token = token or os.getenv("DISCORD_TOKEN")
    folder_path = Path(folder) if folder else ASSETS
    if not token:
        log.info("app emoji upload skipped: no DISCORD_TOKEN; keeping Unicode")
        return 0
    if not folder_path.is_dir():
        log.warning("app emoji upload skipped: asset folder missing")
        return 0
    headers = {"Authorization": f"Bot {token}"}
    own_session = session is None
    session = session or aiohttp.ClientSession()
    try:
        if app_id is None:
            url = f"{API}/oauth2/applications/@me"
            async with session.get(url, headers=headers) as resp:
                if resp.status != 200:
                    log.warning(
                        "app emoji upload skipped: application lookup status=%s",
                        resp.status,
                    )
                    return 0
                app_id = str((await resp.json())["id"])
        base = f"{API}/applications/{app_id}/emojis"
        async with session.get(base, headers=headers) as resp:
            if resp.status != 200:
                log.warning("app emoji upload skipped: list status=%s", resp.status)
                return 0
            body = await resp.json()
            items = body.get("items", []) if isinstance(body, dict) else body
        mapping = {
            e["name"][3:]: markup(e)
            for e in items or []
            if isinstance(e, dict)
            and isinstance(e.get("name"), str)
            and e["name"].startswith("ai_")
            and e.get("id")
        }
        log.info("app emoji already on the application: %d", len(mapping))
        for path in sorted(folder_path.iterdir()):
            if not wanted(path.name, essentials, set(mapping)):
                continue
            try:
                payload = payload_for_file(path)
            except ValueError as exc:
                log.warning("app emoji skipped %s: %s", path.name, exc)
                continue
            created = await _create(session, base, payload, headers)
            if created and created.get("id"):
                mapping[key_for_filename(path.name)] = markup(created)
                log.info("app emoji uploaded %s", path.stem)
        if not mapping:
            log.warning("app emoji upload produced no emoji; keeping Unicode")
            return 0
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(mapping, indent=1), encoding="utf8")
        loaded = icons.load(out_path)
        log.info("emoji map written to %s with %d emoji", out_path, loaded)
        return loaded
    except aiohttp.ClientError as exc:
        log.warning("app emoji upload failed: %s", type(exc).__name__)
        return 0
    except Exception as exc:  # noqa: BLE001 - cosmetic sync must not crash bot
        log.warning("app emoji upload failed: %s", type(exc).__name__)
        return 0
    finally:
        if own_session:
            await session.close()
