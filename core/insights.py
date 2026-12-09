"""Usage insights built only from counts (usage and events tables). Never reads message text.

Three audiences: a user's own insights, and an owner-only health summary.
Every function takes an optional `now` (unix seconds) so tests can use fixed dates.
"""

import time

from . import db, icons

BARS = "▁▂▃▄▅▆▇█"
DAY = 86400
TOKENS_SQL = "COALESCE(SUM(COALESCE(input_tokens,0) + COALESCE(output_tokens,0)),0)"


def _now(now):
    return int(time.time()) if now is None else int(now)


def _unicode_sparkline(values) -> str:
    hi = max(values)
    if hi <= 0:
        return BARS[0] * len(values)
    top = len(BARS) - 1
    return "".join(BARS[min(top, int(v / hi * top + 0.5))] for v in values)


def sparkline(values) -> str:
    if not values:
        return ""
    if all(icons.has(f"bar_{i}") for i in range(1, 9)):
        return icons.spark(values)
    return _unicode_sparkline(values)


def percentile(sorted_values, p: float):
    if not sorted_values:
        return None
    return sorted_values[int(round((len(sorted_values) - 1) * p))]


async def record_event(user_id: int, name: str, now=None) -> None:
    await db.execute(
        "INSERT INTO events(user_id, name, created_at) VALUES(?,?,?)",
        (user_id, name, _now(now)),
    )


async def daily_counts(user_id: int, days: int = 14, now=None) -> list:
    """[(YYYY-MM-DD, requests, tokens)] for the last `days` UTC days, oldest first, zero-filled."""
    now = _now(now)
    start = now - now % DAY - (days - 1) * DAY
    rows = await db.fetchall(
        f"SELECT strftime('%Y-%m-%d', created_at, 'unixepoch') AS d, COUNT(*) AS n, {TOKENS_SQL} AS t "
        "FROM usage WHERE user_id=? AND created_at>=? AND created_at<=? GROUP BY d",
        (user_id, start, now),
    )
    found = {r["d"]: (r["n"], r["t"]) for r in rows}
    out = []
    for i in range(days):
        key = time.strftime("%Y-%m-%d", time.gmtime(start + i * DAY))
        n, t = found.get(key, (0, 0))
        out.append((key, n, t))
    return out


async def model_breakdown(user_id: int, start: int, end: int) -> list:
    rows = await db.fetchall(
        f"SELECT provider, model, COUNT(*) AS n, COALESCE(SUM(status='success'),0) AS ok, "
        f"COALESCE(SUM(status!='success'),0) AS failed, {TOKENS_SQL} AS tokens, AVG(latency_ms) AS avg_ms "
        "FROM usage WHERE user_id=? AND created_at>=? AND created_at<=? "
        "GROUP BY provider, model ORDER BY n DESC LIMIT 10",
        (user_id, start, end),
    )
    return [dict(r) for r in rows]


async def hour_histogram(user_id: int, start: int, end: int) -> list:
    """Requests per UTC hour, 24 numbers."""
    rows = await db.fetchall(
        "SELECT CAST(strftime('%H', created_at, 'unixepoch') AS INTEGER) AS h, COUNT(*) AS n "
        "FROM usage WHERE user_id=? AND created_at>=? AND created_at<=? GROUP BY h",
        (user_id, start, end),
    )
    hist = [0] * 24
    for r in rows:
        hist[r["h"]] = r["n"]
    return hist


def streak(series) -> int:
    """Consecutive active days ending today (or yesterday, if today has no activity yet)."""
    counts = [n for _, n, _ in series]
    if counts and counts[-1] == 0:
        counts = counts[:-1]
    run = 0
    for n in reversed(counts):
        if n > 0:
            run += 1
        else:
            break
    return run


async def user_summary(user_id: int, days: int = 30, now=None) -> dict:
    now = _now(now)
    start = now - days * DAY
    models = await model_breakdown(user_id, start, now)
    hours = await hour_histogram(user_id, start, now)
    series = await daily_counts(user_id, 14, now)
    total = sum(m["n"] for m in models)
    ok = sum(m["ok"] for m in models)
    return {
        "requests": total,
        "ok": ok,
        "failed": total - ok,
        "success_rate": round(100 * ok / total) if total else None,
        "tokens": sum(m["tokens"] for m in models),
        "busiest_hour": hours.index(max(hours)) if any(hours) else None,
        "top_model": f"{models[0]['provider']}/{models[0]['model']}"
        if models
        else None,
        "streak": streak(series),
        "models": models,
    }


def tips(summary: dict) -> list:
    """Plain rule-based hints. At most three."""
    out = []
    n, rate, models = summary["requests"], summary["success_rate"], summary["models"]
    if n == 0:
        return ["No activity yet. Try `/chat` to get started."]
    if n >= 5 and rate is not None and rate < 80:
        out.append(
            "More than 1 in 5 requests failed. Check your key and model name with `/setup` and `/model`."
        )
    if n >= 10 and len(models) == 1:
        out.append("Curious how another model answers? Try `/compare`.")
    avg = models[0]["avg_ms"] if models else None
    if avg and avg > 15000:
        out.append(
            f"Replies from {summary['top_model']} take about {round(avg / 1000)} seconds on average. A smaller model may feel faster."
        )
    if summary["streak"] >= 3:
        out.append(f"{summary['streak']} days in a row. Nice streak!")
    return out[:3]


async def owner_summary(days: int = 7, now=None) -> dict:
    """Health and growth numbers for the bot owner. Counts only, no user list, no text."""
    now = _now(now)
    start = now - days * DAY
    win = (start, now)
    tot = await db.fetchone(
        "SELECT COUNT(*) AS n, COALESCE(SUM(status='success'),0) AS ok, COUNT(DISTINCT user_id) AS users "
        "FROM usage WHERE created_at>=? AND created_at<=?",
        win,
    )
    by_provider = await db.fetchall(
        "SELECT provider, COUNT(*) AS n, COALESCE(SUM(status!='success'),0) AS failed "
        "FROM usage WHERE created_at>=? AND created_at<=? GROUP BY provider ORDER BY failed DESC",
        win,
    )
    lat = [
        r["latency_ms"]
        for r in await db.fetchall(
            "SELECT latency_ms FROM usage WHERE status='success' AND latency_ms IS NOT NULL "
            "AND created_at>=? AND created_at<=? ORDER BY latency_ms LIMIT 5000",
            win,
        )
    ]
    ev = {}
    for name in ("setup_started", "setup_completed"):
        r = await db.fetchone(
            "SELECT COUNT(DISTINCT user_id) AS c FROM events WHERE name=? AND created_at>=? AND created_at<=?",
            (name,) + win,
        )
        ev[name] = r["c"]
    chatted = await db.fetchone(
        "SELECT COUNT(DISTINCT user_id) AS c FROM usage WHERE status='success' AND created_at>=? AND created_at<=?",
        win,
    )
    returned = await db.fetchone(
        "SELECT COUNT(*) AS c FROM (SELECT user_id FROM usage WHERE status='success' AND created_at>=? AND created_at<=? "
        "GROUP BY user_id HAVING COUNT(DISTINCT strftime('%Y-%m-%d', created_at, 'unixepoch')) >= 2)",
        win,
    )
    n = tot["n"]
    return {
        "requests": n,
        "failed": n - tot["ok"],
        "error_rate": round(100 * (n - tot["ok"]) / n, 1) if n else None,
        "active_users": tot["users"],
        "p50_ms": percentile(lat, 0.5),
        "p95_ms": percentile(lat, 0.95),
        "by_provider": [dict(r) for r in by_provider],
        "funnel": {
            "setup_started": ev["setup_started"],
            "setup_completed": ev["setup_completed"],
            "chatted": chatted["c"],
            "returned": returned["c"],
        },
    }


def memory_mb():
    """This process's memory in MB, or None if it cannot be read."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    try:
        import resource

        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        return None
