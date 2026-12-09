"""C6: Personal notes - /remember saves a note, /notes lists them.

Table: notes(user_id, text, created_at)
Opt-in toggle use_notes on user row. Include only newest notes up to ~500 chars in system prompt.
"""

import time
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core import db, icons, limits
from bot.commands import scope_for
from bot import chat

log = logging.getLogger("ashen.notes")


class NotesCog(commands.Cog):
    """C6: Personal notes commands."""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(name="remember", description="Save a personal note")
    @app_commands.describe(text="The note text", days="Days to keep (default 30)")
    async def remember_cmd(
        self, interaction: discord.Interaction, text: str, days: int = 30
    ):
        """Save a note for this user."""
        uid = interaction.user.id
        due = int(time.time()) + days * 86400
        await db.execute(
            "INSERT OR REPLACE INTO notes(user_id, text, created_at) VALUES(?,?,?)",
            (uid, text, due),
        )
        await interaction.response.send_message(
            icons.custom("download", "💾") + f" Note saved for {days} day(s).",
            ephemeral=True,
        )

    @app_commands.command(name="notes", description="List your saved notes")
    async def notes_cmd(self, interaction: discord.Interaction):
        """List all saved notes for this user."""
        uid = interaction.user.id
        rows = await db.fetchall(
            "SELECT text, created_at FROM notes WHERE user_id=?", (uid,)
        )
        if not rows:
            await interaction.response.send_message(
                "You have no saved notes.", ephemeral=True
            )
            return
        note_count = len(rows)
        preview_lines = []
        bullet = icons.custom("bullet", "•")
        for r in rows[:10]:  # show max 10 notes
            created = time.strftime("%Y-%m-%d", time.gmtime(r["created_at"]))
            text = r["text"]
            # Truncate long notes in the list
            if len(text) > 200:
                text = text[:200] + "..."
            preview_lines.append(f"{bullet} {text} (saved {created})")
        remaining = note_count - 10
        if remaining > 0:
            preview_lines.append(f"... and {remaining} more notes")
        await interaction.response.send_message(
            "\n".join(preview_lines), ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(NotesCog(bot))
