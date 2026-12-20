"""Data and charts for the Irvington-Maplewood history story (step 2).

Run from anywhere:
    python build_story_data.py <essexcountyatlas folder>

Reads the site's own data (census tracts 1940-2020, tract income as a share
of the US median, town tables for 1940/1950, HOLC grades, dated highways) and
writes into the site folder:

  data/story-majority.geojson   2020 tracts with the census year each first
                                counted fewer than half its people as white
                                (first_year), and pct_white for every decade
                                (w1940, w1960 ... w2020). Earlier decades are
                                moved onto 2020 tracts by area overlap.
  data/story-series.csv         the numbers behind the charts
  images/story-*.svg            the charts shown in the story's chapters

Census race here is white / non-white, the only split published for every
decade from 1940. In Irvington and Maplewood the non-white population was
almost entirely Black in these years; the text says "non-white" where it uses
these figures.
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

SITE = Path(sys.argv[1])
D = SITE / "data"
FT = 3424  # NJ State Plane, feet
YEARS = [1940, 1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020]
TRACT_YEARS = [1960, 1970, 1980, 1990, 2000, 2010, 2020]
TOWNS = ["Irvington", "Maplewood"]
NEAR_FT = 1320       # 1/4 mile from the Parkway or I-78
NEAR_SHARE = 0.6     # a tract counts as "along the highway" if this much of it is within NEAR_FT

muni = gpd.read_file(D / "essex-municipalities.geojson").to_crs(FT)
town_geom = {t: muni.loc[muni.BASENAME == t].union_all() for t in TOWNS}
race_csv = pd.read_csv(D / "essex-towns-race-1940-1950.csv")
inc_csv = pd.read_csv(D / "essex-towns-income-1950.csv")


def tracts(year):
    t = gpd.read_file(D / f"essex-tracts-{year}.geojson").to_crs(FT)
    inc = gpd.read_file(D / f"essex-income-{year}.geojson")
    if "tract" in inc and inc.tract.notna().any():
        t = t.merge(pd.DataFrame(inc[["tract", "ratio"]]), on="tract", how="left")
    return t


def town_of(t):
    pts = t.representative_point()
    out = pd.Series(None, index=t.index, dtype=object)
    for name, g in town_geom.items():
        out[pts.within(g)] = name
    return out


# ---- 1. Town series: % white and income as a share of the US median ----------
rows = []
for y in YEARS:
    for town in TOWNS:
        r = dict(year=y, group=town, pct_white=np.nan, income_ratio=np.nan, pop=np.nan)
        if y in (1940, 1950):
            c = race_csv[(race_csv.municipality == town) & (race_csv.year == y)]
            if len(c) and pd.notna(c.total_population.iloc[0]):
                r.update(pop=c.total_population.iloc[0], pct_white=100 * c.white.iloc[0] / c.total_population.iloc[0])
            if y == 1950:
                c = inc_csv[inc_csv.iloc[:, 0] == town]
                if len(c) and pd.notna(c.iloc[0, 3]):
                    r["income_ratio"] = float(c.iloc[0, 3])
        else:
            t = tracts(y)
            t = t[town_of(t) == town]
            r.update(pop=t.total.sum(), pct_white=100 * t.white.sum() / t.total.sum())
            ok = t[t.ratio > 0]
            r["income_ratio"] = (ok.ratio * ok.total).sum() / ok.total.sum()
        rows.append(r)

# ---- 2. Irvington: tracts along the Parkway / I-78 vs the rest ----------------
roads = gpd.read_file(D / "essex-roads-opened.geojson").to_crs(FT)
hw = roads[(roads.kind == "highway") &
           roads.road.isin(["Garden State Parkway", "Interstate 78"])].union_all().buffer(NEAR_FT)
for y in TRACT_YEARS:
    t = tracts(y)
    t = t[town_of(t) == "Irvington"]
    share = t.geometry.intersection(hw).area / t.geometry.area
    for grp, sel in [("Irvington, along the highways", share >= NEAR_SHARE),
                     ("Irvington, rest of town", share < NEAR_SHARE)]:
        g = t[sel]
        ok = g[g.ratio > 0]
        rows.append(dict(year=y, group=grp, pop=g.total.sum(), n_tracts=len(g),
                         pct_white=100 * g.white.sum() / g.total.sum(),
                         income_ratio=(ok.ratio * ok.total).sum() / ok.total.sum()))

S = pd.DataFrame(rows)
S.round(3).to_csv(D / "story-series.csv", index=False)
print(S.round(2).to_string())

# ---- 3. When each place first became majority non-white ----------------------
base = gpd.read_file(D / "essex-tracts-2020.geojson").to_crs(FT)[["tract", "geometry"]]
base["area"] = base.area
out = base.copy()
first = pd.Series(np.nan, index=base.index)
for y in [1940] + TRACT_YEARS:
    t = gpd.read_file(D / f"essex-tracts-{y}.geojson").to_crs(FT)
    t = t[t.total > 0]
    t["src_area"] = t.area
    ov = gpd.overlay(base[["tract", "geometry"]].rename(columns={"tract": "b"}),
                     t[["total", "white", "src_area", "geometry"]], how="intersection")
    w = ov.area / ov.src_area
    agg = pd.DataFrame({"b": ov.b, "tot": ov.total * w, "wh": ov.white * w}).groupby("b").sum()
    pw = (100 * agg.wh / agg.tot).where(agg.tot > 0)
    col = base.tract.map(pw)
    out[f"w{y}"] = col.round(1)
    newly = first.isna() & (col < 50)
    first[newly] = y
out["first_year"] = first.astype("Int64")
out["town"] = town_of(out)
out["label"] = np.where(out.first_year.isna(), "Still majority white in 2020",
                        "Majority non-white from " + out.first_year.astype(str))
out = out.drop(columns="area").to_crs(4326)
out["geometry"] = out.geometry.simplify(0.00005)
out.to_file(D / "story-majority.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)
print(out.groupby("first_year", dropna=False).size())

# ---- 4. Charts (SVG) -----------------------------------------------------------
IMG = SITE / "images"
IMG.mkdir(exist_ok=True)
FONT = 'font-family="Calibri, Carlito, sans-serif"'
COL = {"Irvington": "#c2410c", "Maplewood": "#1d4ed8",
       "Irvington, along the highways": "#c2410c", "Irvington, rest of town": "#f59e0b"}
EVENTS = {1955: "Parkway", 1977: "I-78 done"}


def chart(path, groups, field, ymax, yfmt, title, ref=None, ref_label=None, note=None,
          dashed=()):
    W, H, L, R, T, B = 560, 316, 46, 150, 34, 50
    x0, x1 = 1940, 2020
    sx = lambda y: L + (y - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: T + (1 - v / ymax) * (H - T - B)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H}" fill="#fff"/>',
         f'<text x="{L}" y="18" font-size="14" font-weight="700" fill="#222">{title}</text>']
    for v in np.linspace(0, ymax, 5):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#e5e5e5"/>')
        s.append(f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#666">{yfmt(v)}</text>')
    for y in range(1940, 2021, 20):
        s.append(f'<text x="{sx(y):.1f}" y="{H - B + 16}" text-anchor="middle" fill="#666">{y}</text>')
    for y, lab in EVENTS.items():
        s.append(f'<line x1="{sx(y):.1f}" x2="{sx(y):.1f}" y1="{T}" y2="{H - B}" stroke="#999" stroke-dasharray="3 3"/>')
        s.append(f'<text x="{sx(y) + 3:.1f}" y="{T + 10}" fill="#777" font-size="11">{lab}</text>')
    if ref is not None:
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(ref):.1f}" y2="{sy(ref):.1f}" stroke="#444" stroke-width="1"/>')
        s.append(f'<text x="{L + 4}" y="{sy(ref) - 5:.1f}" fill="#444" font-size="11">{ref_label}</text>')
    ends = []
    for g in groups:
        d = S[(S.group == g) & S[field].notna()].sort_values("year")
        if d.empty:
            continue
        pts = " ".join(f"{sx(y):.1f},{sy(v):.1f}" for y, v in zip(d.year, d[field]))
        dash = ' stroke-dasharray="6 4"' if g in dashed else ""
        s.append(f'<polyline points="{pts}" fill="none" stroke="{COL[g]}" stroke-width="2.5"{dash}/>')
        for y, v in zip(d.year, d[field]):
            s.append(f'<circle cx="{sx(y):.1f}" cy="{sy(v):.1f}" r="3" fill="{COL[g]}"/>')
        ends.append([sy(d[field].iloc[-1]) + 4, sx(d.year.iloc[-1]) + 7, g])
    ends.sort()
    for k in range(1, len(ends)):  # keep end labels at least 15 px apart
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 15)
    for y, x, g in ends:
        name = g.replace("Irvington, ", "")
        s.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="{COL[g]}" font-weight="700">{name}</text>')
    if note:
        s.append(f'<text x="{L}" y="{H - 8}" fill="#777" font-size="11">{note}</text>')
    s.append("</svg>")
    (IMG / path).write_text("\n".join(s), encoding="utf-8")


pct = lambda v: f"{v:.0f}%"
chart("story-white.svg", TOWNS, "pct_white", 100, pct,
      "Share of residents counted as white", ref=50, ref_label="half",
      note="Maplewood 1950 not published. Census race: white / non-white.")
chart("story-income.svg", TOWNS, "income_ratio", 2.4, lambda v: f"{v:.1f}×",
      "Median income ÷ US median", ref=1, ref_label="US median",
      note="1950: Irvington only. 1960+: tract medians, population-weighted.")
nearf = ["Irvington, along the highways", "Irvington, rest of town"]
chart("story-irv-white.svg", nearf, "pct_white", 100, pct,
      "Irvington: share white, by distance to the highways", ref=50, ref_label="half",
      note=f"Along = at least {int(NEAR_SHARE * 100)}% of the tract within ¼ mile of the Parkway or I-78.")
chart("story-irv-income.svg", nearf, "income_ratio", 1.6, lambda v: f"{v:.1f}×",
      "Irvington: median income ÷ US median", ref=1, ref_label="US median",
      note=f"Along = at least {int(NEAR_SHARE * 100)}% of the tract within ¼ mile of the Parkway or I-78.")
print("charts written")
