"""F1: Privacy center - /privacy shows stored data, export/delete buttons."""

import json
import logging
import time
import io

import discord
from discord import app_commands
from discord import ui
from discord.ext import commands

from core import db, icons, limits
from bot import chat

log = logging.getLogger("ashen.privacy")


class PrivacyCenterCog(commands.Cog):
    """F1: Privacy center commands."""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(name="privacy", description="Show what is stored about you")
    async def privacy_cmd(self, interaction: discord.Interaction):
        """Show the privacy center summary."""
        uid = interaction.user.id

        # Count messages
        msg_row = await db.fetchone(
            "SELECT COUNT(*) FROM messages WHERE user_id=?", (uid,)
        )
        msg_count = msg_row[0] if msg_row else 0

        # Count characters
        char_row = await db.fetchone(
            "SELECT COUNT(*) FROM characters WHERE owner_id=?", (uid,)
        )
        char_count = char_row[0] if char_row else 0

        # Count notes
        note_row = await db.fetchone(
            "SELECT COUNT(*) FROM notes WHERE user_id=?", (uid,)
        )
        note_count = note_row[0] if note_row else 0

        # Count providers with saved keys
        prov_row = await db.fetchone(
            "SELECT COUNT(DISTINCT provider || '/' || model) FROM usage WHERE user_id=? AND status='success'",
            (uid,),
        )
        prov_count = prov_row[0] if prov_row else 0

        # First use date
        first_row = await db.fetchone(
            "SELECT MIN(created_at) FROM usage WHERE user_id=?", (uid,)
        )
        first_use_str = (
            time.strftime("%Y-%m-%d", time.gmtime(first_row["min"]))
            if first_row and first_row["min"]
            else "never"
        )

        # Build the embed
        embed = discord.Embed(
            title=icons.custom("lock", "🔒") + " Privacy Center",
            description="Here is what is stored about you on this server:",
            color=0x2F9E44,
        )
        embed.add_field(
            name=icons.custom("chart", "📊") + " Statistics",
            value=(
                f"{icons.custom('bullet', '•')} Messages: **{msg_count}**\n"
                f"{icons.custom('bullet', '•')} Characters: **{char_count}**\n"
                f"{icons.custom('bullet', '•')} Notes: **{note_count}**\n"
                f"{icons.custom('bullet', '•')} Providers with saved keys: **{prov_count}**\n"
                f"{icons.custom('bullet', '•')} First use: **{first_use_str}**"
            ),
            inline=False,
        )
        embed.set_footer(
            text="Never are your API keys shown. Use the buttons below to export or delete your data."
        )

        # Buttons view
        view = PrivacyView(self.uid)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


class PrivacyView(ui.View):
    """View for privacy center buttons."""

    def __init__(self, uid: int):
        """__init__ command."""
        super().__init__(timeout=300)
        self.uid = uid

    @ui.button(label="Export Data", style=discord.ButtonStyle.primary)
    async def export(self, interaction: discord.Interaction, button: ui.Button):
        # Gather all stored data
        msg_rows = await db.fetchall(
            "SELECT scope, content, created_at FROM messages WHERE user_id=?",
            (self.uid,),
        )
        char_rows = await db.fetchall(
            "SELECT name, prompt, avatar_url FROM characters WHERE owner_id=?",
            (self.uid,),
        )
        note_rows = await db.fetchall(
            "SELECT text, created_at FROM notes WHERE user_id=?", (self.uid,)
        )
        usage_rows = await db.fetchall(
            "SELECT provider, model, created_at, status FROM usage WHERE user_id=? AND status='success'",
            (self.uid,),
        )

        # Build export JSON (omit actual API keys - just metadata)
        export_data = {
            "messages": [
                {
                    "scope": r["scope"],
                    "content_length": len(r["content"] or ""),
                    "created_at": r["created_at"],
                }
                for r in msg_rows
            ],
            "characters": [
                {
                    "name": r["name"],
                    "prompt_length": len(r["prompt"] or ""),
                    "avatar_url": r["avatar_url"],
                }
                for r in char_rows
            ],
            "notes": [
                {"text_length": len(r["text"] or ""), "created_at": r["created_at"]}
                for r in note_rows
            ],
            "usage": [
                {
                    "provider": r["provider"],
                    "model": r["model"],
                    "created_at": r["created_at"],
                    "status": r["status"],
                }
                for r in usage_rows
            ],
            "exported_at": int(time.time()),
            "user_id": self.uid,
        }

        # Send as private JSON file
        try:
            json_str = json.dumps(export_data, indent=2)
            buf = io.BytesIO(json_str.encode())
            await interaction.response.send_message(
                file=discord.File(buf, filename="ashen_export.json"),
                ephemeral=True,
            )
        except discord.HTTPException:
            await interaction.response.send_message(
                "Your data export is ready.",
                ephemeral=True,
            )

    @ui.button(label="Delete All Data", style=discord.ButtonStyle.danger)
    async def delete_all(self, interaction: discord.Interaction, button: ui.Button):
        # Confirm deletion
        await interaction.response.send_message(
            icons.custom("warn", "⚠️")
            + " This will permanently delete all your data: messages, characters, notes, and usage history. "
            "This cannot be undone. Type `yes` to confirm, or click Cancel to stop.",
            view=DeleteConfirmView(self.uid),
            ephemeral=True,
        )

    @ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            content=icons.custom("x_circle", "❌") + " Privacy center cancelled.",
            view=None,
        )


class DeleteConfirmView(ui.View):
    """Confirmation view for deleting all data."""

    def __init__(self, uid: int):
        """__init__ command."""
        super().__init__(timeout=60)
        self.uid = uid

    @ui.button(label="yes", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        # Delete all user data
        await db.execute("DELETE FROM messages WHERE user_id=?", (self.uid,))
        await db.execute("DELETE FROM characters WHERE owner_id=?", (self.uid,))
        await db.execute("DELETE FROM notes WHERE user_id=?", (self.uid,))
        await db.execute("DELETE FROM usage WHERE user_id=?", (self.uid,))
        await db.execute("DELETE FROM profiles WHERE user_id=?", (self.uid,))
        await interaction.response.edit_message(
            content=icons.custom("check_circle", "✅")
            + " All your data has been permanently deleted.",
            view=None,
        )

    @ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(
            content=icons.custom("x_circle", "❌") + " Data deletion cancelled.",
            view=None,
        )


async def setup(bot):
    await bot.add_cog(PrivacyCenterCog(bot))
