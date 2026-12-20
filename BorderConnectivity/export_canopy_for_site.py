"""Export the canopy results (canopy_borders.py, canopy_years.py) for the
site's "Tree canopy" page.

Usage: python export_canopy_for_site.py <analysis output dir> <essexcountyatlas folder>
Writes
  data/essex-canopy-borders.geojson   one line per border between Essex towns
  images/canopy-essex.png             canopy share on a ~11 m grid (Meta 1 m map),
                                      green, transparent where there are no trees;
                                      its corner coordinates are printed for the YAML
  images/canopy-profiles.svg          canopy by distance from four core borders
  images/canopy-towns.svg             canopy by town, 1985-2025 (USFS NLCD TCC)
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

# --- Border lines --------------------------------------------------------------
b = gpd.read_file(out / "canopy_borders.gpkg")
yrs = pd.read_csv(out / "canopy_border_years.csv")
pct = lambda v: "n/a" if pd.isna(v) else f"{v * 100:.0f}%"
rows = []
for r in b.itertuples():
    y = yrs[yrs.bid == r.bid].set_index("year")
    hi_a = r.canopy_a >= r.canopy_b
    rich, poor = (r.town_a, r.town_b) if hi_a else (r.town_b, r.town_a)
    trend = ""
    if 1985 in y.index and 2025 in y.index:
        trend = (f"30 m yearly map, 0-200 m each side: {r.town_a} {y.a[1985]:.0f}% → {y.a[2025]:.0f}%, "
                 f"{r.town_b} {y.b[1985]:.0f}% → {y.b[2025]:.0f}% (1985 → 2025)")
    rows.append(dict(
        title=f"{r.town_a} | {r.town_b}",
        gap=round(float(r.gap_pts), 1),
        display=f"Tree canopy within 200 m: {r.town_a} {pct(r.canopy_a)}, {r.town_b} {pct(r.canopy_b)}",
        yards=(f"Outside parks: {r.town_a} {pct(r.yards_a)}, {r.town_b} {pct(r.yards_b)}"
               if pd.notna(r.yards_a) and pd.notna(r.yards_b) else "Outside parks: almost all parkland"),
        line=f"Right at the line (0-50 m): {r.town_a} {pct(r.line_a)}, {r.town_b} {pct(r.line_b)}",
        trend=trend, geometry=r.geometry))
g = gpd.GeoDataFrame(rows, crs=b.crs).to_crs(4326)
g["geometry"] = g.geometry.simplify(0.00003)
g.to_file(site / "data" / "essex-canopy-borders.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)

# --- Canopy overlay image --------------------------------------------------------
with rasterio.open(out / "canopy_essex.tif") as r:
    a = r.read(1).astype(float) / 100
    bnd = r.bounds
t = Transformer.from_crs(3857, 4326, always_xy=True)
corners = [t.transform(bnd.left, bnd.top), t.transform(bnd.right, bnd.top),
           t.transform(bnd.right, bnd.bottom), t.transform(bnd.left, bnd.bottom)]
# one green, 16 levels of opacity (a palette PNG keeps the file ~1.3 MB)
lev = (np.clip(a, 0, 1) * 15).round().astype(np.uint8)
img = Image.fromarray(lev, "P")
img.putpalette([26, 110, 52] * 16)
img.save(site / "images" / "canopy-essex.png", optimize=True,
         transparency=bytes(int(k * 200 / 15) for k in range(16)))
print("overlay corners [lon, lat] (top-left, top-right, bottom-right, bottom-left):")
print([[round(x, 6), round(y, 6)] for x, y in corners])

# --- Profiles chart ----------------------------------------------------------------
P = pd.read_csv(out / "canopy_profile.csv")
CORE = [("Irvington", "Maplewood"), ("East Orange", "South Orange"),
        ("Glen Ridge", "Bloomfield"), ("Millburn", "Maplewood")]
W, Hh, L, T, PW, PH, GX, GY = 560, 420, 40, 40, 235, 140, 60, 56
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {Hh}" {FONT} font-size="11">',
     f'<rect width="{W}" height="{Hh}" fill="#fff"/>',
     f'<text x="{L - 30}" y="18" font-size="14" font-weight="700" fill="#222">Tree canopy by distance from the border</text>',
     f'<text x="{L - 30}" y="33" fill="#666">Share of land under trees in each 25 m band, each side (Meta 1 m map)</text>']
for k, (ta, tb) in enumerate(CORE):
    ox_, oy_ = L + (k % 2) * (PW + GX), T + 18 + (k // 2) * (PH + GY)
    q = P[((P.town_a == ta) & (P.town_b == tb)) | ((P.town_a == tb) & (P.town_b == ta))]
    sx = lambda d: ox_ + PW / 2 + d / 400 * PW / 2
    sy = lambda v: oy_ + PH - v * PH
    s.append(f'<text x="{ox_}" y="{oy_ - 6}" font-weight="700" fill="#222">{ta} | {tb}</text>')
    for v in (0, 0.25, 0.5, 0.75, 1):
        s.append(f'<line x1="{ox_}" x2="{ox_ + PW}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#eee"/>')
        s.append(f'<text x="{ox_ - 4}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#888">{int(v * 100)}%</text>')
    s.append(f'<line x1="{sx(0)}" x2="{sx(0)}" y1="{oy_}" y2="{oy_ + PH}" stroke="#111" stroke-width="1.5"/>')
    for town, sign, col in ((ta, -1, "#c2410c"), (tb, 1, "#1d6b34")):
        d = q[q.town == town].sort_values("band")
        pts = " ".join(f"{sx(sign * (bd + 12.5)):.1f},{sy(c):.1f}" for bd, c in zip(d.band, d.canopy))
        s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2.2"/>')
        anchor = "start" if sign < 0 else "end"
        x = ox_ + 3 if sign < 0 else ox_ + PW - 3
        s.append(f'<text x="{x}" y="{oy_ + 12}" text-anchor="{anchor}" fill="{col}" font-weight="700">{town}</text>')
    for dd in (-400, -200, 0, 200, 400):
        s.append(f'<text x="{sx(dd):.1f}" y="{oy_ + PH + 13}" text-anchor="middle" fill="#888">{abs(dd)} m</text>')
s.append("</svg>")
(site / "images" / "canopy-profiles.svg").write_text("\n".join(s), encoding="utf-8")

# --- Towns over time chart -----------------------------------------------------------
Tn = pd.read_csv(out / "canopy_town_years.csv")
SHOW = {"Millburn": "#1d6b34", "Maplewood": "#4d9a5c", "Glen Ridge": "#7fb88a",
        "East Orange": "#e08a3c", "Irvington": "#c2410c", "Newark": "#7c2d12"}
W, Hh, L, R, T, B = 560, 300, 44, 110, 34, 30
sx = lambda y: L + (y - 1985) / 40 * (W - L - R)
sy = lambda v: T + (1 - v / 60) * (Hh - T - B)
s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {Hh}" {FONT} font-size="11">',
     f'<rect width="{W}" height="{Hh}" fill="#fff"/>',
     f'<text x="{L}" y="18" font-size="14" font-weight="700" fill="#222">Tree canopy by town, 1985-2025</text>']
for v in (0, 15, 30, 45, 60):
    s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#eee"/>')
    s.append(f'<text x="{L - 4}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#888">{v}%</text>')
for y in (1985, 1995, 2005, 2015, 2025):
    s.append(f'<text x="{sx(y):.1f}" y="{Hh - 10}" text-anchor="middle" fill="#888">{y}</text>')
ends = []
for town, col in SHOW.items():
    d = Tn[Tn.town == town].sort_values("year")
    pts = " ".join(f"{sx(y):.1f},{sy(v):.1f}" for y, v in zip(d.year, d.canopy))
    s.append(f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="2.2"/>')
    ends.append([sy(d.canopy.iloc[-1]) + 4, town, col])
ends.sort()
for k in range(1, len(ends)):
    ends[k][0] = max(ends[k][0], ends[k - 1][0] + 13)
for y, town, col in ends:
    s.append(f'<text x="{sx(2025) + 6:.1f}" y="{y:.1f}" fill="{col}" font-weight="700">{town}</text>')
s.append(f'<text x="{L}" y="{Hh}" dy="-0" fill="#888" font-size="10"></text></svg>')
(site / "images" / "canopy-towns.svg").write_text("\n".join(s), encoding="utf-8")
print("written")
