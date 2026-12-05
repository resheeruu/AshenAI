"""Daily caps per user. They protect users from surprise provider bills.
Token totals only include what the provider reports; unknown stays unknown."""
import time

from . import config, db


def day_start() -> int:
    t = time.gmtime()
    return int(time.time()) - (t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec)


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
    return None
