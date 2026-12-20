"""Connectivity inside Essex County's towns, and highways as barriers.

Three measures, all on the OpenStreetMap walk network (via OSMnx):

1. Street detour: for every street intersection, the median walking detour
   (network distance / straight-line distance) to points 400-800 m away.
   Each street gets the mean of its two ends.
2. Highway detour score: each motorway in Essex is cut into ~400 m pieces;
   for point pairs 200 m out on opposite sides (every 100 m) we measure the
   walking detour to get across. An analogue of the Highway Barrier Score of
   Aiello et al. (PNAS 2025) with walking access in place of social ties.
3. Highway Fragmentation Index per town (Aiello et al., Eq. 5): the town is
   cut into pieces by its motorways and HFI = 1 - sum((pop_i / pop)^2), with
   2020 census block populations. 0 = no highway divides the residents.

Usage: python within_town.py <tiger_cousub.shp> <tabblock20.shp> <output_dir>
(output_dir is the one border_connectivity.py used, so the OSM cache is reused)
"""
import sys
import time
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import Point
from shapely.ops import linemerge, polygonize, substring, unary_union

CRS = 32618
RING = (400, 800)        # m: straight-line distance band for the street detour
RING_SAMPLES = 40        # targets per intersection
CAP = 3.0                # detours above this (or unreachable) count as CAP
HWY_PIECE = 400          # m: length of each highway piece
HWY_STEP = 100           # m between sample pairs along a piece
HWY_OFFSETS = (200, 350) # m out from the highway on each side (350 if no street at 200)
SNAP_MAX = 80            # m: max distance from a sample point to the walk network
BATCH = 64               # Dijkstra sources per batch

cous, blocks_shp, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
ox.settings.use_cache = True
ox.settings.cache_folder = str(out / "osm_cache")
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

# --- Towns and the same download area as border_connectivity.py -------------
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns.to_crs(CRS)[["town", "GEOID", "ALAND", "geometry"]].reset_index(drop=True)
essex = towns.union_all()
area_ll = gpd.GeoSeries([essex.buffer(1500)], crs=CRS).to_crs(4326).iloc[0]

log("loading networks (from cache)")
Gw = ox.project_graph(ox.graph_from_polygon(area_ll, network_type="walk", retain_all=True), to_crs=CRS)
Gd = ox.project_graph(ox.graph_from_polygon(area_ll, network_type="drive", retain_all=True), to_crs=CRS)
log(f"walk: {len(Gw):,} nodes; drive: {len(Gd):,} nodes")

# Walk network as a sparse matrix, largest connected piece only (the small
# pieces are mostly unconnected footpath fragments in the data).
Gu = ox.convert.to_undirected(Gw)
ids = np.array(list(Gu.nodes))
pos = {n: i for i, n in enumerate(ids)}
xy = np.array([[Gu.nodes[n]["x"], Gu.nodes[n]["y"]] for n in ids])
rows, cols, w = [], [], []
for u, v, d in Gu.edges(data=True):
    rows.append(pos[u]); cols.append(pos[v]); w.append(max(d["length"], 0.01))
# parallel edges between the same two nodes: keep the shortest
best = {}
for r, c, l in zip(rows, cols, w):
    k = (min(r, c), max(r, c))
    best[k] = min(best.get(k, np.inf), l)
r_, c_ = np.array([k[0] for k in best]), np.array([k[1] for k in best])
l_ = np.array(list(best.values()))
A = coo_matrix((np.r_[l_, l_], (np.r_[r_, c_], np.r_[c_, r_])), shape=(len(ids), len(ids))).tocsr()
ncomp, lab = connected_components(A, directed=False)
main = lab == np.bincount(lab).argmax()
log(f"walk graph: {main.sum():,} of {len(ids):,} nodes in the main connected network")
main_idx = np.flatnonzero(main)
tree = cKDTree(xy[main_idx])


def snap(pts, maxd=SNAP_MAX):
    d, i = tree.query(pts)
    return np.where(d <= maxd, main_idx[i], -1)


# --- 1. Street detour -----------------------------------------------------------
ed = ox.graph_to_gdfs(ox.convert.to_undirected(Gd), nodes=False).reset_index()
ed["hw"] = ed["highway"].apply(lambda h: h[0] if isinstance(h, list) else h)
nd = ox.graph_to_gdfs(Gd, edges=False)
streets = ed[~ed["hw"].isin(["motorway", "motorway_link"])].copy()
streets = streets[streets.geometry.centroid.within(essex)]
src_nodes = pd.unique(np.r_[streets["u"].values, streets["v"].values])
src_xy = nd.loc[src_nodes, ["x", "y"]].values
src_w = snap(src_xy, 60)
log(f"street detour: {len(src_nodes):,} intersections")

rng = np.random.default_rng(1)
uniq = np.unique(src_w[src_w >= 0])
val_by_w = {}
for b0 in range(0, len(uniq), BATCH):
    batch = uniq[b0:b0 + BATCH]
    D = dijkstra(A, directed=False, indices=batch, limit=CAP * RING[1])
    for k, s in enumerate(batch):
        near = tree.query_ball_point(xy[s], RING[1])
        t = main_idx[near]
        e = np.hypot(*(xy[t] - xy[s]).T)
        t, e = t[e >= RING[0]], e[e >= RING[0]]
        if len(t) == 0:
            continue
        if len(t) > RING_SAMPLES:
            pick = rng.choice(len(t), RING_SAMPLES, replace=False)
            t, e = t[pick], e[pick]
        ratio = np.minimum(D[k, t] / e, CAP)  # inf (not reached) -> CAP
        val_by_w[s] = float(np.median(ratio))
    if b0 // BATCH % 50 == 0:
        log(f"  {b0 + len(batch):,} / {len(uniq):,}")
node_val = pd.Series({n: val_by_w.get(w_) for n, w_ in zip(src_nodes, src_w) if w_ >= 0}, dtype=float)
streets["d"] = (streets["u"].map(node_val) + streets["v"].map(node_val)) / 2
streets = streets.dropna(subset=["d"])
streets["town"] = gpd.sjoin(gpd.GeoDataFrame(geometry=streets.geometry.centroid, crs=CRS),
                            towns[["town", "geometry"]], predicate="within")["town"]
streets["len"] = streets.length
log(f"street detour done: {len(streets):,} streets, county median {streets['d'].median():.2f}")

# --- 2. Highway detour score ---------------------------------------------------
# rivers: a pair whose straight line crosses a river is measuring the river,
# not the highway (Route 21 runs beside the Passaic), so it is dropped
rivers = ox.features_from_polygon(area_ll, {"waterway": ["river"]}).to_crs(CRS)
rivers = unary_union(list(rivers.geometry[rivers.geom_type.isin(["LineString", "MultiLineString"])]))
mw = ed[ed["hw"] == "motorway"].copy()
mw = mw[mw.intersects(essex.buffer(300))]
merged = linemerge(unary_union(list(mw.geometry)))
lines = list(getattr(merged, "geoms", [merged]))
pieces = []
for ln in lines:
    n = max(1, int(round(ln.length / HWY_PIECE)))
    for i in range(n):
        pieces.append(substring(ln, ln.length * i / n, ln.length * (i + 1) / n))
pieces.sort(key=lambda g: -g.length)
kept = []
for p in pieces:  # one of each pair of carriageways
    mid = p.interpolate(0.5, normalized=True)
    if p.length < 100 or any(k.distance(mid) < 70 for k in kept):
        continue
    kept.append(p)
mw_sidx = mw.sindex
hrows = []
for p in kept:
    pairs, river_skips = [], 0
    for dist in np.arange(HWY_STEP / 2, p.length, HWY_STEP):
        c = p.interpolate(dist)
        c1, c2 = p.interpolate(max(dist - 10, 0)), p.interpolate(min(dist + 10, p.length))
        dx, dy = c2.x - c1.x, c2.y - c1.y
        nrm = np.hypot(dx, dy) or 1
        for off in HWY_OFFSETS:
            ox_, oy_ = -dy / nrm * off, dx / nrm * off
            na_, nb_ = snap(np.array([(c.x + ox_, c.y + oy_), (c.x - ox_, c.y - oy_)]))
            if na_ >= 0 and nb_ >= 0:
                if shapely.LineString([xy[na_], xy[nb_]]).intersects(rivers):
                    river_skips += 1
                else:
                    pairs.append((na_, nb_))
                break
    ratios = []
    if pairs:
        na = np.array([a for a, _ in pairs])
        D = dijkstra(A, directed=False, indices=na, limit=CAP * 2 * max(HWY_OFFSETS) * 1.5)
        for k, (s, t) in enumerate(pairs):
            e = np.hypot(*(xy[t] - xy[s]))
            if e < 150:
                continue
            ratios.append(min(D[k, t] / e, CAP))
    near = mw.iloc[mw_sidx.query(p.buffer(30), predicate="intersects")]
    refs = near["ref"].dropna().astype(str) if "ref" in near else pd.Series(dtype=str)
    names = near["name"].dropna().astype(str) if "name" in near else pd.Series(dtype=str)
    road = (refs.mode().iloc[0] if len(refs) else names.mode().iloc[0] if len(names) else "Highway")
    if len(names) and len(refs):
        road = f"{road} ({names.mode().iloc[0]})"
    hrows.append({"road": road.replace(";", " / "), "samples": len(ratios),
                  "river_skips": river_skips, "in_essex": p.centroid.within(essex),
                  "detour": float(np.median(ratios)) if len(ratios) >= 2 else None,
                  "geometry": p})
hwy = gpd.GeoDataFrame(hrows, crs=CRS)
log(f"river pairs dropped: {hwy['river_skips'].sum()}")
log(f"highway pieces: {len(hwy)}, measured {hwy['detour'].notna().sum()}, "
    f"median detour {hwy['detour'].median():.2f}")

# --- 3. Highway Fragmentation Index ------------------------------------------
log("reading census blocks")
bl = gpd.read_file(blocks_shp, where="COUNTYFP20 = '013'")[["POP20", "geometry"]].to_crs(CRS)
bl["geometry"] = bl.representative_point()
mw_lines = unary_union(list(mw.geometry))
trow = []
for _, t in towns.iterrows():
    cut = mw_lines.intersection(t.geometry.buffer(20))
    polys = [g for g in polygonize(unary_union([t.geometry.boundary, cut]))
             if g.representative_point().within(t.geometry)] or [t.geometry]
    parts = gpd.GeoDataFrame({"part": range(len(polys))}, geometry=polys, crs=CRS)
    b = gpd.sjoin(bl[bl.within(t.geometry)], parts, predicate="within")
    pop = b.groupby("part")["POP20"].sum()
    total = bl[bl.within(t.geometry)]["POP20"].sum()
    hfi = 1 - ((pop / total) ** 2).sum() if total else 0
    s = streets[streets["town"] == t.town]
    land_km2 = t.ALAND / 1e6
    inter = nd[(nd["street_count"] >= 3) & nd.within(t.geometry)]
    trow.append({
        "town": t.town, "pop2020": int(total), "hfi": round(float(hfi), 3),
        "pieces_with_people": int((pop > 0).sum()),
        "largest_piece_share": round(float(pop.max() / total), 3) if total else None,
        "highway_km": round(mw_lines.intersection(t.geometry).length / 1000 / 2, 1),  # ~2 carriageways
        "highway_km_per_km2": round(mw_lines.intersection(t.geometry).length / 2000 / land_km2, 2),
        "street_detour_mean": round(float(np.average(s["d"], weights=s["len"])), 2) if len(s) else None,
        "share_streets_detour_over_2": round(float(s.loc[s["d"] > 2, "len"].sum() / s["len"].sum()), 3) if len(s) else None,
        "intersections_per_km2": round(len(inter) / land_km2, 1),
        "geometry": t.geometry,
    })
tc = gpd.GeoDataFrame(trow, crs=CRS)
log("town summary:")
print(tc.drop(columns="geometry").sort_values("hfi", ascending=False).to_string(), flush=True)

# --- Write --------------------------------------------------------------------
streets[["u", "v", "hw", "name", "town", "d", "len", "geometry"]].assign(
    name=lambda x: x["name"].astype(str)).to_file(out / "streets_detour.gpkg", driver="GPKG")
hwy.to_file(out / "highway_detour.gpkg", driver="GPKG")
tc.to_file(out / "town_connectivity.gpkg", driver="GPKG")
tc.drop(columns="geometry").to_csv(out / "town_connectivity.csv", index=False)
log("done")
