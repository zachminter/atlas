"""Thesis step 3: are highways harsher barriers than town borders?

Town borders and highways are measured the same way, on the same
OpenStreetMap walk network:

  * Every barrier line is cut into ~400 m pieces. Every 100 m along a piece,
    two points are placed 200 m out on opposite sides (350 m if no street is
    within reach at 200 m), snapped to the walk network.
  * Detour = walking distance / straight-line distance between the two points
    (capped at 5; no path counts as 5).
  * Crossings per km = places where a walkable street or path crosses the line
    (crossings closer than 30 m count once, e.g. two sidewalks of one street).

Barriers
  town borders  every border between two Essex County towns (TIGER 2023)
  highways      the limited-access roads (kind "highway") in the atlas's
                MajorRoadways selection (essexcountyatlas/data/essex-roads-opened.geojson)

Each sample pair is put in one category by what its straight line crosses:
  "border only"          a town border, no highway
  "highway only"         a highway inside one town, no town border
  "border and highway"   both (the highway runs on or near the border)
Pairs that cross a river are dropped (they measure the river). Pairs that
also cross a railway are kept but flagged, and summarised separately.

Control: the street grid itself makes walks longer or shorter (suburban hills
and cul-de-sacs vs a city grid). So for every sample, the same pair (same
length and direction) is also measured CONTROL_SHIFT m to each side, where it
crosses no border, highway, river or railway. Each barrier's "excess detour"
is its median detour divided by the median of its own controls.

Usage:
  python barrier_compare.py <tl_2023_34_cousub.shp> <essex-roads-opened.geojson> <output_dir>
output_dir is the one border_connectivity.py used (its osm_cache is reused).
Writes barrier_pieces.gpkg, barrier_pairs.gpkg, barrier_compare_summary.csv,
barrier_compare_places.csv.
"""
import sys
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.ops import linemerge, substring, unary_union

CRS = 32618
PIECE = 400            # m
STEP = 100             # m between sample pairs
OFFSETS = (200, 350)   # m out on each side (350 only if no street at 200)
SNAP_MAX = 80          # m
CAP = 5.0
MIN_E = 150            # m: drop pairs whose snapped points ended up this close
CLUSTER = 30           # m: crossings closer than this count once
CONTROL_SHIFT = 550    # m: control pairs sit this far to each side of the barrier

cous, roads_path, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ox.settings.use_cache = True
ox.settings.cache_folder = str(out / "osm_cache")
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

# --- Towns, network (same download area as border_connectivity.py) ----------
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns.to_crs(CRS)[["town", "geometry"]].reset_index(drop=True)
essex = towns.union_all()
area_ll = gpd.GeoSeries([essex.buffer(1500)], crs=CRS).to_crs(4326).iloc[0]

log("loading walk network (from cache)")
Gw = ox.project_graph(ox.graph_from_polygon(area_ll, network_type="walk", retain_all=True), to_crs=CRS)
Gu = ox.convert.to_undirected(Gw)
ids = np.array(list(Gu.nodes))
pos = {n: i for i, n in enumerate(ids)}
xy = np.array([[Gu.nodes[n]["x"], Gu.nodes[n]["y"]] for n in ids])
best = {}
for u, v, d in Gu.edges(data=True):
    k = (min(pos[u], pos[v]), max(pos[u], pos[v]))
    best[k] = min(best.get(k, np.inf), max(d["length"], 0.01))
r_, c_ = np.array([k[0] for k in best]), np.array([k[1] for k in best])
l_ = np.array(list(best.values()))
A = coo_matrix((np.r_[l_, l_], (np.r_[r_, c_], np.r_[c_, r_])), shape=(len(ids),) * 2).tocsr()
_, lab = connected_components(A, directed=False)
main_idx = np.flatnonzero(lab == np.bincount(lab).argmax())
tree = cKDTree(xy[main_idx])
walk_edges = ox.graph_to_gdfs(Gu, nodes=False).reset_index()
walk_edges = walk_edges[walk_edges.intersects(essex.buffer(500))]
log(f"walk graph: {len(main_idx):,} nodes in the main network")


def snap(pts):
    d, i = tree.query(pts)
    return np.where(d <= SNAP_MAX, main_idx[i], -1)


log("rivers and railways (OSM)")
feat = lambda tags: ox.features_from_polygon(area_ll, tags).to_crs(CRS)
rv = feat({"waterway": ["river"]})
rivers = unary_union(list(rv.geometry[rv.geom_type.isin(["LineString", "MultiLineString"])]))
rl = feat({"railway": ["rail"]})
rl = rl[rl.geom_type.isin(["LineString", "MultiLineString"])]
if "service" in rl:
    rl = rl[rl["service"].isna()]  # main lines, not sidings and yards
rail = unary_union(list(rl.geometry))

# --- Barrier lines -----------------------------------------------------------
roads = gpd.read_file(roads_path).to_crs(CRS)
hw = roads[roads["kind"] == "highway"]
hw_all = unary_union(list(hw.geometry))
borders_all = unary_union([g.boundary for g in towns.geometry])

border_lines = []
for i in range(len(towns)):
    for j in range(i + 1, len(towns)):
        a, b = towns.geometry[i], towns.geometry[j]
        if not a.buffer(1).intersects(b):
            continue
        shared = a.boundary.intersection(b.buffer(2))
        shared = linemerge(shared) if shared.geom_type == "MultiLineString" else shared
        for ln in getattr(shared, "geoms", [shared]):
            if ln.geom_type == "LineString" and ln.length > 50:
                border_lines.append(("border", f"{towns.town[i]} | {towns.town[j]}", ln))

hw_merged = linemerge(hw_all)
hw_lines = [ln for ln in getattr(hw_merged, "geoms", [hw_merged])
            if ln.length > 50 and ln.intersects(essex)]


def cut(ln):
    n = max(1, int(round(ln.length / PIECE)))
    return [substring(ln, ln.length * k / n, ln.length * (k + 1) / n) for k in range(n)]


pieces = [(k, name, p) for k, name, ln in border_lines for p in cut(ln)]
hp = sorted((p for ln in hw_lines for p in cut(ln)), key=lambda g: -g.length)
kept = []
for p in hp:  # one of each pair of carriageways
    mid = p.interpolate(0.5, normalized=True)
    if p.length < 100 or not mid.within(essex.buffer(50)) or any(q.distance(mid) < 70 for q in kept):
        continue
    kept.append(p)
hw_sidx = hw.sindex
for p in kept:
    near = hw.iloc[hw_sidx.query(p.buffer(40), predicate="intersects")]
    road = near["road"].mode().iloc[0] if len(near) else "Highway"
    pieces.append(("highway", road, p))
log(f"pieces: {sum(k == 'border' for k, _, _ in pieces)} border, {len(kept)} highway")

# --- Sample pairs ---------------------------------------------------------------
town_sidx = towns.sindex


def town_at(pt):
    hit = towns.iloc[town_sidx.query(pt, predicate="within")]
    return hit.town.iloc[0] if len(hit) else None


pair_rows, piece_rows = [], []
for pid, (kind, name, p) in enumerate(pieces):
    pairs, controls = [], []
    for dist in np.arange(STEP / 2, p.length, STEP):
        c = p.interpolate(dist)
        c1, c2 = p.interpolate(max(dist - 10, 0)), p.interpolate(min(dist + 10, p.length))
        dx, dy = c2.x - c1.x, c2.y - c1.y
        nrm = np.hypot(dx, dy) or 1
        for off in OFFSETS:
            ox_, oy_ = -dy / nrm * off, dx / nrm * off
            a_, b_ = snap(np.array([(c.x + ox_, c.y + oy_), (c.x - ox_, c.y - oy_)]))
            if a_ >= 0 and b_ >= 0:
                pairs.append((a_, b_))
                for side in (1, -1):
                    sx, sy = -dy / nrm * CONTROL_SHIFT * side, dx / nrm * CONTROL_SHIFT * side
                    ca, cb = snap(np.array([(c.x + sx + ox_, c.y + sy + oy_),
                                            (c.x + sx - ox_, c.y + sy - oy_)]))
                    if ca >= 0 and cb >= 0:
                        controls.append((ca, cb))
                break
    # crossings of the line by walkable streets/paths
    hits = walk_edges[walk_edges.intersects(p)].geometry.intersection(p)
    pts = [g for h in hits for g in (getattr(h, "geoms", [h])) if g.geom_type == "Point"]
    clusters = []
    for q in pts:
        if all(q.distance(c) > CLUSTER for c in clusters):
            clusters.append(q)
    piece_rows.append(dict(pid=pid, kind=kind, name=name, length_m=p.length,
                           crossings=len(clusters), geometry=p))
    if not pairs:
        continue
    allp = pairs + controls
    src = np.array([a for a, _ in allp])
    D = dijkstra(A, directed=False, indices=src, limit=CAP * 2 * max(OFFSETS) * 1.5)
    for k, (s, t) in enumerate(allp):
        is_control = k >= len(pairs)
        e = float(np.hypot(*(xy[t] - xy[s])))
        if e < MIN_E:
            continue
        seg = shapely.LineString([xy[s], xy[t]])
        if seg.intersects(rivers):
            continue
        x_hw, x_border = seg.intersects(hw_all), seg.intersects(borders_all)
        if is_control:
            if not (x_hw or x_border or seg.intersects(rail)):
                pair_rows.append(dict(pid=pid, kind=kind, name=name, category="control",
                                      rail=False, town_a=town_at(shapely.Point(xy[s])),
                                      town_b=town_at(shapely.Point(xy[t])), straight_m=e,
                                      detour=min(D[k, t] / e, CAP), geometry=seg))
            continue
        ta, tb = town_at(shapely.Point(xy[s])), town_at(shapely.Point(xy[t]))
        if ta is None or tb is None:
            continue  # an end outside Essex
        cat = ("border and highway" if x_hw and x_border else
               "border only" if x_border else "highway only" if x_hw else "neither")
        pair_rows.append(dict(pid=pid, kind=kind, name=name, category=cat,
                              rail=seg.intersects(rail), town_a=ta, town_b=tb,
                              straight_m=e, detour=min(D[k, t] / e, CAP), geometry=seg))
    if pid % 100 == 0:
        log(f"  piece {pid} / {len(pieces)}")

pairs = gpd.GeoDataFrame(pair_rows, crs=CRS)
pcs = gpd.GeoDataFrame(piece_rows, crs=CRS)
ctrl = pairs[pairs.category == "control"]
med = pairs[pairs.category != "control"].groupby("pid").detour.median()
pcs["control_detour"] = pcs.pid.map(ctrl.groupby("pid").detour.median())
pcs["detour"] = pcs.pid.map(med)
pcs["samples"] = pcs.pid.map(pairs[pairs.category != "control"].groupby("pid").size()).fillna(0).astype(int)
pcs["crossings_per_km"] = pcs.crossings / (pcs.length_m / 1000)
pcs["excess"] = pcs.detour / pcs.control_detour
pcs["category"] = pcs.pid.map(pairs[pairs.category != "control"].groupby("pid").category.agg(lambda s: s.mode().iloc[0]))
pcs["town"] = [town_at(g.interpolate(0.5, normalized=True)) if k == "highway" else None
               for k, g in zip(pcs.kind, pcs.geometry)]

# --- Summaries -------------------------------------------------------------------
def summ(g):
    c = ctrl[ctrl.pid.isin(g.pid.unique())]
    return pd.Series(dict(pairs=len(g), median_detour=g.detour.median(),
                          control_pairs=len(c), control_median=c.detour.median(),
                          excess=g.detour.median() / c.detour.median(),
                          mean_detour=g.detour.mean(),
                          share_over_1_5=(g.detour > 1.5).mean(),
                          share_over_2=(g.detour > 2).mean()))


cats = ["border only", "highway only", "border and highway"]
p2 = pairs[pairs.category.isin(cats)]
S = pd.concat([
    p2[~p2.rail].groupby("category").apply(summ).assign(rail="no railway"),
    p2[p2.rail].groupby("category").apply(summ).assign(rail="also crosses a railway"),
]).reset_index()
cross = pcs.groupby("kind").apply(lambda g: g.crossings.sum() / (g.length_m.sum() / 1000))
S["crossings_per_km_all_pieces"] = S.category.map(
    {"border only": cross.get("border"), "highway only": cross.get("highway"),
     "border and highway": np.nan})
S.round(3).to_csv(out / "barrier_compare_summary.csv", index=False)
print(S.round(2).to_string())
print("crossings per km:", cross.round(1).to_dict())

# By place: each town border, and each highway within each town
pl = p2[~p2.rail].copy()
pl["place"] = np.where(pl.kind == "border", pl.name,
                       pl.name + " in " + np.where(pl.town_a == pl.town_b, pl.town_a,
                                                   pl.town_a + "/" + pl.town_b))
P = pl.groupby(["kind", "place", "category"]).apply(summ).reset_index()
P = P[P.pairs >= 5].sort_values("median_detour", ascending=False)
P.round(3).to_csv(out / "barrier_compare_places.csv", index=False)
print(P[P.place.str.contains("Irvington|Maplewood|East Orange|Glen Ridge|Millburn")]
      .round(2).to_string())

pcs.to_file(out / "barrier_pieces.gpkg", driver="GPKG")
pairs.to_file(out / "barrier_pairs.gpkg", driver="GPKG")
log("done")
