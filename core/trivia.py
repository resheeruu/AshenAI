"""Trivia question parsing (guide B3).

Models sometimes wrap JSON in prose or add extra keys, so parsing is
defensive: find the first {...} block, parse it, validate everything.
"""
import json
import re

_BLOCK = re.compile(r"\{.*\}", re.S)


def parse_question(raw: str) -> dict | None:
    """-> {"question": str, "options": [4 x str], "correct": 0..3} or None."""
    if not raw:
        return None
    match = _BLOCK.search(raw)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    question = data.get("question")
    options = data.get("options")
    correct = data.get("correct")
    if not isinstance(question, str) or not question.strip():
        return None
    if not isinstance(options, list) or len(options) != 4:
        return None
    if not all(isinstance(o, str) and o.strip() for o in options):
        return None
    if isinstance(correct, bool) or not isinstance(correct, int) or not 0 <= correct <= 3:
        return None
    return {
        "question": question.strip()[:400],
        "options": [o.strip()[:200] for o in options],
        "correct": correct,
    }


PROMPT = (
    "Create one fun, SFW trivia question with exactly four answer options. "
    "Reply with ONLY a JSON object, no markdown fence, in this exact shape:\n"
    '{"question": "...", "options": ["...", "...", "...", "..."], "correct": 0}\n'
    "where correct is the 0-based index of the right option. G-rated, general knowledge."
)
