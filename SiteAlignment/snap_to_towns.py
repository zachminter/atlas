"""Snap the site's fill layers to the town lines, so colours end exactly on
the borders the maps draw.

Census tracts from older censuses, block groups and ZIP code areas were drawn
on different base maps from the town boundaries, so their edges wander up to
a few hundred feet either side of the town lines. On the maps this shows as
slivers of one town's colour inside the next town. This script redraws each
shape's outline (the data values are untouched):

  1. Cut every shape at the town lines.
  2. Keep each piece that is a real part of the shape: at least KEEP_SHARE of
     the shape, or at least 20% of the town it falls in (so a small town that
     shares a ZIP code with a bigger one keeps its colour). Smaller pieces are
     slivers and are dropped.
  3. Inside each town, give the leftover gaps to the neighbouring kept piece
     that shares the longest edge with them: always where the gap was covered
     before (a dropped sliver), and only for thin gaps where it was not (the
     space between a tract's edge and the town line). Real holes, such as
     water or land no tract covered, stay empty.
  4. Glue each shape's pieces back together.

The town lines are data/essex-municipalities.geojson for Essex and the TIGER
2023 county subdivisions (BorderConnectivity/output/towns.geojson) for the
neighbouring towns, the same lines the site draws.

Run it after any script that rewrites one of the files below, since those
scripts write the unsnapped shapes:
  python snap_to_towns.py <essexcountyatlas> <BorderConnectivity/output/towns.geojson> [file ...]
"""
import sys
import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

warnings.filterwarnings("ignore")
SITE, NEIGHBOURS = Path(sys.argv[1]), Path(sys.argv[2])
D = SITE / "data"
FT = 3424          # NJ State Plane, feet
SLIVER_FT = 60     # a gap thinner than this (average width) counts as a sliver

YEARS = [1940, 1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020]
FILES = ([f"essex-tracts-{y}.geojson" for y in YEARS]
         + [f"essex-edu-{y}.geojson" for y in YEARS]
         + [f"essex-income-{y}.geojson" for y in YEARS]
         + [f"essex-population-tracts-{y}.geojson" for y in YEARS[3:]]
         + ["story-majority.geojson", "story-springfield-tracts.geojson",
            "essex-commute-tracts.geojson", "essex-access-bg.geojson"])
ZIP_FILES = ["essex-sci-zips.geojson", "translucent-friends.geojson"]


def reference_towns():
    essex = gpd.read_file(D / "essex-municipalities.geojson").to_crs(FT)
    essex = essex.rename(columns={"BASENAME": "town"})[["town", "geometry"]]
    nb = gpd.read_file(NEIGHBOURS).to_crs(FT)
    nb = nb[~nb.town.isin(essex.town) & (nb.town != "City of Orange")]
    t = pd.concat([essex, nb[["town", "geometry"]]], ignore_index=True)
    t["geometry"] = t.geometry.make_valid().buffer(0)
    # Neighbouring towns must not overlap Essex: Essex lines win.
    ess = essex.union_all()
    t.loc[len(essex):, "geometry"] = t.loc[len(essex):].geometry.difference(ess)
    return gpd.GeoDataFrame(t, crs=FT)


def polys(g):
    """Keep only the polygon parts of a geometry."""
    parts = [p for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.union_all(parts) if parts else shapely.Polygon()


def snap(g, towns, keep_share, fill_all=False):
    g = g.reset_index(drop=True)
    geom = g.geometry.to_crs(FT).make_valid().buffer(0)
    shapes = gpd.GeoDataFrame({"sid": range(len(g))}, geometry=geom, crs=FT)
    covered = shapes.union_all()
    area_all = towns.union_all()

    pieces = gpd.overlay(shapes, towns, how="intersection", keep_geom_type=True)
    pieces["a"] = pieces.area
    pieces = pieces[pieces.a > 1]
    tot = pieces.groupby("sid").a.transform("sum")
    town_area = pieces.town.map(towns.set_index("town").area)
    biggest = pieces.a == pieces.groupby("sid").a.transform("max")
    keep = (pieces.a >= keep_share * tot) | (pieces.a >= 0.2 * town_area) | biggest
    kept = pieces[keep].copy()

    out = {i: [] for i in range(len(g))}
    for r in kept.itertuples():
        out[r.sid].append(r.geometry)

    # Fill the gaps inside each town.
    for t in towns.itertuples():
        mine = kept[kept.town == t.town]
        if mine.empty:
            continue
        rem = t.geometry.difference(mine.union_all())
        for p in shapely.get_parts(rem):
            if p.geom_type != "Polygon" or p.area < 1:
                continue
            was_covered = p.intersection(covered).area > 0.5 * p.area
            thin = 2 * p.area / p.length < SLIVER_FT
            if not (was_covered or thin or fill_all):
                continue
            touch = mine[mine.distance(p) < 1]
            if touch.empty:
                if not (was_covered or fill_all):
                    continue
                touch = mine.iloc[[int(np.argmin(mine.distance(p)))]]
            edge = touch.geometry.apply(lambda k: p.boundary.intersection(k.buffer(1)).length)
            out[touch.sid.iloc[int(np.argmax(edge.values))]].append(p)

    # Parts of a shape outside every reference town stay as they were.
    outside = shapes.geometry.difference(area_all)
    new = []
    for i in range(len(g)):
        parts = out[i] + ([outside.iloc[i]] if outside.iloc[i].area > 1 else [])
        new.append(polys(shapely.union_all(parts)).buffer(0) if parts else shapes.geometry.iloc[i])
    res = g.copy()
    res["geometry"] = gpd.GeoSeries(new, crs=FT).to_crs(4326).values
    geoms = shapely.make_valid(np.asarray(res.geometry.values))
    geoms = shapely.make_valid(shapely.set_precision(geoms, 0.00001))
    res["geometry"] = [polys(x) for x in geoms]
    return gpd.GeoDataFrame(res, geometry="geometry", crs=4326)


def edge_offset(g, towns):
    """90th percentile distance (ft) from shape edges near a town line to that line."""
    segs = shapely.get_parts(shapely.line_merge(towns.boundary.union_all()))
    tree = shapely.STRtree(segs)
    L = shapely.get_parts(g.to_crs(FT).boundary.union_all())
    pts = np.concatenate([shapely.line_interpolate_point(l, np.arange(0, l.length, 100)) for l in L if l.length])
    _, d = tree.query_nearest(pts, return_distance=True, all_matches=False)
    near = d[d < 400]
    return float(np.percentile(near, 90)) if len(near) else 0.0


towns = reference_towns()
# Optional: name files to snap only those.
ONLY = set(sys.argv[3:])
for name, share in [(f, 0.05) for f in FILES] + [(f, 0.2) for f in ZIP_FILES]:
    f = D / name
    if not f.exists() or (ONLY and name not in ONLY):
        continue
    g = gpd.read_file(f)
    before = edge_offset(g, towns)
    # ZIP areas have holes where there are no addresses: fill them from the
    # neighbouring ZIP in the same town. Other layers keep real holes (the port).
    s = snap(g, towns, share, fill_all=name in ZIP_FILES)
    after = edge_offset(s, towns)
    kb0 = f.stat().st_size // 1024
    s.to_file(f, driver="GeoJSON")
    print(f"{name}: {len(s)} shapes, edge offset p90 {before:.0f} ft -> {after:.0f} ft, "
          f"{kb0} -> {f.stat().st_size // 1024} KB")
