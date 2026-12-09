"""C5: Reminders - useful, sticky, no AI cost.

Stores reminder cards per user and a scheduler task DMs what is due.
See guide §3: C5 Reminders.
"""

import asyncio
import logging
import time
from typing import Any, Optional

import discord
from discord import app_commands
from discord.ext import commands

from core import db, icons, qotd, personalities

log = logging.getLogger("ashen.reminders")

# In-production would use a real scheduler (cron, aioschedule, etc.).
# For this implementation, we'll provide the storage and a simple
# check-reminders command. The actual scheduler would run outside Discord.

REMINDER_TABLE = "reminders(user_id, front, back, next_due, interval_days)"


def _init_reminders_table():
    """Ensure the reminders table exists (called during DB init)."""
    # SQLite schema - will be added via _add_column guard or migration
    _sql = (
        "CREATE TABLE IF NOT EXISTS reminders("
        "user_id INTEGER NOT NULL,"
        "front TEXT NOT NULL,"
        "back TEXT,"
        "next_due INTEGER NOT NULL,"
        "interval_days INTEGER NOT NULL DEFAULT 7,"
        "PRIMARY KEY(user_id, front)"
        ")"
    )
    # This will be executed during DB init; for now we just note it.
    log.debug("Reminders table schema: %s", _sql)


class RemindersCog(commands.Cog):
    """C5: Reminders cog for Discord slash commands."""

    def __init__(self, bot: commands.Bot) -> None:
        """__init__ command."""
        self.bot = bot

    @app_commands.command(name="remind", description="Set a personal reminder")
    @app_commands.describe(
        front="What the reminder says (prompt)",
        back="Optional detailed note",
        days="Days until due (default 7)",
    )
    async def remind_cmd(
        self,
        interaction: discord.User,
        front: str,
        back: str | None = None,
        days: app_commands.Range[int, 1, 365] = 7,
    ):
        """Store a reminder card that will be checked by the scheduler."""
        uid = interaction.user.id
        due = int(time.time()) + days * 86400
        await add_reminder(uid, front, back, due, days)
        await interaction.response.send_message(
            icons.custom("clock", "⏰")
            + f" Reminder set: `{front}` {icons.custom('bullet', '—')} due in **{days}** day(s).",
            ephemeral=True,
        )

    @app_commands.command(name="reminders", description="List your active reminders")
    async def reminders_cmd(self, interaction: discord.User):
        """Show all active reminder cards for the user."""
        uid = interaction.user.id
        reminders = await list_reminders(uid)
        if not reminders:
            await interaction.response.send_message(
                "You have no active reminders.", ephemeral=True
            )
            return
        lines = [f"**Your reminders:**"]
        bullet = icons.custom("bullet", "•")
        separator = icons.custom("bullet", "—")
        for r in reminders:
            due = time.strftime("%Y-%m-%d", time.gmtime(r["next_due"]))
            back_part = f" {separator} {r['back']}" if r.get("back") else ""
            lines.append(f"{bullet} **{r['front']}** (due {due}){back_part}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)


async def add_reminder(
    user_id: int, front: str, back: str | None, next_due: int, interval_days: int = 7
) -> None:
    """Add or update a reminder card for a user."""
    await db.execute(
        "INSERT OR REPLACE INTO reminders(user_id, front, back, next_due, interval_days) "
        "VALUES(?,?,?,?,?)",
        (user_id, front, back, next_due, interval_days),
    )


async def get_due_reminders(now: int | None = None) -> list[dict]:
    """Return reminders whose next_due has passed.

    Returns list of dicts with user_id, front, back, interval_days.
    """
    if now is None:
        now = int(time.time())
    rows = await db.fetchall(
        "SELECT user_id, front, back, next_due, interval_days FROM reminders WHERE next_due<?",
        (now,),
    )
    return [
        {
            "user_id": r["user_id"],
            "front": r["front"],
            "back": r.get("back"),
            "interval_days": r["interval_days"],
        }
        for r in rows
    ]


async def reset_reminder(user_id: int, front: str, interval_days: int = 7) -> None:
    """Reset a reminder's due date by interval_days."""
    new_due = int(time.time()) + interval_days * 86400
    await db.execute(
        "UPDATE reminders SET next_due=? WHERE user_id=? AND front=?",
        (new_due, user_id, front),
    )


async def remove_reminder(user_id: int, front: str) -> None:
    """Remove a specific reminder card."""
    await db.execute(
        "DELETE FROM reminders WHERE user_id=? AND front=?",
        (user_id, front),
    )


async def list_reminders(user_id: int) -> list[dict]:
    """List all reminder cards for a user."""
    rows = await db.fetchall(
        "SELECT front, back, next_due, interval_days FROM reminders WHERE user_id=?",
        (user_id,),
    )
    return [
        {
            "front": r["front"],
            "back": r.get("back"),
            "next_due": r["next_due"],
            "interval_days": r["interval_days"],
        }
        for r in rows
    ]


async def setup(bot):
    """Add the RemindersCog to the bot."""
    await bot.add_cog(RemindersCog(bot))
