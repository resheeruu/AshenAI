"""C3: Study quizzes - /quiz topic count makes multiple-choice questions with A-D buttons,
scores answers and explains mistakes. Later: flashcards with spaced repetition reminders (C5)."""

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot.quiz_cog import QuizCog

log = logging.getLogger("ashen.quiz")


async def setup(bot: commands.Bot) -> None:
    """Add the QuizCog to the bot."""
    await bot.add_cog(QuizCog(bot))
