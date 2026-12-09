"""Upload AshenAI static + animated emoji as Discord application emoji.

Usage:
  python scripts/upload_emojis.py PATH/TO/discord-emoji
  python scripts/upload_emojis.py PATH/TO/discord-emoji --essentials
  python scripts/upload_emojis.py PATH/TO/discord-emoji --out data/emoji_map.json

Requires `DISCORD_TOKEN`. Existing emoji are reused. Uploads are rate-limited,
and failed uploads can be retried safely. No secrets are printed. The bot
performs the same upload by itself when `data/emoji_map.json` is missing.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.emoji_upload import (  # noqa: E402
    ESSENTIALS,
    key_for_filename,
    markup,
    payload_for_file,
    sync,
    wanted,
)

__all__ = [
    "ESSENTIALS",
    "key_for_filename",
    "markup",
    "payload_for_file",
    "sync",
    "wanted",
]


def main(folder: str, essentials: bool, out: str) -> None:
    """Upload the folder's emoji and write (or refresh) the map."""
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    loaded = asyncio.run(
        sync(folder=folder, out=out, essentials=essentials, force=True)
    )
    if loaded:
        print(f"wrote {out} with {loaded} emoji. Restart the bot to use them.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--essentials", action="store_true")
    parser.add_argument("--out", default=os.getenv("EMOJI_MAP", "data/emoji_map.json"))
    args = parser.parse_args()
    main(args.folder, args.essentials, args.out)
