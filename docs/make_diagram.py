"""Generates docs/problem-solution.svg from the demo data.

Run:  python docs/make_diagram.py
Then: export a PNG with a headless browser (see README section "Diagram").
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from html import escape
from pathlib import Path

from llm_spend.clock import FixedClock
from llm_spend.providers import DemoCostProvider
from llm_spend.services import CostCollector, DashboardService

W, H = 1600, 900
BG = "#0d1117"
CARD = "#161b22"
BORDER = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
RED = "#f85149"
GREEN = "#3fb950"
CYAN = "#39c5cf"
OPENAI = "#3fb950"
ANTHROPIC = "#f0883e"
YELLOW = "#d29922"
FONT = "Segoe UI, Inter, Helvetica, Arial, sans-serif"
MONO = "Cascadia Mono, Consolas, Menlo, monospace"

OUT = Path(__file__).with_name("problem-solution.svg")


# -- tiny SVG helpers ---------------------------------------------------------


def text(x, y, s, size=16, fill=TEXT, weight=400, anchor="start", family=FONT, extra=""):
    return (
        f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" fill="{fill}" '
        f'font-weight="{weight}" text-anchor="{anchor}" {extra}>{escape(s)}</text>'
    )


def rect(x, y, w, h, fill=CARD, stroke=BORDER, rx=14, extra=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" {extra}/>'


def line_path(values, x, y, w, h, vmax):
    step = w / (len(values) - 1)
    pts = [(x + i * step, y + h - v / vmax * h) for i, v in enumerate(values)]
    return pts, "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)


def bars(values, x, y, w, h, vmax, color):
    bw = w / len(values)
    out = []
    for i, v in enumerate(values):
        bh = v / vmax * h
        out.append(
            f'<rect x="{x + i * bw + 1:.1f}" y="{y + h - bh:.1f}" width="{bw - 2:.1f}" height="{bh:.1f}" '
            f'rx="1.5" fill="{color}" opacity="0.85"/>'
        )
    return "".join(out)


def arrow(x1, y1, x2, y2, color=MUTED, width=2.5):
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}" '
        f'marker-end="url(#arrow-{color[1:]})"/>'
    )


# -- data -------------------------------------------------------------------------


def load():
    clock = FixedClock(date(2026, 12, 10))
    d = DashboardService(CostCollector([DemoCostProvider()]), clock).build(30, budget=3000)
    per_provider: dict[str, dict[date, float]] = defaultdict(lambda: defaultdict(float))
    for r in d.records:
        per_provider[r.provider][r.day] += float(r.usd)
    days = list(d.summary.by_day)
    return d, days, {p: [v[day] for day in days] for p, v in per_provider.items()}


# -- drawing ---------------------------------------------------------------------


def problem_panel(d, days, per_provider):
    x0, y0, pw = 40, 130, 720
    out = [text(x0, y0, "THE PROBLEM", 15, RED, 700, extra='letter-spacing="2"')]
    out.append(text(x0, y0 + 34, "LLM bills grow quietly, and nobody can say why.", 24, TEXT, 600))

    # two separate consoles
    cy, cw, ch = y0 + 64, 345, 170
    for i, (name, color, key) in enumerate(
        (("OpenAI console", OPENAI, "openai"), ("Anthropic console", ANTHROPIC, "anthropic"))
    ):
        cx = x0 + i * (cw + 30)
        vals = per_provider[key]
        out.append(rect(cx, cy, cw, ch))
        out.append(f'<circle cx="{cx + 22}" cy="{cy + 26}" r="6" fill="{color}"/>')
        out.append(text(cx + 36, cy + 31, name, 16, TEXT, 600))
        out.append(bars(vals, cx + 20, cy + 52, cw - 40, 80, max(vals), color))
        out.append(text(cx + 20, cy + 156, "only its own numbers", 14, MUTED))
    # "separate" divider between them
    mid = x0 + cw + 15
    out.append(
        f'<line x1="{mid}" y1="{cy + 20}" x2="{mid}" y2="{cy + ch - 20}" stroke="{RED}" stroke-width="2" stroke-dasharray="5 5"/>'
    )

    # combined bill with mystery spike
    by = cy + ch + 28
    bh = 300
    out.append(rect(x0, by, pw, bh))
    out.append(text(x0 + 24, by + 36, "Total daily bill", 17, TEXT, 600))
    out.append(text(x0 + pw - 24, by + 36, "last 30 days", 14, MUTED, anchor="end"))
    totals = [float(v) for v in d.summary.by_day.values()]
    gx, gy, gw, gh = x0 + 30, by + 120, pw - 60, 140
    pts, path = line_path(totals, gx, gy, gw, gh, max(totals))
    out.append(f'<path d="{path}" fill="none" stroke="{MUTED}" stroke-width="3" stroke-linejoin="round"/>')
    spike_i = days.index(d.spikes[0].day)
    sx, sy = pts[spike_i]
    out.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="9" fill="{RED}"/>')
    # question bubble
    qx, qy = gx, by + 52  # above the line, left of the spike
    out.append(rect(qx, qy, 250, 92, fill="#2d1214", stroke=RED, rx=12))
    out.append(text(qx + 16, qy + 30, "Bill doubled on Dec 1.", 16, TEXT, 600))
    out.append(text(qx + 16, qy + 55, "Which model? Which team?", 15, "#ffb3ad"))
    out.append(text(qx + 16, qy + 77, "Which API key?", 15, "#ffb3ad"))
    out.append(
        f'<line x1="{qx + 250}" y1="{qy + 46}" x2="{sx - 10:.1f}" y2="{sy - 4:.1f}" stroke="{RED}" stroke-width="2"/>'
    )
    out.append(text(gx, gy + gh + 30, days[0].strftime("%d %b"), 13, MUTED))
    out.append(text(gx + gw, gy + gh + 30, days[-1].strftime("%d %b"), 13, MUTED, anchor="end"))

    # pains
    py = by + bh + 40
    for i, pain in enumerate(
        ("Two consoles, no combined view", "No answer to “what changed?”", "Over budget? You find out on the invoice")
    ):
        out.append(text(x0 + 4, py + i * 30, "✗", 18, RED, 700))
        out.append(text(x0 + 32, py + i * 30, pain, 17, TEXT))
    return "".join(out)


def solution_panel(d, days):
    x0, y0, pw = 840, 130, 720
    out = [text(x0, y0, "THE SOLUTION", 15, GREEN, 700, extra='letter-spacing="2"')]
    out.append(text(x0, y0 + 34, "llm-spend: one dashboard that explains the bill.", 24, TEXT, 600))

    # data flow
    fy = y0 + 64
    out.append(rect(x0, fy, 200, 48, rx=10))
    out.append(f'<circle cx="{x0 + 20}" cy="{fy + 24}" r="6" fill="{OPENAI}"/>')
    out.append(text(x0 + 34, fy + 30, "OpenAI Costs API", 15, TEXT, 500))
    out.append(rect(x0, fy + 62, 200, 48, rx=10))
    out.append(f'<circle cx="{x0 + 20}" cy="{fy + 86}" r="6" fill="{ANTHROPIC}"/>')
    out.append(text(x0 + 34, fy + 92, "Anthropic Cost API", 15, TEXT, 500))
    out.append(arrow(x0 + 205, fy + 24, x0 + 268, fy + 50))
    out.append(arrow(x0 + 205, fy + 86, x0 + 268, fy + 62))
    lx = x0 + 275
    out.append(rect(lx, fy + 6, 445, 98, fill="#0f2a2e", stroke=CYAN, rx=12))
    out.append(text(lx + 20, fy + 40, "llm-spend", 20, CYAN, 700, family=MONO))
    out.append(text(lx + 20, fy + 70, "one model of cost  ·  by day, model, project, key", 14, TEXT))
    out.append(text(lx + 20, fy + 92, "spike detection  ·  forecast  ·  plain-language insights", 14, MUTED))

    # dashboard mock
    dy = fy + 130
    dh = 520
    out.append(rect(x0, dy, pw, dh, fill="#010409", stroke=BORDER))
    out.append(f'<circle cx="{x0 + 20}" cy="{dy + 18}" r="5" fill="{RED}"/>')
    out.append(f'<circle cx="{x0 + 38}" cy="{dy + 18}" r="5" fill="{YELLOW}"/>')
    out.append(f'<circle cx="{x0 + 56}" cy="{dy + 18}" r="5" fill="{GREEN}"/>')
    out.append(text(x0 + 76, dy + 23, "$ llm-spend report --budget 3000", 13, MUTED, family=MONO))

    # KPIs
    ky, kw = dy + 44, 160
    kpis = (
        ("Total · 30 days", f"${d.summary.total:,.0f}", TEXT),
        ("Week over week", f"{d.trend.week_over_week_pct:+.0f}%", GREEN),
        ("Projected Dec", f"${d.forecast.projected:,.0f}", RED),
        ("Budget", f"${d.budget:,.0f}", MUTED),
    )
    for i, (label, value, color) in enumerate(kpis):
        kx = x0 + 20 + i * (kw + 13)
        out.append(rect(kx, ky, kw, 70, fill=CARD, rx=10))
        out.append(text(kx + 14, ky + 24, label, 13, MUTED))
        out.append(text(kx + 14, ky + 56, value, 24, color, 700))

    # sparkline with the answer
    sy0 = ky + 150  # bars start here; the callout sits in the gap above them
    totals = [float(v) for v in d.summary.by_day.values()]
    gx, gw, gh = x0 + 24, pw - 48, 90
    out.append(bars(totals, gx, sy0, gw, gh, max(totals), CYAN))
    spike_i = days.index(d.spikes[0].day)
    bw = gw / len(totals)
    sbh = totals[spike_i] / max(totals) * gh
    sx = gx + spike_i * bw
    out.append(
        f'<rect x="{sx + 1:.1f}" y="{sy0 + gh - sbh:.1f}" width="{bw - 2:.1f}" height="{sbh:.1f}" rx="1.5" fill="{RED}"/>'
    )
    ax = sx - 360
    cy = ky + 84
    out.append(rect(ax, cy, 330, 52, fill="#2d1214", stroke=RED, rx=10))
    out.append(text(ax + 14, cy + 21, "Dec 1: 2.2× a normal day", 14, TEXT, 600))
    out.append(text(ax + 14, cy + 42, "claude-opus-5-5 via key backfill-job", 14, "#ffb3ad", family=MONO))
    out.append(
        f'<line x1="{ax + 330}" y1="{cy + 26}" x2="{sx + bw / 2:.1f}" y2="{sy0 + gh - sbh - 4:.1f}" stroke="{RED}" stroke-width="2"/>'
    )

    # by project
    py = sy0 + gh + 32
    out.append(text(x0 + 24, py, "Who spends it", 15, TEXT, 600))
    colors = {"openai": OPENAI, "anthropic": ANTHROPIC}
    top = d.summary.by_project[:4]
    vmax = float(top[0].usd)
    for i, pc in enumerate(top):
        yy = py + 12 + i * 28
        name = d.directory.project_name(pc.project_id)
        out.append(text(x0 + 24, yy + 15, name, 14, TEXT))
        bwid = float(pc.usd) / vmax * 330
        out.append(
            f'<rect x="{x0 + 200}" y="{yy + 3}" width="{bwid:.1f}" height="16" rx="3" fill="{colors[pc.provider]}"/>'
        )
        out.append(text(x0 + 210 + bwid, yy + 16, f"${pc.usd:,.0f}  ·  {d.summary.share(pc.usd):.0%}", 13, MUTED))

    # insights
    iy = py + 140
    insights = (
        (RED, "✗", "Over budget: on track for $3,016, above $3,000"),
        (YELLOW, "!", "Spike on Tue 01 Dec, mostly claude-opus-5-5 via key backfill-job"),
        (CYAN, "•", "Cache reads are only 10% of spend: prompt caching may be underused"),
    )
    for i, (color, icon, msg) in enumerate(insights):
        out.append(text(x0 + 24, iy + i * 24, icon, 15, color, 700, family=MONO))
        out.append(text(x0 + 46, iy + i * 24, msg, 14, TEXT))
    return "".join(out)


def build() -> str:
    d, days, per_provider = load()
    markers = "".join(
        f'<marker id="arrow-{c[1:]}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
        f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>'
        for c in (MUTED, CYAN)
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
        f"<defs>{markers}</defs>",
        f'<rect width="{W}" height="{H}" fill="{BG}"/>',
        text(40, 70, "Where did our LLM money go?", 34, TEXT, 700),
        text(W - 40, 70, "llm-spend · open source", 18, MUTED, anchor="end", family=MONO),
        f'<line x1="40" y1="96" x2="{W - 40}" y2="96" stroke="{BORDER}"/>',
        problem_panel(d, days, per_provider),
        # the bridge between panels
        f'<circle cx="800" cy="500" r="26" fill="{BG}" stroke="{CYAN}" stroke-width="2.5"/>',
        f'<path d="M790,488 L806,500 L790,512" fill="none" stroke="{CYAN}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>',
        solution_panel(d, days),
        text(40, H - 24, "Data: llm-spend demo (sample data).", 13, MUTED),
        text(W - 40, H - 24, "pip install llm-spend   ·   llm-spend demo", 15, CYAN, 600, anchor="end", family=MONO),
        "</svg>",
    ]
    return "\n".join(parts)


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT}")
