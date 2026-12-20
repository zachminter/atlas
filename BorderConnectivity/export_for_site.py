"""Write the border connectivity results as small GeoJSON files for the site.

Usage: python export_for_site.py <analysis output dir> <site data dir>
Writes essex-borders.geojson, essex-border-crossings.geojson and
essex-border-samples.geojson.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
name = lambda t: t.replace("City of Orange", "Orange")
BARRIERS = {"highway": "a highway", "rail": "a rail line",
            "park_cemetery": "a park, golf course or cemetery", "river": "a river"}


def write(gdf, path):
    gdf = gdf.to_crs(4326)
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, 0.00001)
    gdf = gdf[~gdf.geometry.is_empty]
    data = json.loads(gdf.to_json(drop_id=True))
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{path.name}: {len(gdf)} features, {path.stat().st_size // 1024} KB")


b = gpd.read_file(src / "borders.geojson")
rows = []
for _, r in b.iterrows():
    along = {k: r[f"along_{k}"] for k in BARRIERS}
    main = max(along, key=along.get)
    barrier = main if along[main] >= 0.3 else "none"
    low = bool(r["low_confidence"])
    rows.append({
        "label": f"{name(r.town_a)} – {name(r.town_b)}",
        "kind": r["kind"],
        "low_confidence": low,
        "detour": None if low else round(float(r["detour_median"]), 2),
        "drive_per_km": round(float(r["drive_per_km"]), 1),
        "barrier": barrier,
        "detour_text": ("Too few streets near the line to measure (water, river or parkland)"
                        if low else
                        f"Detour index {r['detour_median']:.2f}: walking across takes "
                        f"{r['detour_median']:.1f}× the straight-line distance"),
        "crossing_text": (f"{int(r['drive_crossings'])} street crossings in "
                          f"{r['length_km']:.1f} km ({r['drive_per_km']:.1f} per km); "
                          f"{int(r['walk_crossings'])} on foot"),
        "barrier_text": ("Runs along " + BARRIERS[barrier] + f" for {along[barrier]:.0%} of its length"
                         if barrier != "none" else "No highway, rail line, park or river along most of it"),
        "geometry": r.geometry,
    })
write(gpd.GeoDataFrame(rows, crs=b.crs), dst / "essex-borders.geojson")

c = gpd.read_file(src / "crossings.geojson")[["mode", "geometry"]]
c["mode"] = c["mode"].map({"drive": "Street crossing", "walk only": "Path or footway only (no cars)"})
write(c, dst / "essex-border-crossings.geojson")

s = gpd.read_file(src / "detour_samples.geojson")
s = s[s["status"] == "ok"][["detour", "geometry"]]
write(s, dst / "essex-border-samples.geojson")

# --- Within-town measures (within_town.py) ------------------------------------
ROADS = [("NJTP", "New Jersey Turnpike"), ("GSP", "Garden State Parkway"), ("I 280", "I-280"),
         ("I 78", "I-78"), ("I 80", "I-80"), ("I 95", "I-95"), ("NJ 21", "Route 21"),
         ("NJ 24", "Route 24"), ("US 1", "US 1/9"), ("US 22", "US 22")]


def road_label(road):
    """OSM ref (e.g. "I 95 / NJTP (New Jersey Turnpike)") -> a plain name"""
    ref = road.split(" (")[0]
    if "Pulaski Skyway" in road:
        return "Pulaski Skyway (US 1/9)"
    for code, label in ROADS:  # first match wins: the Turnpike before I-95
        if code in ref:
            return label + (" express lanes" if "EXPR" in ref else "")
    return ref

if (src / "streets_detour.gpkg").exists():
    # streets_green.gpkg (naip_greenness.py) is streets_detour.gpkg plus greenness
    green_file = src / "streets_green.gpkg"
    st = gpd.read_file(green_file if green_file.exists() else src / "streets_detour.gpkg")
    st = st[["d", "geometry"] + (["green_share"] if "green_share" in st else [])]
    st["geometry"] = st.geometry.simplify(2)
    st["d"] = st["d"].round(2)
    if "green_share" in st:  # g: percent of the 20 m either side of the street that is green
        st["g"] = (st.pop("green_share") * 100).round().astype("Int64")
    write(st, dst / "essex-streets.geojson")

    hw = gpd.read_file(src / "highway_detour.gpkg")
    hw["low_confidence"] = hw["detour"].isna()
    hw["detour"] = hw["detour"].round(2)
    hw["label"] = hw["road"].map(road_label)
    hw = hw[hw["in_essex"]]
    hw["detour_text"] = hw.apply(
        lambda r: "Too few streets on both sides to measure" if r.low_confidence else
        f"Detour index {r.detour:.2f}: crossing on foot takes {r.detour:.1f}× the straight-line distance",
        axis=1)
    hw["sample_text"] = hw["samples"].map(lambda n: f"{n} test pairs, 200 m out on each side")
    write(hw[["label", "detour", "low_confidence", "detour_text", "sample_text", "geometry"]],
          dst / "essex-highway-barriers.geojson")

    tc = gpd.read_file(src / "town_connectivity.gpkg")
    tc["label"] = tc["town"].map(name)
    tc["hfi_text"] = tc.apply(lambda r: (
        f"Highway Fragmentation Index {r.hfi:.2f}: highways split its {r.pop2020:,} residents "
        f"into {r.pieces_with_people} pieces; the largest holds {r.largest_piece_share:.0%}")
        if r.hfi > 0 else f"Highway Fragmentation Index 0: no highway divides its {r.pop2020:,} residents",
        axis=1)
    tc["hwy_text"] = tc.apply(lambda r: f"{r.highway_km:.1f} km of highway ({r.highway_km_per_km2:.2f} km per km²)"
                              if r.highway_km > 0 else "No highway", axis=1)
    tc["street_text"] = tc.apply(lambda r: (
        f"Average street detour {r.street_detour_mean:.2f}; {r.share_streets_detour_over_2:.0%} of "
        f"streets over 2; {r.intersections_per_km2:.0f} intersections per km²"), axis=1)
    # Street detour near and away from highways, per town (length-weighted):
    # within 200 m of a motorway, 200-500 m, and over 500 m away
    st_all = gpd.read_file(src / "streets_detour.gpkg")
    hwy_lines = gpd.read_file(src / "highway_detour.gpkg").geometry.union_all()
    st_all["zone"] = pd.cut(st_all.geometry.distance(hwy_lines), [-1, 200, 500, 1e9],
                            labels=["near", "mid", "far"])
    for z in ["near", "mid", "far"]:
        sub = st_all[st_all["zone"] == z]
        grp = sub.groupby("town")
        tc[f"d_{z}"] = tc["town"].map(grp.apply(lambda q: np.average(q["d"], weights=q["len"]),
                                                include_groups=False)).round(2)
        tc[f"km_{z}"] = tc["town"].map(grp["len"].sum() / 1000).round(1)
        tc[f"over15_{z}"] = tc["town"].map(grp.apply(
            lambda q: q.loc[q["d"] > 1.5, "len"].sum() / q["len"].sum(), include_groups=False)).round(2)
    extra = []
    if green_file.exists():  # street greenness per town, overall and near / away from highways
        sg = gpd.read_file(green_file).dropna(subset=["green_share"])
        sg["zone"] = pd.cut(sg.geometry.distance(hwy_lines), [-1, 200, 500, 1e9], labels=["near", "mid", "far"])
        wavg = lambda q: np.average(q["green_share"], weights=q["len"]) * 100
        tc["green"] = tc["town"].map(sg.groupby("town").apply(wavg, include_groups=False)).round()
        for z in ["near", "far"]:
            tc[f"green_{z}"] = tc["town"].map(sg[sg["zone"] == z].groupby("town").apply(
                wavg, include_groups=False)).round()
        tc["green_text"] = tc["green"].map(lambda g: f"Streets {g:.0f}% green on average (within 20 m, NAIP 2025)")
        extra = ["green", "green_near", "green_far", "green_text"]
    tc["geometry"] = tc.geometry.simplify(5)
    write(tc[["label", "hfi", "street_detour_mean", "hfi_text", "hwy_text", "street_text",
              "d_near", "d_mid", "d_far", "km_near", "over15_near", "over15_far"] + extra + ["geometry"]],
          dst / "essex-town-connectivity.geojson")
