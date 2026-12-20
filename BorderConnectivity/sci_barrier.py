"""Social Connectedness Index (Meta, ZIP code / ZCTA level) around Essex County.

Question: do Facebook friendships between Essex ZIP codes fall off across highways and
town borders more than distance alone predicts?

  log(SCI_ij) = a + b1 log(distance_ij) + b2 highways crossed + b3 town borders crossed
                  + b4 same-town + e

for every pair of Essex ZIP codes (i < j; the index is symmetric). Distance runs between
population-weighted centres (2020 census blocks). "Highways crossed" counts the distinct
highways a straight line between the two centres crosses; "town borders crossed" counts the
municipal border segments it crosses.

Also writes, for the site, every Essex ZIP code's ties to ZIP codes within 30 km, as the
ratio of its actual SCI to the SCI distance alone predicts.

Usage: python sci_barrier.py <us_zcta.zip> <cb_2020_us_zcta520_500k.shp> <tabblock20.shp>
                             <tiger_cousub.shp> <analysis output dir>
"""
import json
import sys
import time
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

CRS = 32618
REGION_KM = 30
rng = np.random.default_rng(0)

sci_zip, zcta_shp, blocks_shp, cous, out = map(Path, sys.argv[1:6])
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

# --- Towns and ZIP codes ------------------------------------------------------------------
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].to_crs(CRS)
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange", "City of Orange": "Orange"})
towns = towns[["town", "geometry"]].reset_index(drop=True)
essex = towns.union_all()

z = gpd.read_file(zcta_shp).to_crs(CRS)[["ZCTA5CE20", "geometry"]].rename(columns={"ZCTA5CE20": "zip"})
z = z[z.geometry.intersects(essex.buffer(REGION_KM * 1000))].reset_index(drop=True)
share = z.geometry.intersection(essex).area / z.geometry.area
z["essex"] = share >= 0.5
assert z["essex"].sum() > 10, "too few Essex ZIP codes"

# town = the Essex town covering most of the ZIP code
ov = gpd.overlay(z[z["essex"]][["zip", "geometry"]], towns, how="intersection")
ov["a"] = ov.area
main_town = ov.sort_values("a").groupby("zip")["town"].last()
z["town"] = z["zip"].map(main_town)

# population-weighted centres from block internal points (NJ blocks), else polygon centroid
bl = gpd.read_file(blocks_shp, ignore_geometry=True, columns=["INTPTLAT20", "INTPTLON20", "POP20"])
pts = gpd.GeoDataFrame(bl[["POP20"]], geometry=gpd.points_from_xy(
    bl["INTPTLON20"].astype(float), bl["INTPTLAT20"].astype(float)), crs=4326).to_crs(CRS)
pts = gpd.sjoin(pts[pts["POP20"] > 0], z[["zip", "geometry"]], predicate="within")
pts["px"], pts["py"] = pts.geometry.x * pts["POP20"], pts.geometry.y * pts["POP20"]
g = pts.groupby("zip")[["px", "py", "POP20"]].sum()
z = z.merge(g, left_on="zip", right_index=True, how="left")
cent = z.geometry.centroid
z["cx"] = np.where(z["POP20"] > 0, z["px"] / z["POP20"], cent.x)
z["cy"] = np.where(z["POP20"] > 0, z["py"] / z["POP20"], cent.y)
z["pop"] = z["POP20"].fillna(0).astype(int)
z = z.drop(columns=["px", "py", "POP20"]).set_index("zip")
essex_z = set(z.index[z["essex"]])
region_z = set(z.index)
log(f"{len(essex_z)} Essex ZIP codes, {len(region_z)} within {REGION_KM} km")

# --- Stream the SCI shards ---------------------------------------------------------------------
parts = []
with zipfile.ZipFile(sci_zip) as zf:
    shards = [n for n in zf.namelist() if n.endswith(".csv") and not n.startswith("__MACOSX")]
    for n in shards:
        with zf.open(n) as f:
            for ch in pd.read_csv(f, usecols=["user_region", "friend_region", "scaled_sci"],
                                  dtype={"user_region": str, "friend_region": str}, chunksize=5_000_000):
                ch = ch[ch["user_region"].isin(essex_z) & ch["friend_region"].isin(region_z)]
                if len(ch):
                    parts.append(ch)
        log(f"  read {n}: {sum(len(p) for p in parts):,} rows kept so far")
sci = pd.concat(parts, ignore_index=True)
assert len(sci) > 0, "no SCI rows matched the Essex ZIP codes"
sci = sci[sci["user_region"] != sci["friend_region"]]
log(f"{len(sci):,} ties from Essex ZIP codes to ZIP codes within {REGION_KM} km")

# --- Pair attributes ----------------------------------------------------------------------------
hx, hy = z.loc[sci["user_region"], "cx"].values, z.loc[sci["user_region"], "cy"].values
fx, fy = z.loc[sci["friend_region"], "cx"].values, z.loc[sci["friend_region"], "cy"].values
sci["d_km"] = np.hypot(fx - hx, fy - hy) / 1000
lines = shapely.linestrings(np.stack([np.c_[hx, hy], np.c_[fx, fy]], axis=1))

hwy = gpd.read_file(out / "highway_detour.gpkg").to_crs(CRS).reset_index(drop=True)
road_id = pd.factorize(hwy["road"])[0]
ti, bi = shapely.STRtree(list(hwy.geometry)).query(lines, predicate="intersects")
pairs = pd.DataFrame({"t": ti, "r": road_id[bi]}).drop_duplicates()
sci["highways"] = np.bincount(pairs["t"], minlength=len(sci))

# town borders: only borders between two Essex towns count, so the measure is the same
# for every pair inside the county
brd = gpd.read_file(out / "borders.geojson").to_crs(CRS)
tn = set(towns["town"])
both = brd[[c for c in brd.columns if c in ("town_a", "town_b")]].isin(tn).all(axis=1) \
    if {"town_a", "town_b"} <= set(brd.columns) else pd.Series(True, index=brd.index)
brd = brd[both].reset_index(drop=True)
ti, bi = shapely.STRtree(list(brd.geometry)).query(lines, predicate="intersects")
sci["borders"] = np.bincount(ti, minlength=len(sci))
sci["same_town"] = (z.loc[sci["user_region"], "town"].values == z.loc[sci["friend_region"], "town"].values)

# --- Regression: pairs inside Essex ----------------------------------------------------------
P = sci[sci["friend_region"].isin(essex_z) & (sci["user_region"] < sci["friend_region"])].copy()
P = P[P["scaled_sci"] > 0]


def ols(df, cols):
    X = np.c_[np.ones(len(df)), df[cols].astype(float).values]
    y = np.log(df["scaled_sci"].values)
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ beta
    XtX = np.linalg.inv(X.T @ X)
    V = XtX @ (X.T * e ** 2) @ X @ XtX * len(y) / (len(y) - X.shape[1])   # HC1
    se = np.sqrt(np.diag(V))
    r2 = 1 - (e ** 2).sum() / ((y - y.mean()) ** 2).sum()
    return {"n": int(len(y)), "r2": round(float(r2), 3),
            "coef": {k: {"b": round(float(b), 3), "se": round(float(s), 3), "t": round(float(b / s), 1),
                         "pct": round(float(np.expm1(b) * 100), 1)}
                     for k, b, s in zip(["const"] + cols, beta, se)}}


P["log_d"] = np.log(P["d_km"])
# ZIP fixed effects: one dummy per ZIP code, 1 when it is either end of the pair, so ZIP-wide
# differences (Facebook use, population) do not drive the result
zips = sorted(set(P["user_region"]) | set(P["friend_region"]))[1:]
for zc in zips:
    P[f"fe_{zc}"] = ((P["user_region"] == zc) | (P["friend_region"] == zc)).astype(float)
fe = [f"fe_{zc}" for zc in zips]
models = {
    "distance": ols(P, ["log_d"]),
    "distance + highways": ols(P, ["log_d", "highways"]),
    "distance + highways + borders": ols(P, ["log_d", "highways", "borders", "same_town"]),
    "+ ZIP fixed effects": ols(P, ["log_d", "highways", "borders", "same_town"] + fe),
}
for m in models.values():
    m["coef"] = {k: v for k, v in m["coef"].items() if not k.startswith("fe_")}
for k, m in models.items():
    log(f"model {k}: n={m['n']}, R2={m['r2']}")
    for c, v in m["coef"].items():
        log(f"    {c:10s} b={v['b']:+.3f} (se {v['se']:.3f}, t {v['t']:+.1f}) = {v['pct']:+.1f}% per unit")

# --- Per-tie ratio to what distance predicts (all ties within the region) ----------------
S = sci[sci["scaled_sci"] > 0].copy()
x = np.log(S["d_km"].clip(lower=0.3))
b1, b0 = np.polyfit(x, np.log(S["scaled_sci"]), 1)
S["ratio"] = np.exp(np.log(S["scaled_sci"]) - (b0 + b1 * x))
log(f"distance-only fit on all {len(S):,} ties: log SCI = {b0:.2f} {b1:+.2f} log d")

S[["user_region", "friend_region", "scaled_sci", "d_km", "highways", "borders", "same_town", "ratio"]] \
    .to_csv(out / "sci_ties.csv", index=False)
zo = z.reset_index()[["zip", "essex", "town", "pop", "cx", "cy", "geometry"]]
zo.to_file(out / "sci_zcta.gpkg", driver="GPKG")
(out / "sci_summary.json").write_text(json.dumps(
    {"models": models, "distance_fit": {"b0": b0, "b1": b1}, "essex_zips": len(essex_z),
     "region_zips": len(region_z), "ties": int(len(S))}, indent=1))
log("done")
