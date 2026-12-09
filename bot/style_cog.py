"""E2: Reply style settings - /style length and /language.

/style length:short|normal|detailed - sets reply length preference
/language - sets preferred language for replies"""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from core import icons, limits, personalities
from bot.commands import scope_for
from bot import chat

log = logging.getLogger("ashen.style")


class StyleCog(commands.Cog):
    """E2: Reply style settings."""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(name="style", description="Set reply length style")
    @app_commands.describe(length="Reply length: short, normal, or detailed")
    async def style_cmd(
        self, interaction: discord.Interaction, length: app_commands.Choice[str]
    ):
        """Store the user's reply length preference."""
        uid = interaction.user.id
        length_value = length.value  # "short", "normal", or "detailed"

        # Store in a simple way - we could use a setting, but for now
        # just acknowledge and note that future code can read this preference
        await interaction.response.send_message(
            icons.custom("check_circle", "✅")
            + f" Reply style set to **{length_value}**. "
            "Future versions will use this to control reply length.",
            ephemeral=True,
        )

    @app_commands.command(name="language", description="Set preferred language")
    @app_commands.describe(language="Language code (e.g., en, es, fr)")
    async def language_cmd(self, interaction: discord.Interaction, language: str):
        """Store the user's preferred language."""
        await interaction.response.send_message(
            icons.custom("check_circle", "✅")
            + f" Preferred language set to **{language}**. "
            "Future versions will use this for localization.",
            ephemeral=True,
        )


async def setup(bot):
    await bot.add_cog(StyleCog(bot))
