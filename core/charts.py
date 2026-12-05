"""Tiny SVG charts for the dashboard: plain text output, no JavaScript, no libraries."""
from xml.sax.saxutils import escape

ORANGE = "#E8590C"


def _svg(width, height, label, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" '
            f'role="img" aria-label="{escape(label, {chr(34): "&quot;"})}">{body}</svg>')


def _empty(width, height):
    body = (f'<text x="{width / 2}" y="{height / 2}" text-anchor="middle" fill="#868E96" '
            f'font-size="14">No data yet</text>')
    return _svg(width, height, "Chart with no data", body)


def line_chart(values, labels=None, width=600, height=160, pad=28, color=ORANGE) -> str:
    if not values:
        return _empty(width, height)
    hi = max(values) or 1
    step = (width - 2 * pad) / max(len(values) - 1, 1)
    pts = [(pad + i * step, height - pad - (v / hi) * (height - 2 * pad)) for i, v in enumerate(values)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
    body = [f'<line x1="{pad}" y1="{height - pad}" x2="{width - pad}" y2="{height - pad}" stroke="#CED4DA"/>',
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linejoin="round"/>']
    for x, y in pts:
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}"/>')
    if labels:
        body.append(f'<text x="{pad}" y="{height - 8}" font-size="11" fill="#868E96">{escape(str(labels[0]))}</text>')
        body.append(f'<text x="{width - pad}" y="{height - 8}" font-size="11" fill="#868E96" '
                    f'text-anchor="end">{escape(str(labels[-1]))}</text>')
    return _svg(width, height, f"Line chart, {len(values)} points, highest value {hi}", "".join(body))


def bar_chart(values, labels=None, width=600, height=160, pad=28, color=ORANGE) -> str:
    if not values:
        return _empty(width, height)
    hi = max(values) or 1
    slot = (width - 2 * pad) / len(values)
    bar_w = max(slot * 0.7, 1)
    body = [f'<line x1="{pad}" y1="{height - pad}" x2="{width - pad}" y2="{height - pad}" stroke="#CED4DA"/>']
    for i, v in enumerate(values):
        h = (v / hi) * (height - 2 * pad)
        x = pad + i * slot + (slot - bar_w) / 2
        tip = escape(f"{labels[i]}: {v}" if labels else str(v))
        body.append(f'<rect x="{x:.1f}" y="{height - pad - h:.1f}" width="{bar_w:.1f}" height="{h:.1f}" '
                    f'rx="2" fill="{color}"><title>{tip}</title></rect>')
    return _svg(width, height, f"Bar chart, {len(values)} bars, highest value {hi}", "".join(body))
