"""Export fiscal_over_time.py results for essex-fiscal.html.

Usage: python export_fiscal_years_for_site.py <essexcountyatlas>
Writes data/essex-fiscal-years.geojson, images/fiscal-income-gap.svg,
images/fiscal-value-gap.svg, images/fiscal-crosses-stays.svg.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

OUT = Path(__file__).parent / "output"
site = Path(sys.argv[1])
FONT = 'font-family="Carlito, Calibri, sans-serif"'
INK, MUTED, GRID = "#222222", "#666666", "#e5e5e5"
# four core borders (thesis answer 13), validated categorical slots 1, 2, 3, 7
CORE = {"East Orange | Glen Ridge": "#257de0", "Irvington | Maplewood": "#f47230",
        "Newark | South Orange": "#00b894", "Maplewood | Millburn": "#6a4ce2"}
QCOL = {"translucent": "#6a4ce2", "open, similar": "#00b894",
        "closed, unequal": "#f47230", "closed, similar": "#9e9e9e"}
short = lambda s: s.replace("City of Orange", "Orange")

B = gpd.read_file(OUT / "fiscal_years_borders.gpkg")
S = pd.read_csv(OUT / "fiscal_years_borders.csv")
S["border"] = S.border.map(short)
E = S.pivot(index="bid", columns="year", values="ev_gap")
I = S.pivot(index="bid", columns="year", values="income_gap")

# --- Map data ------------------------------------------------------------------------
g = B.to_crs(4326).copy()
g["geometry"] = g.geometry.simplify(0.00005)
feats = []
x = lambda v: f"{v:.1f}×"
for _, r in g.iterrows():
    p = {"title": short(f"{r.poorer} | {r.richer}"), "richer": short(r.richer), "quadrant": r.quadrant}
    for y in E.columns:
        v = E.at[r.bid, y]
        p[f"ev_{y}"] = None if pd.isna(v) else round(float(v), 2)
    for y in range(1950, 2030, 10):
        v = I.at[r.bid, y] if y in I.columns else np.nan
        p[f"inc_{y}"] = None if pd.isna(v) else round(float(v), 2)
    p["value_line"] = (f"Property value per resident, {short(r.richer)} ÷ other side: "
                       f"{x(r.ev_2004)} in 2004, {x(r.ev_peak)} at its peak ({int(r.ev_max_year)}), {x(r.ev_2026)} in 2026")
    inc = [(y, p[f"inc_{y}"]) for y in range(1950, 2030, 10) if p[f"inc_{y}"] is not None]
    p["income_line"] = ("Median income, same ratio: " + ", ".join(f"{y} {v:.1f}×" for y, v in inc)) if inc else ""
    cr = []
    if pd.notna(r.walk_open):
        cr.append(f"walking {r.walk_open:.0%}")
    if pd.notna(r.commute_share):
        cr.append(f"short commutes {r.commute_share:.0%}")
    p["crosses_line"] = "Crosses (share of the no-border level): " + ", ".join(cr) if cr else ""
    p["stays_line"] = (f"Stays (higher-value ÷ lower-value side): property {x(r.ev_pc_ratio)}, local school money "
                       f"{x(r.school_local_ratio)}, income {x(r.income_ratio)}, canopy "
                       f"{r.canopy_richer:.0%} vs {r.canopy_poorer:.0%}")
    p["aid_line"] = (f"State share of school revenue: {short(r.poorer)} {r.state_aid_poorer:.0%}, "
                     f"{short(r.richer)} {r.state_aid_richer:.0%}" + (" (same district)" if r.same_district else ""))
    p["crosses"] = None if pd.isna(r.crosses) else round(float(r.crosses), 3)
    p["stays"] = None if pd.isna(r.stays) else round(float(r.stays), 3)
    gj = json.loads(gpd.GeoSeries([r.geometry]).to_json())["features"][0]["geometry"]

    def rnd(c):
        return [rnd(v) for v in c] if isinstance(c[0], list) else [round(c[0], 5), round(c[1], 5)]
    gj["coordinates"] = rnd(gj["coordinates"])
    feats.append({"type": "Feature", "properties": p, "geometry": gj})
(site / "data/essex-fiscal-years.geojson").write_text(
    json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":"), ensure_ascii=False),
    encoding="utf8")


# --- Line charts ------------------------------------------------------------------------
def lines(path, field, x0, x1, ticks, ymax, title, sub, note):
    W, H, L, R, T, Bm = 310, 232, 30, 104, 46, 34
    sx = lambda y: L + (y - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: T + (1 - (v - 1) / (ymax - 1)) * (H - T - Bm)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT} font-size="11">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="0" y="14" font-size="13" font-weight="700" fill="{INK}">{title}</text>',
         f'<text x="0" y="29" fill="{MUTED}">{sub}</text>']
    for v in range(1, int(ymax) + 1):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
        s.append(f'<text x="{L - 5}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="{MUTED}">{v}×</text>')
    for y in ticks:
        s.append(f'<text x="{sx(y):.1f}" y="{H - Bm + 15}" text-anchor="middle" fill="{MUTED}">{y}</text>')
    ends = []
    for name, col in CORE.items():
        d = S[(S.border == name) & S[field].notna() & S.year.between(x0, x1)].sort_values("year")
        pts = " ".join(f"{sx(y):.1f},{sy(v):.1f}" for y, v in zip(d.year, d[field]))
        s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2" '
                 f'stroke-linejoin="round" stroke-linecap="round"/>')
        if field == "income_gap":
            for y, v in zip(d.year, d[field]):
                s.append(f'<circle cx="{sx(y):.1f}" cy="{sy(v):.1f}" r="3" fill="{col}" stroke="#fff" stroke-width="1"/>')
        ends.append([sy(d[field].iloc[-1]), sx(d.year.iloc[-1]), name, col, d[field].iloc[-1]])
    ends.sort()
    for k in range(1, len(ends)):
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 24)
    for y, xx, name, col, v in ends:
        a, b = name.split(" | ")
        s.append(f'<line x1="{xx + 3:.1f}" x2="{xx + 11:.1f}" y1="{y - 3:.1f}" y2="{y - 3:.1f}" stroke="{col}" stroke-width="3"/>')
        s.append(f'<text x="{xx + 14:.1f}" y="{y:.1f}" fill="{INK}">{a} |</text>')
        s.append(f'<text x="{xx + 14:.1f}" y="{y + 11:.1f}" fill="{INK}">{b} <tspan fill="{MUTED}">{v:.1f}×</tspan></text>')
    s.append(f'<text x="0" y="{H - 4}" fill="{MUTED}" font-size="10">{note}</text>')
    s.append("</svg>")
    (site / "images" / path).write_text("\n".join(s), encoding="utf8")


lines("fiscal-income-gap.svg", "income_gap", 1950, 2020, [1950, 1970, 1990, 2010], 4.5,
      "Income gap across the border, 1950–2020",
      "Median income, higher-value side ÷ lower-value side",
      "No 1950 figure for Maplewood. Census decades.")
lines("fiscal-value-gap.svg", "ev_gap", 2004, 2026, [2004, 2010, 2016, 2022], 6,
      "Property value gap, 2004–2026",
      "Taxable property value per resident, higher ÷ lower side",
      "NJ Tables of Equalized Valuations; Census population.")

# --- Crosses vs stays ------------------------------------------------------------------
L_ = pd.read_csv(OUT / "border_ledger.csv").dropna(subset=["crosses", "stays"])
W, H, Lm, R, T, Bm = 320, 310, 34, 10, 56, 36
x0, x1, y0, y1 = 0.4, 1.3, 1.0, 4.5
sx = lambda v: Lm + (v - x0) / (x1 - x0) * (W - Lm - R)
sy = lambda v: T + (1 - np.log(v / y0) / np.log(y1 / y0)) * (H - T - Bm)
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT} font-size="11">',
     f'<rect width="{W}" height="{H}" fill="#fff"/>',
     f'<text x="0" y="14" font-size="13" font-weight="700" fill="{INK}">What crosses, what stays</text>',
     f'<text x="0" y="29" fill="{MUTED}">Each dot is one border between two Essex towns.</text>',
     f'<text x="0" y="42" fill="{MUTED}">Up: what stays apart (typical gap, higher-value ÷ lower-value side).</text>']
for v in [1, 1.5, 2, 3, 4]:
    s.append(f'<line x1="{Lm}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="{GRID}"/>')
    s.append(f'<text x="{Lm - 5}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="{MUTED}">{v:g}×</text>')
for v in [0.4, 0.6, 0.8, 1.0, 1.2]:
    s.append(f'<text x="{sx(v):.1f}" y="{H - Bm + 14}" text-anchor="middle" fill="{MUTED}">{v:.0%}</text>')
s.append(f'<line x1="{sx(0.9):.1f}" x2="{sx(0.9):.1f}" y1="{T}" y2="{H - Bm}" stroke="#999" stroke-dasharray="3 3"/>')
s.append(f'<line x1="{Lm}" x2="{W - R}" y1="{sy(1.5):.1f}" y2="{sy(1.5):.1f}" stroke="#999" stroke-dasharray="3 3"/>')
s.append(f'<text x="{W - R}" y="{H - 6}" text-anchor="end" fill="{INK}">Right: how freely people cross (no border = 100%) →</text>')
for x, y, t, a in [(sx(1.29), sy(4.35), "TRANSLUCENT", "end"), (sx(0.41), sy(4.35), "WALLED AND UNEQUAL", "start"),
                   (sx(1.29), sy(1.04), "OPEN, SIMILAR", "end"), (sx(0.41), sy(1.04), "CLOSED, SIMILAR", "start")]:
    s.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{a}" font-size="10" font-weight="700" fill="{MUTED}">{t}</text>')
for _, r in L_.sort_values("stays").iterrows():
    s.append(f'<circle cx="{sx(min(r.crosses, 1.29)):.1f}" cy="{sy(r.stays):.1f}" r="4.5" fill="{QCOL[r.quadrant]}" '
             f'stroke="#fff" stroke-width="2"/>')
LAB = {("East Orange", "South Orange"): (-7, 4, "end"), ("Irvington", "Maplewood"): (7, 4, "start"),
       ("East Orange", "Glen Ridge"): (-7, 4, "end"), ("Newark", "South Orange"): (-7, 13, "end")}
for (a, b), (dx, dy, an) in LAB.items():
    r = L_[(L_.poorer == a) & (L_.richer == b)].iloc[0]
    s.append(f'<text x="{sx(r.crosses) + dx:.1f}" y="{sy(r.stays) + dy:.1f}" text-anchor="{an}" fill="{INK}" '
             f'font-size="10">{short(a)} | {b}</text>')
s.append("</svg>")
(site / "images/fiscal-crosses-stays.svg").write_text("\n".join(s), encoding="utf8")

print(len(feats), "borders")
for n in CORE:
    d = S[S.border == n]
    print(n, d.dropna(subset=["income_gap"])[["year", "income_gap"]].round(2).values.tolist())
    print("  ev", d.dropna(subset=["ev_gap"])[["year", "ev_gap"]].iloc[[0, -1]].round(2).values.tolist(),
          "peak", d.loc[d.ev_gap.idxmax(), ["year", "ev_gap"]].round(2).tolist())
