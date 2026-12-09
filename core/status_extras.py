"""Small repo-verified random touches for AshenAI status output."""

from __future__ import annotations

import random
from collections.abc import Sequence

_last_status_thought: str | None = None

FAN_FACTS: tuple[str, ...] = (
    "AshenAI has 78 shared `ash` reaction-GIF actions, including `dance`, `hug`, `pat`, `wave`, `wink`, and `laugh`.",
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
    "I am feeling curious.",
    "I am ready when you are.",
    "I am quietly checking in.",
    "I am curious about the next request.",
    "I feel ready and calm.",
    "I am listening for your request.",
    "I am here for whatever comes.",
    "I am checking details quietly.",
    "Something new might appear.",
    "There is nothing pressing right now.",
    "I am still here.",
    "I am waiting for a request.",
    "I am paying attention.",
    "I am keeping track.",
    "I am thinking it through.",
    "A quiet little hum is running.",
    "My mind is full of possibilities.",
    "I am calm, curious, and ready.",
    "I am not sure, but I am trying.",
    "I wonder what happens next.",
    "I think this will work.",
    "I am happy to help.",
    "I am ready.",
    "I am listening.",
    "I am here.",
    "Things are quiet on my side.",
    "I am curious.",
    "I am steady.",
    "I am paying attention.",
)


def random_choice(choices: Sequence[str]) -> str:
    """Return one random item from a non-empty sequence."""
    return random.choice(list(choices))


def random_fan_fact() -> str:
    """Return one random, repo-verified fan fact about AshenAI."""
    return random_choice(FAN_FACTS)


def random_status_thought() -> str:
    """Return a random status expression, avoiding an immediate repeat."""
    global _last_status_thought
    choices = list(RANDOM_STATUS_THOUGHTS)
    if len(choices) > 1 and _last_status_thought in choices:
        choices.remove(_last_status_thought)
    thought = random.choice(choices)
    _last_status_thought = thought
    return thought
