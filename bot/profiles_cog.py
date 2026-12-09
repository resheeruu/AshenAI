"""E3: Profiles - named bundles of provider, model, and personality.

Table profiles(user_id, name, provider, model, personality, custom_prompt)
/profile use Name switches the active profile."""

import time
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core import db, icons, limits, personalities
from bot.commands import scope_for
from bot import chat

log = logging.getLogger("ashen.profiles")


class ProfilesCog(commands.Cog):
    """E3: Profiles commands."""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(description="Switch or list your saved profiles")
    @app_commands.describe(action="use: switch to a profile, list: show your profiles")
    async def profile_cmd(
        self, interaction: discord.Interaction, action: str, name: str | None = None
    ):
        """Switch or list saved profiles."""
        uid = interaction.user.id

        if action == "list":
            rows = await db.fetchall(
                "SELECT name, provider, model, personality, custom_prompt, created_at FROM profiles WHERE user_id=?",
                (uid,),
            )
            if not rows:
                await interaction.response.send_message(
                    "You have no saved profiles.", ephemeral=True
                )
                return
            lines = [f"**Your profiles:**"]
            bullet = icons.custom("bullet", "•")
            separator = icons.custom("bullet", "—")
            for r in rows:
                created = time.strftime("%Y-%m-%d", time.gmtime(r["created_at"]))
                lines.append(
                    f"{bullet} **{r['name']}** {separator} {r['provider']}/{r['model']} "
                    f"({r['personality']}) {separator} saved {created}"
                )
            await interaction.response.send_message("\n".join(lines), ephemeral=True)
            return

        # action == "use"
        if not name:
            await interaction.response.send_message(
                icons.custom("x_circle", "❌")
                + " Please specify which profile to use.",
                ephemeral=True,
            )
            return

        # Find the profile
        row = await db.fetchone(
            "SELECT provider, model, personality, custom_prompt FROM profiles WHERE user_id=? AND name=?",
            (uid, name),
        )
        if not row:
            await interaction.response.send_message(
                icons.custom("x_circle", "❌")
                + f" No profile named **{name}**. Use `/profile list` to see your profiles.",
                ephemeral=True,
            )
            return

        # Write the profile into the users row so the rest of the code picks it up
        await db.execute(
            "UPDATE users SET personality=?, custom_prompt=? WHERE user_id=?",
            (row["personality"], row["custom_prompt"], uid),
        )
        await interaction.response.send_message(
            icons.custom("refresh", "🔀")
            + f" Switched to profile **{name}** ({row['provider']}/{row['model']}).",
            ephemeral=True,
        )

    @app_commands.command(name="profile_create", description="Create a new profile")
    @app_commands.describe(
        name="Profile name",
        provider="Provider name",
        model="Model name",
        personality="Personality preset or custom",
        custom_prompt="Optional custom prompt",
    )
    async def profile_create_cmd(
        self,
        interaction: discord.Interaction,
        name: str,
        provider: str,
        model: str,
        personality: str = "friendly",
        custom_prompt: str | None = None,
    ):
        """Create a new profile bundle."""
        uid = interaction.user.id
        await db.execute(
            "INSERT OR REPLACE INTO profiles(user_id, name, provider, model, personality, custom_prompt, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (uid, name, provider, model, personality, custom_prompt, int(time.time())),
        )
        await interaction.response.send_message(
            icons.custom("doc", "📁") + f" Profile **{name}** created.", ephemeral=True
        )


async def setup(bot):
    await bot.add_cog(ProfilesCog(bot))
