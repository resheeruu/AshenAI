"""AshenAI entry point. Run: python main.py"""

import asyncio
import logging
import re
import time

import aiohttp
import discord
from discord.ext import commands

from bot import chat, games
from core import config, db, history, qotd


class RedactFilter(logging.Filter):
    """Last line of defense: scrub anything that looks like a key or auth header from logs."""

    PATTERN = re.compile(
        r"(sk-[A-Za-z0-9_\-]{8,}|gsk_[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_\-]{8,}|Bearer\s+\S+)"
    )

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self.PATTERN.sub("[redacted]", record.getMessage())
        record.args = ()
        return True


class AshenBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = (
            True  # also enable "Message Content Intent" in the Developer Portal
        )
        super().__init__(
            command_prefix=commands.when_mentioned, intents=intents, help_command=None
        )
        self.http_session: aiohttp.ClientSession | None = None
        self.busy: set[int] = set()  # users with a request in flight
        self.stops: dict[int, asyncio.Event] = {}  # per-user Stop buttons (guide A9)
        self.started_at = time.time()  # for /status
        self.sem = asyncio.Semaphore(
            config.MAX_PARALLEL
        )  # caps simultaneous AI calls (RAM)
        self.maint_task: asyncio.Task | None = None
        self.qotd_task: asyncio.Task | None = None

    async def setup_hook(self):
        config.master_key()  # fail fast with a clear message if MASTER_KEY is wrong
        await db.init()
        self.http_session = aiohttp.ClientSession()
        # Persistent buttons: rebuild them from their custom_id after a restart (guide A3).
        self.add_dynamic_items(
            chat.RegenBtn,
            chat.ShorterBtn,
            chat.MoreBtn,
            chat.DeleteBtn,
            chat.RateUpBtn,
            chat.RateDownBtn,
            chat.StopBtn,
            games.TriviaBtn,
            games.ArenaBtn,
        )
        await self.load_extension("bot.commands")
        await self.load_extension("bot.community")
        await self.load_extension("bot.games")
        await self.load_extension("bot.reminders")
        await self.load_extension("bot.quiz")
        await self.load_extension("bot.code_helper")
        await self.load_extension("bot.notes")
        await self.load_extension("bot.style")
        await self.load_extension("bot.profiles")
        await self.load_extension("bot.privacy")
        if config.DEV_GUILD_ID:
            guild = discord.Object(id=config.DEV_GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        await self.tree.sync()
        self.maint_task = asyncio.create_task(maintenance_loop(self))
        self.qotd_task = asyncio.create_task(qotd_loop(self))

    async def on_ready(self):
        await self.change_presence(activity=discord.Game(name="/setup to begin"))
        logging.getLogger("ashen").info(
            "Online as %s (gateway: %s)", self.user, config.BIFROST_URL or "direct mode"
        )

    async def close(self):
        for task in (self.maint_task, self.qotd_task):
            if task:
                task.cancel()
        if self.http_session:
            await self.http_session.close()
        db.close()
        await super().close()


async def qotd_loop(bot: AshenBot):
    """Post the question of the day once a day at 12:00 UTC (guide B5).

    A date marker in `meta` guarantees exactly one post per day even if the
    loop wakes up twice or the process restarts mid-day.
    """
    log = logging.getLogger("ashen.qotd")
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            # seconds until the next 12:00 UTC
            await asyncio.sleep(qotd.seconds_until_noon(time.time()))

            # Re-read the clock *after* sleeping: the date may have changed.
            today = time.strftime("%Y-%m-%d", time.gmtime())
            row = await db.fetchone("SELECT value FROM meta WHERE key='qotd_posted'")
            if row and row["value"] == today:
                continue
            sent = 0
            for gs in await db.fetchall(
                "SELECT guild_id, qotd_channel_id, qotd_index FROM guild_settings "
                "WHERE qotd_channel_id IS NOT NULL"
            ):
                question, nxt = qotd.next_question(gs["qotd_index"] or 0)
                ch = bot.get_channel(gs["qotd_channel_id"])
                if ch is None:
                    continue  # channel deleted or bot removed; skip, don't crash
                try:
                    await ch.send(f"🌅 **Question of the day**\n\n{question}")
                    sent += 1
                except discord.HTTPException:
                    log.warning("QOTD send failed in guild %s", gs["guild_id"])
                    continue
                await db.execute(
                    "UPDATE guild_settings SET qotd_index=? WHERE guild_id=?",
                    (nxt, gs["guild_id"]),
                )
            await db.execute(
                "INSERT INTO meta(key, value) VALUES('qotd_posted', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (today,),
            )
            if sent:
                log.info("QOTD posted to %s server(s)", sent)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("qotd loop failed; will retry next hour")
            await asyncio.sleep(3600)


async def maintenance_loop(bot: AshenBot):
    """Delete expired history daily (guide F2), prune stale rows, VACUUM monthly."""
    log = logging.getLogger("ashen.maintenance")
    await bot.wait_until_ready()
    while not bot.is_closed():
        try:
            removed = await history.purge_expired()
            if removed:
                log.info("retention: removed %s expired messages", removed)
            now_ts = int(time.time())
            stale = await db.execute("DELETE FROM games WHERE expires_at<?", (now_ts,))
            stale += await db.execute(
                "DELETE FROM arena_rounds WHERE revealed=0 AND created_at<?",
                (now_ts - 3600,),  # never leave an unrevealed round forever
            )
            if stale:
                log.info("games: pruned %s expired row(s)", stale)
            await db.execute(
                "DELETE FROM answer_meta WHERE created_at<?", (now_ts - 90 * 86400,)
            )
            row = await db.fetchone("SELECT value FROM meta WHERE key='last_vacuum'")
            last = int(row["value"]) if row and row["value"] else 0
            if time.time() - last > 30 * 86400:
                await db.execute("VACUUM")
                await db.execute(
                    "INSERT INTO meta(key, value) VALUES('last_vacuum', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(int(time.time())),),
                )
                log.info("VACUUM done")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("maintenance failed; will retry tomorrow")
        await asyncio.sleep(24 * 3600)


def main():
    if not config.DISCORD_TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN is missing. Copy .env.example to .env and fill it in."
        )
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(RedactFilter())
    AshenBot().run(config.DISCORD_TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
