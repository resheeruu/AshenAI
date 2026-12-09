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
    "A quiet log isn’t the same as a healthy service; checks are only useful when they can find a problem.",
    "No `ERROR` lines today are good news only if requests are actually arriving + succeeding.",
    "Provider logos + output depend on actual Discord rendering + permissions, not only repo source.",
    "A successful deploy isn’t a live test; matching user action + logs are.",
    "Failed requests can reflect provider free-tier `429`, `402`, `503`, model, key, or channel issues; read the actual status + provider.",
    "A clean repo + green CI don’t prove actual Discord rendering + real provider keys + owner permissions.",
    "In-flight requests + failed requests tell different stories; check both + the current provider/model.",
    "Uptime shows process duration, not that every Discord, provider, OAuth, webhook, or GIF dependency is working.",
    "Ephemeral `/status` keeps operational hints private; it doesn’t verify your provider billing.",
    "A single retry after a `429`, `502`, `503`, or `504` may help; repeated retries can worsen rate limits.",
    "Free-model fallback can reduce paid usage + still hit free rate limits; provider dashboards remain source of truth for billing.",
    "Webhook permissions affect reusable output; normal reply/channel fallback only works if Discord permissions + content rules allow it.",
    "Random flavor shouldn’t obscure required health lines; treat this as a playful extra, not diagnostic proof.",
    "Global owner sections only appear for `OWNER_ID`; normal users see personal + public status.",
    "A fresh restart resets in-flight work; check database + provider state separately when diagnosing.",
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
