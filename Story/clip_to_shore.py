"""Clip the site's map data to the shoreline, so every map stops at the water.

Usage:
  python clip_to_shore.py <essexcountyatlas> [<tl_2023_34_cousub.shp> <areawater folder>]

With the two extra arguments it first (re)builds essex-water.geojson (next to
this script) from the Census TIGER area-water polygons (tl_2023_<county>_areawater)
for Essex and its neighbours 34003, 34017, 34031 and 34039 (the Passaic River
and Newark Bay are split between counties). It keeps only the shore: the
Passaic and Hackensack rivers, Newark Bay, and unnamed channels and port slips
joined to them, about 2.1 sq mi inside Essex. Inland reservoirs, lakes and ponds
are left filled.

Then it cuts that water out of, in place:
  - every fill layer (tracts and towns for every decade, redlining, friendships
    and the rest), the town shapes and the county outline;
  - every town-border line (against the water shrunk by ~15 m, so lines that
    run along the shore survive).
Land outside Essex is kept: some maps show neighbouring towns and ZIP codes.

Left alone on purpose: roads, streets and highways (bridges cross the water),
points and labels, and the outside-NJ mask.

Each feature keeps its properties and id; only its geometry changes. A
feature wholly in the water is dropped. Safe to run again. Re-run it after any
script rewrites a data file (build_parts123_data.py, build_part4.py).
"""
import glob
import json
import sys
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

SITE = Path(sys.argv[1]).resolve()
D = SITE / "data"
WATER = Path(__file__).resolve().parent / "essex-water.geojson"
SHORE_WATER = ["Passaic Riv", "Newark Bay", "Hackensack Riv"]

if len(sys.argv) == 4:
    import geopandas as gpd
    import pandas as pd
    ft = 3424  # NJ State Plane, feet
    towns = gpd.read_file(sys.argv[2])
    towns = towns[(towns.STATEFP == "34") & (towns.COUNTYFP == "013")].to_crs(ft)
    full = towns.union_all()
    water = pd.concat([gpd.read_file(f).to_crs(ft) for f in glob.glob(str(Path(sys.argv[3]) / "*_areawater.shp"))])
    water = water[water.intersects(full.buffer(30000))]
    # Only the shore: the rivers and bay, plus unnamed channels and port slips
    # joined to them. Inland reservoirs, lakes, ponds and brooks stay filled.
    named = water[water.FULLNAME.isin(SHORE_WATER)]
    joined = water[water.FULLNAME.isna() & water.intersects(named.union_all().buffer(20))]
    water = pd.concat([named, joined]).union_all()
    print(f"Essex land: {full.difference(water).area / 27878400:.2f} sq mi (Census ALAND {towns.ALAND.sum() / 2589988.11:.2f})")
    gpd.GeoSeries([water], crs=ft).to_crs(4326).to_file(WATER, driver="GeoJSON", COORDINATE_PRECISION=6)

water = unary_union([shape(f["geometry"]) for f in json.load(open(WATER, encoding="utf8"))["features"]])
water_lines = water.buffer(-0.00015)  # ~15 m in from the shore

POLYGON_FILES = [
    "essex-access-bg", "essex-canopy-towns", "essex-fiscal-towns", "essex-municipalities",
    "essex-municipalities-land", "essex-county-shoreline",
    "essex-redlining", "essex-town-connectivity", "part1-founded", "part1-lineage",
    "part2-highway-band", "story-majority", "story-springfield-tracts", "translucent-friends",
    *[f"essex-{k}-{y}" for k in ("edu", "income", "tracts", "population") for y in range(1940, 2030, 10)],
    *[f"essex-population-tracts-{y}" for y in range(1970, 2030, 10)],
]
BORDER_LINE_FILES = [
    "essex-borders", "essex-borders-fiscal", "essex-canopy-borders", "essex-commute-barriers",
    "essex-fiscal-years", "essex-border-samples", "part4-borders",
]


def rnd(o):
    if isinstance(o, float):
        return round(o, 6)
    if isinstance(o, (list, tuple)):
        return [rnd(x) for x in o]
    return o


def keep(geom, kind):
    """The parts of geom of the wanted kind (polygons or lines), or None."""
    if geom.is_empty:
        return None
    want = ("Polygon", "MultiPolygon") if kind == "polygon" else ("LineString", "MultiLineString")
    if geom.geom_type in want:
        return geom
    parts = [g for g in getattr(geom, "geoms", []) if g.geom_type in want]
    return unary_union(parts) if parts else None


for names, kind, mask in ((POLYGON_FILES, "polygon", water), (BORDER_LINE_FILES, "line", water_lines)):
    for name in names:
        p = D / f"{name}.geojson"
        if not p.exists():
            continue
        g = json.load(open(p, encoding="utf8"))
        out, cut, dropped = [], 0, 0
        for f in g["features"]:
            if not f.get("geometry"):
                out.append(f)
                continue
            geom = shape(f["geometry"])
            if kind == "polygon" and not geom.is_valid:
                geom = geom.buffer(0)
            if not geom.intersects(mask):
                out.append(f)
                continue
            try:
                new = keep(geom.difference(mask), kind)
            except Exception:  # a self-touching shape: repair it, then cut
                new = keep(geom.buffer(0).difference(mask), kind) if kind == "polygon" else keep(geom.difference(mask.buffer(0)), kind)
            if new is None:
                dropped += 1
                continue
            # Rounding to 6 decimals (~0.1 m) nudges a few shore points back over
            # the water line; ignore slivers under ~100 m2 (or ~2.5 m of line).
            lost = geom.area - new.area if kind == "polygon" else geom.length - new.length
            if lost < (1e-8 if kind == "polygon" else 3e-5):
                out.append(f)  # already clipped
                continue
            m = mapping(new)
            f["geometry"] = {"type": m["type"], "coordinates": rnd(m["coordinates"])}
            out.append(f)
            cut += 1
        g["features"] = out
        if cut or dropped:
            p.write_text(json.dumps(g, separators=(",", ":")), encoding="utf8")
        print(f"{name}: {cut} clipped, {dropped} dropped (all water)")
