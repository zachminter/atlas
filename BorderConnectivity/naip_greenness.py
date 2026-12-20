"""Street greenness in Essex County from NAIP 2025 aerial imagery.

NDVI = (NIR - red) / (NIR + red), from the 4-band NAIP images (red = band 1,
near-infrared = band 4), read at 1.2 m (the images' first overview; full
resolution is 0.6 m) from Microsoft's Planetary Computer.

For every street in streets_detour.gpkg (from within_town.py), within 20 m
of the street centreline:
  ndvi_mean    mean NDVI
  green_share  share of pixels with NDVI above GREEN (vegetation: trees,
               grass, gardens; NDVI cannot tell trees from grass)

Usage: python naip_greenness.py <tiger_cousub.shp> <analysis output dir>
Writes <out>/naip/ (per-image NDVI), <out>/essex_ndvi_2025.tif and
<out>/streets_green.gpkg.
"""
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import planetary_computer
import pystac_client
import rasterio
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterstats import zonal_stats

YEAR = 2025
FACTOR = 2           # read at 1/2 resolution: 1.2 m
BUFFER = 20          # m each side of the street centreline
GREEN = 0.2          # NDVI above this counts as vegetation
NODATA = -128        # NDVI stored as int8, NDVI * 100

cous, out = Path(sys.argv[1]), Path(sys.argv[2])
tiles_dir = out / "naip"
tiles_dir.mkdir(parents=True, exist_ok=True)
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

cs = gpd.read_file(cous)
essex = cs[cs["COUNTYFP"] == "013"].to_crs(4326).union_all()
cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1",
                                modifier=planetary_computer.sign_inplace)
items = [i for i in cat.search(collections=["naip"], intersects=essex.buffer(0.01).__geo_interface__).items()
         if int(i.properties["naip:year"]) == YEAR]
log(f"{len(items)} NAIP {YEAR} images, flown {sorted({i.datetime.date().isoformat() for i in items})}")

# --- NDVI per image -----------------------------------------------------------
paths = []
for k, item in enumerate(items):
    path = tiles_dir / f"{item.id}_ndvi.tif"
    paths.append(path)
    if path.exists():
        continue
    with rasterio.open(item.assets["image"].href) as src:
        h, w = src.height // FACTOR, src.width // FACTOR
        red, nir = src.read([1, 4], out_shape=(2, h, w), resampling=Resampling.average).astype("float32")
        valid = (red + nir) > 0
        ndvi = np.where(valid, (nir - red) / np.maximum(nir + red, 1), np.nan)
        data = np.where(valid, np.clip(np.round(ndvi * 100), -100, 100), NODATA).astype("int8")
        transform = src.transform * src.transform.scale(src.width / w, src.height / h)
        profile = dict(driver="GTiff", height=h, width=w, count=1, dtype="int8", crs=src.crs,
                       transform=transform, nodata=NODATA, compress="deflate", tiled=True)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
    log(f"  {k + 1}/{len(items)} {item.id} ({item.datetime.date()})")

mosaic_path = out / f"essex_ndvi_{YEAR}.tif"
if not mosaic_path.exists():
    log("mosaicking")
    arr, transform = merge([str(p) for p in paths], nodata=NODATA)
    with rasterio.open(paths[0]) as s:
        crs = s.crs
    with rasterio.open(mosaic_path, "w", driver="GTiff", height=arr.shape[1], width=arr.shape[2],
                       count=1, dtype="int8", crs=crs, transform=transform, nodata=NODATA,
                       compress="deflate", tiled=True, BIGTIFF="IF_SAFER") as dst:
        dst.write(arr[0], 1)

# --- Per street ----------------------------------------------------------------
with rasterio.open(mosaic_path) as src:
    crs = src.crs
streets = gpd.read_file(out / "streets_detour.gpkg")
buf = streets.to_crs(crs).buffer(BUFFER, cap_style="flat")
log(f"zonal stats for {len(streets):,} streets")


def green(x):
    v = x.compressed() if hasattr(x, "compressed") else x
    return float((v > GREEN * 100).mean()) if v.size else np.nan


stats = zonal_stats(list(buf), str(mosaic_path), stats=["mean", "count"],
                    add_stats={"green": green}, nodata=NODATA)
streets["ndvi_mean"] = [s["mean"] / 100 if s["mean"] is not None else np.nan for s in stats]
streets["green_share"] = [s["green"] for s in stats]
streets["pixels"] = [s["count"] for s in stats]
streets.to_file(out / "streets_green.gpkg", driver="GPKG")
log(f"done: median NDVI {streets['ndvi_mean'].median():.2f}, "
    f"median green share {streets['green_share'].median():.2f}")
print(streets.groupby("town").apply(lambda q: np.average(q["green_share"].fillna(0), weights=q["len"]),
                                    include_groups=False).sort_values().round(2).to_string())
