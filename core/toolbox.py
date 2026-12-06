"""One-shot fun prompts: one command with a choice list (guide B7).

Discord limits how many slash commands a bot may have, so everything here
shares the single /toolbox command. All templates are one-shot prompts that
reuse answer(..., one_shot=True).
"""

TEMPLATES: dict[str, str] = {
    "pirate": (
        "Rewrite the text below like a cheerful pirate captain. Keep every fact, "
        "name and code block exactly correct -- only the wording and flavor change.\n\n{text}"
    ),
    "formal": (
        "Rewrite the text below in polished formal English, as if for a company memo. "
        "Keep all facts and code blocks intact.\n\n{text}"
    ),
    "shakespeare": (
        "Rewrite the text below in the style of Shakespeare: thee, thou, iambic flourishes. "
        "Keep every fact and code block intact so the meaning never changes.\n\n{text}"
    ),
    "genz": (
        "Rewrite the text below in casual Gen-Z internet English (no caps lock needed). "
        "Keep all facts and code blocks intact; do not add slang that changes the meaning.\n\n{text}"
    ),
    "eli5": (
        "Explain the text below like I am five years old: short sentences, one concrete "
        "analogy, no jargon. Then one line with the grown-up version.\n\n{text}"
    ),
    "name_ideas": (
        "Suggest 8 short, available-sounding name ideas for what is described below. "
        "One per line, with a two-word reason each. No trademarked names.\n\n{text}"
    ),
    "caption_ideas": (
        "Write 6 short social-media caption ideas for what is described below. "
        "One per line, varied tone, no hashtags longer than 3 words.\n\n{text}"
    ),
    "project_ideas": (
        "Suggest 5 small project ideas based on what is described below. "
        "Each: a one-line pitch and the single hardest part. Small enough for a weekend.\n\n{text}"
    ),
    "roast_me": (
        "The writer below opted in to a gentle roast of THEMSELVES only. Rules you must "
        "follow: roast only the person who wrote this, never anyone else; never mention "
        "protected traits (race, gender, religion, disability, nationality, body, family); "
        "keep it light, playful and clearly affectionate; max 4 short lines. If the message "
        "is about someone else or gives you nothing, roast their bravery instead.\n\n"
        "Their message: {text}"
    ),
}

# Actions that make no sense without text the user pastes in.
NEEDS_TEXT = {"pirate", "formal", "shakespeare", "genz", "eli5",
              "name_ideas", "caption_ideas", "project_ideas"}


def actions() -> list[str]:
    return list(TEMPLATES)


def build(action: str, text: str, user: str = "") -> str | None:
    """The final one-shot prompt, or None for an unknown action."""
    template = TEMPLATES.get(action)
    if template is None:
        return None
    return template.format(text=(text or "").strip() or "(nothing was provided)",
                           user=user)
