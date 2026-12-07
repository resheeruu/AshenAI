"""E1: Personality builder - extension entry point.

Loads PersonalityCog from bot/personality_cog.
"""

import logging

from bot.personality_cog import PersonalityCog

log = logging.getLogger("ashen.personality")


async def setup(bot) -> None:
    """Add the PersonalityCog to the bot."""
    await bot.add_cog(PersonalityCog(bot))
