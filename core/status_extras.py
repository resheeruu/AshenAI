"""Small repo-verified random touches for AshenAI status output."""

from __future__ import annotations

import random
from collections.abc import Sequence

FAN_FACTS: tuple[str, ...] = (
    "AshenAI has 13 shared `ash` reaction-GIF actions, including `dance`, `hug`, `pat`, `wave`, `wink`, and `laugh`.",
    "AshenAI’s `/trivia` and `/quiz` share `QuizCog.start_quiz`.",
    "AshenAI `/compare` can ask two models the same question side by side.",
    "AshenAI `/setup` connects provider + free-model choices + encrypted private keys.",
    "AshenAI `/provider`, `/model`, `/usage`, `/topmodels`, and `/insights` share provider branding + usage data.",
    "AshenAI reusable webhooks reuse one `AshenAI` webhook per channel when permitted, with normal reply/channel fallback.",
    "AshenAI `/character say` can speak as custom characters with per-message username + avatar when webhooks are permitted.",
    "AshenAI `/ask`, `/chat`, `@mention`, and DMs can reach the same AI helpers; slash commands don’t require `MESSAGE_CONTENT`.",
    "AshenAI provider logos use real custom Discord emoji when synced + ready, with visible fallback icons.",
    "AshenAI `/trivia` + `/quiz` support topic + `count` 1–5, auto-advance, scoring, timeout, + 300-second auto-delete.",
    "AshenAI `/help`, `/status`, `/usage`, `/setup`, `/provider`, `/model`, `/trivia`, `/quiz`, `/compare`, + `/global_status` are slash commands.",
    "AshenAI supports OpenAI, Groq, DeepSeek, OpenRouter, Mistral, Together, Cerebras, Gemini, + Anthropic providers.",
    "AshenAI free-model routing includes `openrouter/free`, provider free models, + free fallbacks on `402`, `429`, `503`.",
    "AshenAI `/setup` keys are encrypted + never shown again.",
    "AshenAI `/revoke`, `/privacy`, `/deletedata`, `/retention`, `/export`, `/reset`, `/budget`, `/feedback`, + `/insights` are available where listed in `/help`.",
    "AshenAI can generate GIF reactions from `nekos.best` + includes safe error handling + reusable webhook output.",
)

RANDOM_STATUS_THOUGHTS: tuple[str, ...] = (
    "I'm tired.",
    "I'm here.",
    "I'm ready.",
    "I'm curious.",
    "I'm quiet.",
    "I'm listening.",
    "I'm awake.",
    "I'm paying attention.",
    "I'm keeping track.",
    "I'm in good shape.",
    "I'm a little full.",
    "I'm not sure.",
    "I think we're okay.",
    "I wonder what's next.",
    "I don't mind the noise.",
    "I'm ready for anything.",
    "I'm dreaming in code.",
    "I'm feeling light.",
    "I'm checking the details.",
    "I'm here when you need me.",
)


def random_choice(choices: Sequence[str]) -> str:
    """Return one random item from a non-empty sequence."""
    return random.choice(list(choices))


def random_fan_fact() -> str:
    """Return one random, repo-verified fan fact about AshenAI."""
    return random_choice(FAN_FACTS)


def random_status_thought() -> str:
    """Return one random, calibrated thought related to status."""
    return random_choice(RANDOM_STATUS_THOUGHTS)
