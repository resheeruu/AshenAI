"""C4: Code helper - /explain-error, /review, /regex, /sql.

Each is a modal with paragraph boxes plus a one-shot prompt using the coder personality.
See guide §3: C4 Code helper.
"""

import logging
from typing import Optional

import discord
from discord import app_commands
from discord import ui
from discord.ext import commands

from core import db, gateway, icons, personalities, limits
from bot.commands import scope_for
from bot import chat

log = logging.getLogger("ashen.code_helper")


class CodeModal(ui.Modal, title="Code Helper"):
    """Base modal for code helper commands with one paragraph box."""

    def __init__(self, label: str, placeholder: str = ""):
        """__init__ command."""
        super().__init__(title=label)
        self.code = ui.TextInput(
            label=label,
            # Discord has no code style: only short and paragraph exist.
            style=discord.TextStyle.paragraph,
            placeholder=placeholder,
            max_length=2000,
        )
        # Modal children must be added explicitly when they are built in __init__;
        # without this the modal opens with no input box at all.
        self.add_item(self.code)

    async def on_submit(self, interaction: discord.Interaction):
        # One-shot prompt using coder personality
        from core import personalities

        coder_system = personalities.get("coder") or (
            "You are AshenAI, a helpful coding assistant. "
            "Keep answers concise, use markdown sparingly, and output "
            "explanations in fenced code blocks."
        )
        user_text = self.code.value.strip()
        if not user_text:
            await interaction.response.send_message(
                icons.custom("x_circle", "❌") + " No code/error provided.",
                ephemeral=True,
            )
            return
        await interaction.response.defer()
        uid = interaction.user.id
        try:
            blocked = await limits.check(uid)
            if blocked:
                raise chat.UserError(blocked)
            setup = await chat.load_setup(uid)
        except chat.UserError as e:
            await interaction.followup.send(
                icons.custom("warn", "⚠️") + f" {e}", ephemeral=True
            )
            return
        system, _ = await chat.build_system(
            self.bot, uid, scope_for(interaction.channel_id), setup
        )
        async with self.bot.sem:
            raw, usage = await gateway.complete(
                self.bot.http_session,
                setup["provider"],
                setup["model"],
                setup["key"],
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": f"{user_text}"},
                ],
            )
        await chat.record_usage(
            uid, setup["provider"], setup["model"], usage, "success"
        )
        # Send the result back
        result = raw[:1900] if raw else "(no response)"
        # Add a reminder about testing generated code/SQL
        final = (
            icons.custom("model", "🤖")
            + f" **Result:**\n```{result}```\n\n"
            + icons.custom("warn", "⚠️")
            + " **Important:** Generated code and SQL should be read and tested "
            "before use, especially anything that deletes or changes data."
        )
        await interaction.followup.send(final, ephemeral=True)


class ExplainErrorModal(CodeModal):
    """/explain-error modal"""

    def __init__(self):
        """__init__ command."""
        super().__init__(
            label="Paste the error message",
            placeholder="e.g., ModuleNotFoundError: ...",
        )


class ReviewModal(CodeModal):
    """/review modal"""

    def __init__(self):
        """__init__ command."""
        super().__init__(
            label="Paste code snippet for review", placeholder="e.g., def foo():"
        )


class RegexModal(CodeModal):
    """/regex modal"""

    def __init__(self):
        """__init__ command."""
        super().__init__(
            label="Describe the pattern you want",
            placeholder="e.g., match phone numbers: (xxx) xxx-xxxx",
        )


class SQLModal(CodeModal):
    """/sql modal"""

    def __init__(self):
        """__init__ command."""
        super().__init__(
            label="Describe the table and question",
            placeholder="e.g., users table, find users who signed up last week",
        )


class CodeHelperCog(commands.Cog):
    """C4: Code helper commands."""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(
        name="explain-error", description="Paste an error and get an explanation"
    )
    async def explain_error(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ExplainErrorModal())

    @app_commands.command(name="review", description="Get feedback on a code snippet")
    async def review(self, interaction: discord.Interaction):
        await interaction.response.send_modal(ReviewModal())

    @app_commands.command(
        name="regex", description="Describe a regex pattern and get an example"
    )
    async def regex(self, interaction: discord.Interaction):
        await interaction.response.send_modal(RegexModal())

    @app_commands.command(name="sql", description="Describe a table and get a query")
    async def sql(self, interaction: discord.Interaction):
        await interaction.response.send_modal(SQLModal())


async def setup(bot):
    await bot.add_cog(CodeHelperCog(bot))
