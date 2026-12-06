"""Hand-maintained model catalog for /model autocomplete (guide A4).

No API calls, no key use. Model names change often: bump UPDATED when you
refresh a list. Typed names that are not in the list are still accepted by
/model -- the catalog only removes the most common beginner mistake.
"""
from . import db

UPDATED = "2026-12"

MODELS: dict[str, list[str]] = {
    "openai": [
        "gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano",
        "o4-mini", "gpt-4-turbo", "gpt-3.5-turbo",
    ],
    "groq": [
        "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "gemma2-9b-it",
        "mixtral-8x7b-32768", "qwen-2.5-32b", "deepseek-r1-distill-llama-70b",
    ],
    "deepseek": ["deepseek-chat", "deepseek-reasoner"],
    "openrouter": [
        "openai/gpt-4o", "openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet",
        "meta-llama/llama-3.3-70b-instruct", "google/gemini-flash-1.5",
        "qwen/qwen-2.5-72b-instruct", "deepseek/deepseek-chat",
    ],
    "mistral": [
        "mistral-large-latest", "mistral-small-latest", "open-mistral-7b",
        "codestral-latest", "pixtral-large-latest",
    ],
    "together": [
        "meta-llama/Llama-3.3-70B-Instruct-Turbo",
        "meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo",
        "Qwen/Qwen2.5-72B-Instruct-Turbo", "mistralai/Mixtral-8x7B-Instruct-v0.1",
    ],
    "cerebras": [
        "llama3.1-8b", "llama3.1-70b", "qwen-3-32b", "gpt-oss-120b",
    ],
    "gemini": [
        "gemini-2.0-flash", "gemini-2.0-flash-lite", "gemini-1.5-pro",
        "gemini-1.5-flash", "gemma-2-27b-it",
    ],
    "anthropic": [
        "claude-sonnet-4-5", "claude-opus-4-1", "claude-3-7-sonnet-latest",
        "claude-3-5-haiku-latest",
    ],
}


def catalog(provider: str) -> list[str]:
    return list(MODELS.get(provider or "", []))


def search(provider: str, query: str = "", extra: list[str] | None = None, limit: int = 25) -> list[str]:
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
