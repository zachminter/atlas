"""Thesis step 6: the fiscal gap across each Essex border over time, and what
crosses each border vs what stays on one side.

Over time (every year with data):
  Property value per resident, 2004-2026: NJ Division of Taxation, Table of
    Equalized Valuations (column 6, net equalized valuation = market value of
    taxable property), one table a year; 2004-2017 from the Internet Archive's
    copies of nj.gov, 2018-2026 from nj.gov. Divided by Census population
    estimates (2000-2010 and 2010-2020 intercensal, 2020-2024 vintage 2024;
    2025 and 2026 use 2024).
  Effective property tax rate, 1997-2025: NJ Division of Taxation GTRhistory.xlsx.
  Median income as a share of the US median, 1950-2020 (census decades):
    1950 from the 1950 Census town table; 1960-2020 from the atlas's tract
    data, population-weighted (as on the Irvington & Maplewood page).

Each border's gap is "richer side / poorer side", with the richer side fixed
as the town with more property value per resident in 2025. A value below 1
means the other town was ahead that year.

What crosses vs what stays (now):
  Crosses  walking: 1 / excess detour over control pairs (barrier_compare.py),
             1 = as easy to walk across as streets elsewhere
           commuting: short commutes that cross / expected without the border
             (lodes_barrier.py), 1 = as many as expected
           state school aid: share of each side's school revenue from the state
  Stays    property value per resident, locally raised school money per
           pupil, median household income (fiscal_gap.py, border_fiscal.csv),
           tree canopy 0-200 m from the line (canopy_borders.py)
  "crosses" score = geometric mean of walking and commuting (1 = no border;
                    commuting alone where no walking pairs were measured).
  Quadrants: crosses >= 0.9 is "crosses freely"; stays >= 1.5 is "a big gap".
  "stays" score   = geometric mean of the four gaps (richer / poorer side).

Usage:
  python fiscal_over_time.py <tev pdf folder, YYYY.pdf> <GTRhistory.xlsx>
      <pep folder> <tl_2023_34_cousub.shp> <essexcountyatlas>
Writes output/fiscal_years_towns.csv, fiscal_years_borders.csv,
border_ledger.csv, fiscal_years_borders.gpkg.
"""
import re
import subprocess
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

HERE = Path(__file__).parent
OUT = HERE / "output"
tevdir, gtrp, pepdir, cousp, site = (Path(a) for a in sys.argv[1:6])

# --- Towns -------------------------------------------------------------------
cs = gpd.read_file(cousp)
cs = cs[(cs.COUNTYFP == "013") & (cs.ALAND > 0)].copy()
cs["town"] = cs.NAME.replace({"South Orange Village": "South Orange"})
TOWNS = sorted(cs.town)
fips = dict(zip(cs.COUSUBFP, cs.town))
# Division of Taxation district codes 0701-0722 are the towns in alphabetical
# order of their tax names (Orange is "ORANGE CITY TWP", between Nutley and Roseland).
TAXORDER = ["Belleville", "Bloomfield", "Caldwell", "Cedar Grove", "East Orange",
            "Essex Fells", "Fairfield", "Glen Ridge", "Irvington", "Livingston",
            "Maplewood", "Millburn", "Montclair", "Newark", "North Caldwell",
            "Nutley", "City of Orange", "Roseland", "South Orange", "Verona",
            "West Caldwell", "West Orange"]
code2town = {f"07{i + 1:02d}": t for i, t in enumerate(TAXORDER)}
assert set(TAXORDER) == set(TOWNS), set(TOWNS) ^ set(TAXORDER)

# --- Equalized valuations ------------------------------------------------------
NUM = r"[\d,]+(?:\.\d+)?"
ev = {}
for pdf in sorted(tevdir.glob("*.pdf")):
    y = int(pdf.stem)
    txt = subprocess.run(["pdftotext", "-raw", str(pdf), "-"], capture_output=True, text=True).stdout
    rows = []
    for ln in txt.splitlines():
        m = re.match(rf"^(07[0-2]\d) ([A-Z].*?) ({NUM}(?: {NUM})+)\s*$", ln.strip())
        if m:
            rows.append((m[1], float(m[3].split()[-1].replace(",", ""))))
    if not rows:  # 2012: no codes, rows in code order under "ESSEX COUNTY"
        lines = txt.splitlines()
        i0 = next(i for i, l in enumerate(lines) if l.strip() == "ESSEX COUNTY")
        k = 0
        for ln in lines[i0 + 1:]:
            m = re.match(rf"^([A-Z][A-Z .*']*?) ({NUM}(?: {NUM})+)\s*$", ln.strip())
            if m and k < 22:
                k += 1
                rows.append((f"07{k:02d}", float(m[2].split()[-1].replace(",", ""))))
    rows = {c: v for c, v in rows if c in code2town}
    assert len(rows) == 22, (y, len(rows))
    for c, v in rows.items():
        ev[(code2town[c], y)] = v
YEARS_EV = sorted({y for _, y in ev})
print("equalized valuations:", YEARS_EV[0], "-", YEARS_EV[-1], f"({len(YEARS_EV)} years)")

# --- Population ------------------------------------------------------------------
pop = {}
for f, cols in [("sub-est00int.csv", range(2000, 2010)), ("sub-est2020int.csv", range(2010, 2020)),
                ("sub-est2024.csv", range(2020, 2025))]:
    d = pd.read_csv(pepdir / f, dtype=str, encoding="latin1")
    d = d[(d.SUMLEV == "061") & (d.STATE == "34") & (d.COUNTY == "013")]
    for _, r in d.iterrows():
        t = fips.get(r.COUSUB)
        if t:
            for y in cols:
                pop[(t, y)] = float(r[f"POPESTIMATE{y}"])
popy = lambda t, y: pop[(t, min(y, 2024))]

# --- Effective tax rates -------------------------------------------------------
g = pd.read_excel(gtrp, sheet_name="Effective Tax Rates 1997-2025", header=None)
yrs = g.iloc[0, 3:].astype(int).tolist()
g = g.iloc[4:]
g = g[g[1].astype(str).str.match(r"^07[0-2]\d$")]
rate = {}
for _, r in g.iterrows():
    t = code2town.get(str(r[1]))
    if t:
        for j, y in enumerate(yrs):
            v = pd.to_numeric(r[3 + j], errors="coerce")
            if pd.notna(v):
                rate[(t, y)] = float(v)

# --- Income by census decade ------------------------------------------------------
D = site / "data"
FT = 3424
tg = cs.to_crs(FT)[["town", "geometry"]]
inc = {}
i50 = pd.read_csv(D / "essex-towns-income-1950.csv")
for _, r in i50.iterrows():
    t = {"Orange": "City of Orange"}.get(r.municipality, r.municipality)
    if pd.notna(r.ratio_to_us):
        inc[(t, 1950)] = float(r.ratio_to_us)
for y in range(1960, 2030, 10):
    tr = gpd.read_file(D / f"essex-tracts-{y}.geojson").to_crs(FT)
    ir = gpd.read_file(D / f"essex-income-{y}.geojson")
    tr = tr.merge(pd.DataFrame(ir[["tract", "ratio"]]), on="tract", how="left")
    pts = gpd.GeoDataFrame(tr[["total", "ratio"]], geometry=tr.representative_point(), crs=FT)
    j = gpd.sjoin(pts, tg, predicate="within")
    j = j[j.ratio > 0]
    for t, s in j.groupby("town"):
        inc[(t, y)] = float((s.ratio * s.total).sum() / s.total.sum())

# --- Town table ------------------------------------------------------------------
rows = []
for t in TOWNS:
    for y in range(1950, 2027):
        r = {"town": t, "year": y}
        if (t, y) in ev:
            r.update(ev=ev[(t, y)], pop=popy(t, y), ev_pc=ev[(t, y)] / popy(t, y))
        if (t, y) in rate:
            r["eff_rate"] = rate[(t, y)]
        if (t, y) in inc:
            r["income_ratio"] = inc[(t, y)]
        if len(r) > 2:
            rows.append(r)
TY = pd.DataFrame(rows)
TY.round(4).to_csv(OUT / "fiscal_years_towns.csv", index=False)
V = TY.set_index(["town", "year"])

# --- Borders (the 48 Essex borders, geometry from canopy_borders.gpkg) ---------------
B = gpd.read_file(OUT / "canopy_borders.gpkg")[["bid", "town_a", "town_b", "length_km",
                                                "canopy_a", "canopy_b", "geometry"]]
B["town_a"] = B.town_a.replace({"South Orange Village": "South Orange"})
B["town_b"] = B.town_b.replace({"South Orange Village": "South Orange"})


def val(t, y, c):
    try:
        v = V.at[(t, y), c]
        return float(v) if pd.notna(v) else np.nan
    except KeyError:
        return np.nan


rich = []
for _, r in B.iterrows():
    a, b = r.town_a, r.town_b
    rich.append((a, b) if val(a, 2025, "ev_pc") >= val(b, 2025, "ev_pc") else (b, a))
B["richer"], B["poorer"] = [x for x, _ in rich], [x for _, x in rich]

ser = []
for _, r in B.iterrows():
    for y in range(1950, 2027):
        e = val(r.richer, y, "ev_pc") / val(r.poorer, y, "ev_pc")
        i = val(r.richer, y, "income_ratio") / val(r.poorer, y, "income_ratio")
        tx = val(r.poorer, y, "eff_rate") / val(r.richer, y, "eff_rate")
        if not (np.isnan(e) and np.isnan(i) and np.isnan(tx)):
            ser.append(dict(bid=r.bid, border=f"{r.poorer} | {r.richer}", richer=r.richer,
                            poorer=r.poorer, year=y, ev_gap=e, income_gap=i, tax_rate_gap=tx))
S = pd.DataFrame(ser)
S.round(3).to_csv(OUT / "fiscal_years_borders.csv", index=False)

piv = lambda c: S.pivot(index="bid", columns="year", values=c)
E, I, X = piv("ev_gap"), piv("income_gap"), piv("tax_rate_gap")
B["ev_2004"], B["ev_2026"] = B.bid.map(E[2004]), B.bid.map(E[2026])
B["ev_min_year"] = B.bid.map(E.idxmin(axis=1))
B["ev_max_year"] = B.bid.map(E.idxmax(axis=1))
B["ev_peak"] = B.bid.map(E.max(axis=1))
B["inc_1950"], B["inc_1970"], B["inc_2020"] = B.bid.map(I.get(1950)), B.bid.map(I[1970]), B.bid.map(I[2020])
B["inc_first_year"] = B.bid.map(I.apply(lambda s: s.first_valid_index(), axis=1))
B["inc_first"] = [I.at[b, y] if pd.notna(y) else np.nan for b, y in zip(B.bid, B.inc_first_year)]
B["tax_1997"], B["tax_2025"] = B.bid.map(X[1997]), B.bid.map(X[2025])

# --- What crosses vs what stays (now) --------------------------------------------------
key = lambda a, b: " | ".join(sorted([a, b]))
B["key"] = [key(a, b) for a, b in zip(B.town_a, B.town_b)]
P = pd.read_csv(OUT / "barrier_compare_places.csv")
P = P[P.kind == "border"].copy()
P["key"] = P.place.str.split(" | ", regex=False).apply(
    lambda v: key(*[x.replace("South Orange Village", "South Orange") for x in v]))
P["w"] = P.pairs
walk = P.groupby("key").apply(lambda d: float(np.exp(np.average(np.log(d.excess), weights=d.w))))
B["walk_excess"] = B.key.map(walk)
C = gpd.read_file(OUT / "commute_border_barrier.gpkg")
C = C[C.kind == "within Essex"].copy()
C["key"] = [key(a.replace("South Orange Village", "South Orange"), b.replace("South Orange Village", "South Orange"))
            for a, b in zip(C.town_a, C.town_b)]
B["commute_share"] = B.key.map(C.set_index("key").apply(lambda r: r.real / r.null if r.null > 0 else np.nan, axis=1))
F = pd.read_csv(OUT / "border_fiscal.csv")
F["key"] = [key(a, b) for a, b in zip(F.town_a, F.town_b)]
F = F.set_index("key")
for c in ["ev_pc_ratio", "school_local_ratio", "income_ratio"]:
    B[c] = B.key.map(F[c])
B["canopy_ratio"] = [max(a, b) / min(a, b) for a, b in zip(B.canopy_a, B.canopy_b)]
B["canopy_richer"] = np.where(B.richer == B.town_a, B.canopy_a, B.canopy_b)
B["canopy_poorer"] = np.where(B.richer == B.town_a, B.canopy_b, B.canopy_a)

# state school aid share, each side (DOE Taxpayers' Guide 2026)
IN = HERE / "fiscal_inputs"
vs = pd.read_excel(IN / "Vital_Statistics_TGES26.xlsx", header=1)
vs = vs.iloc[:, [1, 2, 5]]
vs.columns = ["county", "code", "state_share"]
vs = vs[(vs.county == "Essex") & pd.to_numeric(vs.code, errors="coerce").notna()]
vs = vs.assign(code=vs.code.astype(int)).set_index("code").state_share
SCHOOL = {"Belleville": [(250, 13)], "Bloomfield": [(410, 13)], "Caldwell": [(660, 13)],
          "West Caldwell": [(660, 13)], "Cedar Grove": [(760, 13)], "East Orange": [(1210, 13)],
          "Essex Fells": [(1400, 7), (5630, 6)], "Fairfield": [(1465, 7), (5630, 6)],
          "North Caldwell": [(3630, 7), (5630, 6)], "Roseland": [(4530, 7), (5630, 6)],
          "Glen Ridge": [(1750, 13)], "Irvington": [(2330, 13)], "Livingston": [(2730, 13)],
          "Millburn": [(3190, 13)], "Montclair": [(3310, 13)], "Newark": [(3570, 13)],
          "Nutley": [(3750, 13)], "City of Orange": [(3880, 13)], "Maplewood": [(4900, 13)],
          "South Orange": [(4900, 13)], "Verona": [(5370, 13)], "West Orange": [(5680, 13)]}
state = {t: sum(float(vs[c]) * g for c, g in p) / sum(g for _, g in p) for t, p in SCHOOL.items()}
B["state_aid_richer"], B["state_aid_poorer"] = B.richer.map(state), B.poorer.map(state)
B["same_district"] = [SCHOOL[a] == SCHOOL[b] for a, b in zip(B.town_a, B.town_b)]

B["walk_open"] = 1 / B.walk_excess
# geometric mean of the two; borders with no walking pairs (short, or along
# water) use commuting alone
B["crosses"] = np.exp(np.log(B[["walk_open", "commute_share"]]).mean(axis=1))
B["stays"] = np.exp(np.log(B[["ev_pc_ratio", "school_local_ratio", "income_ratio", "canopy_ratio"]]).mean(axis=1))
OPEN, GAP = 0.9, 1.5  # crosses within 10% of the no-border level; gaps 1.5x or more
B["quadrant"] = np.select(
    [B["crosses"].isna() | B["stays"].isna(), (B["crosses"] >= OPEN) & (B["stays"] >= GAP), B["crosses"] >= OPEN, B["stays"] >= GAP],
    ["not measured", "translucent", "open, similar", "closed, unequal"], "closed, similar")
B.drop(columns="key").to_file(OUT / "fiscal_years_borders.gpkg", driver="GPKG")
L = B.drop(columns=["geometry", "key"])
L.round(3).to_csv(OUT / "border_ledger.csv", index=False)

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 30)
print(L.sort_values("ev_2026", ascending=False)[
    ["poorer", "richer", "ev_2004", "ev_peak", "ev_max_year", "ev_2026", "inc_first_year", "inc_first",
     "inc_1970", "inc_2020", "tax_1997", "tax_2025"]].round(2).to_string(index=False))
print()
print(L.sort_values("stays", ascending=False)[
    ["poorer", "richer", "walk_open", "commute_share", "crosses", "ev_pc_ratio", "school_local_ratio",
     "income_ratio", "canopy_ratio", "stays", "state_aid_poorer", "state_aid_richer"]].round(2).to_string(index=False))
m = L.dropna(subset=["crosses", "stays"])
print(L.quadrant.value_counts().to_string())
print(f"\n{len(m)} borders with both scores; corr(log crosses, log stays) = "
      f"{np.log(m.crosses).corr(np.log(m.stays)):.2f}")
