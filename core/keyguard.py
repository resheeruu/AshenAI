"""Spots text that looks like a secret key so it can be removed from a public channel.
Pattern matching only: nothing is stored and the matched text is never repeated back."""
import re

PATTERNS = {
    "openai-style key": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "groq key": re.compile(r"\bgsk_[A-Za-z0-9]{20,}"),
    "google key": re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"),
    "discord bot token": re.compile(r"\b[MNO][A-Za-z0-9_\-]{23,27}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"),
}


def find_secret_kinds(text: str) -> list:
    return [name for name, pat in PATTERNS.items() if pat.search(text or "")]


def looks_like_secret(text: str) -> bool:
    return bool(find_secret_kinds(text))
