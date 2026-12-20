"""Thesis step 5: car access and walking access to libraries, schools, pools
and parks, by block group, and what town borders do to it.

Car access
  ACS 2020-2024 5-year, table B25044 (tenure by vehicles available):
  households with no vehicle = owner "no vehicle" + renter "no vehicle".
  Also B19013 median household income and B01003 population.

Walking access
  OpenStreetMap walk network (same cached download as the border analysis).
  Destinations:
    library  public library buildings and branches (IMLS Public Libraries
             Survey FY2023, outlets of type CE central and BR branch)
    school   public schools, including charter schools (NCES EDGE public
             school locations 2023-24)
    park     OpenStreetMap leisure=park of at least 0.4 ha (1 acre), plus
             playgrounds and recreation grounds; reached at any point of the
             edge, and each edge point counts for the town it lies in
    pool     OpenStreetMap leisure=swimming_pool or water_park that is not
             private and is not a backyard pool (see POOL rules below). The
             least reliable layer: OSM mixes town pools with swim clubs.
  For every street node: walking distance to the nearest destination of each
  kind (a) anywhere, including neighbouring towns, and (b) inside the node's
  own town; for schools, (b) is the node's own school district(s)
  (TIGER 2024 unified, elementary and secondary districts; a school belongs
  to the district whose NCES id it carries, so charter and county schools
  count only under (a)). (b) matters because school places and town pool memberships are
  normally limited to residents, and libraries are run by each town.
  Walking speed 80 m a minute (4.8 km/h). 15 minutes = 1,200 m.

Weighting by car access
  The walk numbers matter most where households have no car. So the main
  measure is car-free households living more than a 15-minute walk from the
  nearest destination in their own town.

Toward the richer side vs toward the poorer side
  For every pair of neighbouring towns where one has a median household
  income at least 1.25 times the other's (the same rule as the canopy page):
  street nodes within 800 m of the shared border on each side, walking
  minutes to the nearest destination in the town across the border. This
  compares walking from the poorer town into the richer one with walking
  from the richer town into the poorer one.

Usage:
  python walk_access.py <tl_2023_34_cousub.shp> <tl_2024_34_bg.shp> <nhgis acs csv>
                        <BorderConnectivity output dir> <out dir>
                        <pls_fy23_outlet_pud23i.csv> <EDGE_GEOCODE_PUBLICSCH_2324.TXT>
                        <folder with tl_2024_34_unsd/elsd/scsd.shp>
Writes access_bg.gpkg, access_towns.csv, access_pairs.csv, access_points.gpkg.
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

CRS = 32618
SPEED = 80.0           # m per minute
NEAR = 1200.0          # m: a 15-minute walk
LIMIT = 8000.0         # m: Dijkstra stops here (100 minutes)
SNAP_MAX = 150         # m: a destination this far from any street is dropped
EDGE_STEP = 50         # m: park and school edges are sampled this often
PARK_MIN = 4000        # m2
BORDER_BAND = 800      # m
RICH = 1.25
KINDS = ["library", "school", "park", "pool"]

cous, bgp, acsp, bc, out, plsp, ncesp, sdp = (Path(a) for a in sys.argv[1:9])
out.mkdir(parents=True, exist_ok=True)
ox.settings.use_cache = True
ox.settings.cache_folder = str(bc / "osm_cache")
t0 = time.time()
log = lambda *a: print(f"[{time.time() - t0:6.0f}s]", *a, flush=True)

# --- Towns and incomes -------------------------------------------------------
cs = gpd.read_file(cous)
towns = cs[(cs["COUNTYFP"] == "013") & (cs["ALAND"] > 0)].copy()
towns["town"] = towns["NAME"].replace({"South Orange Village": "South Orange"})
towns = towns.to_crs(CRS)[["town", "geometry"]].reset_index(drop=True)
inc = pd.read_csv(bc / "canopy_towns_full.csv").set_index("town")["income"]
towns["income"] = towns.town.map(inc)
essex = towns.union_all()
area_ll = gpd.GeoSeries([essex.buffer(1500)], crs=CRS).to_crs(4326).iloc[0]

# --- Block groups with ACS ---------------------------------------------------
a = pd.read_csv(acsp, skiprows=[1], dtype=str, encoding="latin1")
a = a[(a.STATEA == "34") & (a.COUNTYA == "013")].copy()
num = lambda c: pd.to_numeric(a[c], errors="coerce")
acs = pd.DataFrame({
    "GEOID": a.TL_GEO_ID.values,
    "pop": num("AUO6E001").values,
    "income": num("AURUE001").values,
    "hh": num("AUVYE001").values,
    "hh_nocar": (num("AUVYE003") + num("AUVYE010")).values,
    "renters": num("AUUEE003").values,
})
bg = gpd.read_file(bgp)
bg = bg[bg.COUNTYFP == "013"].to_crs(CRS)[["GEOID", "geometry"]].merge(acs, on="GEOID", how="left")
bg = bg[bg.area > 0].reset_index(drop=True)
# town = the town holding most of the block group
ov = gpd.overlay(bg[["GEOID", "geometry"]], towns[["town", "geometry"]], how="intersection", keep_geom_type=True)
ov["a"] = ov.area
bg["town"] = bg.GEOID.map(ov.sort_values("a").groupby("GEOID").town.last())
bg["nocar_share"] = bg.hh_nocar / bg.hh.where(bg.hh > 0)
log(f"{len(bg)} block groups, {bg.hh.sum():,.0f} households, "
    f"{bg.hh_nocar.sum() / bg.hh.sum():.1%} without a car")

# --- Walk network ------------------------------------------------------------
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
main = lab == np.bincount(lab).argmax()
main_idx = np.flatnonzero(main)
tree = cKDTree(xy[main_idx])
log(f"walk graph: {main.sum():,} nodes in the main network")

# node town (Essex nodes only; -1 outside)
npts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(xy[:, 0], xy[:, 1]), crs=CRS)
j = gpd.sjoin(npts, towns[["geometry"]], predicate="within", how="left")
node_town = j.groupby(level=0).index_right.first().fillna(-1).astype(int).values
jb = gpd.sjoin(npts, bg[["geometry"]], predicate="within", how="left")
node_bg = jb.groupby(level=0).index_right.first().fillna(-1).astype(int).values

# --- Destinations ------------------------------------------------------------
log("destinations (OSM)")
feat = lambda tags: ox.features_from_polygon(area_ll, tags).to_crs(CRS).reset_index()
col = lambda f, c: f[c] if c in f else pd.Series([None] * len(f), index=f.index)


def edge_points(g):
    """Points every EDGE_STEP m along a polygon's edge (or the point itself)."""
    if g.geom_type in ("Polygon", "MultiPolygon"):
        b = g.boundary
        n = max(int(b.length // EDGE_STEP), 1)
        return [b.interpolate(i / n, normalized=True) for i in range(n)] + [g.representative_point()]
    return [g.representative_point()] if not g.is_empty else []


area_m = gpd.GeoSeries([area_ll], crs=4326).to_crs(CRS).iloc[0]
L = pd.read_csv(plsp, dtype=str, encoding="latin1")
L = L[(L.STABR == "NJ") & L.C_OUT_TY.isin(["CE", "BR"])]
lib = gpd.GeoDataFrame({"name": L.LIBNAME.str.title().values},
                       geometry=gpd.points_from_xy(L.LONGITUD.astype(float), L.LATITUDE.astype(float)),
                       crs=4326).to_crs(CRS)
lib = lib[lib.within(area_m)]

N = pd.read_csv(ncesp, sep="|", header=None, dtype=str, encoding="latin1")
N = N[N[3] == "34"]
sch = gpd.GeoDataFrame({"name": N[2].values, "leaid": N[1].values},
                       geometry=gpd.points_from_xy(N[13].astype(float), N[12].astype(float)),
                       crs=4326).to_crs(CRS)
sch = sch[sch.within(area_m)]

pk = feat({"leisure": ["park", "playground"], "landuse": ["recreation_ground"]})
pk = pk[pk.geom_type.isin(["Polygon", "MultiPolygon", "Point"])]
big = pk.geom_type.ne("Point") & (pk.area >= PARK_MIN)
play = (col(pk, "leisure") == "playground") | (col(pk, "landuse") == "recreation_ground")
pk = pk[(big | play) & ~col(pk, "access").isin(["private", "no"])]

pl = feat({"leisure": ["swimming_pool", "water_park"]})
# POOL rules: drop private ones and backyard pools. Keep a pool if it is a
# water park, or is tagged public/permissive/customers/yes/members, or has a
# name, or is at least 300 m2 (a backyard pool is ~50 m2), or sits in a park.
pl = pl[~col(pl, "access").isin(["private", "no"])]
parks_u = pk[pk.geom_type.ne("Point")].union_all()
keep = ((col(pl, "leisure") == "water_park")
        | col(pl, "access").isin(["yes", "public", "permissive", "customers", "members"])
        | col(pl, "name").notna()
        | (pl.area >= 300)
        | pl.intersects(parks_u))
pl = pl[keep]

pts = []
sch["name"] = sch["name"] + "|" + sch["leaid"]  # carried through to D, split below
for kind, f in [("library", lib), ("school", sch), ("park", pk), ("pool", pl)]:
    for _, r in f.iterrows():
        for p in edge_points(r.geometry):
            pts.append((kind, r.get("name"), p, r.geometry.representative_point()))
D = gpd.GeoDataFrame(pts, columns=["kind", "name", "geometry", "centre"], crs=CRS)
dd, ii = tree.query(np.c_[D.geometry.x, D.geometry.y])
D["node"] = np.where(dd <= SNAP_MAX, main_idx[ii], -1)
D = D[D.node >= 0]
D["leaid"] = D.name.where(D.kind == "school").str.split("|").str[1]
D["name"] = D.name.where(D.kind != "school", D.name.str.split("|").str[0])
# town of each point (an edge point of a park counts for the town it is in,
# so Belleville's part of Branch Brook Park counts for Belleville)
jt = gpd.sjoin(D[["geometry"]], towns[["geometry"]], predicate="within", how="left")
D["tid"] = jt.groupby(level=0).index_right.first().reindex(D.index).fillna(-1).astype(int).values
for k in KINDS:
    s = D[D.kind == k]
    log(f"  {k}: {s.drop_duplicates('centre').shape[0]} places "
        f"({(s.tid >= 0).sum()} snapped points in Essex)")

# --- Distances ---------------------------------------------------------------
def nearest(src):
    src = np.unique(src)
    if len(src) == 0:
        return np.full(len(ids), np.inf)
    return dijkstra(A, directed=False, indices=src, min_only=True, limit=LIMIT)


log("walking distances")
d_any, d_own, d_town = {}, {}, {}
for k in KINDS:
    s = D[D.kind == k]
    d_any[k] = nearest(s.node.values)
    d_town[k] = {t: nearest(s[s.tid == t].node.values) for t in range(len(towns))}
    own = np.full(len(ids), np.inf)
    for t in range(len(towns)):
        m = node_town == t
        own[m] = d_town[k][t][m]
    d_own[k] = own

# schools: own district(s) instead of own town
sd = pd.concat([gpd.read_file(sdp / f"tl_2024_34_{t}.shp")[["GEOID", "geometry"]] for t in ("unsd", "elsd", "scsd")])
sd = sd.to_crs(CRS)
sd = sd[sd.intersects(essex)].reset_index(drop=True)
js = gpd.sjoin(npts[main & (node_town >= 0)], sd, predicate="within")
own = np.full(len(ids), np.inf)
s = D[D.kind == "school"]
for geoid, g in js.groupby("GEOID"):
    d = nearest(s[s.leaid == geoid].node.values)
    idx = g.index.values
    own[idx] = np.minimum(own[idx], d[idx])
d_own["school"] = own
log(f"  school districts: {sd.GEOID.nunique()}, schools in them: {s[s.leaid.isin(sd.GEOID)].drop_duplicates('centre').shape[0]}")

# --- Block groups ------------------------------------------------------------
ok = main & (node_bg >= 0)
for k in KINDS:
    for nm, dist in [("any", d_any[k]), ("own", d_own[k])]:
        s = pd.Series(np.minimum(dist[ok], LIMIT) / SPEED).groupby(node_bg[ok]).median()
        bg[f"{k}_{nm}_min"] = s.reindex(bg.index).values
    bg[f"{k}_far"] = bg[f"{k}_own_min"] > NEAR / SPEED
    # which Essex town holds the nearest one (most of the block group's nodes)
    stack = np.vstack([d_town[k][t] for t in range(len(towns))])
    nt = np.where(np.isfinite(stack.min(axis=0)), stack.argmin(axis=0), -1)
    s = pd.Series(nt[ok]).groupby(node_bg[ok]).agg(lambda v: v.value_counts().idxmax())
    bg[f"{k}_near_town"] = s.reindex(bg.index).map(lambda t: towns.town[int(t)] if t >= 0 else None).values
bg["types_far"] = bg[[f"{k}_far" for k in KINDS]].sum(axis=1)
# nearest destination across the border, by the income of the town it is in
for k in KINDS:
    o = bg[bg[f"{k}_near_town"].notna() & (bg[f"{k}_near_town"] != bg.town)]
    r = o[f"{k}_near_town"].map(inc) / o.town.map(inc)
    bg[f"{k}_across"] = ""
    bg.loc[o.index, f"{k}_across"] = np.where(r >= RICH, "richer", np.where(r <= 1 / RICH, "poorer", "similar"))
    g = bg.groupby(f"{k}_across")[["hh", "hh_nocar"]].sum()
    log(f"  nearest {k} across a border: " + "; ".join(f"{i or 'own town'} {int(v.hh):,} hh ({int(v.hh_nocar):,} car-free)" for i, v in g.iterrows()))
bg["types_far"] = bg["types_far"].where(bg[f"{KINDS[0]}_own_min"].notna())
bg.to_file(out / "access_bg.gpkg", driver="GPKG")

# --- Towns -------------------------------------------------------------------
rows = []
for t, g in bg.groupby("town"):
    r = {"town": t, "income": inc.get(t), "households": g.hh.sum(),
         "hh_nocar": g.hh_nocar.sum(), "nocar_share": g.hh_nocar.sum() / g.hh.sum()}
    w = g.hh.fillna(0)
    for k in KINDS:
        m = g[f"{k}_own_min"].notna()
        r[f"{k}_own_min"] = np.average(g.loc[m, f"{k}_own_min"], weights=w[m]) if w[m].sum() else np.nan
        r[f"{k}_any_min"] = np.average(g.loc[m, f"{k}_any_min"], weights=w[m]) if w[m].sum() else np.nan
        r[f"{k}_nocar_far"] = g.loc[g[f"{k}_far"], "hh_nocar"].sum()
        r[f"{k}_hh_far_share"] = g.loc[g[f"{k}_far"], "hh"].sum() / g.hh.sum()
    rows.append(r)
TT = pd.DataFrame(rows).sort_values("income")
TT.round(3).to_csv(out / "access_towns.csv", index=False)

# --- Toward the richer side vs the poorer side --------------------------------
log("border pairs")
pairs = []
nx_ = gpd.GeoSeries(npts.geometry)
for i in range(len(towns)):
    for jx in range(i + 1, len(towns)):
        A_, B_ = towns.geometry[i], towns.geometry[jx]
        if not A_.buffer(1).intersects(B_):
            continue
        shared = A_.boundary.intersection(B_.buffer(2))
        if shared.length < 300:
            continue
        ia, ib = towns.income[i], towns.income[jx]
        if not (max(ia, ib) >= RICH * min(ia, ib)):
            continue
        p, r = (i, jx) if ia < ib else (jx, i)
        band = shared.buffer(BORDER_BAND)
        inband = main & nx_.within(band).values
        row = {"poorer": towns.town[p], "richer": towns.town[r],
               "income_ratio": towns.income[r] / towns.income[p], "border_km": shared.length / 1000}
        for k in KINDS:
            mp, mr = inband & (node_town == p), inband & (node_town == r)
            row[f"{k}_poor_to_rich"] = np.median(np.minimum(d_town[k][r][mp], LIMIT)) / SPEED
            row[f"{k}_rich_to_poor"] = np.median(np.minimum(d_town[k][p][mr], LIMIT)) / SPEED
            row[f"{k}_poor_own"] = np.median(np.minimum(d_town[k][p][mp], LIMIT)) / SPEED
            row[f"{k}_rich_own"] = np.median(np.minimum(d_town[k][r][mr], LIMIT)) / SPEED
        pairs.append(row)
P = pd.DataFrame(pairs).sort_values("income_ratio", ascending=False)
P.round(2).to_csv(out / "access_pairs.csv", index=False)

# destination places for the map (one point per place)
places = D.drop_duplicates(["kind", "centre"]).copy()
places = gpd.GeoDataFrame(places[["kind", "name", "tid"]], geometry=gpd.GeoSeries(places.centre, crs=CRS), crs=CRS)
places["town"] = places.tid.map(lambda t: towns.town[t] if t >= 0 else "outside Essex")
places.drop(columns="tid").to_file(out / "access_points.gpkg", driver="GPKG")

pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
print(TT[["town", "income", "nocar_share", "hh_nocar"] + [f"{k}_own_min" for k in KINDS]
         + [f"{k}_nocar_far" for k in KINDS]].round(2).to_string(index=False))
print(P.round(1).to_string(index=False))
tot = {k: bg.loc[bg[f"{k}_far"], "hh_nocar"].sum() for k in KINDS}
print("car-free households beyond a 15-minute walk (own town):", tot)
log("done")
