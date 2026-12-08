"""Hand-maintained model catalog for /model autocomplete (guide A4).

No API calls, no key use. Model names change often: bump UPDATED when you
refresh a list. Typed names that are not in the list are still accepted by
/model -- the catalog only removes the most common beginner mistake.
"""

from . import db

UPDATED = "2026-12"

MODELS: dict[str, list[str]] = {
    "openai": [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4.1",
        "gpt-4.1-mini",
        "gpt-4.1-nano",
        "o4-mini",
        "gpt-4-turbo",
        "gpt-3.5-turbo",
    ],
    "groq": [
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "gemma2-9b-it",
        "mixtral-8x7b-32768",
        "qwen-2.5-32b",
        "deepseek-r1-distill-llama-70b",
    ],
    "deepseek": ["deepseek-chat", "deepseek-reasoner"],
    "openrouter": [
        "openrouter/free",
        "openai/gpt-4o",
        "openai/gpt-4o-mini",
        "anthropic/claude-3.5-sonnet",
        "meta-llama/llama-3.3-70b-instruct",
        "meta-llama/llama-3.3-70b-instruct:free",
        "qwen/qwen-2.5-72b-instruct:free",
        "deepseek/deepseek-chat:free",
        "google/gemini-flash-1.5",
        "qwen/qwen-2.5-72b-instruct",
        "deepseek/deepseek-chat",
    ],
    "mistral": [
        "mistral-large-latest",
        "mistral-small-latest",
        "open-mistral-7b",
        "codestral-latest",
        "pixtral-large-latest",
    ],
    "together": [
        "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo",
        "Qwen/Qwen2.5-72B-Instruct-Turbo",
        "mistralai/Mixtral-8x7B-Instruct-v0.1",
    ],
    "cerebras": [
        "llama3.1-8b",
        "llama3.1-70b",
        "qwen-3-32b",
        "gpt-oss-120b",
    ],
    "gemini": [
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-1.5-pro",
        "gemini-1.5-flash",
        "gemma-2-27b-it",
    ],
    "anthropic": [
        "claude-sonnet-4-5",
        "claude-opus-4-1",
        "claude-3-7-sonnet-latest",
        "claude-3-5-haiku-latest",
    ],
}


# Models with a provider free tier (or, for OpenRouter, explicitly free routes).
# Ordered: try the lightest / most available first, then fall back in order when
# one is rate-limited or out of quota. Providers not listed here have no known
# free model in this catalog, so callers fall back to the global OpenRouter free
# route instead of silently charging a paid model.
FREE_MODELS: dict[str, list[str]] = {
    "openrouter": [
        "openrouter/free",
        "meta-llama/llama-3.3-70b-instruct:free",
        "qwen/qwen-2.5-72b-instruct:free",
        "deepseek/deepseek-chat:free",
    ],
    "groq": [
        "llama-3.1-8b-instant",
        "llama-3.3-70b-versatile",
        "gemma2-9b-it",
        "qwen-2.5-32b",
    ],
    "gemini": [
        "gemini-2.0-flash-lite",
        "gemini-2.0-flash",
        "gemini-1.5-flash",
    ],
    "cerebras": [
        "llama3.1-8b",
        "qwen-3-32b",
        "llama3.1-70b",
    ],
    "mistral": [
        "open-mistral-7b",
        "mistral-small-latest",
    ],
}


def free_models(provider: str) -> list[str]:
    return list(FREE_MODELS.get(provider or "", []))


def default_free_model(provider: str) -> str | None:
    models = free_models(provider)
    return models[0] if models else None


def is_free_model(provider: str, model: str | None) -> bool:
    if not model:
        return False
    if model in FREE_MODELS.get(provider or "", []):
        return True
    return provider == "openrouter" and (
        model == "openrouter/free" or model.endswith(":free")
    )


def free_candidates(
    provider: str, current_model: str | None = None, limit: int = 4
) -> list[str]:
    """Ordered models to try: the selected model first, then free fallbacks."""
    out: list[str] = []
    if current_model:
        out.append(current_model)
    for model in free_models(provider):
        if model not in out:
            out.append(model)
    return out[:limit]


def catalog(provider: str) -> list[str]:
    return list(MODELS.get(provider or "", []))


def search(
    provider: str, query: str = "", extra: list[str] | None = None, limit: int = 25
) -> list[str]:
    """Favorites first, then the catalog, filtered by what the user typed."""
    q = (query or "").strip().lower()
    out: list[str] = []
    for name in list(extra or []) + catalog(provider):
        if name in out:
            continue
        if q and q not in name.lower():
            continue
        out.append(name)
        if len(out) >= limit:
            break
    return out


async def favorites(user_id: int, provider: str) -> list[str]:
    rows = await db.fetchall(
        "SELECT model FROM favorite_models WHERE user_id=? AND provider=? ORDER BY model",
        (user_id, provider),
    )
    return [r["model"] for r in rows]
