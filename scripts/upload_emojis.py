"""Upload AshenAI static + animated emoji as Discord application emoji.

Usage:
  python scripts/upload_emojis.py PATH/TO/discord-emoji
  python scripts/upload_emojis.py PATH/TO/discord-emoji --essentials
  python scripts/upload_emojis.py PATH/TO/discord-emoji --out data/emoji_map.json

Requires `DISCORD_TOKEN`. Existing emoji are reused. Uploads are rate-limited,
and failed uploads can be retried safely. No secrets are printed.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path

import aiohttp
from dotenv import load_dotenv

load_dotenv()

API = "https://discord.com/api/v10"
EMOJI_MIME_TYPES = {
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


def markup(emoji: dict) -> str:
    prefix = "a" if emoji.get("animated") else ""
    return f"<{prefix}:{emoji['name']}:{emoji['id']}>"


def key_for_filename(filename: str) -> str:
    """`ai_check_circle.png` -> `check_circle`."""
    name = Path(filename).stem
    return name[3:] if name.startswith("ai_") else name


def payload_for_file(path: Path) -> dict[str, str]:
    """Build Discord Create Application Emoji JSON without printing its contents."""
    image = base64.b64encode(path.read_bytes()).decode("ascii")
    suffix = path.suffix.lower()
    mime_type = EMOJI_MIME_TYPES.get(suffix)
    if mime_type is None:
        supported = ", ".join(sorted(EMOJI_MIME_TYPES))
        raise ValueError(f"Unsupported emoji format {suffix!r}; use {supported}")
    return {
        "name": path.stem,
        "image": f"data:{mime_type};base64,{image}",
    }


def wanted(filename: str, essentials: bool, already_uploaded: set[str]) -> bool:
    key = key_for_filename(filename)
    return (
        Path(filename).suffix.lower() in EMOJI_MIME_TYPES
        and key not in already_uploaded
        and (not essentials or key in ESSENTIALS)
    )


async def main(folder, essentials, out) -> None:
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN is missing in .env")

    folder_path = Path(folder)
    headers = {"Authorization": f"Bot {token}"}
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(f"{API}/oauth2/applications/@me") as response:
            if response.status != 200:
                raise SystemExit(
                    f"Could not read Discord application: HTTP {response.status}"
                )
            app_id = (await response.json())["id"]

        async with session.get(f"{API}/applications/{app_id}/emojis") as response:
            if response.status != 200:
                raise SystemExit(
                    f"Could not list application emoji: HTTP {response.status}"
                )
            listed = await response.json()
            items = listed.get("items", []) if isinstance(listed, dict) else []

        mapping = {
            e["name"][3:]: markup(e)
            for e in items
            if isinstance(e, dict)
            and isinstance(e.get("name"), str)
            and e["name"].startswith("ai_")
            and e.get("id")
        }
        print(f"{len(mapping)} AshenAI emoji already on the application")

        files = sorted(folder_path.iterdir())
        for path in files:
            if not wanted(path.name, essentials, set(mapping)):
                continue
            payload = payload_for_file(path)
            name = payload["name"]
            key = key_for_filename(path.name)
            for attempt in range(5):
                async with session.post(
                    f"{API}/applications/{app_id}/emojis", json=payload
                ) as response:
                    if response.status == 429:
                        try:
                            body = await response.json(content_type=None)
                        except ValueError:
                            body = {}
                        retry_after = float(body.get("retry_after", 2))
                        await asyncio.sleep(retry_after + 0.5)
                        continue
                    if response.status in (200, 201):
                        created = await response.json()
                        mapping[key] = markup(created)
                        print("uploaded", name)
                    else:
                        print("FAILED", name, response.status)
                    break
            else:
                print("FAILED", name, "rate-limit retries exhausted")

        output_path = Path(out)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(mapping, indent=1), encoding="utf8")
        print(f"wrote {out} with {len(mapping)} emoji. Restart the bot to use them.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--essentials", action="store_true")
    parser.add_argument("--out", default=os.getenv("EMOJI_MAP", "data/emoji_map.json"))
    args = parser.parse_args()
    asyncio.run(main(args.folder, args.essentials, args.out))
