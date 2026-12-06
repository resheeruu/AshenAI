"""E3: Profiles - named bundles of provider, model, and personality.

Table profiles(user_id, name, provider, model, personality, custom_prompt)
/profile use Name switches the active profile.
"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.profiles_cog import ProfilesCog

log = logging.getLogger("ashen.profiles")


async def setup(bot: commands.Bot) -> None:
    """Add the ProfilesCog to the bot."""
    await bot.add_cog(ProfilesCog(bot))
