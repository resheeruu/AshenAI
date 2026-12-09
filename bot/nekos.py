"""Natural-language `ash <action>` reaction-GIF triggers."""

from __future__ import annotations

import logging
import re
from typing import Any, ClassVar

import discord
from discord.ext import commands
from nekosbest import APIError, Client, ClientError, NotFound

from bot.webhooks import DEFAULT_AVATAR_URL, send_webhook_or_reply

log = logging.getLogger("ashen.nekos")

EMBER_COLOR = 0x6D28D9

# Friendly names nekos.best does not use, mapped onto the closest real
# category so `ash <action>` still fetches a GIF.
ACTION_ALIASES: dict[str, str] = {
    "boop": "poke",
    "bully": "bonk",
    "deredere": "smile",
    "greet": "wave",
    "grin": "smile",
    "handholding": "handhold",
    "hold": "carry",
    "insult": "baka",
    "kill": "shoot",
    "lewd": "blush",
    "lick": "bite",
    "pats": "pat",
    "scoff": "smug",
    "sleepy": "sleep",
    "snuggle": "cuddle",
    "thonking": "think",
    "thumbs": "thumbsup",
    "thinking": "think",
    "triggered": "angry",
}

# Every nekos.best GIF category; its neko/waifu/husbando/kitsune PNGs are
# not reaction GIFs.
GIF_CATEGORIES: frozenset[str] = frozenset(
    {
        "angry",
        "baka",
        "bite",
        "bleh",
        "blowkiss",
        "blush",
        "bonk",
        "bored",
        "carry",
        "clap",
        "confused",
        "cry",
        "cuddle",
        "dance",
        "facepalm",
        "feed",
        "handhold",
        "handshake",
        "happy",
        "highfive",
        "hug",
        "kabedon",
        "kick",
        "kiss",
        "lappillow",
        "laugh",
        "lurk",
        "nod",
        "nom",
        "nope",
        "nya",
        "pat",
        "peck",
        "poke",
        "pout",
        "punch",
        "run",
        "salute",
        "shake",
        "shocked",
        "shoot",
        "shrug",
        "sip",
        "slap",
        "sleep",
        "smile",
        "smug",
        "spin",
        "stare",
        "tableflip",
        "teehee",
        "think",
        "thumbsup",
        "tickle",
        "wag",
        "wave",
        "wink",
        "yawn",
        "yeet",
    }
)

# Every name accepted after `ash`: all GIF categories plus the aliases.
ASH_ACTIONS: frozenset[str] = GIF_CATEGORIES | frozenset(ACTION_ALIASES)


def resolve_action(action: str) -> str:
    """Map an accepted action name onto its nekos.best category."""
    return ACTION_ALIASES.get(action, action)


ASH_TRIGGER_RE = re.compile(
    r"^ash\s+(?P<action>[a-zA-Z]+)(?:\s+(?P<rest>.*))?$",
    re.IGNORECASE | re.DOTALL,
)


def parse_ash_trigger(content: str | None) -> tuple[str, str] | None:
    """Return `(action, target_or_text)` for `ash <action> [@target / text]`."""
    if not content:
        return None
    match = ASH_TRIGGER_RE.match(content.strip())
    if not match:
        return None
    action = match.group("action").lower()
    if action not in ASH_ACTIONS:
        return None
    rest = (match.group("rest") or "").strip()
    return action, rest


def ash_help_text() -> str:
    """Full `ash help` reply listing every accepted action."""
    actions = ", ".join(f"`{name}`" for name in sorted(ASH_ACTIONS))
    return (
        f"{len(ASH_ACTIONS)} `ash` actions: {actions}. "
        "Add `@user` or text after one: `ash hug @friend / hi`."
    )


def _truncate(value: Any, limit: int) -> str:
    return str(value).strip()[:limit]


def _author_name(message: discord.Message) -> str:
    author = getattr(message, "author", None)
    name = (
        getattr(author, "display_name", None)
        or getattr(author, "name", None)
        or "Someone"
    )
    return _truncate(name, 200)


def _author_icon_url(message: discord.Message) -> str | None:
    author = getattr(message, "author", None)
    display_avatar = getattr(author, "display_avatar", None)
    avatar_url = getattr(display_avatar, "url", None)
    if avatar_url:
        return str(avatar_url)
    avatar_url = getattr(author, "avatar_url", None)
    return str(avatar_url) if avatar_url else None


def _target_from_rest(rest: str, message: discord.Message) -> str | None:
    """Find a leading user target in `@target`, `<@id>`, or `@target / text`."""
    rest = rest.strip()
    if not rest:
        return None

    mentions = list(getattr(message, "mentions", None) or [])
    match = re.match(
        r"^(?:(?P<mention><@!?(?P<id>\d+)>)|(?P<handle>@[\w.\-]+))"
        r"(?:\s+/\s*.*|\s+.*)?$",
        rest,
        re.DOTALL,
    )
    if not match:
        return None

    handle = match.group("handle")
    if handle:
        return _truncate(handle.lstrip("@"), 200)

    mention_id = match.group("id")
    for user in mentions:
        if str(getattr(user, "id", "")) == mention_id:
            name = getattr(user, "display_name", None) or getattr(user, "name", None)
            if name:
                return _truncate(name, 200)
    return None


ACTION_PHRASES: dict[str, tuple[str, str]] = {
    "angry": ("{author} is angry!!", "{author} is angry at {target}!!"),
    "baka": ("{author} says baka!!", "{author} calls {target} baka!!"),
    "bite": ("{author} is biting!!", "{author} bites {target}!!"),
    "bleh": ("{author} goes bleh!!", "{author} blehs at {target}!!"),
    "blowkiss": (
        "{author} blows a kiss!!",
        "{author} blows a kiss to {target}!!",
    ),
    "blush": ("{author} is blushing!!", "{author} blushes at {target}!!"),
    "boop": ("{author} goes for a boop!!", "{author} boops {target}!!"),
    "bonk": ("{author} is bonking!!", "{author} bonks {target}!!"),
    "bored": ("{author} is bored!!", "{author} is bored with {target}!!"),
    "bully": ("{author} is bullying!!", "{author} bullies {target}!!"),
    "carry": ("{author} is carrying!!", "{author} carries {target}!!"),
    "clap": ("{author} is clapping!!", "{author} claps for {target}!!"),
    "confused": ("{author} is confused!!", "{author} is confused by {target}!!"),
    "cry": ("{author} is crying!!", "{author} cries on {target}!!"),
    "cuddle": ("{author} is cuddling!!", "{author} cuddles {target}!!"),
    "dance": ("{author} is dancing!!", "{author} dances with {target}!!"),
    "deredere": ("{author} goes deredere!!", "{author} gets deredere with {target}!!"),
    "facepalm": ("{author} facepalms!!", "{author} facepalms at {target}!!"),
    "feed": ("{author} is feeding!!", "{author} feeds {target}!!"),
    "greet": ("{author} greets!!", "{author} greets {target}!!"),
    "grin": ("{author} grins!!", "{author} grins at {target}!!"),
    "handhold": ("{author} holds hands!!", "{author} holds {target}'s hand!!"),
    "handholding": (
        "{author} holds hands!!",
        "{author} holds hands with {target}!!",
    ),
    "handshake": (
        "{author} shakes hands!!",
        "{author} shakes hands with {target}!!",
    ),
    "happy": ("{author} is happy!!", "{author} is happy with {target}!!"),
    "highfive": (
        "{author} goes for a high five!!",
        "{author} high-fives {target}!!",
    ),
    "hold": ("{author} is holding on!!", "{author} holds {target}!!"),
    "hug": ("{author} shares a hug!!", "{author} hugs {target}!!"),
    "insult": ("{author} throws shade!!", "{author} insults {target}!!"),
    "kabedon": ("{author} kabedons!!", "{author} kabedons {target}!!"),
    "kick": ("{author} kicks!!", "{author} kicks {target}!!"),
    "kill": ("{author} is out for the kill!!", "{author} goes after {target}!!"),
    "kiss": ("{author} is kissing!!", "{author} kisses {target}!!"),
    "lappillow": (
        "{author} offers a lap pillow!!",
        "{author} shares a lap pillow with {target}!!",
    ),
    "laugh": ("{author} is laughing!!", "{author} laughs with {target}!!"),
    "lewd": (
        "{author} is getting flustered!!",
        "{author} gets flustered with {target}!!",
    ),
    "lick": ("{author} is licking!!", "{author} licks {target}!!"),
    "lurk": ("{author} is lurking!!", "{author} lurks near {target}!!"),
    "nod": ("{author} nods!!", "{author} nods at {target}!!"),
    "nom": ("{author} is nomming!!", "{author} noms {target}!!"),
    "nope": ("{author} says nope!!", "{author} nopes at {target}!!"),
    "nya": ("{author} says nya!!", "{author} nyas at {target}!!"),
    "pat": ("{author} is patting!!", "{author} pats {target}!!"),
    "pats": ("{author} is patting!!", "{author} pats {target}!!"),
    "peck": ("{author} pecks!!", "{author} pecks {target}!!"),
    "poke": ("{author} pokes!!", "{author} pokes {target}!!"),
    "pout": ("{author} is pouting!!", "{author} pouts at {target}!!"),
    "punch": ("{author} throws a punch!!", "{author} punches {target}!!"),
    "run": ("{author} is running!!", "{author} runs from {target}!!"),
    "salute": ("{author} salutes!!", "{author} salutes {target}!!"),
    "scoff": ("{author} scoffs!!", "{author} scoffs at {target}!!"),
    "shake": ("{author} shakes head no!!", "{author} shakes head at {target}!!"),
    "shocked": ("{author} is shocked!!", "{author} is shocked by {target}!!"),
    "shoot": ("{author} takes aim!!", "{author} shoots at {target}!!"),
    "shrug": ("{author} shrugs!!", "{author} shrugs at {target}!!"),
    "sip": ("{author} takes a sip!!", "{author} sips with {target}!!"),
    "slap": ("{author} slaps!!", "{author} slaps {target}!!"),
    "sleep": ("{author} is sleeping!!", "{author} sleeps on {target}!!"),
    "sleepy": ("{author} is nodding off!!", "{author} dozes on {target}!!"),
    "smile": ("{author} smiles!!", "{author} smiles at {target}!!"),
    "smug": ("{author} is smug!!", "{author} is smug at {target}!!"),
    "snuggle": ("{author} is snuggling!!", "{author} snuggles {target}!!"),
    "spin": ("{author} spins around!!", "{author} spins with {target}!!"),
    "stare": ("{author} stares!!", "{author} stares at {target}!!"),
    "tableflip": (
        "{author} flips the table!!",
        "{author} flips the table at {target}!!",
    ),
    "teehee": ("{author} teehees!!", "{author} teehees at {target}!!"),
    "think": ("{author} is thinking!!", "{author} is thinking about {target}!!"),
    "thonking": ("{author} is thonking!!", "{author} is thonking about {target}!!"),
    "thumbs": ("{author} gives a thumbs up!!", "{author} gives {target} a thumbs up!!"),
    "thumbsup": (
        "{author} gives a thumbs up!!",
        "{author} gives {target} a thumbs up!!",
    ),
    "tickle": ("{author} is tickling!!", "{author} tickles {target}!!"),
    "thinking": ("{author} is thinking!!", "{author} is thinking about {target}!!"),
    "triggered": ("{author} is triggered!!", "{author} is triggered by {target}!!"),
    "wag": ("{author} wags happily!!", "{author} wags at {target}!!"),
    "wave": ("{author} waves!!", "{author} waves at {target}!!"),
    "wink": ("{author} winks!!", "{author} winks at {target}!!"),
    "yawn": ("{author} yawns!!", "{author} yawns at {target}!!"),
    "yeet": ("{author} is about to yeet!!", "{author} yeets {target}!!"),
}


def build_gif_embed(
    action: str,
    rest: str,
    result: Any,
    *,
    message: discord.Message | None = None,
) -> discord.Embed:
    """Build an ultra-minimal full-width reaction-GIF card."""
    message = message or SimpleMessage()
    author = _author_name(message)
    target = _target_from_rest(rest, message)
    solo, with_target = ACTION_PHRASES.get(
        action,
        ("{author} reacts!!", "{author} reacts with {target}!!"),
    )
    template = with_target if target else solo
    action_line = template.format(author=author, target=target or "")

    embed = discord.Embed(color=EMBER_COLOR)
    embed.set_author(
        name=_truncate(action_line, 256), icon_url=_author_icon_url(message)
    )
    url = getattr(result, "url", None)
    if url:
        embed.set_image(url=url)
    return embed


class SimpleMessage:
    """Minimal message shape for direct `build_gif_embed` callers."""

    author = None
    mentions: ClassVar[list[Any]] = []


async def _reply(message: discord.Message, text: str) -> None:
    try:
        await send_webhook_or_reply(
            message,
            text,
            username="AshenAI",
            avatar_url=DEFAULT_AVATAR_URL,
            allowed_mentions=discord.AllowedMentions(replied_user=False),
        )
    except Exception as exc:  # noqa: BLE001 - optional error reply must not crash on_message
        log.warning(
            "ash GIF error reply failed error=%s status=%s",
            type(exc).__name__,
            getattr(exc, "status", None),
        )


async def handle_ash_message(message: discord.Message, client: Client) -> None:
    """Handle one `ash <action>` message using the shared `nekosbest` client."""
    if getattr(getattr(message, "author", None), "bot", False):
        return
    content = (getattr(message, "content", None) or "").strip()
    match = ASH_TRIGGER_RE.match(content)
    if match is None:
        if content.lower() == "ash":
            await _reply(
                message,
                "Try `ash dance`, `ash hug`, `ash pat`, `ash wave`, "
                "`ash wink`, or `ash help` for every action.",
            )
        return

    action = match.group("action").lower()
    rest = (match.group("rest") or "").strip()
    if action == "help":
        log.info("ash GIF help shown")
        await _reply(message, ash_help_text())
        return
    if action not in ASH_ACTIONS:
        log.info("ash GIF unknown action action=%s", action)
        await _reply(
            message,
            f"Unknown `ash` action `{action}`. "
            "Try `ash dance`, `ash hug`, `ash pat`, `ash wave`, "
            "`ash wink`, or `ash help`.",
        )
        return

    category = resolve_action(action)
    log.info("ash GIF trigger accepted action=%s", action)
    try:
        result = await client.get_image(category)
        if isinstance(result, list):
            if not result:
                raise NotFound()
            result = result[0]
        if not getattr(result, "url", None):
            await _reply(message, "The GIF service returned no GIF. Try again.")
            return
        log.info("ash GIF retrieved action=%s", action)
        embed = build_gif_embed(action, rest, result, message=message)
    except NotFound:
        await _reply(message, "I couldn't find a GIF for that action. Try again.")
        return
    except APIError:
        await _reply(message, "The GIF service returned an API error. Try again.")
        return
    except ClientError:
        await _reply(message, "The GIF service connection failed. Try again.")
        return
    except Exception as exc:  # noqa: BLE001 - a GIF trigger must never crash on_message
        log.warning("ash GIF failed action=%s error=%s", action, type(exc).__name__)
        await _reply(message, "The GIF service had a problem. Try again.")
        return

    try:
        await send_webhook_or_reply(
            message,
            username="AshenAI",
            avatar_url=DEFAULT_AVATAR_URL,
            embed=embed,
            allowed_mentions=discord.AllowedMentions(replied_user=False),
        )
        log.info("ash GIF delivered action=%s", action)
    except Exception as exc:  # noqa: BLE001 - GIF output must not crash on_message
        log.warning(
            "ash GIF delivery failed action=%s error=%s status=%s",
            action,
            type(exc).__name__,
            getattr(exc, "status", None),
        )


class NekosCog(commands.Cog):
    """Reaction-GIF trigger cog."""

    def __init__(self, bot, client: Client):
        self.bot = bot
        self.client = client

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if getattr(getattr(message, "author", None), "bot", False):
            return
        try:
            await handle_ash_message(message, self.client)
        except Exception as exc:  # noqa: BLE001 - a GIF trigger must never break other listeners
            log.warning("ash GIF handler failed error=%s", type(exc).__name__)


async def setup(bot):
    client = getattr(bot, "nekos_client", None) or Client()
    await bot.add_cog(NekosCog(bot, client))
