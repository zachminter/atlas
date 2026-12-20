"""Thesis step 4, inside the towns: does tree canopy fall off with distance
from a wealthier neighbour, and near highways?

Same canopy as canopy_borders.py (Meta / WRI 1 m canopy height, trees 3 m or
taller, read at ~3.6 m). Parks, cemeteries, golf courses, forest, recreation
grounds and open water (OpenStreetMap) are left out, so the numbers describe
streets, yards and buildings: the places people live.

For every pixel:
  d_rich     distance to the nearest stretch of its town's border shared with
             a clearly wealthier Essex town (median household income at least
             RICH_RATIO times its own; ACS 2020-24, output/town_fiscal.csv)
  d_highway  distance to the nearest highway (kind "highway" in the atlas's
             MajorRoadways selection, essexcountyatlas/data/essex-roads-opened.geojson)

Outputs (in output_dir):
  canopy_gradient_rich.csv     canopy by town and band of d_rich
  canopy_gradient_highway.csv  canopy by town and band of d_highway
  canopy_gradient_model.csv    within-town comparison on 100 m cells: canopy
                               regressed on bands of d_rich and d_highway with
                               a fixed effect for each town (so it compares
                               places inside the same town), cell-weighted
  canopy_cells_200m.tif        canopy outside parks on a 200 m grid (for the map)
  canopy_towns_full.csv        each town: canopy, canopy outside parks, income

Usage: python canopy_gradient.py <tl_2023_34_cousub.shp> <chm tile .tif>
                                 <essex-roads-opened.geojson> <output_dir>
"""
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.windows import from_bounds
from scipy.ndimage import distance_transform_edt

TREE_M, DOWN = 3, 4
RICH_RATIO = 1.25
RICH_BANDS = [0, 250, 500, 1000, 1500, 2500, 1e9]
HWY_BANDS = [0, 100, 250, 500, 1000, 1e9]
band_label = lambda b: [f"{int(b[i])}-{int(b[i + 1])} m" if b[i + 1] < 1e8 else f"{int(b[i])}+ m"
                        for i in range(len(b) - 1)]

cous, chm_path, roads_path, out = (Path(a) for a in sys.argv[1:5])
ox.settings.use_cache = True
ox.settings.cache_folder = str(out / "osm_cache")
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns[["town", "geometry"]].reset_index(drop=True)
fis = pd.read_csv(out / "town_fiscal.csv")
inc = dict(zip(fis.town, fis.median_hh_income))
towns["income"] = towns.town.map(inc)
t3857 = towns.to_crs(3857)

# --- Rasters -------------------------------------------------------------------
src = rasterio.open(chm_path)
minx, miny, maxx, maxy = t3857.total_bounds
win = from_bounds(minx - 1500, miny - 1500, maxx + 1500, maxy + 1500, src.transform) \
    .round_offsets().round_lengths()
H, W = int(win.height // DOWN), int(win.width // DOWN)
tree = src.read(1, window=win, out_shape=(H, W), resampling=Resampling.nearest) >= TREE_M
tr = src.window_transform(win) * rasterio.Affine.scale(win.width / W, win.height / H)
ground = abs(tr.a) * np.cos(np.radians(40.8))
town_id = rasterize(((g, i + 1) for i, g in enumerate(t3857.geometry)), out_shape=(H, W),
                    transform=tr, fill=0, dtype="int16")

area_ll = towns.to_crs(4326).union_all().buffer(0.01)
feat = ox.features_from_polygon(area_ll, {"natural": "water", "waterway": "riverbank",
                                          "leisure": ["park", "nature_reserve", "golf_course"],
                                          "landuse": ["cemetery", "recreation_ground", "forest"]})
feat = feat[feat.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(3857)
skip = rasterize(((g, 1) for g in feat.geometry), out_shape=(H, W), transform=tr,
                 fill=0, dtype="uint8").astype(bool)
live = (town_id > 0) & ~skip
log(f"grid {W}x{H}, {ground:.2f} m; {live.mean():.2f} of the grid is town land outside parks/water")

roads = gpd.read_file(roads_path)
hw = roads[roads.kind == "highway"].to_crs(3857)
hwr = rasterize(((g, 1) for g in hw.geometry), out_shape=(H, W), transform=tr,
                fill=0, dtype="uint8", all_touched=True)
d_hwy = distance_transform_edt(hwr == 0) * ground
log("highway distances done")

# distance to the border with a clearly wealthier neighbour, town by town
d_rich = np.full((H, W), np.nan, dtype="float32")
tu = towns.to_crs(32618)
richer_of = {}
for i, r in towns.iterrows():
    lines = []
    for j, s in towns.iterrows():
        if i == j or pd.isna(r.income) or pd.isna(s.income) or s.income < RICH_RATIO * r.income:
            continue
        shared = tu.geometry[i].boundary.intersection(tu.geometry[j].buffer(2))
        if shared.length >= 100:
            lines.append(gpd.GeoSeries([shared], crs=32618).to_crs(3857).iloc[0])
            richer_of.setdefault(r.town, []).append(s.town)
    if not lines:
        continue
    m = rasterize(((g, 1) for g in lines), out_shape=(H, W), transform=tr, fill=0,
                  dtype="uint8", all_touched=True)
    rows_, cols_ = np.where(town_id == i + 1)
    r0, r1 = max(rows_.min() - 50, 0), min(rows_.max() + 50, H)
    c0, c1 = max(cols_.min() - 50, 0), min(cols_.max() + 50, W)
    sub = distance_transform_edt(m[r0:r1, c0:c1] == 0) * ground
    inside = town_id[r0:r1, c0:c1] == i + 1
    d_rich[r0:r1, c0:c1][inside] = sub[inside]
log("richer neighbours: " + "; ".join(f"{k}: {', '.join(v)}" for k, v in richer_of.items()))

# --- Bands ------------------------------------------------------------------------
sel = live
df = pd.DataFrame({"tid": town_id[sel], "tree": tree[sel], "d_rich": d_rich[sel], "d_hwy": d_hwy[sel]})
df["town"] = towns.town.values[df.tid - 1]
px_area = ground ** 2 / 1e4  # ha


def banded(col, bands, name):
    d = df.dropna(subset=[col]).copy()
    d["band"] = pd.cut(d[col], bands, right=False, labels=band_label(bands))
    g = d.groupby(["town", "band"], observed=True).agg(canopy=("tree", "mean"), px=("tree", "size")).reset_index()
    g["area_ha"] = g.px * px_area
    g = g[g.area_ha >= 5].drop(columns="px")
    g.round(4).to_csv(out / name, index=False)
    return g


R = banded("d_rich", RICH_BANDS, "canopy_gradient_rich.csv")
Hg = banded("d_hwy", HWY_BANDS, "canopy_gradient_highway.csv")
pd.set_option("display.width", 250)
print(R.pivot_table(index="town", columns="band", values="canopy", observed=True).round(3).to_string())
print(Hg.pivot_table(index="town", columns="band", values="canopy", observed=True).round(3).to_string())

# --- Within-town model on 100 m cells ------------------------------------------------
k = int(round(100 / ground))
Hc, Wc = H // k, W // k
blk = lambda a: a[:Hc * k, :Wc * k].reshape(Hc, k, Wc, k)
live_n = blk(live).sum(axis=(1, 3))
tree_n = blk(tree & live).sum(axis=(1, 3))
tid_c = blk(town_id).max(axis=(1, 3))  # cells on a town line: assigned below by majority
mode_tid = np.zeros((Hc, Wc), dtype=int)
best = np.zeros((Hc, Wc))
for i in range(len(towns)):
    n = blk(town_id == i + 1).sum(axis=(1, 3))
    better = n > best
    mode_tid[better], best[better] = i + 1, n[better]
dr = np.nanmean(np.where(blk(live), blk(d_rich), np.nan), axis=(1, 3))
dh = np.nanmean(np.where(blk(live), blk(d_hwy), np.nan), axis=(1, 3))
C = pd.DataFrame({"tid": mode_tid.ravel(), "n": live_n.ravel(), "canopy": (tree_n / np.maximum(live_n, 1)).ravel(),
                  "d_rich": dr.ravel(), "d_hwy": dh.ravel()})
C = C[(C.tid > 0) & (C.n >= 0.5 * k * k)]  # index = row * Wc + col (used for 1 km blocks)
C["town"] = towns.town.values[C.tid - 1]
C["rich_band"] = pd.cut(C.d_rich, [0, 500, 1500, 1e9], right=False,
                        labels=["rich_0_500", "rich_500_1500", "rich_1500plus"])
C["hwy_band"] = pd.cut(C.d_hwy, [0, 250, 1000, 1e9], right=False,
                       labels=["hwy_0_250", "hwy_250_1000", "hwy_1000plus"])


def fe_ols(d, terms):
    """Canopy on dummies, town fixed effects; returns coefficients (points of canopy)."""
    X = pd.get_dummies(d[terms], drop_first=False).astype(float)
    base = [c for c in X if c.endswith(("1500plus", "1000plus"))]  # reference bands
    X = X.drop(columns=base)
    Xt = pd.get_dummies(d.town, drop_first=False).astype(float)
    Xa = pd.concat([X, Xt], axis=1).values
    y = d.canopy.values * 100
    b, *_ = np.linalg.lstsq(Xa, y, rcond=None)
    return pd.Series(b[:X.shape[1]], index=X.columns)


M = []
both = C.dropna(subset=["rich_band"])
M.append(fe_ols(both, ["rich_band", "hwy_band"]).rename("towns with a wealthier neighbour, both terms"))
M.append(fe_ols(C, ["hwy_band"]).rename("all towns, highway only"))
INNER = ["Newark", "East Orange", "City of Orange", "Irvington", "Bloomfield", "Belleville"]
inner = both[both.town.isin(INNER)]
M.append(fe_ols(inner, ["rich_band", "hwy_band"]).rename("inner towns (" + ", ".join(INNER) + "), both terms"))
Mo = pd.concat(M, axis=1)
# 95% ranges for the inner-towns model: resample whole 1 km blocks of cells
# (neighbouring cells are alike, so single cells would overstate certainty)
inner = inner.assign(block=(inner.index // Wc // 10) * 10000 + (inner.index % Wc) // 10)
blocks = inner.block.unique()
rng = np.random.default_rng(0)
grp = {k: v for k, v in inner.groupby("block")}
boot = []
for _ in range(300):
    pick = rng.choice(blocks, len(blocks))
    boot.append(fe_ols(pd.concat([grp[k] for k in pick]), ["rich_band", "hwy_band"]))
boot = pd.concat(boot, axis=1)
Mo["inner_low95"] = boot.quantile(0.025, axis=1)
Mo["inner_high95"] = boot.quantile(0.975, axis=1)
Mo.round(2).to_csv(out / "canopy_gradient_model.csv")
print("within-town differences, canopy points vs the farthest band (town fixed effects, 100 m cells):")
print(Mo.round(1).to_string())

# --- 200 m grid for the map ------------------------------------------------------------
k2 = int(round(200 / ground))
H2, W2 = H // k2, W // k2
b2 = lambda a: a[:H2 * k2, :W2 * k2].reshape(H2, k2, W2, k2)
n2 = b2(live).sum(axis=(1, 3))
c2 = np.where(n2 >= 0.25 * k2 * k2, b2(tree & live).sum(axis=(1, 3)) / np.maximum(n2, 1) * 100, 255)
with rasterio.open(out / "canopy_cells_200m.tif", "w", driver="GTiff", width=W2, height=H2, count=1,
                   dtype="uint8", crs="EPSG:3857", nodata=255,
                   transform=tr * rasterio.Affine.scale(k2, k2)) as dst:
    dst.write(np.round(c2).astype("uint8"), 1)

# --- Towns ----------------------------------------------------------------------------
col = lambda c: feat[c] if c in feat else pd.Series(None, index=feat.index, dtype=object)
is_water = col("natural").eq("water") | col("waterway").eq("riverbank")
land = (town_id > 0) & ~rasterize(((g, 1) for g in feat[is_water].geometry), out_shape=(H, W),
                                  transform=tr, fill=0, dtype="uint8").astype(bool)
TA = pd.DataFrame({"tid": town_id[land], "tree": tree[land]}).groupby("tid").tree.mean()
TY = df.groupby("tid").tree.mean()
TT = towns.drop(columns="geometry").assign(
    canopy=[TA.get(i + 1) for i in range(len(towns))],
    canopy_outside_parks=[TY.get(i + 1) for i in range(len(towns))],
    richer_neighbours=[", ".join(richer_of.get(t, [])) for t in towns.town])
TT.round(4).to_csv(out / "canopy_towns_full.csv", index=False)
print(TT.sort_values("canopy").round(3).to_string())
log("done")
