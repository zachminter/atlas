"""Write the fiscal-gap (translucent borders) results as GeoJSON for the site.

Usage: python export_fiscal_for_site.py <analysis output dir> <site dir>
Run fiscal_gap.py first. Writes, under <site dir>:
  data/essex-fiscal-towns.geojson    Essex and its land neighbours, with fiscal values
  data/essex-borders-fiscal.geojson  each border, with its 2x2 quadrant
  images/translucent-2x2.png         the scatter chart
After re-running, bump the ?v= on both files in maps/essex-borders.yaml.
"""
import json
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import shapely

src, site = Path(sys.argv[1]), Path(sys.argv[2])
name = lambda t: t.replace("City of Orange", "Orange")
money = lambda v: f"${v:,.0f}"
income = lambda v: "$250,000+" if v >= 250000 else money(v)
# Neighbours across the Passaic or Newark Bay only, with no land border with Essex:
# left off the site's map so only towns that touch Essex on land are shaded.
WATER_ONLY = {"Bayonne", "Jersey City", "East Newark", "Harrison", "Kearny", "North Arlington", "Lyndhurst"}


def write(gdf, path):
    gdf = gdf.to_crs(4326)
    gdf["geometry"] = shapely.set_precision(gdf.geometry.values, 0.00001)
    data = json.loads(gdf.to_json(drop_id=True))
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"{path.name}: {len(gdf)} features, {path.stat().st_size // 1024} KB")


t = pd.read_csv(src / "town_fiscal.csv", dtype={"GEOID": str})
T = t.set_index("town")
shapes = gpd.read_file(src / "towns.geojson")[["town", "geometry"]]
towns = shapes.merge(t, on="town")
towns = towns.to_crs(32618)  # project first: simplify() works in the layer's units
towns["geometry"] = towns.geometry.simplify(5)  # metres; the site only needs the outline
towns["label"] = towns.town.map(name)
towns = towns[~towns.label.isin(WATER_ONLY)]
towns["ev_pc"] = towns.ev_per_capita
towns["value_text"] = towns.apply(lambda r: f"Taxable property per resident: {money(r.ev_per_capita)}", axis=1)
towns["tax_text"] = towns.apply(lambda r: f"Effective tax rate {r.effective_tax_rate:.2f}%; "
                                          f"average home tax bill {money(r.avg_tax_bill)}", axis=1)
towns["income_text"] = towns.apply(lambda r: f"Median household income: {income(r.median_hh_income)}", axis=1)
towns["school_text"] = towns.apply(lambda r: f"School spending per pupil {money(r.school_pp)}, "
                                             f"of which {money(r.school_local_pp)} from local taxes", axis=1)
write(towns[["label", "county", "ev_pc", "value_text", "tax_text", "income_text", "school_text", "geometry"]],
      site / "data" / "essex-fiscal-towns.geojson")

b = gpd.read_file(src / "borders.geojson")[["town_a", "town_b", "geometry"]]
f = pd.read_csv(src / "border_fiscal.csv")
b = b.merge(f, on=["town_a", "town_b"])
Q = {"translucent": "Translucent: easy to walk across, but a large fiscal gap",
     "closed, unequal": "Closed and unequal: hard to walk across, and a large fiscal gap",
     "open, similar": "Open and similar: easy to walk across, similar tax bases",
     "closed, similar": "Closed but similar: hard to walk across, similar tax bases",
     "not measured": "Openness not measured (too few streets near the line)"}


def pair(col, fmt, r):
    p, q = r.poorer_side, r.richer_side
    return f"{name(p)} {fmt(T.at[p, col])} · {name(q)} {fmt(T.at[q, col])}"


rows = []
for _, r in b.iterrows():
    gap = (f"{name(r.richer_side)} has {r.ev_pc_ratio:.1f}× the taxable property per resident "
           f"of {name(r.poorer_side)}")
    rows.append({
        "label": f"{name(r.poorer_side)} | {name(r.richer_side)}",
        "quadrant": r.quadrant,
        "ev_ratio": r.ev_pc_ratio,
        "detour": None if r.quadrant == "not measured" else round(r.detour_median, 2),
        "quadrant_text": Q[r.quadrant],
        "gap_text": gap,
        "detour_text": ("" if r.quadrant == "not measured" else
                        f"Walking detour across: {r.detour_median:.2f}"),
        "value_text": "Property per resident: " + pair("ev_per_capita", money, r),
        "income_text": "Median household income: " + pair("median_hh_income", income, r),
        "bill_text": "Average home tax bill: " + pair("avg_tax_bill", money, r),
        "school_text": ("Same school district" if r.same_school_district else
                        "Locally funded school spending per pupil: " + pair("school_local_pp", money, r)),
        "geometry": r.geometry,
    })
write(gpd.GeoDataFrame(rows, crs=b.crs), site / "data" / "essex-borders-fiscal.geojson")

(site / "images").mkdir(exist_ok=True)
shutil.copy(src / "translucent_2x2.png", site / "images" / "translucent-2x2.png")
print("copied translucent-2x2.png")
