"""Border connectivity for the 22 Essex County towns.

For every border shared by an Essex town (with another Essex town or with a
town in Union, Hudson, Bergen, Passaic or Morris County) this measures how physically open the
border is, using OpenStreetMap streets via OSMnx:

  - drive / walk crossings per km of border
  - detour index: walking-network distance / straight-line distance for
    point pairs ~300 m apart on opposite sides, sampled every 100 m
  - dead ends within 200 m of the border
  - intersection density on each side (500 m strip)
  - share of the border running along a highway, rail line, park/cemetery or river

Usage: python border_connectivity.py <tiger_cousub.shp> <output_dir>
"""
import sys
import json
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from shapely import STRtree
from shapely.geometry import LineString, MultiLineString, Point
from shapely.ops import linemerge, unary_union

CRS = 32618  # UTM 18N, metres
SEVEN = ["Millburn", "City of Orange", "South Orange", "East Orange",
         "Irvington", "Maplewood", "Newark"]
SAMPLE_STEP = 100      # m between detour samples along a border
OFFSETS = (150, 300)   # m each side of the border (300 only if no street at 150)
SNAP_MAX = 75          # m max distance from sample point to a network node
DETOUR_CAP = 5.0       # detours above this (or no path) are recorded as the cap
CROSS_CLUSTER = 30     # m: crossings closer than this count as one (dual carriageways)
STRIP = 500            # m strip each side for intersection density
DEADEND_DIST = 200     # m from border for dead-end count
MIN_SAMPLES = 3        # fewer detour samples than this: flagged low_confidence
MIN_COVERAGE = 0.2     # or samples along less than 20% of the border (water, river)
BARRIER_BUF = 60       # m: border within this of a barrier counts as "along" it

shp, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
ox.settings.use_cache = True
ox.settings.cache_folder = str(out / "osm_cache")


def town_name(row):
    # TIGER NAME is e.g. "Newark", "City of Orange", "South Orange Village"
    return {"South Orange Village": "South Orange"}.get(row["NAME"], row["NAME"])


# --- 1. Towns and border segments -------------------------------------------
COUNTIES = {"013": "Essex", "039": "Union", "017": "Hudson", "003": "Bergen",
            "031": "Passaic", "027": "Morris"}
cs = gpd.read_file(shp)
cs = cs[cs["COUNTYFP"].isin(COUNTIES) & (cs["ALAND"] > 0)].copy()
cs["town"] = cs.apply(town_name, axis=1)
cs["county"] = cs["COUNTYFP"].map(COUNTIES)
cs = cs.to_crs(CRS)[["town", "county", "GEOID", "geometry"]].reset_index(drop=True)
# keep Essex and the towns that touch it
essex_all = cs[cs["county"] == "Essex"].union_all()
cs = cs[(cs["county"] == "Essex") | cs.intersects(essex_all.buffer(5))].reset_index(drop=True)
# town names repeat across counties (e.g. two Washingtons): qualify them
dup = cs["town"].duplicated(keep=False)
cs.loc[dup, "town"] = cs.loc[dup, "town"] + " (" + cs.loc[dup, "county"] + ")"
missing = set(SEVEN) - set(cs["town"])
assert not missing, f"towns not found in TIGER: {missing}"
assert (cs["county"] == "Essex").sum() == 22, cs[cs["county"] == "Essex"]["town"].tolist()

study = cs[cs["county"] == "Essex"]
borders = []
for _, a in study.iterrows():
    for _, b in cs.iterrows():
        if a["town"] == b["town"]:
            continue
        # each pair once: if both are in Essex, keep alphabetical order only
        if b["county"] == "Essex" and b["town"] < a["town"]:
            continue
        shared = a.geometry.boundary.intersection(b.geometry.boundary)
        lines = [g for g in getattr(shared, "geoms", [shared])
                 if g.geom_type in ("LineString", "MultiLineString") and not g.is_empty]
        if not lines:
            continue
        geom = unary_union(lines)
        if geom.geom_type == "MultiLineString":
            geom = linemerge(geom)
        if geom.length < 200:
            continue
        kind = "within Essex" if b["county"] == "Essex" else f"to {b['county']} County"
        borders.append({"town_a": a["town"], "town_b": b["town"], "kind": kind,
                        "south_seven": a["town"] in SEVEN or b["town"] in SEVEN,
                        "geometry": geom})
borders = gpd.GeoDataFrame(borders, crs=CRS)
borders["length_km"] = borders.length / 1000
print(f"{len(borders)} borders:")
print(borders[["town_a", "town_b", "kind", "length_km"]].to_string())

# --- 2. OSM networks and barrier features ------------------------------------
involved = cs[cs["town"].isin(set(borders["town_a"]) | set(borders["town_b"]))]
area = study.union_all().buffer(1500)
area_ll = gpd.GeoSeries([area], crs=CRS).to_crs(4326).iloc[0]

print("downloading drive network ...")
Gd = ox.project_graph(ox.graph_from_polygon(area_ll, network_type="drive",
                                            retain_all=True), to_crs=CRS)
print("downloading walk network ...")
Gw = ox.project_graph(ox.graph_from_polygon(area_ll, network_type="walk",
                                            retain_all=True), to_crs=CRS)
print("downloading barrier features ...")
feat = ox.features_from_polygon(area_ll, {
    "railway": ["rail", "light_rail", "subway"],
    "leisure": ["park", "nature_reserve", "golf_course"],
    "landuse": ["cemetery"],
    "amenity": ["grave_yard"],
    "waterway": ["river"],
    "aeroway": ["aerodrome"],
}).to_crs(CRS)


def edges_gdf(G):
    e = ox.graph_to_gdfs(ox.convert.to_undirected(G), nodes=False)
    e["hw"] = e["highway"].apply(lambda h: h[0] if isinstance(h, list) else h)
    return e.reset_index()


ed, ew = edges_gdf(Gd), edges_gdf(Gw)
nd = ox.graph_to_gdfs(Gd, edges=False)
nw = ox.graph_to_gdfs(Gw, edges=False)

# barrier layers
hw = ed[ed["hw"].isin(["motorway", "motorway_link", "trunk", "trunk_link"])]
col = lambda c: feat[c] if c in feat else pd.Series(index=feat.index, dtype=object)
rail = feat[col("railway").notna() & feat.geom_type.isin(["LineString", "MultiLineString"])]
green = feat[(col("leisure").notna() | col("landuse").notna() | col("amenity").notna()
              | col("aeroway").notna())
             & feat.geom_type.isin(["Polygon", "MultiPolygon"])]
river = feat[col("waterway").notna()]
barrier_layers = {
    "highway": hw.geometry.union_all().buffer(BARRIER_BUF) if len(hw) else None,
    "rail": rail.geometry.union_all().buffer(BARRIER_BUF) if len(rail) else None,
    "park_cemetery": green.geometry.union_all().buffer(BARRIER_BUF / 2) if len(green) else None,
    "river": river.geometry.union_all().buffer(BARRIER_BUF) if len(river) else None,
}


# --- 3. Crossings -------------------------------------------------------------
def crossings(line, edges, exclude_hw=()):
    pts, types = [], []
    e = edges[~edges["hw"].isin(exclude_hw)]
    for i in e.sindex.query(line, predicate="intersects"):
        inter = e.geometry.iloc[i].intersection(line)
        for p in getattr(inter, "geoms", [inter]):
            if p.geom_type == "Point":
                pts.append(p)
                types.append(e["hw"].iloc[i])
    # cluster nearby points (dual carriageways, sidewalks drawn beside roads)
    kept, kept_t = [], []
    for p, t in zip(pts, types):
        if all(p.distance(q) > CROSS_CLUSTER for q in kept):
            kept.append(p)
            kept_t.append(t)
    return kept, kept_t


cross_rows = []
for idx, b in borders.iterrows():
    dp, dt = crossings(b.geometry, ed, exclude_hw=("motorway", "motorway_link"))
    wp, wt = crossings(b.geometry, ew)
    borders.loc[idx, "drive_crossings"] = len(dp)
    borders.loc[idx, "walk_crossings"] = len(wp)
    for p, t in zip(dp, dt):
        cross_rows.append({"border": f"{b.town_a} | {b.town_b}", "mode": "drive",
                           "highway": t, "geometry": p})
    # walk-only crossings: walk crossings not near any drive crossing
    for p, t in zip(wp, wt):
        if all(p.distance(q) > CROSS_CLUSTER for q in dp):
            cross_rows.append({"border": f"{b.town_a} | {b.town_b}", "mode": "walk only",
                               "highway": t, "geometry": p})
borders["drive_per_km"] = borders["drive_crossings"] / borders["length_km"]
borders["walk_per_km"] = borders["walk_crossings"] / borders["length_km"]
crossings_gdf = gpd.GeoDataFrame(cross_rows, crs=CRS)

# --- 4. Detour index ----------------------------------------------------------
Gw_u = ox.convert.to_undirected(Gw)
town_poly = dict(zip(cs["town"], cs.geometry))
node_pts = nw.geometry
node_ids = np.array(nw.index)
node_town = gpd.sjoin(nw[["geometry"]], cs[["town", "geometry"]],
                      predicate="within")["town"]
node_town = node_town[~node_town.index.duplicated()]
trees = {}
for t, grp in node_town.groupby(node_town):
    ids = np.array(grp.index)
    trees[t] = (STRtree(node_pts.loc[ids].values), ids)


def snap(pt, town):
    if town not in trees:
        return None, float("inf")
    tree, ids = trees[town]
    i = tree.nearest(pt)
    nid = ids[i]
    d = node_pts.loc[nid].distance(pt)
    return (nid, d) if d <= SNAP_MAX else (None, d)


def side_points(line, dist, offset):
    """point on line at dist, plus points offset m to the left and right"""
    p = line.interpolate(dist)
    p2 = line.interpolate(min(dist + 5, line.length))
    p1 = line.interpolate(max(dist - 5, 0))
    dx, dy = p2.x - p1.x, p2.y - p1.y
    n = np.hypot(dx, dy) or 1
    nx_, ny_ = -dy / n, dx / n
    return p, Point(p.x + nx_ * offset, p.y + ny_ * offset), Point(p.x - nx_ * offset, p.y - ny_ * offset)


sample_rows = []
for idx, b in borders.iterrows():
    A, B = town_poly[b.town_a], town_poly[b.town_b]
    parts = list(getattr(b.geometry, "geoms", [b.geometry]))
    ratios = []
    for part in parts:
        for dist in np.arange(SAMPLE_STEP / 2, part.length, SAMPLE_STEP):
            # try 150 m each side; if there is no street there (a river, a
            # rail yard, a park), try 300 m so bridges over rivers are found
            found = None
            for off in OFFSETS:
                p, l, r = side_points(part, dist, off)
                if A.contains(l) and B.contains(r):
                    pa, pb = l, r
                elif A.contains(r) and B.contains(l):
                    pa, pb = r, l
                else:
                    continue
                na, da = snap(pa, b.town_a)
                nb, db = snap(pb, b.town_b)
                found = (pa, pb)
                if na is not None and nb is not None:
                    break
            if found is None:
                continue
            pa, pb = found
            if na is None or nb is None:
                sample_rows.append({"border": f"{b.town_a} | {b.town_b}", "detour": None,
                                    "status": "no street nearby",
                                    "geometry": LineString([pa, pb])})
                continue
            euclid = node_pts.loc[na].distance(node_pts.loc[nb])
            if euclid < 100:
                continue
            try:  # search only as far as the cap, so blocked pairs stay fast
                netd, _ = nx.single_source_dijkstra(Gw_u, na, nb, cutoff=DETOUR_CAP * euclid,
                                                    weight="length")
                ratio = min(netd / euclid, DETOUR_CAP)
            except nx.NetworkXNoPath:
                ratio = DETOUR_CAP
            ratios.append(ratio)
            sample_rows.append({"border": f"{b.town_a} | {b.town_b}", "detour": round(ratio, 2),
                                "status": "ok",
                                "geometry": LineString([node_pts.loc[na], node_pts.loc[nb]])})
    borders.loc[idx, "detour_samples"] = len(ratios)
    borders.loc[idx, "detour_median"] = np.median(ratios) if ratios else np.nan
    borders.loc[idx, "share_detour_over_2"] = np.mean(np.array(ratios) > 2) if ratios else np.nan
samples_gdf = gpd.GeoDataFrame(sample_rows, crs=CRS)
# too few street-to-street pairs (water, parkland): the median detour is not
# meaningful. Coverage = samples found / samples possible (one per 100 m).
borders["sample_coverage"] = borders["detour_samples"] / (borders["length_km"] * 1000 / SAMPLE_STEP)
borders["low_confidence"] = ((borders["detour_samples"] < MIN_SAMPLES)
                             | (borders["sample_coverage"] < MIN_COVERAGE))

# --- 5. Dead ends, intersection density, barriers ----------------------------
deadends = nd[nd["street_count"] == 1]
inters = nd[nd["street_count"] >= 3]
for idx, b in borders.iterrows():
    buf = b.geometry.buffer(DEADEND_DIST)
    borders.loc[idx, "dead_ends_200m"] = int(deadends.within(buf).sum())
    for side, t in (("a", b.town_a), ("b", b.town_b)):
        strip = b.geometry.buffer(STRIP).intersection(town_poly[t])
        n = inters.within(strip).sum()
        borders.loc[idx, f"intersections_per_km2_{side}"] = n / (strip.area / 1e6) if strip.area else np.nan
    for name, layer in barrier_layers.items():
        share = b.geometry.intersection(layer).length / b.geometry.length if layer is not None else 0
        borders.loc[idx, f"along_{name}"] = round(share, 2)

# --- 6. Write outputs ---------------------------------------------------------
num = borders.select_dtypes("number").columns
borders[num] = borders[num].round(2)
borders.sort_values(["kind", "detour_median"]).drop(columns="geometry").to_csv(
    out / "borders.csv", index=False)
for gdf, name in ((borders, "borders"), (crossings_gdf, "crossings"),
                  (samples_gdf, "detour_samples")):
    gdf.to_crs(4326).to_file(out / f"{name}.geojson", driver="GeoJSON")
cs[cs["town"].isin(set(borders["town_a"]) | set(borders["town_b"]))].to_crs(4326).to_file(
    out / "towns.geojson", driver="GeoJSON")
print(borders.drop(columns="geometry").sort_values("detour_median").to_string())
