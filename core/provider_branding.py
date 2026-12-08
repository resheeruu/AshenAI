"""Provider branding registry for AshenAI.

Maps providers to their official branding information including emojis,
logo URLs, descriptions, and optional custom Discord application emoji IDs.

Structure per provider:
    name: str - Provider display name
    emoji: str - Unicode fallback emoji (always available)
    emoji_id: Optional[int] - Discord application emoji snowflake ID (None until uploaded)
    primary_color: str - CSS color hex code for theming
    logo_url: Optional[str] - Source logo URL (LobeHub Icons or None)
    fallback_emoji: str - Unicode fallback emoji
    description: str - Provider description
"""

import json
from pathlib import Path

PROVIDER_BRANDING = {
    "openai": {
        "name": "OpenAI",
        "emoji": "🟢",
        "emoji_id": None,
        "primary_color": "1e73be",
        "logo_url": "https://lobehub.com/icons/openai",
        "fallback_emoji": "🟢",
        "description": "Research company deploying safe artificial general intelligence",
    },
    "anthropic": {
        "name": "Anthropic",
        "emoji": "🟣",
        "emoji_id": None,
        "primary_color": "ff0080",
        "logo_url": "https://lobehub.com/icons/anthropic",
        "fallback_emoji": "🟣",
        "description": "AI safety and research company",
    },
    "google": {
        "name": "Google DeepMind",
        "emoji": "🔴",
        "emoji_id": None,
        "primary_color": "4285f4",
        "logo_url": "https://lobehub.com/icons/google",
        "fallback_emoji": "🔴",
        "description": "Artificial intelligence research organization",
    },
    "meta": {
        "name": "Meta",
        "emoji": "🟡",
        "emoji_id": None,
        "primary_color": "25d366",
        "logo_url": "https://lobehub.com/icons/meta",
        "fallback_emoji": "🟡",
        "description": "Technology company",
    },
    "deepseek": {
        "name": "DeepSeek",
        "emoji": "🟦",
        "emoji_id": None,
        "primary_color": "7b00ff",
        "logo_url": "https://lobehub.com/icons/deepseek",
        "fallback_emoji": "🟦",
        "description": "Artificial intelligence company",
    },
    "qwen": {
        "name": "Qwen (Alibaba)",
        "emoji": "🟪",
        "emoji_id": None,
        "primary_color": "7a5cbf",
        "logo_url": None,
        "fallback_emoji": "🟪",
        "description": "Large language model by Alibaba",
    },
    "mistral": {
        "name": "Mistral AI",
        "emoji": "🟤",
        "emoji_id": None,
        "primary_color": "bb2ace",
        "logo_url": "https://lobehub.com/icons/mistral",
        "fallback_emoji": "🟤",
        "description": "AI research and deployment company",
    },
    "xai": {
        "name": "xAI",
        "emoji": "⚪",
        "emoji_id": None,
        "primary_color": "unknown",
        "logo_url": None,
        "fallback_emoji": "⚪",
        "description": "Elon Musk's AI company",
    },
    "cohere": {
        "name": "Cohere",
        "emoji": "🟧",
        "emoji_id": None,
        "primary_color": "0000ff",
        "logo_url": "https://lobehub.com/icons/cohere",
        "fallback_emoji": "🟧",
        "description": "AI platform for enterprises",
    },
    "openrouter": {
        "name": "OpenRouter",
        "emoji": "🟪",
        "emoji_id": None,
        "primary_color": "unknown",
        "logo_url": "https://lobehub.com/icons/openrouter",
        "fallback_emoji": "🟪",
        "description": "Model routing platform",
    },
}


def get_provider_info(provider: str) -> dict:
    """Get branding information for a provider."""
    return PROVIDER_BRANDING.get(
        provider.lower(),
        {
            "name": provider.title(),
            "emoji": "⚪",
            "emoji_id": None,
            "primary_color": "unknown",
            "logo_url": None,
            "fallback_emoji": "⚪",
            "description": "Unknown provider",
        },
    )


# Mapping of emoji names to Unicode characters for backward compatibility
EMOJI_FALLBACK_MAP = {
    "🟢": "openai",
    "🟣": "anthropic",
    "🔴": "google",
    "🟡": "meta",
    "🟦": "deepseek",
    "🟪": "qwen_or_openrouter",
    "🟤": "mistral",
    "⚪": "xai",
    "🟧": "cohere",
}


def get_emoji_for_provider(provider: str) -> str:
    """Get the Unicode emoji for a provider, using fallback if needed."""
    info = get_provider_info(provider)
    return info.get("emoji", "⚪")


# Visible fallback icons for gateway providers without a custom emoji ID yet.
PROVIDER_FALLBACK_EMOJI = {
    "openai": "🟢",
    "anthropic": "✳️",
    "groq": "⚡",
    "deepseek": "🐋",
    "openrouter": "🔀",
    "mistral": "🌬️",
    "together": "🤝",
    "cerebras": "🧠",
    "gemini": "✨",
}


def load_runtime_emojis(path: str | Path = "provider_emojis.json") -> dict[str, str]:
    """Emoji IDs created at runtime by the bot's startup sync (if any)."""
    try:
        data = json.loads(Path(path).read_text())
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): str(v) for k, v in data.items() if v}


def provider_label(provider: str) -> str:
    """Display label with the provider's custom emoji ID or fallback icon."""
    if not provider:
        return "unknown"
    info = get_provider_info(provider)
    emoji_id = info.get("emoji_id") or load_runtime_emojis().get(provider)
    if emoji_id:
        try:
            numeric_id = int(emoji_id)
        except (TypeError, ValueError, OverflowError):
            numeric_id = 0
        if numeric_id > 0:
            return f"<:{provider}:{numeric_id}> {provider}"
    icon = PROVIDER_FALLBACK_EMOJI.get(provider) or info.get("emoji", "⚪")
    return f"{icon} {provider}"
