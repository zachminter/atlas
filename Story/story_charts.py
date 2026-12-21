"""The five charts in Parts 1-3 of the story, drawn dark to match the site.

Reads the town tables the data builder already wrote (data/parts-towns.csv,
data/essex-towns-population-1930-2020.csv), so it needs no raw census files.
Run chart_font.py afterwards to embed the site font.

Usage: python story_charts.py <essexcountyatlas>
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SITE = Path(sys.argv[1])
D, IMG = SITE / "data", SITE / "images"
FOCUS = ["Newark", "Irvington", "East Orange", "Orange", "Maplewood", "South Orange"]
COL = dict(zip(FOCUS, ["#3d8fe8", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#2fa84f"]))

# Dark chart tokens (match css/site.css).
BG, GRID, AXIS, INK, MUTED = "#262a22", "#3a3f34", "#5d6255", "#eceee6", "#b4b8ab"
FONT = 'font-family="Raleway, sans-serif"'
HALO = f'paint-order="stroke" stroke="{BG}" stroke-width="4" stroke-linejoin="round"'


def pack(items, lo, hi, gap=15):
    """Spread label y-positions at least `gap` apart and keep them inside [lo, hi]."""
    items.sort(key=lambda d: d[0])
    for k in range(1, len(items)):
        items[k][0] = max(items[k][0], items[k - 1][0] + gap)
    if items and items[-1][0] > hi:
        items[-1][0] = hi
        for k in range(len(items) - 2, -1, -1):
            items[k][0] = min(items[k][0], items[k + 1][0] - gap)
    if items and items[0][0] < lo:
        items[0][0] = lo
        for k in range(1, len(items)):
            items[k][0] = max(items[k][0], items[k - 1][0] + gap)
    return items


def chart(path, series, ymax, yfmt, title, x0, x1, xticks, events=None, ref=None, ref_label=None,
          note=None, nticks=5, cols=None):
    cols = cols or COL
    W, H_, L, R, Tp, Bm = 600, 360, 52, 118, 64, 52
    sx = lambda y: L + (y - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: Tp + (1 - v / ymax) * (H_ - Tp - Bm)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H_}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H_}" rx="6" fill="{BG}"/>',
         f'<text x="{L}" y="24" font-size="15" font-weight="700" fill="{INK}">{title}</text>']
    for v in np.linspace(0, ymax, nticks):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        s.append(f'<text x="{L - 8}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="{MUTED}">{yfmt(v)}</text>')
    s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(0):.1f}" y2="{sy(0):.1f}" stroke="{AXIS}"/>')
    for y in xticks:
        s.append(f'<text x="{sx(y):.1f}" y="{H_ - Bm + 18}" text-anchor="middle" fill="{MUTED}">{y}</text>')
    # Events sit in their own band above the plot, so they never cross a line label.
    prev = -99
    row = 0
    for y, lab in sorted((events or {}).items()):
        row = 1 - row if sx(y) - prev < 44 else 0
        prev = sx(y)
        s.append(f'<line x1="{sx(y):.1f}" x2="{sx(y):.1f}" y1="{Tp - 4}" y2="{H_ - Bm}" stroke="{AXIS}" stroke-dasharray="3 3"/>')
        s.append(f'<text x="{sx(y):.1f}" y="{Tp - 8 - 13 * row}" text-anchor="middle" fill="{MUTED}" font-size="11">{lab}</text>')
    if ref is not None:
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(ref):.1f}" y2="{sy(ref):.1f}" stroke="{MUTED}" stroke-dasharray="5 3"/>')
    ends = []
    for key, xs, vs in series:
        pts = [(x, v) for x, v in zip(xs, vs) if pd.notna(v)]
        if not pts:
            continue
        s.append(f'<polyline points="{" ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in pts)}" fill="none" '
                 f'stroke="{cols[key]}" stroke-width="2.25" stroke-linejoin="round" stroke-linecap="round"/>')
        for x, v in pts:
            s.append(f'<circle cx="{sx(x):.1f}" cy="{sy(v):.1f}" r="3.5" fill="{cols[key]}" stroke="{BG}" stroke-width="1.5"/>')
        ends.append([sy(pts[-1][1]), sy(pts[-1][1]), key])
    # Line names at the right end; the reference line is named at its left end, below the line.
    for y, y0, key in pack(ends, Tp, H_ - Bm):
        x = W - R + 8
        if abs(y - y0) > 3:
            s.append(f'<line x1="{W - R + 2}" x2="{x - 1}" y1="{y0:.1f}" y2="{y:.1f}" stroke="{cols[key]}" stroke-width="1"/>')
        s.append(f'<text x="{x + 2}" y="{y + 4:.1f}" fill="{cols[key]}" font-weight="700">{key}</text>')
    if ref is not None:
        s.append(f'<text x="{L + 6}" y="{sy(ref) + 14:.1f}" fill="{MUTED}" font-size="11" {HALO}>{ref_label}</text>')
    if note:
        s.append(f'<text x="{L}" y="{H_ - 10}" fill="{MUTED}" font-size="11">{note}</text>')
    s.append("</svg>")
    (IMG / path).write_text("\n".join(s), encoding="utf-8")
    print("wrote", path)


T = pd.read_csv(D / "parts-towns.csv")


def by_town(field):
    out = []
    for t in FOCUS:
        d = T[(T.town == t) & T[field].notna()].sort_values("year")
        out.append((t, list(d.year), list(d[field])))
    return out


pop = pd.read_csv(D / "essex-towns-population-1930-2020.csv").set_index("municipality")
yrs = [int(c) for c in pop.columns if c.isdigit()]
nw = [pop.loc["Newark", str(y)] / 1000 for y in yrs]
rest = [(pop.loc["Essex County total", str(y)] - pop.loc["Newark", str(y)]) / 1000 for y in yrs]
chart("part1-population.svg", [("Newark", yrs, nw), ("Other 21 towns", yrs, rest)], 600,
      lambda v: f"{v:.0f}k", "People in Newark and in the rest of Essex County", 1930, 2020,
      range(1930, 2021, 10), cols={"Newark": COL["Newark"], "Other 21 towns": "#f47230"},
      note="US Census, 1930–2020. Town lines as they were each year.", nticks=7)
EV = {1955: "Parkway", 1967: "1967", 1973: "I-280", 1977: "I-78"}
chart("part2-white.svg", by_town("pct_white"), 100, lambda v: f"{v:.0f}%", "Share of residents counted as white",
      1940, 2020, range(1940, 2021, 20), events=EV,
      note="Census 1940–2020. Maplewood 1950 not published (a township).")
chart("part2-income.svg", by_town("income_ratio"), 3.0, lambda v: f"{v:.1f}×", "Median income ÷ US median",
      1950, 2020, range(1950, 2021, 10), events=EV, ref=1, ref_label="US median", nticks=7,
      note="1950: town figures. 1960–2020: tract medians, population-weighted.")
chart("part3-home-value.svg", by_town("home_value"), 3.0, lambda v: f"{v:.1f}×", "Median home value ÷ US median",
      1960, 2020, range(1960, 2021, 10), ref=1, ref_label="US median", nticks=7,
      note="Owner-occupied homes. 1960 and 1970 estimated from value brackets.")
chart("part3-vacancy.svg", by_town("vacancy"), 16, lambda v: f"{v:.0f}%", "Share of homes standing vacant",
      1960, 2020, range(1960, 2021, 10), note="Vacant ÷ all housing units. Census 1960–2020.")
