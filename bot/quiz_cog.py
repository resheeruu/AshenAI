"""Unified `/quiz` + `/trivia`: five-minute multiple-choice questions with A-D buttons."""

import asyncio
import json
import logging
import re

import discord
from discord import app_commands
from discord.ext import commands

import core.trivia as trivia

from core import db, gateway, icons, personalities, limits
from bot.commands import scope_for
from bot import chat
from core.trivia import parse_question, PROMPT as TRIAL_PROMPT

log = logging.getLogger("ashen.quiz")


def _make_quiz_prompt(topic: str, previous_questions: tuple[str, ...] = ()) -> str:
    prompt = (
        f'Create one multiple-choice quiz question about "{topic}". '
        "Reply with ONLY a JSON object, no markdown fence, in this exact shape:\n"
        '{"question": "...", "options": ["...", "...", "...", "..."], "correct": 0}\n'
        "where correct is the 0-based index of the right option. G-rated, general knowledge."
    )
    if previous_questions:
        joined = "; ".join(previous_questions)
        prompt += f" Do not repeat these questions: {joined}"
    return prompt


def _format_question(topic: str, question: dict, index: int, total: int) -> str:
    letters = "ABCD"
    lines = [
        icons.custom("help", "❓")
        + f" **Quiz: {topic}** (question {index} of {total})",
        "",
        f"**{question['question']}**",
        "",
    ]
    for i, opt in enumerate(question["options"]):
        lines.append(f"**{letters[i]})** {opt}")
    bullet = icons.custom("bullet", "•")
    lines += [
        "",
        f"{bullet} Use A/B/C/D to answer {bullet} Question {index} of {total}",
    ]
    return "\n".join(lines)


async def _generate_question(
    bot, user_id: int, setup: dict, system: str, topic: str, previous_questions=()
):
    """Generate one parsed question, recording usage/failure with status."""
    try:
        async with bot.sem:
            raw, usage = await gateway.complete(
                bot.http_session,
                setup["provider"],
                setup["model"],
                setup["key"],
                [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": _make_quiz_prompt(topic, tuple(previous_questions)),
                    },
                ],
            )
    except gateway.GatewayError as e:
        await chat.record_usage(
            user_id,
            setup["provider"],
            setup["model"],
            None,
            "failed",
            error_status=e.status,
        )
        raise
    await chat.record_usage(
        user_id, setup["provider"], setup["model"], usage, "success"
    )
    return parse_question(raw)


class QuizCog(commands.Cog):
    """`/quiz` + `/trivia` - start a unified multiple-choice quiz"""

    def __init__(self, bot):
        """__init__ command."""
        self.bot = bot

    @app_commands.command(
        name="quiz", description="Start a 5-minute multiple-choice quiz"
    )
    @app_commands.describe(topic="Quiz topic", count="Number of questions (default 3)")
    async def quiz_cmd(
        self, interaction: discord.Interaction, topic: str, count: int = 3
    ):
        await self.start_quiz(interaction, topic, count)

    @app_commands.command(
        name="trivia", description="Start a 5-minute quiz (same as /quiz)"
    )
    @app_commands.describe(topic="Quiz topic", count="Number of questions (default 3)")
    async def trivia_cmd(
        self,
        interaction: discord.Interaction,
        topic: str = "General knowledge",
        count: int = 3,
    ):
        await self.start_quiz(interaction, topic, count)

    async def start_quiz(
        self, interaction: discord.Interaction, topic: str, count: int = 3
    ):
        """Shared `/quiz` + `/trivia` entry point; five-minute prompts."""
        if interaction.guild_id is None:
            await interaction.response.send_message(
                icons.custom("x_circle", "❌") + " /quiz cannot be used in DMs.",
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
        total = max(1, min(5, count))
        try:
            q = await _generate_question(self.bot, uid, setup, system, topic)
        except gateway.GatewayError as e:
            await interaction.followup.send(
                icons.custom("x_circle", "❌") + f" {e.user_message}", ephemeral=True
            )
            return
        if not q:
            await interaction.followup.send(
                icons.custom("x_circle", "❌")
                + " The model did not return a usable quiz question.",
                ephemeral=True,
            )
            return
        view = QuizView(
            q["correct"],
            topic=topic,
            system=system,
            setup=setup,
            bot=self.bot,
            user_id=uid,
            question_text=q["question"],
            index=1,
            total=total,
        )
        message = await interaction.followup.send(
            _format_question(topic, q, 1, total),
            view=view,
            ephemeral=True,
            wait=True,
        )
        if message is not None:
            view.message = message


class QuizView(discord.ui.View):
    """A-D button view for quiz answers."""

    def __init__(
        self,
        correct_idx: int,
        letters: str = "ABCD",
        *,
        topic: str = "",
        system: str = "",
        setup: dict | None = None,
        bot=None,
        user_id: int = 0,
        question_text: str = "",
        index: int = 1,
        total: int = 1,
        score: int = 0,
        previous_questions: list[str] | None = None,
    ):
        """__init__ command."""
        super().__init__(timeout=300)
        self.correct_idx = correct_idx
        self.letters = letters
        self.answered = False
        self.topic = topic
        self.system = system
        self.setup = setup or {}
        self.bot = bot
        self.user_id = user_id
        self.question_text = question_text
        self.index = index
        self.total = total
        self.score = score
        self.previous_questions = list(previous_questions or [])

    async def on_timeout(self) -> None:
        message = getattr(self, "message", None)
        if message is not None:
            try:
                await message.delete()
            except discord.HTTPException:
                pass

    def _schedule_delete(self, message, delay: float = 300) -> None:
        async def _delete_later():
            await asyncio.sleep(delay)
            try:
                await message.delete()
            except discord.HTTPException:
                pass

        asyncio.create_task(_delete_later())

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
        is_correct = idx == self.correct_idx
        if is_correct:
            self.score += 1
            await interaction.response.send_message(
                icons.custom("check_circle", "✅")
                + f" **Correct!** The answer was {self.letters[self.correct_idx]}.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                icons.custom("x_circle", "❌")
                + f" **Wrong!** The correct answer was {self.letters[self.correct_idx]}.",
                ephemeral=True,
            )

        if self.index >= self.total:
            for child in self.children:
                child.disabled = True
            content = (interaction.message.content or "") + (
                "\n\n"
                + icons.custom("check_circle", "🏁")
                + f" Quiz complete! Score {self.score}/{self.total}."
            )
            try:
                await interaction.message.edit(content=content, view=self)
            except discord.HTTPException:
                pass
            self._schedule_delete(interaction.message, 300)
            self.stop()
            return

        try:
            q = await _generate_question(
                self.bot,
                self.user_id,
                self.setup,
                self.system,
                self.topic,
                self.previous_questions + [self.question_text],
            )
        except gateway.GatewayError as e:
            for child in self.children:
                child.disabled = True
            try:
                await interaction.message.edit(
                    content=(interaction.message.content or "")
                    + "\n\n"
                    + icons.custom("x_circle", "❌")
                    + f" Couldn't load the next question: {e.user_message}",
                    view=self,
                )
            except discord.HTTPException:
                pass
            self.stop()
            return
        if not q:
            for child in self.children:
                child.disabled = True
            try:
                await interaction.message.edit(
                    content=(interaction.message.content or "")
                    + "\n\n"
                    + icons.custom("x_circle", "❌")
                    + " The model did not return a usable next question.",
                    view=self,
                )
            except discord.HTTPException:
                pass
            self.stop()
            return

        next_view = QuizView(
            q["correct"],
            self.letters,
            topic=self.topic,
            system=self.system,
            setup=self.setup,
            bot=self.bot,
            user_id=self.user_id,
            question_text=q["question"],
            index=self.index + 1,
            total=self.total,
            score=self.score,
            previous_questions=self.previous_questions + [self.question_text],
        )
        next_view.message = interaction.message
        self.stop()
        try:
            await interaction.message.edit(
                content=_format_question(self.topic, q, self.index + 1, self.total),
                view=next_view,
            )
        except discord.HTTPException:
            pass


async def setup(bot):
    await bot.add_cog(QuizCog(bot))
