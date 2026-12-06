"""C4: Code helper - /explain-error, /review, /regex, /sql.

Each is a modal with paragraph boxes plus a one-shot prompt using the coder personality.
See guide §3: C4 Code helper.
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.code_helper_cog import CodeHelperCog

log = logging.getLogger("ashen.code_helper")


async def setup(bot: commands.Bot) -> None:
    """Add the CodeHelperCog to the bot."""
    await bot.add_cog(CodeHelperCog(bot))
