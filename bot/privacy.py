"""F1: Privacy center - /privacy shows stored data, export/delete buttons."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.privacy_cog import PrivacyCenterCog

log = logging.getLogger("ashen.privacy")


async def setup(bot: commands.Bot) -> None:
    """Add the PrivacyCenterCog to the bot."""
    await bot.add_cog(PrivacyCenterCog(bot))
