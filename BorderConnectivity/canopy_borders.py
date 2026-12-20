"""Thesis step 4: tree canopy on each side of every town border in Essex County.

Canopy: Meta / World Resources Institute global canopy height map, 1 m
(Tolan et al. 2024, Remote Sensing of Environment; imagery mostly 2018-2020),
tile 032010110 from s3://dataforgood-fb-data/forests/v1/alsgedi_global_v6_float/chm/.
A pixel counts as tree canopy if the model puts it at TREE_M metres or taller.
The tile is read at a quarter of its resolution (nearest pixel, about 3.6 m on
the ground): an unbiased sample for area shares in 25 m bands.

For every pixel within MAX_D m of a border between two Essex towns we know its
distance to the nearest border, which border that is, and which town the pixel
is in. Canopy share is then summed in 25 m bands on each side of each border.
Open water (OpenStreetMap natural=water and waterway=riverbank) is left out,
so a lake does not count as "no trees".

Two versions of every number: all land, and "streets and yards" (outside
parks, nature reserves, golf courses, cemeteries, forest and recreation
grounds in OpenStreetMap), so a county park on one side does not decide the
comparison on its own.

Usage: python canopy_borders.py <tl_2023_34_cousub.shp> <chm tile .tif> <output_dir>
Writes canopy_profile.csv (border x side x band), canopy_borders.csv (one row
per border), canopy_towns.csv, canopy_essex.tif (canopy share on a 10 m
grid, for the site map).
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
from shapely.ops import linemerge

TREE_M = 3        # m: canopy height that counts as tree cover
DOWN = 4          # read every 4th pixel each way
MAX_D = 400       # m from the border
BAND = 25         # m
NEAR = 200        # m: "each side" summary uses 0-NEAR m
LINE = 50         # m: "at the line" summary uses 0-LINE m

cous, chm_path, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ox.settings.use_cache = True
ox.settings.cache_folder = str(out / "osm_cache")
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns[["town", "geometry"]].reset_index(drop=True)

# --- Canopy raster (Web Mercator) ----------------------------------------------
src = rasterio.open(chm_path)
t3857 = towns.to_crs(3857)
minx, miny, maxx, maxy = t3857.total_bounds
pad = 1500
win = from_bounds(minx - pad, miny - pad, maxx + pad, maxy + pad, src.transform).round_offsets().round_lengths()
H, W = int(win.height // DOWN), int(win.width // DOWN)
log(f"reading canopy {win.width}x{win.height} -> {W}x{H}")
h = src.read(1, window=win, out_shape=(H, W), resampling=Resampling.nearest)
tr = src.window_transform(win) * rasterio.Affine.scale(win.width / W, win.height / H)
tree = h >= TREE_M
lat0 = np.radians(40.8)
ground = abs(tr.a) * np.cos(lat0)   # metres on the ground per pixel
log(f"pixel {ground:.2f} m on the ground; canopy share in bbox {tree.mean():.3f}")

# --- Zones ---------------------------------------------------------------------
town_id = rasterize(((g, i + 1) for i, g in enumerate(t3857.geometry)), out_shape=(H, W),
                    transform=tr, fill=0, dtype="int16")

log("water (OSM)")
area_ll = towns.to_crs(4326).union_all().buffer(0.01)
wat = ox.features_from_polygon(area_ll, {"natural": "water", "waterway": "riverbank"})
wat = wat[wat.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(3857)
water = rasterize(((g, 1) for g in wat.geometry), out_shape=(H, W), transform=tr,
                  fill=0, dtype="uint8").astype(bool)

log("parks (OSM)")
pk = ox.features_from_polygon(area_ll, {"leisure": ["park", "nature_reserve", "golf_course"],
                                        "landuse": ["cemetery", "recreation_ground", "forest"]})
pk = pk[pk.geom_type.isin(["Polygon", "MultiPolygon"])].to_crs(3857)
park = rasterize(((g, 1) for g in pk.geometry), out_shape=(H, W), transform=tr,
                 fill=0, dtype="uint8").astype(bool)
log(f"park share in bbox {park.mean():.3f}")

borders = []
tu = towns.to_crs(32618)
for i in range(len(tu)):
    for j in range(i + 1, len(tu)):
        a, b = tu.geometry[i], tu.geometry[j]
        if not a.buffer(1).intersects(b):
            continue
        shared = a.boundary.intersection(b.buffer(2))
        if shared.length < 100:
            continue
        borders.append(dict(bid=len(borders) + 1, town_a=tu.town[i], town_b=tu.town[j],
                            ia=i + 1, ib=j + 1, length_km=shared.length / 1000,
                            geometry=linemerge(shared) if shared.geom_type == "MultiLineString" else shared))
B = gpd.GeoDataFrame(borders, crs=32618)
log(f"{len(B)} borders between Essex towns")
bline = rasterize(((g, r.bid) for g, r in zip(B.to_crs(3857).geometry, B.itertuples())),
                  out_shape=(H, W), transform=tr, fill=0, dtype="int16", all_touched=True)
dist_px, (iy, ix) = distance_transform_edt(bline == 0, return_indices=True)
near_b = bline[iy, ix]
dist_m = dist_px * ground
del iy, ix
log("distances done")

# --- Profiles --------------------------------------------------------------------
ia = dict(zip(B.bid, B.ia)); ib = dict(zip(B.bid, B.ib))
sel = (dist_m < MAX_D) & (town_id > 0) & ~water & (near_b > 0)
df = pd.DataFrame({"bid": near_b[sel], "tid": town_id[sel],
                   "band": (dist_m[sel] // BAND * BAND).astype(int), "tree": tree[sel],
                   "park": park[sel]})
# keep pixels in one of the border's own two towns (not a third town near a corner)
df = df[(df.tid == df.bid.map(ia)) | (df.tid == df.bid.map(ib))]
df["side"] = np.where(df.tid == df.bid.map(ia), "a", "b")
P = df.groupby(["bid", "side", "band"]).agg(canopy=("tree", "mean"), px=("tree", "size")).reset_index()
P["area_m2"] = P.px * ground ** 2
Q = df[~df.park].groupby(["bid", "side", "band"]).agg(canopy_yards=("tree", "mean"),
                                                         px=("tree", "size")).reset_index()
Q["area_yards_m2"] = Q.px * ground ** 2
P = P.merge(Q.drop(columns="px"), on=["bid", "side", "band"], how="left")
P = P.merge(B[["bid", "town_a", "town_b"]], on="bid")
P["town"] = np.where(P.side == "a", P.town_a, P.town_b)
P.drop(columns="px").round(4).to_csv(out / "canopy_profile.csv", index=False)


def share(d, lo, hi, col="canopy", area="area_m2"):
    d = d[(d.band >= lo) & (d.band < hi)].dropna(subset=[col])
    return (d[col] * d[area]).sum() / d[area].sum() if d[area].sum() > 0 else np.nan


rows = []
for r in B.itertuples():
    pa, pb = P[(P.bid == r.bid) & (P.side == "a")], P[(P.bid == r.bid) & (P.side == "b")]
    rows.append(dict(bid=r.bid, town_a=r.town_a, town_b=r.town_b, length_km=round(r.length_km, 2),
                     canopy_a=share(pa, 0, NEAR), canopy_b=share(pb, 0, NEAR),
                     line_a=share(pa, 0, LINE), line_b=share(pb, 0, LINE),
                     far_a=share(pa, NEAR, MAX_D), far_b=share(pb, NEAR, MAX_D),
                     yards_a=share(pa, 0, NEAR, "canopy_yards", "area_yards_m2"),
                     yards_b=share(pb, 0, NEAR, "canopy_yards", "area_yards_m2"),
                     park_share_a=1 - pa[pa.band < NEAR].area_yards_m2.sum() / pa[pa.band < NEAR].area_m2.sum(),
                     park_share_b=1 - pb[pb.band < NEAR].area_yards_m2.sum() / pb[pb.band < NEAR].area_m2.sum(),
                     area_a_ha=pa[pa.band < NEAR].area_m2.sum() / 1e4,
                     area_b_ha=pb[pb.band < NEAR].area_m2.sum() / 1e4))
C = pd.DataFrame(rows)
C["gap_pts"] = (C.canopy_a - C.canopy_b).abs() * 100          # 0-200 m each side
C["line_gap_pts"] = (C.line_a - C.line_b).abs() * 100          # 0-50 m each side
C["yards_gap_pts"] = (C.yards_a - C.yards_b).abs() * 100      # 0-200 m, outside parks
C["ratio"] = C[["canopy_a", "canopy_b"]].max(axis=1) / C[["canopy_a", "canopy_b"]].min(axis=1)
C = C.sort_values("gap_pts", ascending=False)
C.round(4).to_csv(out / "canopy_borders.csv", index=False)
pd.set_option("display.width", 250)
print(C[["town_a", "town_b", "length_km", "canopy_a", "canopy_b", "gap_pts", "yards_a", "yards_b",
         "yards_gap_pts", "park_share_a", "park_share_b"]].round(3).to_string())
B.drop(columns=["ia", "ib"]).merge(C.drop(columns=["town_a", "town_b", "length_km"]), on="bid") \
    .to_file(out / "canopy_borders.gpkg", driver="GPKG")

# --- Towns -----------------------------------------------------------------------
land = (town_id > 0) & ~water
T = pd.DataFrame({"tid": town_id[land], "tree": tree[land], "park": park[land]})
TA, TY = T.groupby("tid").tree.mean(), T[~T.park].groupby("tid").tree.mean()
TT = pd.DataFrame({"town": towns.town,
                   "canopy": [TA.get(i + 1, np.nan) for i in range(len(towns))],
                   "canopy_yards": [TY.get(i + 1, np.nan) for i in range(len(towns))]})
TT.sort_values("canopy").round(4).to_csv(out / "canopy_towns.csv", index=False)
print(TT.sort_values("canopy").round(3).to_string())

# --- 10 m canopy share grid for the site -------------------------------------
k = max(1, int(round(10 / ground)))
Hc, Wc = H // k, W // k
grid = tree[:Hc * k, :Wc * k].reshape(Hc, k, Wc, k).mean(axis=(1, 3))
with rasterio.open(out / "canopy_essex.tif", "w", driver="GTiff", width=Wc, height=Hc, count=1,
                   dtype="uint8", crs="EPSG:3857", compress="deflate",
                   transform=tr * rasterio.Affine.scale(k, k)) as dst:
    dst.write((grid * 100).round().astype("uint8"), 1)
log("done")
