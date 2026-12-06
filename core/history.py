"""Per-user, per-channel conversation memory. Every query filters by user_id."""
import time

from . import db

MAX_STORED = 200  # per user per scope; older rows are pruned to protect your 1 GB disk


async def add(user_id: int, scope: str, role: str, content: str) -> None:
    await db.execute(
        "INSERT INTO messages(user_id, scope, role, content, created_at) VALUES(?,?,?,?,?)",
        (user_id, scope, role, content, int(time.time())),
    )
    await db.execute(
        "DELETE FROM messages WHERE user_id=? AND scope=? AND id NOT IN "
        "(SELECT id FROM messages WHERE user_id=? AND scope=? ORDER BY id DESC LIMIT ?)",
        (user_id, scope, user_id, scope, MAX_STORED),
    )


async def recent(user_id: int, scope: str, limit: int) -> list[dict]:
    rows = await db.fetchall(
        "SELECT role, content FROM messages WHERE user_id=? AND scope=? ORDER BY id DESC LIMIT ?",
        (user_id, scope, limit),
    )
    out = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    while out and out[0]["role"] != "user":  # some providers require the first turn to be 'user'
        out.pop(0)
    return out


async def clear(user_id: int, scope: str) -> int:
    return await db.execute("DELETE FROM messages WHERE user_id=? AND scope=?", (user_id, scope))


async def pop_last(user_id: int, scope: str, role: str) -> None:
    await db.execute(
        "DELETE FROM messages WHERE id=(SELECT id FROM messages "
        "WHERE user_id=? AND scope=? AND role=? ORDER BY id DESC LIMIT 1)",
        (user_id, scope, role),
    )


async def export_markdown(user_id: int, scope: str, limit: int = 200) -> str:
    """A Markdown file of one conversation, for /export (guide A6)."""
    rows = await db.fetchall(
        "SELECT role, content, created_at FROM messages WHERE user_id=? AND scope=? "
        "ORDER BY id DESC LIMIT ?",
        (user_id, scope, limit),
    )
    if not rows:
        return ""
    lines = [f"# AshenAI export — {scope} — {len(rows)} messages", ""]
    for r in reversed(rows):
        who = "You" if r["role"] == "user" else "AI"
        stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(r["created_at"]))
        lines.append(f"**{who}:** ({stamp})")
        lines.append(r["content"])
        lines.append("")
    return "\n".join(lines)


async def purge_expired(now: int | None = None) -> int:
    """Delete messages older than each user's retention_days (guide F2).

    Users with retention_days 0 (forever) or no users row are kept.
    """
    now = now or int(time.time())
    return await db.execute(
        "DELETE FROM messages WHERE id IN ("
        "SELECT m.id FROM messages m JOIN users u ON u.user_id=m.user_id "
        "WHERE u.retention_days>0 AND m.created_at < ? - u.retention_days*86400)",
        (now,),
    )


async def purge_user(user_id: int, now: int | None = None) -> int:
    """Apply one user's retention setting right now (used by /retention).

    retention_days 0 means forever: nothing is deleted.
    """
    row = await db.fetchone("SELECT retention_days FROM users WHERE user_id=?", (user_id,))
    days = int(row["retention_days"]) if row and row["retention_days"] else 0
    if days <= 0:
        return 0
    now = now or int(time.time())
    return await db.execute(
        "DELETE FROM messages WHERE user_id=? AND created_at < ?",
        (user_id, now - days * 86400),
    )
