"""Write the LODES commuting and Facebook SCI results as small files for the site.

Usage: python export_flows_sci.py <analysis output dir> <site data dir> <cb_2020_34_tract_500k.shp>
Writes essex-commute-barriers.geojson, essex-commute-tracts.geojson, essex-commute-flows.json,
essex-sci-zips.geojson and essex-sci-ties.json.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

src, dst, tract_shp = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
COUNTIES = ["013", "017", "003", "031", "027", "039", "035", "023"]
COUNTY_NAME = {"013": "Essex", "017": "Hudson", "003": "Bergen", "031": "Passaic", "027": "Morris",
               "039": "Union", "035": "Somerset", "023": "Middlesex"}
name = lambda t: t.replace("City of Orange", "Orange")
ROADS = [("NJTP", "New Jersey Turnpike"), ("GSP", "Garden State Parkway"), ("I 280", "I-280"),
         ("I 78", "I-78"), ("I 80", "I-80"), ("I 95", "I-95"), ("NJ 21", "Route 21"),
         ("NJ 24", "Route 24"), ("US 1", "US 1/9"), ("US 22", "US 22")]


def road_label(road):  # same as export_for_site.py
    ref = road.split(" (")[0]
    if "Pulaski Skyway" in road:
        return "Pulaski Skyway (US 1/9)"
    for code, label in ROADS:
        if code in ref:
            return label + (" express lanes" if "EXPR" in ref else "")
    return ref


def write(gdf, path, tol=0.00001):
    gdf = gdf.to_crs(4326)
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, tol)
    gdf = gdf[~gdf.geometry.is_empty]
    path.write_text(json.dumps(json.loads(gdf.to_json(drop_id=True)), separators=(",", ":")), encoding="utf-8")
    print(f"{path.name}: {len(gdf)} features, {path.stat().st_size // 1024} KB")


def barrier_text(r):
    if pd.isna(r["barrier"]):
        return "Too few commutes cross it to score"
    more = r["barrier"] < 0
    return (f"{int(r['real']):,} commutes cross it; a random model with the same distances and job "
            f"locations predicts {r['null']:,.0f}: {abs(r['barrier']) * 100:.0f}% "
            f"{'more' if more else 'fewer'} than expected")


# --- Commuting Barrier Score: highway pieces and town borders -----------------------------
h = gpd.read_file(src / "commute_highway_barrier.gpkg")
h = h[h["in_essex"]] if "in_essex" in h else h
h = gpd.GeoDataFrame({"kind": "highway", "label": h["road"].map(road_label), "barrier": h["barrier"].round(3),
                      "real": h["real"], "null": h["null"], "geometry": h.geometry}, crs=h.crs)
b = gpd.read_file(src / "commute_border_barrier.gpkg")
b = gpd.GeoDataFrame({"kind": "border", "label": name(b["town_a"]) + " – " + b["town_b"].map(name),
                      "barrier": b["barrier"].round(3), "real": b["real"], "null": b["null"],
                      "geometry": b.geometry}, crs=b.crs)
cb = pd.concat([h, b], ignore_index=True)
cb["text"] = cb.apply(barrier_text, axis=1)
cb["barrier"] = cb["barrier"].astype(object).where(cb["barrier"].notna(), None)
cb = cb.drop(columns=["real", "null"])
cb["geometry"] = cb.to_crs(32618).geometry.simplify(5).to_crs(cb.crs)
write(cb, dst / "essex-commute-barriers.geojson")

# --- Commute flows: home tracts in Essex, workplace tracts in NJ -----------------------------
t = gpd.read_file(tract_shp)[["GEOID", "COUNTYFP", "geometry"]]
fl = pd.read_csv(src / "commute_tract_flows.csv", dtype={"ht": str, "wt": str})
assert len(fl) > 0
t = t[t["COUNTYFP"].isin(COUNTIES)].reset_index(drop=True)
idx = {g: i for i, g in enumerate(t["GEOID"])}

# town of each Essex tract (largest overlap with a county subdivision)
tw = gpd.read_file(src / "towns.geojson").to_crs(32618)
tcol = "town" if "town" in tw else "NAME"
ess = t[t["COUNTYFP"] == "013"].to_crs(32618)
ov = gpd.overlay(ess[["GEOID", "geometry"]], tw[[tcol, "geometry"]], how="intersection")
ov["a"] = ov.area
t["town"] = t["GEOID"].map(ov.sort_values("a").groupby("GEOID")[tcol].last().map(name)).fillna("")

town_of = dict(zip(t["GEOID"], t["town"]))
flows, summary = {}, {}
for ht, g in fl.groupby("ht"):
    tot = int(g["S000"].sum())
    inr = g[g["wt"].isin(idx)]
    own = int(g.loc[g["wt"].map(town_of).fillna("") == town_of.get(ht, "?"), "S000"].sum())
    essex_jobs = int(g.loc[g["wt"].str[2:5] == "013", "S000"].sum())
    flows[ht] = [[idx[w], int(n)] for w, n in zip(inr["wt"], inr["S000"])]
    summary[ht] = {"workers": tot, "own_town": round(own / tot * 100), "essex": round(essex_jobs / tot * 100),
                   "newark": round(int(g.loc[g["wt"].map(town_of) == "Newark", "S000"].sum()) / tot * 100)}
t["id"] = t.index
t["county"] = t["COUNTYFP"].map(COUNTY_NAME)
t["in_essex"] = t["COUNTYFP"] == "013"
for k in ("workers", "own_town", "essex", "newark"):
    t[k] = t["GEOID"].map(lambda g: summary.get(g, {}).get(k))
t["geometry"] = t.to_crs(32618).geometry.simplify(15).to_crs(t.crs)
write(t[["id", "GEOID", "county", "town", "in_essex", "workers", "own_town", "essex", "newark", "geometry"]],
      dst / "essex-commute-tracts.geojson")
(dst / "essex-commute-flows.json").write_text(json.dumps(flows, separators=(",", ":")))
print(f"essex-commute-flows.json: {len(flows)} home tracts, {(dst / 'essex-commute-flows.json').stat().st_size // 1024} KB")

# --- SCI ------------------------------------------------------------------------------------
z = gpd.read_file(src / "sci_zcta.gpkg")
ties = pd.read_csv(src / "sci_ties.csv", dtype={"user_region": str, "friend_region": str})
z["geometry"] = z.geometry.simplify(30)
z["town"] = z["town"].fillna("").map(name)
write(z[["zip", "essex", "town", "pop", "geometry"]], dst / "essex-sci-zips.geojson")
out = {}
for u, g in ties.groupby("user_region"):
    out[u] = {f: round(float(r), 2) for f, r in zip(g["friend_region"], g["ratio"])}
(dst / "essex-sci-ties.json").write_text(json.dumps(out, separators=(",", ":")))
print(f"essex-sci-ties.json: {len(out)} Essex ZIP codes, {(dst / 'essex-sci-ties.json').stat().st_size // 1024} KB")
