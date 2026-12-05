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
