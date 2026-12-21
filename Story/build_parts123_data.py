"""Data and charts for Parts 1-3 of the site story.

Part 1 (the county): when each town split off, Newark's share of the county,
percent white by decade, highways.
Parts 2-3 (the six focus towns: Newark, Irvington, East Orange, Orange,
Maplewood, South Orange): race, income, home value, vacancy, highway land,
tax base, school money, tree canopy, households without a car.

Town figures
  population       data/essex-towns-population-1930-2020.csv (census)
  percent white    1940, 1950: data/essex-towns-race-1940-1950.csv (printed
                   census volumes); 1960-2020: the site's tracts, summed by town
                   (each tract goes to the town holding its interior point)
  income           1950: data/essex-towns-income-1950.csv; 1960-2020: tract
                   median income / US median, averaged with population weights
  home value       1970-2020: the census's own town tables (NHGIS), median value
                   of owner-occupied homes / US median; 1960 from tract brackets
  vacancy          1970-2020: NHGIS time series A43 (towns); 1960 from tracts
  highway land     share of the town within 1/4 mile of a limited-access highway
  tax base etc.    data/essex-fiscal-towns.geojson, essex-fiscal-years.geojson,
                   essex-canopy-towns.geojson, essex-access-bg.geojson

Usage: python build_parts123_data.py <essexcountyatlas> <NHGIS housing csv folder>
Writes data/parts-towns.csv, data/part1-founded.geojson,
data/part1-founded-labels.geojson, data/part2-highway-band.geojson and
images/part1-population.svg, part2-white.svg, part2-income.svg,
part3-home-value.svg, part3-vacancy.svg.
"""
import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

SITE, H = Path(sys.argv[1]), Path(sys.argv[2])
D, IMG = SITE / "data", SITE / "images"
FT = 3424
QMI = 1320
FOCUS = ["Newark", "Irvington", "East Orange", "Orange", "Maplewood", "South Orange"]
# Categorical slots 1-6 of the site's chart palette, in this fixed order.
COL = dict(zip(FOCUS, ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]))
YEARS = [1960, 1970, 1980, 1990, 2000, 2010, 2020]
norm = lambda t: {"City of Orange": "Orange", "South Orange Village": "South Orange"}.get(t, t)

# --- When each town became its own municipality (Wikipedia, each town's article,
# which cite Snyder, The Story of New Jersey's Civil Boundaries 1606-1968) ----------
FOUNDED = {
    "Newark": (1666, "settled 1666; a city from 1836"),
    "Fairfield": (1798, "as Caldwell Township, from Newark and Acquackanonk townships"),
    "Orange": (1806, "from Newark Township"),
    "Bloomfield": (1812, "from Newark Township"),
    "Livingston": (1813, "from Caldwell and Springfield townships"),
    "Belleville": (1839, "from Bloomfield"),
    "Millburn": (1857, "from Springfield Township"),
    "Maplewood": (1861, "as South Orange Township, from Clinton Township and Orange; renamed Maplewood 1922"),
    "East Orange": (1863, "from Orange"),
    "West Orange": (1863, "from Orange"),
    "Montclair": (1868, "from Bloomfield"),
    "South Orange": (1869, "as a village within South Orange Township; fully separate 1904"),
    "Irvington": (1874, "as a village, from Clinton Township (itself formed from Orange in 1834)"),
    "Nutley": (1874, "as Franklin Township, from Belleville"),
    "Caldwell": (1892, "from Caldwell Township"),
    "Cedar Grove": (1892, "as Verona Township, from Caldwell Township; renamed Cedar Grove 1908"),
    "Glen Ridge": (1895, "from Bloomfield"),
    "North Caldwell": (1898, "from Caldwell Township"),
    "Essex Fells": (1902, "from Caldwell Township"),
    "West Caldwell": (1904, "from Caldwell Township"),
    "Verona": (1907, "from Verona Township"),
    "Roseland": (1908, "from Livingston"),
}

muni = gpd.read_file(D / "essex-municipalities-land.geojson")
muni["town"] = muni.BASENAME.map(norm)
f = muni[["town", "geometry"]].copy()
f["year"] = f.town.map(lambda t: FOUNDED[t][0])
f["how"] = f.town.map(lambda t: FOUNDED[t][1])
f["era"] = pd.cut(f.year, [0, 1700, 1820, 1870, 1900, 1910], labels=["1666", "1798-1813", "1839-1869", "1874-1899", "1902-1908"]).astype(str)
f.to_file(D / "part1-founded.geojson", driver="GeoJSON")
lab = f.copy()
lab["geometry"] = lab.to_crs(FT).representative_point().to_crs(4326)
lab["label"] = lab.town + "\n" + lab.year.astype(str)
lab[["town", "year", "label", "geometry"]].to_file(D / "part1-founded-labels.geojson", driver="GeoJSON")

# --- How Newark Township split, year by year (drawn on today's town lines) ------------------------
# Each municipality and the one it was formed from (same Wikipedia sources). Clinton Township
# (1834, from Orange) held today's Irvington and Maplewood; its remainder went to Newark in 1902.
# Millburn was part of Springfield Township until 1857.
PARENT = {"Fairfield": "Newark", "Orange": "Newark", "Bloomfield": "Newark", "Livingston": "Fairfield",
          "Clinton Township": "Orange", "Belleville": "Bloomfield", "Millburn": "Springfield Township",
          "Maplewood": "Clinton Township", "East Orange": "Orange", "West Orange": "Orange",
          "Montclair": "Bloomfield", "South Orange": "Maplewood", "Irvington": "Clinton Township",
          "Nutley": "Belleville", "Caldwell": "Fairfield", "Cedar Grove": "Fairfield", "Glen Ridge": "Bloomfield",
          "North Caldwell": "Fairfield", "Essex Fells": "Fairfield", "West Caldwell": "Fairfield",
          "Verona": "Cedar Grove", "Roseland": "Livingston"}
BORN = {t: FOUNDED[t][0] for t in FOUNDED} | {"Clinton Township": 1834, "Springfield Township": 0}
BORN["Newark"] = 0
FAMILY = {"Newark": "Newark", "Springfield Township": "Springfield", "Millburn": "Springfield"}
for t in ["Orange", "Clinton Township", "Maplewood", "East Orange", "West Orange", "South Orange", "Irvington"]:
    FAMILY[t] = "Orange"
for t in ["Bloomfield", "Belleville", "Montclair", "Nutley", "Glen Ridge"]:
    FAMILY[t] = "Bloomfield"
for t in ["Fairfield", "Livingston", "Caldwell", "Cedar Grove", "North Caldwell", "Essex Fells", "West Caldwell",
          "Verona", "Roseland"]:
    FAMILY[t] = "Caldwell"


def held_by(entity, y):
    """The municipality that held this place in year y."""
    while BORN[entity] > y:
        entity = PARENT[entity]
    return entity


def name_then(entity, y):
    return {"Fairfield": "Caldwell Township", "Maplewood": "South Orange Township", "Nutley": "Franklin Township",
            "Cedar Grove": "Verona Township" if y < 1908 else "Cedar Grove", "Newark": "Newark Township" if y < 1836 else "Newark",
            "Irvington": "Irvington (village)" if y < 1898 else "Irvington"}.get(entity, entity)


SNAPS = [1797, 1813, 1840, 1869, 1908]
lin = []
for y in SNAPS:
    for t, geom in zip(f.town, f.geometry):
        start = "Clinton Township" if t in ("Irvington", "Maplewood") and y < BORN[t] else t
        e = held_by(start, y)
        prev = SNAPS[SNAPS.index(y) - 1] if y != SNAPS[0] else -1
        lin.append(dict(snap=y, entity=e, family=FAMILY[e], label=name_then(e, y),
                        new=int(prev < BORN.get(e, 0) <= y), born=BORN.get(e, 0), geometry=geom))
L = gpd.GeoDataFrame(lin, crs=4326).to_crs(FT)
L = L.dissolve(["snap", "entity"], aggfunc="first").reset_index()
L["geometry"] = L.geometry.buffer(0)
pts = L.copy()
from shapely.ops import polylabel
pts["geometry"] = [polylabel(max(g.geoms, key=lambda a: a.area) if g.geom_type == "MultiPolygon" else g, 20) for g in L.geometry]
from shapely.affinity import translate
pts["geometry"] = [translate(g, -1800, 600) if e == "Orange" else g for g, e in zip(pts.geometry, pts.entity)]
pts["text"] = [f"{lab}\n{b}" if n and b > 0 else lab for lab, n, b in zip(L.label, L.new, L.born)]
L.to_crs(4326)[["snap", "entity", "family", "label", "new", "geometry"]].to_file(D / "part1-lineage.geojson", driver="GeoJSON")
pts.to_crs(4326)[["snap", "entity", "text", "new", "geometry"]].to_file(D / "part1-lineage-labels.geojson", driver="GeoJSON")
for y in SNAPS:
    print(y, sorted(L[L["snap"] == y].label))

# --- Tracts summed by town -------------------------------------------------------------------
towns_ft = muni.to_crs(FT).set_index("town").geometry


def tracts(y):
    g = gpd.read_file(D / f"essex-tracts-{y}.geojson").to_crs(FT)
    inc = pd.DataFrame(gpd.read_file(D / f"essex-income-{y}.geojson"))[["tract", "ratio"]]
    g = g.merge(inc, on="tract", how="left")
    for c in ["total", "white", "ratio"]:
        g[c] = pd.to_numeric(g[c], errors="coerce")
    pts = g.representative_point()
    g["town"] = None
    for t, geom in towns_ft.items():
        g.loc[pts.within(geom), "town"] = t
    return g


rows = []
county = []
for y in YEARS:
    g = tracts(y)
    county.append(dict(year=y, county_white=100 * g.white.sum() / g.total.sum(),
                       newark_white=100 * g[g.town == "Newark"].white.sum() / g[g.town == "Newark"].total.sum(),
                       rest_white=100 * g[g.town != "Newark"].white.sum() / g[g.town != "Newark"].total.sum()))
    for t in FOCUS:
        s = g[g.town == t]
        ok = s[s.ratio > 0]
        rows.append(dict(year=y, town=t, pct_white=100 * s.white.sum() / s.total.sum(),
                         income_ratio=(ok.ratio * ok.total).sum() / ok.total.sum()))
T = pd.DataFrame(rows)
race40 = pd.read_csv(D / "essex-towns-race-1940-1950.csv")
race40["town"] = race40.municipality.map(norm)
for r in race40[race40.town.isin(FOCUS)].itertuples():
    if pd.notna(r.pct_white):
        T = pd.concat([T, pd.DataFrame([dict(year=r.year, town=r.town, pct_white=r.pct_white)])])
inc50 = pd.read_csv(D / "essex-towns-income-1950.csv")
inc50["town"] = inc50.municipality.map(norm)
for r in inc50[inc50.town.isin(FOCUS)].itertuples():
    T = pd.concat([T, pd.DataFrame([dict(year=1950, town=r.town, income_ratio=r.ratio_to_us)])])
T = T.groupby(["town", "year"], as_index=False).first()
pop = pd.read_csv(D / "essex-towns-population-1930-2020.csv")
pop["town"] = pop.municipality.map(norm)
P = pop.melt(id_vars=["municipality", "town"], var_name="year", value_name="pop")
P["year"] = P.year.astype(int)
T = T.merge(P[["town", "year", "pop"]], on=["town", "year"], how="outer")
T = T[T.town.isin(FOCUS)]


# --- Home value and vacancy (NHGIS housing tables) ------------------------------------------------
def hcsv(name):
    fp = next(H.glob(f"*{name}*.csv"))
    d = pd.read_csv(fp, skiprows=[1], dtype=str, encoding="latin1")
    lab = pd.read_csv(fp, nrows=1, dtype=str, encoding="latin1").iloc[0]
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
    c = np.cumsum(counts)
    k = int(np.searchsorted(c, n / 2))
    if k >= len(lows) - 1:
        return lows[-1]
    before = c[k - 1] if k else 0
    return lows[k] + (n / 2 - before) / counts[k] * (lows[k + 1] - lows[k])


B60 = [0, 5000, 7500, 10000, 12500, 15000, 17500, 20000, 25000, 35000]
B70 = [0, 5000, 7500, 10000, 12500, 15000, 17500, 20000, 25000, 35000, 50000]
num = lambda d, cs: d[cs].apply(pd.to_numeric, errors="coerce").fillna(0)
us = {1960: 11900}  # Census Bureau, Historical Census of Housing Tables: Home Values
d, lab = hcsv("1970_nation")
vb70 = [c for c in d.columns if c.startswith("CG7")]
us[1970] = interp_median(num(d, vb70).iloc[0], B70)
SRC = [(1970, "1970_cty_sub", None), (1980, "1980_cty_sub", ["Median value"]), (1990, "1990_cty_sub", ["Median"]),
       (2000, "2000_cty_sub", ["Median value"]), (2010, "20105_cty_sub", ["Estimates: Median value (dollars)"]),
       (2020, "20205_cty_sub", ["Estimates: Median value (dollars)"])]
for y, name, labels in SRC[1:]:
    d, lab = hcsv(name.replace("cty_sub", "nation"))
    us[y] = float(d[col(lab, *labels)].iloc[0])


def town_of(name):
    """NHGIS town names ('Orange city', 'South Orange Village township') -> site names."""
    n = re.sub(r"\s+(city|town|township|village|borough)$", "", str(name).strip(), flags=re.I)
    n = re.sub(r"\s+(city|town|township|village|borough)$", "", n, flags=re.I)
    return norm({"South Orange Village": "South Orange", "City of Orange": "Orange"}.get(n, n))


hv, vac = {}, {}
for y, name, labels in SRC:
    d, lab = hcsv(name)
    d = d[(d.STATEA == "34") & (d.COUNTYA == "013")]
    ncol = next(c for c in ["COUSUB", "CTY_SUB", "NAME_E", "AREANAME"] if c in d)
    for i, r in d.iterrows():
        t = town_of(r[ncol])
        if t in FOCUS:
            v = interp_median(num(d.loc[[i]], vb70).iloc[0], B70) if y == 1970 else float(r[col(lab, *labels)])
            hv[(t, y)] = v / us[y]
ts, _ = hcsv("ts_nominal_cty_sub")
ts = ts[ts.NHGISCODE.str[3:7].eq("0013")]
for _, r in ts.iterrows():
    t = town_of(r.get("NAME2020", r.get("NAME2010", "")))
    if t in FOCUS:
        for y in YEARS[1:]:
            o, v = pd.to_numeric(r.get(f"A43AA{y}"), errors="coerce"), pd.to_numeric(r.get(f"A43AB{y}"), errors="coerce")
            if pd.notna(o) and pd.notna(v) and o + v > 0:
                vac[(t, y)] = 100 * v / (o + v)
# 1960: from tract tables (the printed report's value brackets and vacancy)
d, lab = hcsv("1960_tract")
d = d[(d.STATEA == "34") & (d.COUNTYA == "013")]
vb = [c for c in d.columns if c.startswith("B7O")]
tid = lambda x: (str(int(str(x).split(".")[0])) if str(x).split(".")[0].isdigit() else str(x))
t60 = pd.DataFrame({"tract": [p + a if isinstance(p, str) else tid(a) for p, a in zip(d.PRETRACTA, d.TRACTA)]})
t60[vb] = num(d, vb).values
t60["units"] = num(d, ["B62001"]).values[:, 0]
t60["vac"] = num(d, ["B65001", "B65002"]).sum(axis=1).values
g60 = tracts(1960).merge(t60, on="tract", how="left")
for t in FOCUS:
    s = g60[g60.town == t]
    if s[vb].sum().sum() > 0:
        hv[(t, 1960)] = interp_median(s[vb].sum(), B60) / us[1960]
    if s.units.sum() > 0:
        vac[(t, 1960)] = 100 * s.vac.sum() / s.units.sum()
T["home_value"] = [hv.get((t, y)) for t, y in zip(T.town, T.year)]
T["vacancy"] = [vac.get((t, y)) for t, y in zip(T.town, T.year)]

# --- Highways: land within 1/4 mile of a limited-access highway ------------------------------------
roads = gpd.read_file(D / "essex-roads-opened.geojson").to_crs(FT)
limited = roads[(roads.kind == "highway")]
band = limited.union_all().buffer(QMI)
gpd.GeoDataFrame(geometry=[band.intersection(towns_ft[FOCUS].union_all())], crs=FT).to_crs(4326).assign(
    geometry=lambda x: x.geometry.simplify(0.00003)).to_file(D / "part2-highway-band.geojson", driver="GeoJSON")
hwshare = {t: 100 * towns_ft[t].intersection(band).area / towns_ft[t].area for t in FOCUS}
hwroads = {t: sorted(limited[limited.intersects(towns_ft[t])].road.unique()) for t in FOCUS}

# --- Today: tax base, school money, canopy, cars ----------------------------------------------------
fis = gpd.read_file(D / "essex-fiscal-towns.geojson")
fis = fis[fis.county == "Essex"].assign(town=lambda x: x.label.map(norm)).set_index("town")
fy = gpd.read_file(D / "essex-fiscal-years.geojson")
aid = {}
for line in fy.aid_line.dropna():
    for nm, pct in re.findall(r"([A-Z][A-Za-z .]+?) (\d+)%", line.split(":", 1)[1]):
        aid[norm(nm.strip())] = int(pct)
can = gpd.read_file(D / "essex-canopy-towns.geojson").assign(town=lambda x: x.town.map(norm)).set_index("town")
bg = gpd.read_file(D / "essex-access-bg.geojson")
bg["town"] = bg.town.map(norm)
bg["hh"] = pd.to_numeric(bg.hh, errors="coerce")
bg["nocar_hh"] = bg.hh * pd.to_numeric(bg.nocar, errors="coerce") / 100
nocar = (bg.groupby("town").nocar_hh.sum() / bg.groupby("town").hh.sum() * 100)
money = lambda s: int(re.search(r"\$([\d,]+)", s).group(1).replace(",", ""))
now = pd.DataFrame([dict(town=t, ev_pc=float(fis.loc[t, "ev_pc"]), income=money(fis.loc[t, "income_text"]),
                         per_pupil=money(fis.loc[t, "school_text"]),
                         local_per_pupil=int(re.findall(r"\$([\d,]+)", fis.loc[t, "school_text"])[1].replace(",", "")),
                         state_aid_share=aid.get(t), canopy=float(can.loc[t, "pct"]), nocar=nocar.get(t),
                         highway_land=hwshare[t], highways="; ".join(hwroads[t])) for t in FOCUS])
T = T.merge(now, on="town", how="left")
T.sort_values(["town", "year"]).to_csv(D / "parts-towns.csv", index=False, float_format="%.3f")
C = pd.DataFrame(county)
print(C.round(1).to_string(index=False))
print(now.round(1).to_string(index=False))
print(T[T.year.isin([1940, 1950, 1960, 1970, 1980, 1990, 2000, 2020])].pivot(index="year", columns="town", values="pct_white").round(1))
print(T.pivot(index="year", columns="town", values="income_ratio").dropna(how="all").round(2))
print(T.pivot(index="year", columns="town", values="home_value").dropna(how="all").round(2))
print(T.pivot(index="year", columns="town", values="vacancy").dropna(how="all").round(1))
C.to_csv(D / "parts-county.csv", index=False, float_format="%.2f")

# --- Charts (same look as the Irvington-Maplewood story's) -------------------------------------
FONT = 'font-family="Carlito, Calibri, sans-serif"'


def chart(path, series, ymax, yfmt, title, x0, x1, xticks, events=None, ref=None, ref_label=None, note=None,
          nticks=5, cols=None, dashed=(), ev_bottom=False):
    cols = cols or COL
    W, H_, L, R, Tp, Bm = 560, 330, 50, 120, 34, 50
    sx = lambda y: L + (y - x0) / (x1 - x0) * (W - L - R)
    sy = lambda v: Tp + (1 - v / ymax) * (H_ - Tp - Bm)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H_}" {FONT} font-size="12">',
         f'<rect width="{W}" height="{H_}" fill="#fff"/>',
         f'<text x="{L}" y="18" font-size="14" font-weight="700" fill="#222">{title}</text>']
    for v in np.linspace(0, ymax, nticks):
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#e5e5e5"/>')
        s.append(f'<text x="{L - 6}" y="{sy(v) + 4:.1f}" text-anchor="end" fill="#666">{yfmt(v)}</text>')
    for y in xticks:
        s.append(f'<text x="{sx(y):.1f}" y="{H_ - Bm + 16}" text-anchor="middle" fill="#666">{y}</text>')
    HALO = 'paint-order="stroke" stroke="#fff" stroke-width="4" stroke-linejoin="round"'
    for k, (y, labx) in enumerate((events or {}).items()):
        s.append(f'<line x1="{sx(y):.1f}" x2="{sx(y):.1f}" y1="{Tp}" y2="{H_ - Bm}" stroke="#bbb" stroke-dasharray="3 3"/>')
        ly = (H_ - Bm - 6 - 13 * (k % 2)) if ev_bottom else (Tp + 10 + 13 * (k % 2))
        s.append(f'<text x="{sx(y) + 3:.1f}" y="{ly}" fill="#666" font-size="11" {HALO}>{labx}</text>')
    if ref is not None:
        s.append(f'<line x1="{L}" x2="{W - R}" y1="{sy(ref):.1f}" y2="{sy(ref):.1f}" stroke="#444"/>')
        s.append(f'<text x="{W - R - 4}" y="{sy(ref) + 14:.1f}" text-anchor="end" fill="#444" font-size="11" {HALO}>{ref_label}</text>')
    ends = []
    for key, xs, vs in series:
        pts = [(x, v) for x, v in zip(xs, vs) if pd.notna(v)]
        if not pts:
            continue
        dash = ' stroke-dasharray="6 4"' if key in dashed else ""
        s.append(f'<polyline points="{" ".join(f"{sx(x):.1f},{sy(v):.1f}" for x, v in pts)}" fill="none" '
                 f'stroke="{cols[key]}" stroke-width="2"{dash} stroke-linejoin="round"/>')
        for x, v in pts:
            s.append(f'<circle cx="{sx(x):.1f}" cy="{sy(v):.1f}" r="4" fill="{cols[key]}" stroke="#fff" stroke-width="2"/>')
        ends.append([sy(pts[-1][1]) + 4, sx(pts[-1][0]) + 8, key])
    ends.sort()
    for k in range(1, len(ends)):
        ends[k][0] = max(ends[k][0], ends[k - 1][0] + 15)
    for y, x, key in ends:
        s.append(f'<line x1="{x:.1f}" x2="{x + 10:.1f}" y1="{y - 4:.1f}" y2="{y - 4:.1f}" stroke="{cols[key]}" stroke-width="3"/>')
        s.append(f'<text x="{x + 14:.1f}" y="{y:.1f}" fill="#222">{key}</text>')
    if note:
        s.append(f'<text x="{L}" y="{H_ - 8}" fill="#777" font-size="11">{note}</text>')
    s.append("</svg>")
    (IMG / path).write_text("\n".join(s), encoding="utf-8")


def by_town(field):
    out = []
    for t in FOCUS:
        d = T[(T.town == t) & T[field].notna()].sort_values("year")
        out.append((t, list(d.year), list(d[field])))
    return out


# Part 1: Newark and the rest of the county, 1930-2020 (thousands of people).
tot = pop.set_index("municipality")
yrs = [int(c) for c in pop.columns if c.isdigit()]
nw = [tot.loc["Newark", str(y)] / 1000 for y in yrs]
rest = [(tot.loc["Essex County total", str(y)] - tot.loc["Newark", str(y)]) / 1000 for y in yrs]
chart("part1-population.svg", [("Newark", yrs, nw), ("The other 21 towns", yrs, rest)], 600,
      lambda v: f"{v:.0f}k", "People in Newark and in the rest of Essex County", 1930, 2020,
      range(1930, 2021, 10), cols={"Newark": COL["Newark"], "The other 21 towns": "#f47230"},
      note="US Census, 1930-2020. Town lines as they were each year.", nticks=7)
EV = {1955: "Parkway", 1967: "1967", 1973: "I-280", 1977: "I-78"}
chart("part2-white.svg", by_town("pct_white"), 100, lambda v: f"{v:.0f}%", "Share of residents counted as white",
      1940, 2020, range(1940, 2021, 20), events=EV, ev_bottom=True,
      note="Census 1940-2020. Maplewood 1950 not published (a township).")
chart("part2-income.svg", by_town("income_ratio"), 3.0, lambda v: f"{v:.1f}×", "Median income ÷ US median",
      1950, 2020, range(1950, 2021, 10), events=EV, ref=1, ref_label="US median", nticks=7,
      note="1950: town figures. 1960-2020: tract medians, population-weighted.")
chart("part3-home-value.svg", by_town("home_value"), 3.0, lambda v: f"{v:.1f}×", "Median home value ÷ US median",
      1960, 2020, range(1960, 2021, 10), ref=1, ref_label="US median", nticks=7,
      note="Owner-occupied homes. 1960 and 1970 estimated from value brackets.")
chart("part3-vacancy.svg", by_town("vacancy"), 16, lambda v: f"{v:.0f}%", "Share of homes standing vacant",
      1960, 2020, range(1960, 2021, 10), note="Vacant ÷ all housing units. Census 1960-2020.")
print("wrote parts-towns.csv, part1-founded*.geojson, part2-highway-band.geojson and five charts;",
      "highway land:", {t: round(v) for t, v in hwshare.items()})
