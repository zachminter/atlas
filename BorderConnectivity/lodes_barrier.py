"""Commuting Barrier Scores for Essex County's highways and town borders, after
Aiello et al., "Urban highways are barriers to social ties" (PNAS 2025),
with Census LODES home-to-work commutes in place of their Twitter ties.

Ties: every job in LODES8 (New Jersey, all jobs JT00) whose home and work
census blocks are 0.1-10 km apart, with at least one end in Essex, drawn as a
straight line between the two blocks' internal points (as the article does).

Null model (the article's, adapted): each tie keeps its home block and its
length; its workplace is redrawn among all workplace blocks at that distance
(+-5%, at least +-100 m) with probability proportional to the jobs there.
The rewiring ignores highways and borders. REALIZATIONS runs are averaged.

  Barrier Score of a highway piece / border = (null crossings - real crossings)
                                               / real crossings
  Positive = fewer real commutes cross it than distance and job density predict.
  B(d): the same, county-wide, for ties in 0.5 km distance bins, per unit length
  (the article's Eq. 1-2); B = mean of the significant B(d) up to 10 km (Eq. 3).

Usage: python lodes_barrier.py <tabblock20.shp> <od_main.csv.gz> <tiger_cousub.shp> <analysis output dir>
"""
import json
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from shapely import STRtree

CRS = 32618
REALIZATIONS = 20
MAX_D = 10000
MIN_D = 100
REGION_BUF = 12000   # m around Essex: blocks that can be a home or workplace
RING_TOL = 0.05      # rewired workplace within +-5% of the original distance
RING_MIN = 100       # ... and at least +-100 m
COUNTIES = ["013", "017", "003", "031", "027", "039", "035", "023"]
rng = np.random.default_rng(42)

blocks_shp, od_path, cous, out = map(Path, sys.argv[1:5])
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

# --- Blocks -----------------------------------------------------------------------
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].to_crs(CRS)
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange", "City of Orange": "Orange"})
essex = towns.union_all()
region = essex.buffer(REGION_BUF)
# (an SQL IN filter on the shapefile returns nothing, so filter in pandas)
bl = gpd.read_file(blocks_shp, ignore_geometry=True,
                   columns=["GEOID20", "COUNTYFP20", "INTPTLAT20", "INTPTLON20", "POP20"])
bl = bl[bl["COUNTYFP20"].isin(COUNTIES)].reset_index(drop=True)
assert len(bl) > 0, "no census blocks read for the region's counties"
pts = gpd.GeoSeries(gpd.points_from_xy(bl["INTPTLON20"].astype(float), bl["INTPTLAT20"].astype(float)),
                    crs=4326).to_crs(CRS)
bl["x"], bl["y"] = pts.x.values, pts.y.values
bl = bl[pts.within(region).values].set_index("GEOID20")
log(f"{len(bl):,} blocks within {REGION_BUF / 1000:.0f} km of Essex")

# --- LODES ties -----------------------------------------------------------------------
od = pd.read_csv(od_path, usecols=["w_geocode", "h_geocode", "S000"], dtype={"w_geocode": str, "h_geocode": str})
od = od[od["w_geocode"].isin(bl.index) & od["h_geocode"].isin(bl.index)]
jobs = od.groupby("w_geocode")["S000"].sum()          # jobs per workplace block (for the null model)
log(f"{len(od):,} home-work block pairs inside the region, {od['S000'].sum():,} jobs")
od = od[(od["w_geocode"].str[2:5] == "013") | (od["h_geocode"].str[2:5] == "013")]
hx, hy = bl.loc[od["h_geocode"], "x"].values, bl.loc[od["h_geocode"], "y"].values
wx, wy = bl.loc[od["w_geocode"], "x"].values, bl.loc[od["w_geocode"], "y"].values
d = np.hypot(wx - hx, wy - hy)
keep = (d >= MIN_D) & (d <= MAX_D)
od, hx, hy, wx, wy, d = od[keep], hx[keep], hy[keep], wx[keep], wy[keep], d[keep]
n = od["S000"].values
# one tie per job
rep = np.repeat(np.arange(len(od)), n)
T = dict(h=od["h_geocode"].values[rep], hx=hx[rep], hy=hy[rep], wx=wx[rep], wy=wy[rep], d=d[rep])
log(f"{len(rep):,} ties (jobs) 0.1-10 km long with an end in Essex")

# --- Barriers: highway pieces and town borders ----------------------------------------
hwy = gpd.read_file(out / "highway_detour.gpkg").to_crs(CRS).reset_index(drop=True)
brd = gpd.read_file(out / "borders.geojson").to_crs(CRS).reset_index(drop=True)
trees = {"hwy": STRtree(list(hwy.geometry)), "brd": STRtree(list(brd.geometry))}


def crossings(hx, hy, wx, wy):
    """per-barrier crossing counts, and per-tie highway crossing counts"""
    lines = shapely.linestrings(np.stack([np.c_[hx, hy], np.c_[wx, wy]], axis=1))
    res = {}
    per_tie = None
    for k, tree in trees.items():
        ti, bi = tree.query(lines, predicate="intersects")
        res[k] = np.bincount(bi, minlength=len(hwy) if k == "hwy" else len(brd))
        if k == "hwy":
            per_tie = np.bincount(ti, minlength=len(lines))
    return res, per_tie


real, real_tie = crossings(T["hx"], T["hy"], T["wx"], T["wy"])
log(f"real ties: {real['hwy'].sum():,} highway-piece crossings, {real['brd'].sum():,} town-border crossings")

# --- Null model -------------------------------------------------------------------------
cand = jobs.index.values
cx, cy, cw = bl.loc[cand, "x"].values, bl.loc[cand, "y"].values, jobs.values.astype(float)
order = np.argsort(T["h"], kind="stable")
homes, starts = np.unique(T["h"][order], return_index=True)
ends = np.r_[starts[1:], len(order)]
new_w = np.empty((REALIZATIONS, len(order)), dtype=np.int64)
for k, (h, s, e) in enumerate(zip(homes, starts, ends)):
    idx = order[s:e]
    hxh, hyh = bl.at[h, "x"], bl.at[h, "y"]
    dc = np.hypot(cx - hxh, cy - hyh)
    srt = np.argsort(dc)
    dcs, cws = dc[srt], np.r_[0, np.cumsum(cw[srt])]
    dt = T["d"][idx]
    tol = np.maximum(RING_MIN, RING_TOL * dt)
    lo, hi = np.searchsorted(dcs, dt - tol), np.searchsorted(dcs, dt + tol)
    span = cws[hi] - cws[lo]
    r = rng.random((REALIZATIONS, len(idx)))
    pick = np.searchsorted(cws, cws[lo] + r * span, side="right") - 1
    pick = np.clip(pick, lo, np.maximum(hi - 1, lo))
    new_w[:, idx] = srt[pick]
    if k % 5000 == 0:
        log(f"  rewiring: {k:,} / {len(homes):,} home blocks")
null_hwy, null_brd, null_tie = [], [], []
for r in range(REALIZATIONS):
    res, per_tie = crossings(T["hx"], T["hy"], cx[new_w[r]], cy[new_w[r]])
    null_hwy.append(res["hwy"]); null_brd.append(res["brd"]); null_tie.append(per_tie)
    log(f"  null run {r + 1}/{REALIZATIONS}: {res['hwy'].sum():,} highway / {res['brd'].sum():,} border crossings")
null_hwy, null_brd, null_tie = map(np.array, (null_hwy, null_brd, null_tie))
null_d = np.hypot(cx[new_w] - T["hx"], cy[new_w] - T["hy"])


def scores(real_c, null_c, min_count=30):
    m, sd = null_c.mean(0), null_c.std(0, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        b = (m - real_c) / real_c
        z = (m - real_c) / (sd / np.sqrt(REALIZATIONS))
    ok = (real_c >= min_count) & (m >= min_count)
    return np.where(ok, b, np.nan), np.where(ok, z, np.nan), m


hwy["real"], hwy["null"] = real["hwy"], 0.0
hwy["barrier"], hwy["z"], hwy["null"] = scores(real["hwy"], null_hwy)
brd["real"] = real["brd"]
brd["barrier"], brd["z"], brd["null"] = scores(real["brd"], null_brd)

# --- B(d), county-wide ----------------------------------------------------------------------
bins = np.arange(0, MAX_D + 500, 500)
rows = []
for lo_, hi_ in zip(bins[:-1], bins[1:]):
    m = (T["d"] >= lo_) & (T["d"] < hi_)
    if m.sum() < 200:
        continue
    c_real = np.mean(real_tie[m] / (T["d"][m] / 1000))
    c_null = []
    for r in range(REALIZATIONS):
        mr = (null_d[r] >= lo_) & (null_d[r] < hi_)
        c_null.append(np.mean(null_tie[r][mr] / (null_d[r][mr] / 1000)))
    c_null = np.array(c_null)
    b = (c_null.mean() - c_real) / c_real
    z = (c_null.mean() - c_real) / (c_null.std(ddof=1) / np.sqrt(REALIZATIONS))
    rows.append({"d_km": lo_ / 1000, "ties": int(m.sum()), "B": round(float(b), 3), "z": round(float(z), 1),
                 "significant": bool(abs(z) > 2.58)})
bd = pd.DataFrame(rows, columns=["d_km", "ties", "B", "z", "significant"])
assert len(bd) > 0, "no distance bin had enough ties for B(d)"
B = float(bd.loc[bd["significant"], "B"].mean())
log(f"county Barrier Score B (mean of significant B(d), 0-10 km): {B:+.3f}")
print(bd.to_string(index=False), flush=True)

hwy.to_file(out / "commute_highway_barrier.gpkg", driver="GPKG")
brd.to_file(out / "commute_border_barrier.gpkg", driver="GPKG")
(out / "commute_barrier_summary.json").write_text(json.dumps(
    {"B": B, "B_d": rows, "ties": int(len(rep)), "realizations": REALIZATIONS, "lodes_file": od_path.name}, indent=1))

# --- Tract-level flows for the site's flow map ------------------------------------------
od_all = pd.read_csv(od_path, usecols=["w_geocode", "h_geocode", "S000"], dtype={"w_geocode": str, "h_geocode": str})
od_all = od_all[od_all["h_geocode"].str[2:5] == "013"]
od_all["ht"], od_all["wt"] = od_all["h_geocode"].str[:11], od_all["w_geocode"].str[:11]
flows = od_all.groupby(["ht", "wt"])["S000"].sum().reset_index()
flows.to_csv(out / "commute_tract_flows.csv", index=False)
log(f"tract flows: {len(flows):,} pairs from {flows['ht'].nunique()} Essex home tracts")
log("done")
