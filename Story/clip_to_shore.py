"""Clip the site's map data to Essex County's shoreline.

Usage: python clip_to_shore.py <essexcountyatlas>

Census tracts and town polygons follow legal borders, which run out into the
Passaic River and Newark Bay. This cuts the county's water
(data/essex-water-cover.geojson) out of every fill layer and every town-border
line, so the basemap's own water shows through and everything stops at the shore.

Left alone on purpose:
  - roads, streets and highways (bridges cross the water and must stay whole);
  - points and labels;
  - the outside-NJ mask, the water cover itself and the shoreline outline.

Each feature keeps its properties and id; only its geometry changes, and a
feature that lies wholly in the water is dropped. Safe to run again. Re-run it
after any script rewrites a data file (build_parts123_data.py, build_part4.py).
"""
import json
import sys
from pathlib import Path

from shapely.geometry import mapping, shape
from shapely.ops import unary_union

SITE = Path(sys.argv[1]).resolve()
D = SITE / "data"

POLYGON_FILES = [
    "essex-access-bg", "essex-canopy-towns", "essex-fiscal-towns", "essex-municipalities",
    "essex-redlining", "essex-town-connectivity", "part1-founded", "part1-lineage",
    "part2-highway-band", "story-majority", "story-springfield-tracts", "translucent-friends",
    *[f"essex-{k}-{y}" for k in ("edu", "income", "tracts", "population") for y in range(1940, 2030, 10)],
    *[f"essex-population-tracts-{y}" for y in range(1970, 2030, 10)],
]
BORDER_LINE_FILES = [
    "essex-borders", "essex-borders-fiscal", "essex-canopy-borders", "essex-commute-barriers",
    "essex-fiscal-years", "essex-border-samples", "part4-borders",
]

water = unary_union([shape(f["geometry"]) for f in json.load(open(D / "essex-water-cover.geojson", encoding="utf8"))["features"]])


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


for names, kind in ((POLYGON_FILES, "polygon"), (BORDER_LINE_FILES, "line")):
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
            if not geom.is_valid:
                geom = geom.buffer(0) if kind == "polygon" else geom
            if not geom.intersects(water):
                out.append(f)
                continue
            new = keep(geom.difference(water), kind)
            if new is None:
                dropped += 1
                continue
            # Rounding to 6 decimals (~0.1 m) nudges a few shore points back over
            # the water line; ignore slivers under ~50 m2 (or ~2.5 m of line).
            lost = geom.area - new.area if kind == "polygon" else geom.length - new.length
            if lost < (5e-9 if kind == "polygon" else 3e-5):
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
