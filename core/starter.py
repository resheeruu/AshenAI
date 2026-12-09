"""Starter allowance: a small daily number of messages for users without their own key.

Ported from the AshenAI v2 Public Launch Plan (source zip `ashenai (1).zip`).
Kept DISABLED by default: the owner must choose a backend before this may be
exposed publicly (pooling free-tier keys likely breaks provider terms).

The backend is any OpenAI-compatible endpoint the operator is entitled to share.
Everything here is about fairness and safety: per-user cap, shared daily cap,
consent, and a circuit breaker that pauses the starter when the backend keeps
failing. Nothing here reads message text.
"""

import time

from . import config, db, limits

PROVIDER = "starter"
EVENT_USER_LIMIT, EVENT_GLOBAL_LIMIT, EVENT_DOWN = (
    "starter_limit_user",
    "starter_limit_global",
    "starter_down",
)


def enabled() -> bool:
    """Off unless the owner opted in AND configured a backend."""
    return bool(config.STARTER_ENABLED and config.STARTER_URL and config.STARTER_KEY)


class Breaker:
    """Opens after `threshold` failures inside `window` seconds, stays open for `cooldown` seconds."""

    def __init__(self, threshold=3, window=120, cooldown=300):
        self.threshold, self.window, self.cooldown = threshold, window, cooldown
        self.fails, self.opened = [], None

    def failure(self, now=None):
        now = time.time() if now is None else now
        self.fails = [t for t in self.fails if now - t <= self.window] + [now]
        if len(self.fails) >= self.threshold:
            self.opened = now

    def success(self):
        self.fails, self.opened = [], None

    def is_open(self, now=None) -> bool:
        now = time.time() if now is None else now
        if self.opened is not None and now - self.opened < self.cooldown:
            return True
        if self.opened is not None:  # cooldown over: allow a trial request
            self.opened, self.fails = None, []
        return False


async def _count(user_id, start, only_success):
    sql = "SELECT COUNT(*) AS n FROM usage WHERE provider=? AND created_at>=?"
    params = [PROVIDER, start]
    if user_id is not None:
        sql += " AND user_id=?"
        params.append(user_id)
    if only_success:
        sql += " AND status='success'"
    return int((await db.fetchone(sql, tuple(params)))["n"])


async def has_consent(user_id) -> bool:
    row = await db.fetchone(
        "SELECT starter_consent FROM users WHERE user_id=?", (user_id,)
    )
    return bool(row and row["starter_consent"])


async def set_consent(user_id) -> None:
    await db.execute(
        "INSERT INTO users(user_id, starter_consent, created_at) VALUES(?,1,?) "
        "ON CONFLICT(user_id) DO UPDATE SET starter_consent=1",
        (user_id, int(time.time())),
    )


async def status(user_id, now=None) -> dict:
    start = limits.day_start() if now is None else now - now % 86400
    used = await _count(
        user_id, start, True
    )  # failed requests don't use up your allowance
    g_used = await _count(
        None, start, False
    )  # but they count toward the shared safety cap
    return {
        "enabled": enabled(),
        "consent": await has_consent(user_id),
        "user_used": used,
        "user_limit": config.STARTER_PER_USER_DAILY,
        "user_left": max(0, config.STARTER_PER_USER_DAILY - used),
        "global_used": g_used,
        "global_limit": config.STARTER_GLOBAL_DAILY,
        "global_left": max(0, config.STARTER_GLOBAL_DAILY - g_used),
    }


async def owner_stats(now=None) -> dict:
    """Counts for the owner's `/starter` line in /ownerstats.

    Numbers only, never message text. Requests, failures and people are for
    today (the caps are daily); limit hits come from the events table;
    converted counts people who used the starter and later stored their own
    key, across all time.
    """
    start = limits.day_start() if now is None else now - now % 86400
    req = await _count(None, start, False)
    ok = await _count(None, start, True)
    people = int(
        (
            await db.fetchone(
                "SELECT COUNT(DISTINCT user_id) AS c FROM usage "
                "WHERE provider=? AND created_at>=?",
                (PROVIDER, start),
            )
        )["c"]
    )
    uh = int(
        (
            await db.fetchone(
                "SELECT COUNT(*) AS c FROM events WHERE name=? AND created_at>=?",
                (EVENT_USER_LIMIT, start),
            )
        )["c"]
    )
    gh = int(
        (
            await db.fetchone(
                "SELECT COUNT(*) AS c FROM events WHERE name=? AND created_at>=?",
                (EVENT_GLOBAL_LIMIT, start),
            )
        )["c"]
    )
    converted = int(
        (
            await db.fetchone(
                "SELECT COUNT(DISTINCT u.user_id) AS c FROM usage u "
                "JOIN user_keys k ON k.user_id=u.user_id "
                "WHERE u.provider=?",
                (PROVIDER,),
            )
        )["c"]
    )
    return {
        "enabled": enabled(),
        "requests": req,
        "failures": req - ok,
        "people": people,
        "user_hits": uh,
        "global_hits": gh,
        "converted": converted,
    }


async def check(user_id, breaker=None, now=None):
    """None if the user may send a starter message, else (code, text).

    Codes: consent, user_limit, global_limit, down.
    """
    s = await status(user_id, now)
    if not s["consent"]:
        return (
            "consent",
            "Starter messages are sent to AI services that the bot owner chooses.",
        )
    if s["user_left"] <= 0:
        return (
            "user_limit",
            f"You have used all {s['user_limit']} starter messages for today. "
            "They reset at 00:00 UTC. To keep going right now, add your own key "
            "with /setup. It takes about a minute.",
        )
    if s["global_left"] <= 0:
        return (
            "global_limit",
            "Today's shared starter capacity is used up. It resets at 00:00 UTC. "
            "You can keep chatting right now by adding your own key with /setup.",
        )
    if breaker is not None and breaker.is_open(now):
        return (
            "down",
            "The starter service is resting for a few minutes. "
            "Add your own key with /setup to keep chatting right now.",
        )
    return None
