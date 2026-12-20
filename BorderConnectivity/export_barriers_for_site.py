"""Export barrier_compare.py's results for the site's "Borders vs highways" page.

Usage: python export_barriers_for_site.py <analysis output dir> <essexcountyatlas folder>
Writes data/essex-barrier-pieces.geojson: one line per ~400 m piece of a town
border or highway, with
  kind        border | highway
  name        "Irvington | Maplewood" or "Garden State Parkway"
  place       for highways, the town(s) the piece runs through
  category    what most of its sample pairs crossed (border only, highway only,
              border and highway)
  detour      median walking detour across it
  control     median detour of the same walks 550 m to either side
  excess      detour / control (1.0 = no harder to cross than nearby streets);
              -1 where fewer than 2 samples or controls
  crossings_per_km   walkable streets/paths crossing it per km
  samples
"""
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np

out, site = Path(sys.argv[1]), Path(sys.argv[2])
p = gpd.read_file(out / "barrier_pieces.gpkg")
ok = (p.samples >= 2) & p.control_detour.notna()
p["excess"] = np.where(ok, p.excess, -1).round(2)
p["detour"] = p.detour.round(2)
p["control"] = p.control_detour.round(2)
p["crossings_per_km"] = p.crossings_per_km.round(1)
p["place"] = p.town.fillna("")
p["title"] = np.where(p.kind == "border", "Border: " + p["name"],
                      p["name"] + np.where(p.place != "", " in " + p.place, ""))


def describe(r):
    if r.excess < 0:
        return "Too few streets on both sides to measure"
    pct = round((r.excess - 1) * 100)
    word = (f"{pct}% longer than" if pct > 0 else f"{-pct}% shorter than" if pct < 0
            else "the same as")
    return f"Walks across: {word} nearby walks that cross nothing ({r.detour} vs {r.control})"


p["display"] = [describe(r) for r in p.itertuples()]
p["detail"] = [f"{r.crossings_per_km} street or path crossings per km; {r.samples} sample walks"
               for r in p.itertuples()]
cols = ["kind", "name", "place", "category", "detour", "control", "excess",
        "crossings_per_km", "samples", "title", "display", "detail", "geometry"]
g = p[cols].to_crs(4326)
g["geometry"] = g.geometry.simplify(0.00003)
g.to_file(site / "data" / "essex-barrier-pieces.geojson", driver="GeoJSON", COORDINATE_PRECISION=5)
print(g.groupby("kind").excess.describe())
