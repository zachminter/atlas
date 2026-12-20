"""Thesis step 4, over time: canopy on each side of each Essex town border,
every year 1985-2025.

Canopy: USFS NLCD Tree Canopy Cover, CONUS, v2025-6 (30 m, percent cover;
the NLCD version, which removes small year-to-year noise). One GeoTIFF per year
cut to Essex from the ImageServer
imagery.geoplatform.gov/iipp/rest/services/Vegetation/USFS_EDW_NLCD_TCC_CONUS
(exportImage, LockRaster on each year's raster, EPSG:3857, 30 m).
Values over 100 are background and are ignored.

The 1 m Meta map (canopy_borders.py) is sharper and is used for the border
profiles; this one is coarser but gives the same measure for 41 years.

Usage: python canopy_years.py <tl_2023_34_cousub.shp> <folder of tcc_YYYY.tif> <output_dir>
Writes canopy_border_years.csv and canopy_town_years.csv.
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt

NEAR = 200  # m each side

cous, tcc_dir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns[["town", "geometry"]].reset_index(drop=True)
t3857 = towns.to_crs(3857)

files = sorted(tcc_dir.glob("tcc_*.tif"))
ref = rasterio.open(files[0])
H, W, tr = ref.height, ref.width, ref.transform
ground = abs(tr.a) * np.cos(np.radians(40.8))

town_id = rasterize(((g, i + 1) for i, g in enumerate(t3857.geometry)), out_shape=(H, W),
                    transform=tr, fill=0, dtype="int16")
tu = towns.to_crs(32618)
B = []
for i in range(len(tu)):
    for j in range(i + 1, len(tu)):
        a, b = tu.geometry[i], tu.geometry[j]
        if a.buffer(1).intersects(b):
            shared = a.boundary.intersection(b.buffer(2))
            if shared.length >= 100:
                B.append(dict(bid=len(B) + 1, town_a=tu.town[i], town_b=tu.town[j], ia=i + 1,
                              ib=j + 1, geometry=shared))
B = gpd.GeoDataFrame(B, crs=32618)
bl = rasterize(((g, r.bid) for g, r in zip(B.to_crs(3857).geometry, B.itertuples())),
               out_shape=(H, W), transform=tr, fill=0, dtype="int16", all_touched=True)
d, (iy, ix) = distance_transform_edt(bl == 0, return_indices=True)
nb, dm = bl[iy, ix], d * ground
ia, ib = dict(zip(B.bid, B.ia)), dict(zip(B.bid, B.ib))
sel = (dm < NEAR) & (town_id > 0) & (nb > 0)
base = pd.DataFrame({"bid": nb[sel], "tid": town_id[sel]})
keep = ((base.tid == base.bid.map(ia)) | (base.tid == base.bid.map(ib))).values
base = base[keep]
base["side"] = np.where(base.tid == base.bid.map(ia), "a", "b")

rows, trows = [], []
for f in files:
    year = int(f.stem.split("_")[1])
    v = rasterio.open(f).read(1).astype(float)
    v[v > 100] = np.nan
    df = base.assign(tcc=v[sel][keep]).dropna()
    g = df.groupby(["bid", "side"]).tcc.mean().unstack()
    for bid, r in g.iterrows():
        rows.append(dict(year=year, bid=bid, a=r.get("a"), b=r.get("b")))
    tv = pd.DataFrame({"tid": town_id.ravel(), "tcc": v.ravel()}).query("tid > 0").dropna()
    for tid, m in tv.groupby("tid").tcc.mean().items():
        trows.append(dict(year=year, town=towns.town[tid - 1], canopy=m))
Y = pd.DataFrame(rows).merge(B[["bid", "town_a", "town_b"]], on="bid")
Y["gap_pts"] = (Y.a - Y.b).abs()
Y.round(2).to_csv(out / "canopy_border_years.csv", index=False)
T = pd.DataFrame(trows)
T.round(2).to_csv(out / "canopy_town_years.csv", index=False)

pd.set_option("display.width", 250)
w = Y.pivot_table(index=["town_a", "town_b"], columns="year", values="gap_pts")
print(w[[1985, 1995, 2005, 2015, 2025]].round(1).sort_values(2025, ascending=False).to_string())
print(T.pivot_table(index="town", columns="year", values="canopy")[[1985, 2005, 2025]].round(1)
      .sort_values(2025).to_string())
