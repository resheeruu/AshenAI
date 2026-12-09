"""Daily caps and the monthly token budget. They protect users from surprise
provider bills. Token totals only include what the provider reports; unknown
stays unknown (guide F4)."""

import time
from datetime import datetime, timezone

from . import config, db, icons


def day_start() -> int:
    t = time.gmtime()
    return int(time.time()) - (t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec)


def month_start() -> int:
    now = datetime.now(timezone.utc)
    return int(
        now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    )


async def month_tokens(user_id: int) -> int:
    row = await db.fetchone(
        "SELECT COALESCE(SUM(COALESCE(input_tokens,0) + COALESCE(output_tokens,0)),0) AS t "
        "FROM usage WHERE user_id=? AND created_at>=?",
        (user_id, month_start()),
    )
    return int(row["t"])


async def budget_state(user_id: int) -> tuple[str | None, str | None]:
    """(blocked, warning) from the user's monthly token budget (guide F4).

    Stops at 100 percent, warns at 80. Tokens are an estimate: responses where
    the provider reported no token count are not included.
    """
    row = await db.fetchone(
        "SELECT monthly_token_budget FROM users WHERE user_id=?", (user_id,)
    )
    budget = (
        int(row["monthly_token_budget"]) if row and row["monthly_token_budget"] else 0
    )
    if budget <= 0:
        return None, None
    used = await month_tokens(user_id)
    if used >= budget:
        return (
            f"Monthly token budget reached ({used:,} of {budget:,} estimated tokens). "
            "It resets on the 1st. Use `/budget` to raise or clear it.",
            None,
        )
    if used >= budget * 0.8:
        return (
            None,
            icons.custom("warn", "⚠️")
            + f" estimated {used:,}/{budget:,} monthly tokens used",
        )
    return None, None


async def warning(user_id: int) -> str | None:
    _, w = await budget_state(user_id)
    return w


async def today(user_id: int) -> tuple[int, int]:
    row = await db.fetchone(
        "SELECT COUNT(*) AS n, "
        "COALESCE(SUM(COALESCE(input_tokens,0) + COALESCE(output_tokens,0)),0) AS t "
        "FROM usage WHERE user_id=? AND created_at>=?",
        (user_id, day_start()),
    )
    return int(row["n"]), int(row["t"])


async def check(user_id: int) -> str | None:
    n, t = await today(user_id)
    if n >= config.DAILY_REQUEST_CAP:
        return f"Daily request limit reached ({config.DAILY_REQUEST_CAP}). It resets at 00:00 UTC."
    if t >= config.DAILY_TOKEN_CAP:
        return f"Daily token limit reached ({config.DAILY_TOKEN_CAP:,}). It resets at 00:00 UTC."
    blocked, _ = await budget_state(user_id)
    return blocked
