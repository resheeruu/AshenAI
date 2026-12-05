"""Splits long text into Discord-sized pieces without breaking code blocks.

If a piece ends inside a ``` code block, the block is closed there and reopened (with the same
language tag) at the start of the next piece, so formatting survives. Prefers to cut at line ends.
"""


def split_message(text: str, limit: int = 1850) -> list[str]:
    eff = max(limit - 30, 100)  # room for the closing/reopening fence lines
    chunks: list[str] = []
    buf = ""
    fence = None  # the opening fence line (like "```python") while inside a code block

    def close_chunk():
        nonlocal buf
        out = buf
        if fence:
            if not out.endswith("\n"):
                out += "\n"
            out += "```"
        if out.strip():
            chunks.append(out)
        buf = (fence + "\n") if fence else ""

    for line in text.splitlines(keepends=True):
        pieces = [line[i:i + eff] for i in range(0, len(line), eff)] if len(line) > eff else [line]
        for piece in pieces:
            if len(buf) + len(piece) > eff and buf.strip():
                close_chunk()
            buf += piece
        stripped = line.strip()
        if stripped.startswith("```"):
            fence = None if fence else stripped
    if buf.strip():
        chunks.append(buf)
    return chunks or [""]
