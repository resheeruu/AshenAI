"""C6: Personal notes - /remember saves a note, /notes lists them.

Table: notes(user_id, text, created_at)
Opt-in toggle use_notes on user row. Include only newest notes up to ~500 chars in system prompt.
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.notes_cog import NotesCog

log = logging.getLogger("ashen.notes")


async def setup(bot: commands.Bot) -> None:
    """Add the NotesCog to the bot."""
    await bot.add_cog(NotesCog(bot))
