"""E2: Reply style settings - /style length and /language.

/style length:short|normal|detailed - sets reply length preference
/language - sets preferred language for replies
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.style_cog import StyleCog

log = logging.getLogger("ashen.style")


async def setup(bot: commands.Bot) -> None:
    """Add the StyleCog to the bot."""
    await bot.add_cog(StyleCog(bot))
