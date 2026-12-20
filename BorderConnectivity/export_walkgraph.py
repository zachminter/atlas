"""Write the Essex walking network as compact JSON for the in-browser Route and
Walkshed tool on the site's Borders page.

Usage: python export_walkgraph.py <tiger_cousub.shp> <analysis output dir> <site data dir>

Output data/essex-walk-graph.json:
  scale  coordinates are lon/lat * scale, rounded to integers
  x, y   node coordinates
  u, v   edge end nodes (indices into x/y); len = edge length in decimetres
  g      {edge index: [x1, y1, x2, y2, ...]} inner points of curved edges,
         in the u -> v direction
  hx     {edge index: road index} edges that cross a highway (bridge,
         underpass or crosswalk over a motorway)
  roads  highway names for hx
Only the largest connected piece of the walk network is kept (the rest are
unconnected footpath fragments).
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
from shapely import STRtree
from shapely.ops import unary_union

CRS = 32618
SCALE = 100000
cous, src, dst = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ox.settings.use_cache = True
ox.settings.cache_folder = str(src / "osm_cache")

cs = gpd.read_file(cous)
essex = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].to_crs(CRS).union_all()
area_ll = gpd.GeoSeries([essex.buffer(1500)], crs=CRS).to_crs(4326).iloc[0]
Gw = ox.graph_from_polygon(area_ll, network_type="walk", retain_all=True)
Gd = ox.graph_from_polygon(area_ll, network_type="drive", retain_all=True)

G = ox.convert.to_undirected(Gw)
G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
nodes = list(G.nodes)
idx = {n: i for i, n in enumerate(nodes)}
x = [round(G.nodes[n]["x"] * SCALE) for n in nodes]
y = [round(G.nodes[n]["y"] * SCALE) for n in nodes]

# one edge per node pair (the shortest), with its geometry
best = {}
for a, b, d in G.edges(data=True):
    k = (min(idx[a], idx[b]), max(idx[a], idx[b]))
    if k[0] == k[1]:
        continue
    if k not in best or d["length"] < best[k][1]["length"]:
        best[k] = ((idx[a], idx[b]), d)

# motorways, to flag the walk edges that cross them
ROADS = [("NJTP", "New Jersey Turnpike"), ("GSP", "Garden State Parkway"), ("I 280", "I-280"),
         ("I 78", "I-78"), ("I 80", "I-80"), ("I 95", "I-95"), ("NJ 21", "Route 21"),
         ("NJ 24", "Route 24"), ("US 1", "US 1/9"), ("US 22", "US 22")]


def road_name(ref):
    ref = " / ".join(ref) if isinstance(ref, list) else str(ref)
    for code, label in ROADS:
        if code in ref:
            return label
    return "a highway"


ed = ox.graph_to_gdfs(Gd, nodes=False)
ed["hw"] = ed["highway"].apply(lambda h: h[0] if isinstance(h, list) else h)
mw = ed[ed["hw"] == "motorway"]
mw_names = [road_name(r) for r in mw.get("ref", [None] * len(mw))]
tree = STRtree(list(mw.geometry))
roads, road_idx = [], {}

U, V, L, g, hx = [], [], [], {}, {}
for (a, b), d in best.values():
    e = len(U)
    U.append(a); V.append(b); L.append(round(d["length"] * 10))
    geom = d.get("geometry")
    if geom is not None:
        coords = list(geom.coords)
        # store inner points in the a -> b direction
        if np.hypot(coords[0][0] - G.nodes[nodes[a]]["x"], coords[0][1] - G.nodes[nodes[a]]["y"]) > \
           np.hypot(coords[-1][0] - G.nodes[nodes[a]]["x"], coords[-1][1] - G.nodes[nodes[a]]["y"]):
            coords = coords[::-1]
        inner = coords[1:-1]
        if inner:
            g[e] = [v for c in inner for v in (round(c[0] * SCALE), round(c[1] * SCALE))]
        line = geom
    else:
        from shapely.geometry import LineString
        line = LineString([(G.nodes[nodes[a]]["x"], G.nodes[nodes[a]]["y"]),
                           (G.nodes[nodes[b]]["x"], G.nodes[nodes[b]]["y"])])
    hits = tree.query(line, predicate="crosses")
    if len(hits):
        name = mw_names[hits[0]]
        if name not in road_idx:
            road_idx[name] = len(roads); roads.append(name)
        hx[e] = road_idx[name]

out = {"scale": SCALE, "x": x, "y": y, "u": U, "v": V, "len": L, "g": g, "hx": hx, "roads": roads}
path = dst / "essex-walk-graph.json"
path.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"{len(x):,} nodes, {len(U):,} edges, {len(g):,} curved, {len(hx):,} highway crossings "
      f"({', '.join(roads)}); {path.stat().st_size / 1e6:.1f} MB")
