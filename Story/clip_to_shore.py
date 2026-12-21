"""Clip the site's map data to the shoreline, so every map stops at the water.

Usage:
  python clip_to_shore.py <essexcountyatlas> [<tl_2023_34_cousub.shp> <areawater folder> <ShorelinePolygon.shp>]

With the three extra arguments it first (re)builds essex-water.geojson (next to
this script) for the area the maps show (74.70-73.85 W, 40.50-41.15 N), as the
union of:
  - Census TIGER area water (tl_2023_<county>_areawater: NJ 34003, 34013,
    34017, 34023, 34027, 34031, 34035, 34039; NY 36005, 36047, 36061, 36081,
    36085), keeping only the shore: the ocean, bays, kills, channels and big
    rivers in SHORE_WATER, plus unnamed channels and port slips joined to them;
  - atlas/ShorelineClip/ShorelinePolygon.shp, New Jersey's land: inside New
    Jersey (TIGER county subdivisions), whatever it doesn't count as land is
    coastal water. It has no lake holes, and it treats the Passaic as land, so
    the TIGER rivers are still needed.
Inland reservoirs, lakes, ponds and brooks are left filled.

Then it cuts that water out of, in place:
  - every fill layer (tracts and towns for every decade, redlining, friendships
    and the rest), the town shapes and the county outline;
  - every town-border line (against the water shrunk by ~15 m, so lines that
    run along the shore survive).
Land outside Essex is kept: some maps show neighbouring towns and New Jersey
and New York ZIP codes.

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
SHORE_WATER = [
    "Atlantic Ocean", "Lower New York Bay", "New York Bay", "Upper New York Bay", "Raritan Bay", "Newark Bay",
    "Jamaica Bay", "Gravesend Bay", "Flushing Bay", "Island Chnnl", "Rockaway Inlt", "Gerritsen Inlt",
    "Arthur Kill", "Kill Van Kull", "Hudson Riv", "East Riv", "Harlem Riv", "Bronx Riv",
    "Passaic Riv", "Hackensack Riv", "Raritan Riv",
]

if len(sys.argv) == 5:
    import geopandas as gpd
    import pandas as pd
    from shapely.geometry import box
    ft = 3424  # NJ State Plane, feet
    ext = gpd.GeoSeries([box(-74.70, 40.50, -73.85, 41.15)], crs=4326).to_crs(ft).iloc[0]
    towns = gpd.read_file(sys.argv[2]).to_crs(ft)
    essex = towns[(towns.STATEFP == "34") & (towns.COUNTYFP == "013")]
    tiger = pd.concat([gpd.read_file(f) for f in glob.glob(str(Path(sys.argv[3]) / "*_areawater.shp"))]).to_crs(ft)
    tiger = tiger[tiger.intersects(ext)]
    named = tiger[tiger.FULLNAME.isin(SHORE_WATER)]
    joined = tiger[tiger.FULLNAME.isna() & tiger.intersects(named.union_all().buffer(20))]
    nj_land = gpd.read_file(sys.argv[4]).to_crs(ft)
    nj_land = nj_land[nj_land.intersects(ext)].make_valid().union_all()
    nj = towns[(towns.STATEFP == "34") & towns.intersects(ext)].union_all().intersection(ext)
    water = pd.concat([named, joined]).union_all().union(nj.difference(nj_land)).intersection(ext)
    print(f"Essex land: {essex.union_all().difference(water).area / 27878400:.2f} sq mi (Census ALAND {essex.ALAND.sum() / 2589988.11:.2f})")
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
