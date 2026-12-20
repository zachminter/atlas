"""Home values, vacancy and Springfield Avenue for the Irvington & Maplewood
story (thesis steps 2 and 7).

Home value = median value of owner-occupied homes as a share of the US median
(so inflation drops out, as with income on the same page).
  1960  printed-report tract tables (value of property, 10 brackets); town and
        group medians interpolated from the pooled brackets. US 1960 median
        $11,900 (Census Bureau, Historical Census of Housing Tables: Home Values).
  1970  value brackets for towns, tracts and the US; medians interpolated.
  1980, 1990, 2000  published medians (2000: all owner-occupied units).
  2010, 2020  ACS 2006-10 and 2016-20 5-year medians (B25077).
  For groups of tracts from 1980 on: the average of tract medians, weighted by
  occupied housing units.
Vacancy = vacant / all housing units. 1960 printed-report tables; 1970-2020
NHGIS time series A43 (each census's own tracts and towns).

Groups
  towns            Irvington, Maplewood (towns: the census's own figures)
  Irvington along the Parkway / I-78 vs the rest (as build_story_data.py)
  Springfield Ave  tracts with >= 40% of their area within 1/4 mile of the
                   avenue, in Newark, Irvington and Maplewood, against the rest
                   of each town; plus race and income from the site's tract data
  now              households without a car (ACS 2020-24 block groups) and
                   tree canopy (Meta CHM) within 1/4 mile of the avenue

Usage:
  python build_story_housing.py <essexcountyatlas> <housing csv folder>
      <springfield_ave.geojson> <Access/output> <BorderConnectivity/output>
Writes data/story-housing.csv, data/story-springfield.csv,
data/story-springfield-ave.geojson, data/story-springfield-tracts.geojson,
images/story-home-value.svg, story-vacancy.svg, story-springfield.svg.
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.mask import mask

SITE, H, AVE, ACC, BC = (Path(a) for a in sys.argv[1:6])
D, IMG = SITE / "data", SITE / "images"
FT = 3424
QMI = 1320
YEARS = [1960, 1970, 1980, 1990, 2000, 2010, 2020]
US1960 = 11900


def csv(name):
    f = next(H.glob(f"*{name}*.csv"))
    d = pd.read_csv(f, skiprows=[1], dtype=str, encoding="latin1")
    lab = pd.read_csv(f, nrows=1, dtype=str, encoding="latin1").iloc[0]
    return d, lab


def col(lab, *names):
    for n in names:
        hit = [c for c, v in lab.items() if isinstance(v, str) and v.strip().lower() == n.lower()]
        if hit:
            return hit[0]
    raise KeyError(names)


def interp_median(counts, lows):
    counts = np.asarray(counts, float)
    n = counts.sum()
    if n <= 0:
        return np.nan
    c = np.cumsum(counts)
    k = int(np.searchsorted(c, n / 2))
    if k >= len(lows) - 1:
        return lows[-1]
    before = c[k - 1] if k else 0
    return lows[k] + (n / 2 - before) / counts[k] * (lows[k + 1] - lows[k])


B60 = [0, 5000, 7500, 10000, 12500, 15000, 17500, 20000, 25000, 35000]
B70 = [0, 5000, 7500, 10000, 12500, 15000, 17500, 20000, 25000, 35000, 50000]
num = lambda d, cs: d[cs].apply(pd.to_numeric, errors="coerce").fillna(0)
essex = lambda d: d[(d.STATEA == "34") & (d.COUNTYA == "013")]


def tid(x):
    x = str(x).split(".")[0]
    return str(int(x)) if x.isdigit() else x


# --- Tract tables -----------------------------------------------------------------
tr = {}  # year -> DataFrame(tract, value bins or median, occ, vac)
d, lab = csv("1960_tract")
d = essex(d)
vb = [c for c in d.columns if c.startswith("B7O")]
t = pd.DataFrame({"tract": [p + a if isinstance(p, str) else tid(a) for p, a in zip(d.PRETRACTA, d.TRACTA)]})  # 1960 suburban tracts carry a town prefix (BE0140)
t[vb] = num(d, vb).values
t["units"] = num(d, ["B62001"]).values[:, 0]
t["vac"] = num(d, ["B65001", "B65002"]).sum(axis=1).values
t["occ"] = t.units - t.vac
tr[1960] = t
d, lab = csv("1970_tract")
d = essex(d)
vb70 = [c for c in d.columns if c.startswith("CG7")]
t = pd.DataFrame({"tract": d.TRACTA.map(tid)})
t[vb70] = num(d, vb70).values
tr[1970] = t
for y, name, labels in [(1980, "1980_tract", ["Median value"]), (1990, "1990_tract", ["Median"]),
                        (2000, "2000_tract", ["Median value"]), (2010, "20105_tract", ["Estimates: Median value (dollars)"]),
                        (2020, "20205_tract", ["Estimates: Median value (dollars)"])]:
    d, lab = csv(name)
    d = essex(d)
    t = pd.DataFrame({"tract": d.TRACTA.map(tid), "median": pd.to_numeric(d[col(lab, *labels)], errors="coerce").values})
    tr[y] = t
# vacancy, 1970-2020 tracts (time series, nominal)
ts, _ = csv("ts_nominal_tract")
for y in YEARS[1:]:
    g = ts[ts[f"GJOIN{y}"].notna() & ts[f"GJOIN{y}"].str[3:7].eq("0013")].copy()
    g["tract"] = g[f"GJOIN{y}"].str[8:].map(tid)
    g["occ"] = pd.to_numeric(g[f"A43AA{y}"], errors="coerce")
    g["vac"] = pd.to_numeric(g[f"A43AB{y}"], errors="coerce")
    tr[y] = tr[y].merge(g[["tract", "occ", "vac"]], on="tract", how="left")

# --- Towns and the US -----------------------------------------------------------------
us = {1960: US1960}
d, lab = csv("1970_nation")
us[1970] = interp_median(num(d, vb70).iloc[0], B70)
for y, name, labels in [(1980, "1980_nation", ["Median value"]), (1990, "1990_nation", ["Median"]),
                        (2000, "2000_nation", ["Median value"]), (2010, "20105_nation", ["Estimates: Median value (dollars)"]),
                        (2020, "20205_nation", ["Estimates: Median value (dollars)"])]:
    d, lab = csv(name)
    us[y] = float(d[col(lab, *labels)].iloc[0])
print("US median value:", {k: round(v) for k, v in us.items()})

# --- Geometry: tracts by year, towns, groups ----------------------------------------------
muni = gpd.read_file(D / "essex-municipalities.geojson").to_crs(FT)
TOWNS = ["Newark", "Irvington", "Maplewood"]
town_geom = {t: muni.loc[muni.BASENAME == t].union_all() for t in TOWNS}
roads = gpd.read_file(D / "essex-roads-opened.geojson").to_crs(FT)
hw = roads[(roads.kind == "highway") &
           roads.road.isin(["Garden State Parkway", "Interstate 78"])].union_all().buffer(QMI)
ave = gpd.read_file(AVE).to_crs(FT)
ave_buf = ave.union_all().buffer(QMI)


def tracts(y):
    g = gpd.read_file(D / f"essex-tracts-{y}.geojson").to_crs(FT)
    g["geometry"] = g.geometry.make_valid().buffer(0)
    inc = gpd.read_file(D / f"essex-income-{y}.geojson")
    g = g.merge(pd.DataFrame(inc[["tract", "ratio"]]), on="tract", how="left")
    g = g.merge(tr[y], on="tract", how="left")
    pts = g.representative_point()
    g["town"] = None
    for name, geom in town_geom.items():
        g.loc[pts.within(geom), "town"] = name
    g["hw_share"] = g.geometry.intersection(hw).area / g.area
    g["ave_share"] = g.geometry.intersection(ave_buf).area / g.area
    return g


def group_stats(g, y):
    r = {"pop": g.total.sum(), "pct_white": 100 * g.white.sum() / g.total.sum() if g.total.sum() else np.nan,
         "n_tracts": len(g)}
    ok = g[g.ratio > 0]
    r["income_ratio"] = (ok.ratio * ok.total).sum() / ok.total.sum() if len(ok) else np.nan
    if y == 1960:
        v = interp_median(g[vb].sum(), B60)
    elif y == 1970:
        v = interp_median(g[vb70].sum(), B70)
    else:
        ok = g[(g["median"] > 0) & (g.occ > 0)]
        v = np.average(ok["median"], weights=ok.occ) if len(ok) else np.nan
    r["home_value"] = v / us[y]
    r["vacancy"] = 100 * g.vac.sum() / (g.occ.sum() + g.vac.sum()) if (g.occ.sum() + g.vac.sum()) else np.nan
    return r


# town figures from the census's own town tables (1970-2020); 1960 from tracts
cty = {}
for y, name, labels in [(1970, "1970_cty_sub", None), (1980, "1980_cty_sub", ["Median value"]),
                        (1990, "1990_cty_sub", ["Median"]), (2000, "2000_cty_sub", ["Median value"]),
                        (2010, "20105_cty_sub", ["Estimates: Median value (dollars)"]),
                        (2020, "20205_cty_sub", ["Estimates: Median value (dollars)"])]:
    d, lab = csv(name)
    d = d[(d.STATEA == "34") & (d.COUNTYA == "013")]
    namecol = "CTY_SUB" if "CTY_SUB" in d else ("COUSUB" if "COUSUB" in d else "NAME_E")
    for _, r in d.iterrows():
        nm = str(r.get(namecol, r.get("AREANAME", "")))
        for t in TOWNS:
            if nm.lower().startswith(t.lower()):
                v = interp_median(num(d.loc[[_]], vb70).iloc[0], B70) if y == 1970 else float(r[col(lab, *labels)])
                cty[(t, y)] = v / us[y]
tsc, _ = csv("ts_nominal_cty_sub")
tsc = tsc[tsc.NHGISCODE.str[3:7].eq("0013")]
cvac = {}
for _, r in tsc.iterrows():
    nm = str(r.get("NAME", r.get("CTY_SUB", "")))
    for t in TOWNS:
        if nm.lower().startswith(t.lower()):
            for y in YEARS[1:]:
                o, v = pd.to_numeric(r.get(f"A43AA{y}"), errors="coerce"), pd.to_numeric(r.get(f"A43AB{y}"), errors="coerce")
                if pd.notna(o) and pd.notna(v) and o + v > 0:
                    cvac[(t, y)] = 100 * v / (o + v)

rows, sf = [], []
corr_geo = []
for y in YEARS:
    g = tracts(y)
    for t in ["Irvington", "Maplewood"]:
        s = group_stats(g[g.town == t], y)
        if (t, y) in cty:
            s["home_value"] = cty[(t, y)]
        if (t, y) in cvac:
            s["vacancy"] = cvac[(t, y)]
        rows.append(dict(year=y, group=t, **s))
    irv = g[g.town == "Irvington"]
    for grp, sel in [("Irvington, along the highways", irv.hw_share >= 0.6),
                     ("Irvington, rest of town", irv.hw_share < 0.6)]:
        rows.append(dict(year=y, group=grp, **group_stats(irv[sel], y)))
    for t in TOWNS:
        tt = g[g.town == t]
        on = tt.ave_share >= 0.4
        for grp, sel in [("along Springfield Ave", on), ("rest of town", ~on)]:
            sf.append(dict(year=y, town=t, group=grp, **group_stats(tt[sel], y)))
        if y == 2020:
            corr_geo.append(tt[on].assign(segment=t)[["tract", "segment", "geometry"]])
HS = pd.DataFrame(rows)
SF = pd.DataFrame(sf)

# --- Springfield Ave now: car-free households and canopy ---------------------------------
bg = gpd.read_file(ACC / "access_bg.gpkg").to_crs(FT)
now = []
with rasterio.open(BC / "canopy_essex.tif") as src:
    for t in TOWNS:
        tg = town_geom[t]
        corr = ave_buf.intersection(tg)
        b = bg[bg.town == t]
        on = b.geometry.intersection(ave_buf).area / b.area >= 0.4
        r = {"town": t, "nocar_along": b[on].hh_nocar.sum() / b[on].hh.sum(),
             "nocar_town": b.hh_nocar.sum() / b.hh.sum(), "hh_along": b[on].hh.sum()}
        for nm, geom in [("canopy_along", corr), ("canopy_town", tg)]:
            gg = gpd.GeoSeries([geom], crs=FT).to_crs(src.crs).iloc[0]
            a, _ = mask(src, [gg], crop=True, filled=False)
            v = a[0].compressed().astype(float)
            v = v[(v >= 0) & (v <= 1)] if v.max() <= 1.0 else v[(v >= 0) & (v <= 100)] / 100
            r[nm] = float(v.mean()) if len(v) else np.nan
        now.append(r)
NOW = pd.DataFrame(now)

pd.set_option("display.width", 220)
HS.round(3).to_csv(D / "story-housing.csv", index=False)
SF.round(3).to_csv(D / "story-springfield.csv", index=False)
NOW.round(3).to_csv(D / "story-springfield-now.csv", index=False)
print(HS[["year", "group", "home_value", "vacancy", "n_tracts"]].round(2).to_string(index=False))
print(SF[["year", "town", "group", "n_tracts", "pct_white", "income_ratio", "home_value", "vacancy"]].round(2).to_string(index=False))
print(NOW.round(3).to_string(index=False))

# --- Map layers ------------------------------------------------------------------------------
ave.to_crs(4326).assign(geometry=lambda d: d.geometry.simplify(0.00002))[["town", "miles", "geometry"]].to_file(
    D / "story-springfield-ave.geojson", driver="GeoJSON")
cg = pd.concat(corr_geo)
cg = gpd.GeoDataFrame(cg, geometry="geometry", crs=FT).dissolve("segment").reset_index()
cg.to_crs(4326).assign(geometry=lambda d: d.geometry.simplify(0.00003))[["segment", "geometry"]].to_file(
    D / "story-springfield-tracts.geojson", driver="GeoJSON")

# --- Charts (same style as build_story_data.py) --------------------------------------------------
FONT = 'font-family="Carlito, Calibri, sans-serif"'
COL = {"Irvington": "#c2410c", "Maplewood": "#1d4ed8",
       "Irvington, along the highways": "#c2410c", "Irvington, rest of town": "#fdba74",
       "Newark": "#00b894", }
EVENTS = {1955: "Parkway", 1967: "1967", 1977: "I-78 done"}


def chart(path, data, groups, field, ymax, yfmt, title, ref=None, ref_label=None, note=None, cols=None, names=None, nticks=5):
    cols = cols or COL
    W, H_, L, R, T, Bm = 560, 316, 46, 170, 34, 50
    x0, x1 = 1950, 2020
    sx = lambda y: L + (y - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: T + (1 - v / ymax) * (H_ - T - Bm)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H_}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H_}" fill="#fff"/>',
         f'<text x="{L}" y="18" font-size="14" font-weight="700" fill="#222">{title}</text>']
    for v in np.linspace(0, ymax, nticks):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#e5e5e5"/>')
        s.append(f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#666">{yfmt(v)}</text>')
    for y in range(1960, 2021, 20):
        s.append(f'<text x="{sx(y):.1f}" y="{H_ - Bm + 16}" text-anchor="middle" fill="#666">{y}</text>')
    for y, labx in EVENTS.items():
        s.append(f'<line x1="{sx(y):.1f}" x2="{sx(y):.1f}" y1="{T}" y2="{H_ - Bm}" stroke="#999" stroke-dasharray="3 3"/>')
        s.append(f'<text x="{sx(y) + 3:.1f}" y="{T + 10}" fill="#777" font-size="11">{labx}</text>')
    if ref is not None:
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(ref):.1f}" y2="{sy(ref):.1f}" stroke="#444"/>')
        s.append(f'<text x="{L + 4}" y="{sy(ref) - 5:.1f}" fill="#444" font-size="11">{ref_label}</text>')
    ends = []
    for key, sel in groups:
        d = data[sel & data[field].notna()].sort_values("year")
        if d.empty:
            continue
        pts = " ".join(f"{sx(y):.1f},{sy(v):.1f}" for y, v in zip(d.year, d[field]))
        dash = ' stroke-dasharray="6 4"' if "rest" in key else ""
        s.append(f'<polyline points="{pts}" fill="none" stroke="{cols[key]}" stroke-width="2.5"{dash}/>')
        for y, v in zip(d.year, d[field]):
            s.append(f'<circle cx="{sx(y):.1f}" cy="{sy(v):.1f}" r="3" fill="{cols[key]}"/>')
        ends.append([sy(d[field].iloc[-1]) + 4, sx(d.year.iloc[-1]) + 8, key])
    ends.sort()
    for k in range(1, len(ends)):
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 15)
    for y, x, key in ends:
        s.append(f'<line x1="{x:.1f}" x2="{x + 10:.1f}" y1="{y - 4:.1f}" y2="{y - 4:.1f}" stroke="{cols[key]}" stroke-width="3"/>')
        s.append(f'<text x="{x + 14:.1f}" y="{y:.1f}" fill="#222">{(names or {}).get(key, key)}</text>')
    if note:
        s.append(f'<text x="{L}" y="{H_ - 8}" fill="#777" font-size="11">{note}</text>')
    s.append("</svg>")
    (IMG / path).write_text("\n".join(s), encoding="utf-8")


two = [(t, HS.group == t) for t in ["Irvington", "Maplewood"]]
chart("story-home-value.svg", HS, two, "home_value", 3.0, nticks=7, yfmt=lambda v: f"{v:.1f}×",
      title="Median home value ÷ US median", ref=1, ref_label="US median",
      note="Owner-occupied homes. Census 1960–2000, ACS 2006–10 and 2016–20.")
chart("story-vacancy.svg", HS, [(t, HS.group == t) for t in ["Maplewood"]] + [(g, HS.group == g) for g in ["Irvington, along the highways", "Irvington, rest of town"]],
      "vacancy", 16, lambda v: f"{v:.0f}%", "Share of homes standing vacant",
      names={"Irvington, along the highways": "Irvington, along highways", "Irvington, rest of town": "Irvington, rest of town"},
      note="Vacant ÷ all housing units. Census 1960–2020.")
SC = {"Newark": "#00b894", "Irvington": "#c2410c", "Maplewood": "#1d4ed8"}
on = SF[SF.group == "along Springfield Ave"]
chart("story-springfield.svg", on, [(t, on.town == t) for t in TOWNS], "income_ratio", 2.0,
      lambda v: f"{v:.1f}×", "Along Springfield Ave: median income ÷ US median", ref=1, ref_label="US median",
      cols=SC, note="Tracts within ¼ mile of the avenue, by town.")
print("wrote story-housing.csv, story-springfield*.csv/geojson, story-home-value.svg, story-vacancy.svg, story-springfield.svg")
