"""Export the "Whole towns" and "Inside the towns" views of the Tree canopy page
(after canopy_borders.py, canopy_years.py, canopy_gradient.py).

Usage: python export_canopy_views.py <analysis output dir> <essexcountyatlas folder>
Writes
  data/essex-canopy-towns.geojson     towns with canopy, canopy outside parks, income
  data/essex-canopy-borders.geojson   adds town-wide values, town_gap and the
                                      wealthier side (rich_town) to each border
  images/canopy-cells.png             canopy outside parks on a 200 m grid
                                      (corners printed for the YAML)
  images/canopy-pairs.svg             neighbouring towns: whole town vs at the border
  images/canopy-gradient-rich.svg     canopy by distance from a wealthier neighbour
  images/canopy-gradient-highway.svg  canopy by distance from a highway
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from PIL import Image
from pyproj import Transformer

out, site = Path(sys.argv[1]), Path(sys.argv[2])
FONT = 'font-family="Calibri, Carlito, sans-serif"'
RAMP = [(0, "#edf8e9"), (10, "#c7e9c0"), (20, "#a1d99b"), (30, "#74c476"),
        (40, "#41ab5d"), (50, "#238b45"), (60, "#005a32")]

T = pd.read_csv(out / "canopy_towns_full.csv")
tw = dict(zip(T.town, T.canopy))
inc = dict(zip(T.town, T.income))

# --- Towns ------------------------------------------------------------------------
m = gpd.read_file(site / "data" / "essex-municipalities.geojson")
m["town"] = m.BASENAME.replace({"Orange": "City of Orange"})
m = m.merge(T, on="town", how="left")
m["pct"] = (m.canopy * 100).round(0)
m["label"] = m.pct.astype("Int64").astype(str) + "%"
m["display"] = ("Tree canopy: " + m.label + " of the town; " +
                (m.canopy_outside_parks * 100).round(0).astype("Int64").astype(str) + "% outside parks")
m["detail"] = "Median household income $" + m.income.map(lambda v: f"{v:,.0f}" if pd.notna(v) else "n/a")
m["detail"] = np.where(m.income >= 250000, "Median household income $250,000 or more", m.detail)
m[["town", "pct", "label", "display", "detail", "geometry"]].to_file(
    site / "data" / "essex-canopy-towns.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)

# --- Borders: add town-wide numbers --------------------------------------------------
b = gpd.read_file(site / "data" / "essex-canopy-borders.geojson")
ab = b.title.str.split(" \\| ", expand=True)
b["town_gap"] = [round(abs(tw[x] - tw[y]) * 100, 1) for x, y in zip(ab[0], ab[1])]
b["whole"] = [f"Whole towns: {x} {tw[x] * 100:.0f}%, {y} {tw[y] * 100:.0f}%" for x, y in zip(ab[0], ab[1])]


def richer(x, y):
    if pd.isna(inc.get(x)) or pd.isna(inc.get(y)):
        return ""
    return x if inc[x] >= 1.25 * inc[y] else y if inc[y] >= 1.25 * inc[x] else ""


b["rich_town"] = [richer(x, y) for x, y in zip(ab[0], ab[1])]
b.to_file(site / "data" / "essex-canopy-borders.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)

# --- 200 m cells image ------------------------------------------------------------------
with rasterio.open(out / "canopy_cells_200m.tif") as r:
    a = r.read(1)
    bnd = r.bounds
rgba = np.zeros(a.shape + (4,), dtype=np.uint8)
for lo, col in RAMP:
    sel = (a >= lo) & (a != 255)
    rgba[sel, :3] = [int(col[i:i + 2], 16) for i in (1, 3, 5)]
    rgba[sel, 3] = 235
Image.fromarray(rgba, "RGBA").save(site / "images" / "canopy-cells.png", optimize=True)
t = Transformer.from_crs(3857, 4326, always_xy=True)
print("cells corners:", [[round(v, 6) for v in t.transform(x, y)] for x, y in
                         [(bnd.left, bnd.top), (bnd.right, bnd.top), (bnd.right, bnd.bottom), (bnd.left, bnd.bottom)]])

# --- Pairs chart (dumbbells) ---------------------------------------------------------------
C = pd.read_csv(out / "canopy_borders.csv")
PAIRS = [("Irvington", "Maplewood"), ("East Orange", "South Orange"), ("East Orange", "Glen Ridge"),
         ("Bloomfield", "Glen Ridge"), ("Newark", "South Orange"), ("City of Orange", "South Orange"),
         ("Belleville", "Nutley"), ("Millburn", "Maplewood")]
W, L, R, top, rowh = 560, 170, 20, 56, 34
H = top + rowh * len(PAIRS) + 30
sx = lambda v: L + v / 0.8 * (W - L - R)
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT} font-size="11">',
     f'<rect width="{W}" height="{H}" fill="#fff"/>',
     f'<text x="10" y="18" font-size="14" font-weight="700" fill="#222">Neighbouring towns: whole town vs at the border</text>',
     f'<text x="10" y="34" fill="#555"><tspan fill="#1d6b34" font-weight="700">●</tspan> whole town   '
     f'<tspan fill="#9a3412" font-weight="700">◆</tspan> within 200 m of the shared border</text>']
for v in (0, 0.2, 0.4, 0.6, 0.8):
    s.append(f'<line x1="{sx(v):.1f}" x2="{sx(v):.1f}" y1="{top - 8}" y2="{H - 26}" stroke="#eee"/>')
    s.append(f'<text x="{sx(v):.1f}" y="{H - 12}" text-anchor="middle" fill="#888">{int(v * 100)}%</text>')
for k, (x, y) in enumerate(PAIRS):
    r = C[((C.town_a == x) & (C.town_b == y)) | ((C.town_a == y) & (C.town_b == x))].iloc[0]
    bx = {r.town_a: r.canopy_a, r.town_b: r.canopy_b}
    for j, town in enumerate((x, y)):
        yy = top + k * rowh + j * 13
        name = town.replace("City of ", "")
        s.append(f'<text x="{L - 8}" y="{yy + 4}" text-anchor="end" fill="#333">{name}</text>')
        s.append(f'<line x1="{sx(min(tw[town], bx[town])):.1f}" x2="{sx(max(tw[town], bx[town])):.1f}" '
                 f'y1="{yy}" y2="{yy}" stroke="#bbb" stroke-width="2"/>')
        s.append(f'<circle cx="{sx(tw[town]):.1f}" cy="{yy}" r="4.5" fill="#1d6b34"/>')
        bxx = sx(bx[town])
        s.append(f'<path d="M{bxx:.1f},{yy - 5} l5,5 l-5,5 l-5,-5 z" fill="#9a3412"/>')
    s.append(f'<line x1="10" x2="{W - R}" y1="{top + k * rowh + 22}" y2="{top + k * rowh + 22}" stroke="#f3f3f3"/>')
s.append("</svg>")
(site / "images" / "canopy-pairs.svg").write_text("\n".join(s), encoding="utf-8")


# --- Gradient charts ------------------------------------------------------------------------
def gradient_chart(csv, towns, title, sub, name, ymax=0.5):
    G = pd.read_csv(out / csv)
    bands = list(dict.fromkeys(G.band))
    order = sorted(bands, key=lambda s_: float(s_.split("-")[0].split("+")[0]))
    W, H, L, R, T_, B = 560, 290, 44, 120, 50, 40
    sx = lambda i: L + i / (len(order) - 1) * (W - L - R)
    sy = lambda v: T_ + (1 - v / ymax) * (H - T_ - B)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT} font-size="11">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="10" y="18" font-size="14" font-weight="700" fill="#222">{title}</text>',
         f'<text x="10" y="34" fill="#666">{sub}</text>']
    for v in np.arange(0, ymax + 0.01, 0.1):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#eee"/>')
        s.append(f'<text x="{L - 4}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#888">{v * 100:.0f}%</text>')
    for i, bnd in enumerate(order):
        s.append(f'<text x="{sx(i):.1f}" y="{H - 22}" text-anchor="middle" fill="#888">{bnd}</text>')
    s.append(f'<text x="{(L + W - R) / 2:.0f}" y="{H - 6}" text-anchor="middle" fill="#666">distance →</text>')
    ends = []
    for town, col in towns.items():
        d = G[G.town == town].set_index("band").reindex(order)
        pts = [(sx(i), sy(v)) for i, v in enumerate(d.canopy) if pd.notna(v)]
        if not pts:
            continue
        s.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) +
                 f'" fill="none" stroke="{col}" stroke-width="2.2"/>')
        for x, y in pts:
            s.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{col}"/>')
        ends.append([pts[-1][1] + 4, pts[-1][0] + 7, town.replace("City of ", ""), col])
    ends.sort()
    for k in range(1, len(ends)):
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 14)
    for y, x, town, col in ends:
        s.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{col}" font-weight="700">{town}</text>')
    s.append("</svg>")
    (site / "images" / name).write_text("\n".join(s), encoding="utf-8")


gradient_chart("canopy_gradient_rich.csv",
               {"Maplewood": "#1d6b34", "Bloomfield": "#4d9a5c", "East Orange": "#e08a3c",
                "City of Orange": "#b45309", "Irvington": "#c2410c", "Newark": "#7c2d12"},
               "Moving away from a wealthier neighbour",
               "Canopy outside parks, by distance from the border with a town that earns 25%+ more",
               "canopy-gradient-rich.svg")
gradient_chart("canopy_gradient_highway.csv",
               {"Millburn": "#1d6b34", "Livingston": "#4d9a5c", "East Orange": "#e08a3c",
                "City of Orange": "#b45309", "Irvington": "#c2410c", "Newark": "#7c2d12"},
               "Moving away from a highway",
               "Canopy outside parks, by distance from the nearest highway",
               "canopy-gradient-highway.svg", ymax=0.6)
print("written")
