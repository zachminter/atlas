"""Export walk_access.py results for essex-access.html.

Usage: python export_access_for_site.py <Access/output> <essexcountyatlas>
Writes data/essex-access-bg.geojson, data/essex-access-points.geojson,
images/access-library.svg.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ACROSS_WORD = {"richer": "a higher-income", "poorer": "a lower-income", "similar": "a similar-income"}

src, site = Path(sys.argv[1]), Path(sys.argv[2])
KINDS = ["library", "school", "park", "pool"]
NOUN = {"library": "library", "school": "public school", "park": "park", "pool": "pool"}
OWN = {"library": "own town's", "school": "own district's", "park": "own town's", "pool": "own town's"}
NO = 99.5  # walk_access caps at 100 minutes: none within reach

bg = gpd.read_file(src / "access_bg.gpkg")
# block groups with fewer than 30 households (port, airport, parkland) are left off the map
bg = bg[bg.hh.fillna(0) >= 30].copy()
bg["geometry"] = bg.geometry.simplify(5)
bg = bg.to_crs(4326)


def mins(v):
    if pd.isna(v):
        return None
    return None if v >= NO else int(round(v))


rows = []
for _, r in bg.iterrows():
    p = {"town": r.town, "hh": int(r.hh), "nocar": int(round(100 * r.nocar_share)),
         "title": f"{r.town}, block group {r.GEOID[-7:-1]}-{r.GEOID[-1]}",
         "cars": f"{100 * r.nocar_share:.0f}% of {int(r.hh):,} households have no car"
                 + (f"; median income ${r.income:,.0f}" if pd.notna(r.income) else "")}
    walks = []
    for k in KINDS:
        own, any_ = mins(r[f"{k}_own_min"]), mins(r[f"{k}_any_min"])
        p[f"{k}_own"] = own if own is not None else 100
        p[f"{k}_far"] = int(own is None or own > 15)
        p[f"{k}_cls"] = 2 * int(r.nocar_share >= 0.2) + p[f"{k}_far"]
        p[f"{k}_across"] = r[f"{k}_across"] or ""
        p[f"{k}_near"] = r[f"{k}_near_town"] or ""
        t = f"{NOUN[k]} {own} min" if own is not None else f"{NOUN[k]}: none in reach"
        if any_ is not None and (own is None or any_ < own - 1):
            t += f" (nearest anywhere {any_} min)"
        walks.append(t)
        p[f"{k}_txt"] = (f"Nearest {NOUN[k]} is in {r[f'{k}_near_town']} ({ACROSS_WORD[r[f'{k}_across']]} town)"
                         if r[f"{k}_across"] else f"Nearest {NOUN[k]} is in {r.town}")
    p["walks"] = "Walk within own town (district for schools): " + "; ".join(walks)
    rows.append(p)

feats = []
for p, g in zip(rows, bg.geometry):
    gj = json.loads(gpd.GeoSeries([g]).to_json())["features"][0]["geometry"]

    def rnd(c):
        return [rnd(x) for x in c] if isinstance(c[0], list) else [round(c[0], 5), round(c[1], 5)]
    gj["coordinates"] = rnd(gj["coordinates"])
    feats.append({"type": "Feature", "properties": p, "geometry": gj})
(site / "data/essex-access-bg.geojson").write_text(
    json.dumps({"type": "FeatureCollection", "features": feats}, separators=(",", ":")), encoding="utf8")

pts = gpd.read_file(src / "access_points.gpkg").to_crs(4326)
pts = pts[pts.town != "outside Essex"]
pts["name"] = pts["name"].fillna("").astype(str).str.replace(r"\s+", " ", regex=True)
pts["label"] = np.where(pts.name != "", pts.name, pts.kind.map(NOUN).str.capitalize())
pts["geometry"] = pts.geometry.set_precision(1e-5)
pts[["kind", "label", "town", "geometry"]].to_file(site / "data/essex-access-points.geojson", driver="GeoJSON")

# Chart: car-free households beyond a 15-minute walk of their town's library
T = pd.read_csv(src / "access_towns.csv")
T = T[T.library_nocar_far > 0].sort_values("library_nocar_far", ascending=False).head(10)
W, rowh, left, top = 225, 19, 68, 34
H = top + rowh * len(T) + 30
mx = 16000
x = lambda v: left + (W - left - 80) * v / mx
poorer = {"Newark", "East Orange", "City of Orange", "Irvington"}
out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-24 0 {W + 60} {H}" fill="#eceee6" font-family="Carlito, Calibri, sans-serif" font-size="12">',
       f'<text x="0" y="13" font-weight="bold">Car-free households more than a</text>',
       f'<text x="0" y="26" font-weight="bold">15-minute walk from their town\'s library</text>']
for i, (_, r) in enumerate(T.iterrows()):
    y = top + 8 + i * rowh
    name = r.town.replace("City of Orange", "Orange")
    col = "#b2182b" if r.town in poorer else "#878787"
    out.append(f'<text x="{left - 6}" y="{y + 12}" text-anchor="end">{name}</text>')
    out.append(f'<rect x="{left}" y="{y + 2}" width="{max(x(r.library_nocar_far) - left, 1):.1f}" height="{rowh - 8}" fill="{col}"/>')
    out.append(f'<text x="{x(r.library_nocar_far) + 4:.1f}" y="{y + 12}">{int(r.library_nocar_far):,}'
               f' <tspan fill="#666">({100 * r.nocar_share:.0f}%)</tspan></text>')
out.append(f'<text x="0" y="{H - 6}" fill="#666" font-size="10">Red: a quarter or more have no car. (%): share car-free.</text>')
out.append("</svg>")
(site / "images/access-library.svg").write_text("\n".join(out), encoding="utf8")
print(len(feats), "block groups;", len(pts), "places")
