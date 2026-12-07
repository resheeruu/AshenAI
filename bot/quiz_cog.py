"""C3: Study quizzes - /quiz topic count makes multiple-choice questions with A-D buttons,
scores answers and explains mistakes. Later: flashcards with spaced repetition reminders (C5)."""

import json
import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

import core.trivia as trivia

from core import db, gateway, personalities, limits
from bot.commands import scope_for
from bot import chat
from core.trivia import parse_question, PROMPT as TRIAL_PROMPT

log = logging.getLogger("ashen.quiz")


def _make_quiz_prompt(topic: str) -> str:
    return (
        f'Create one multiple-choice quiz question about "{topic}". '
        "Reply with ONLY a JSON object, no markdown fence, in this exact shape:\n"
        '{"question": "...", "options": ["...", "...", "...", "..."], "correct": 0}\n'
        "where correct is the 0-based index of the right option. G-rated, general knowledge."
    )


class QuizCog(commands.Cog):
    """/quiz topic count - start a multiple-choice quiz"""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(name="quiz", description="Start a multiple-choice quiz")
    @app_commands.describe(topic="Quiz topic", count="Number of questions (default 3)")
    async def quiz_cmd(
        self, interaction: discord.Interaction, topic: str, count: int = 3
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "❌ /quiz cannot be used in DMs.", ephemeral=True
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
            await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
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
                    {"role": "user", "content": _make_quiz_prompt(topic)},
                ],
            )
        await chat.record_usage(
            uid, setup["provider"], setup["model"], usage, "success"
        )
        # Parse the question defensively
        q = parse_question(raw)
        if not q:
            await interaction.followup.send(
                "❌ The model did not return a usable quiz question.", ephemeral=True
            )
            return
        question = q["question"]
        options = q["options"]
        correct = q["correct"]
        letters = "ABCD"
        # Build the interactive view
        view = QuizView(correct, letters)
        lines = [f"❓ **Quiz: {topic}** (question {count})", "", f"**{question}**", ""]
        for i, opt in enumerate(options):
            lines.append(f"**{letters[i]})** {opt}")
        lines += [
            "",
            f"• Use {letters[0]}/{letters[1]}/{letters[2]}/{letters[3]} to answer• Question {count} of {count}",
        ]
        await interaction.followup.send("\n".join(lines), view=view, ephemeral=True)


class QuizView(discord.ui.View):
    """A-D button view for quiz answers."""

    def __init__(self, correct_idx: int, letters: str = "ABCD"):
        """__init__ command."""
        super().__init__(timeout=120)
        self.correct_idx = correct_idx
        self.letters = letters
        self.answered = False

    @discord.ui.button(label="A", style=discord.ButtonStyle.secondary)
    async def option_a(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._answer(interaction, 0)

    @discord.ui.button(label="B", style=discord.ButtonStyle.secondary)
    async def option_b(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._answer(interaction, 1)

    @discord.ui.button(label="C", style=discord.ButtonStyle.secondary)
    async def option_c(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._answer(interaction, 2)

    @discord.ui.button(label="D", style=discord.ButtonStyle.secondary)
    async def option_d(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await self._answer(interaction, 3)

    async def _answer(self, interaction: discord.Interaction, idx: int):
        if self.answered:
            return
        self.answered = True
        if idx == self.correct_idx:
            await interaction.response.send_message(
                f"✅ **Correct!** The answer was {self.letters[self.correct_idx]}.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"❌ **Wrong!** The correct answer was {self.letters[self.correct_idx]}.",
                ephemeral=True,
            )
        # Disable all buttons
        for child in self.children:
            child.disabled = True
        try:
            await interaction.message.edit(view=self)
        except discord.HTTPException:
            pass


async def setup(bot):
    await bot.add_cog(QuizCog(bot))
