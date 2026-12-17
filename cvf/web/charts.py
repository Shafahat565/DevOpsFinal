"""Tiny inline-SVG chart helpers (no JavaScript, no CDN, works offline)."""
import math
from markupsafe import Markup, escape

NAVY, TEAL, ORANGE, RED, GREEN, GREY = "#1F3A5F", "#0F8B8D", "#E07A1F", "#C0392B", "#2E8B57", "#8A94A3"


def gauge(score, size=190):
    r, cx, cy = 70, 95, 95
    th = math.pi * max(0, min(100, score)) / 100
    x, y = cx - r * math.cos(th), cy - r * math.sin(th)
    col = GREEN if score >= 75 else ORANGE if score >= 45 else RED
    return Markup(f'<svg viewBox="0 0 190 120" width="{size}" role="img" aria-label="score {score}">'
                  f'<path d="M {cx-r} {cy} A {r} {r} 0 0 1 {cx+r} {cy}" fill="none" stroke="#E4E8EE" stroke-width="16" stroke-linecap="round"/>'
                  f'<path d="M {cx-r} {cy} A {r} {r} 0 0 1 {x:.1f} {y:.1f}" fill="none" stroke="{col}" stroke-width="16" stroke-linecap="round"/>'
                  f'<text x="{cx}" y="{cy-8}" text-anchor="middle" font-size="36" font-weight="700" fill="{NAVY}">{score}</text>'
                  f'<text x="{cx}" y="{cy+14}" text-anchor="middle" font-size="12" fill="#667">out of 100</text></svg>')


def bars(values, labels, width=430, height=170, highlight_last=True):
    if not values:
        return Markup('<div class="muted">no data yet</div>')
    n, pad, base = len(values), 28, height - 26
    bw = (width - 2 * pad) / n
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">']
    for i, (v, lab) in enumerate(zip(values, labels)):
        h = (base - 22) * v / 100
        x = pad + i * bw + bw * 0.15
        col = ORANGE if (highlight_last and i == n - 1) else TEAL
        out.append(f'<rect x="{x:.1f}" y="{base-h:.1f}" width="{bw*0.7:.1f}" height="{h:.1f}" rx="3" fill="{col}"/>'
                   f'<text x="{x+bw*0.35:.1f}" y="{base-h-5:.1f}" text-anchor="middle" font-size="11" fill="#333">{v}</text>'
                   f'<text x="{x+bw*0.35:.1f}" y="{height-8}" text-anchor="middle" font-size="10" fill="#667">{escape(lab)}</text>')
    out.append(f'<line x1="{pad-4}" y1="{base}" x2="{width-pad+4}" y2="{base}" stroke="#C9D1DB"/></svg>')
    return Markup("".join(out))


def stacked(months, data, order, colors, budget=None, width=470, height=210):
    if not months:
        return Markup('<div class="muted">no data yet</div>')
    totals = [sum(data[m].get(s, 0) for s in order) for m in months]
    vmax = max(totals + [budget or 0]) * 1.12
    pad, base = 34, height - 26
    bw = (width - 2 * pad) / len(months)
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">']
    for i, m in enumerate(months):
        x, y0 = pad + i * bw + bw * 0.18, base
        for s in order:
            v = data[m].get(s, 0)
            h = (base - 14) * v / vmax
            y0 -= h
            out.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="{bw*0.64:.1f}" height="{h:.1f}" fill="{colors[s]}"/>')
        out.append(f'<text x="{x+bw*0.32:.1f}" y="{y0-4:.1f}" text-anchor="middle" font-size="10" fill="#333">${totals[i]:,.0f}</text>'
                   f'<text x="{x+bw*0.32:.1f}" y="{height-8}" text-anchor="middle" font-size="10" fill="#667">{m[5:]}/{m[2:4]}</text>')
    if budget:
        yb = base - (base - 14) * budget / vmax
        out.append(f'<line x1="{pad-6}" y1="{yb:.1f}" x2="{width-pad+6}" y2="{yb:.1f}" stroke="{RED}" stroke-dasharray="5 4" stroke-width="1.6"/>'
                   f'<text x="{pad-4}" y="{yb-4:.1f}" font-size="10" fill="{RED}">budget ${budget:,.0f}</text>')
    out.append(f'<line x1="{pad-6}" y1="{base}" x2="{width-pad+6}" y2="{base}" stroke="#C9D1DB"/></svg>')
    return Markup("".join(out))


def line(points, spikes=(), width=760, height=190):
    """points: [(label, value)]; spikes: set of labels to mark."""
    if len(points) < 2:
        return Markup('<div class="muted">no data yet</div>')
    pad, base = 40, height - 28
    vmax = max(v for _, v in points) * 1.15
    n = len(points)
    xy = [(pad + i * (width - 2 * pad) / (n - 1), base - (base - 12) * v / vmax) for i, (_, v) in enumerate(points)]
    out = [f'<svg viewBox="0 0 {width} {height}" width="100%" role="img">',
           f'<line x1="{pad}" y1="{base}" x2="{width-pad}" y2="{base}" stroke="#C9D1DB"/>',
           f'<polyline fill="none" stroke="{NAVY}" stroke-width="2" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in xy)}"/>']
    for (lab, v), (x, y) in zip(points, xy):
        if lab in spikes:
            out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{RED}"/><text x="{x:.1f}" y="{y-9:.1f}" text-anchor="middle" font-size="11" fill="{RED}" font-weight="700">spike ${v:,.0f}</text>')
    step = max(1, n // 6)
    for i in range(0, n, step):
        out.append(f'<text x="{xy[i][0]:.1f}" y="{height-8}" text-anchor="middle" font-size="10" fill="#667">{escape(points[i][0][5:])}</text>')
    out.append(f'<text x="4" y="{base-(base-12)*points[0][1]/vmax-4:.1f}" font-size="10" fill="#667">${points[0][1]:,.0f}</text></svg>')
    return Markup("".join(out))
