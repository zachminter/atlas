"""Overview map of border connectivity. Usage: python make_map.py <output_dir>"""
import sys
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D

out = Path(sys.argv[1])
CRS = 32618
towns = gpd.read_file(out / "towns.geojson").to_crs(CRS)
borders = gpd.read_file(out / "borders.geojson").to_crs(CRS)
cross = gpd.read_file(out / "crossings.geojson").to_crs(CRS)
ESSEX = towns["county"] == "Essex"

bins = [1, 1.3, 1.5, 2, 3, 5.01]
colors = ["#1a9850", "#91cf60", "#fee08b", "#fc8d59", "#d73027"]
cmap, norm = ListedColormap(colors), BoundaryNorm(bins, len(colors))

fig, ax = plt.subplots(figsize=(13, 16))
towns[ESSEX].plot(ax=ax, color="#f2f0eb", edgecolor="none")
towns[~ESSEX].plot(ax=ax, color="#fafafa", edgecolor="none")
towns.boundary.plot(ax=ax, color="#bbbbbb", linewidth=0.5)
for _, b in borders.iterrows():
    if b["low_confidence"]:
        gpd.GeoSeries([b.geometry], crs=CRS).plot(ax=ax, color="#9a9a9a", linewidth=1.5,
                                                  linestyle=(0, (3, 2)))
        continue
    gpd.GeoSeries([b.geometry], crs=CRS).plot(
        ax=ax, color=cmap(norm(b["detour_median"])),
        linewidth=1.2 + b["drive_per_km"] * 0.7, capstyle="round")
cross[cross["mode"] == "drive"].plot(ax=ax, color="#222222", markersize=3, zorder=5)
cross[cross["mode"] == "walk only"].plot(ax=ax, color="#2b6cb0", markersize=6,
                                        marker="^", zorder=5)

minx, miny, maxx, maxy = towns[ESSEX].total_bounds
ax.set_xlim(minx - 1500, maxx + 1500)
ax.set_ylim(miny - 1500, maxy + 1500)
ax.set_axis_off()
# label Essex towns at their centre, neighbours by the part inside the view
from shapely.geometry import box
view = box(ax.get_xlim()[0], ax.get_ylim()[0], ax.get_xlim()[1], ax.get_ylim()[1])
for _, t in towns.iterrows():
    shape = t.geometry if t["county"] == "Essex" else t.geometry.intersection(view)
    if shape.is_empty:
        continue
    p = shape.representative_point()
    ax.annotate(t["town"].replace("City of ", "").replace("South Orange", "S. Orange"),
                (p.x, p.y), ha="center", va="center",
                fontsize=9 if t["county"] == "Essex" else 7,
                weight="bold" if t["county"] == "Essex" else "normal",
                color="#333333" if t["county"] == "Essex" else "#888888")
handles = [Line2D([], [], color=c, lw=5,
                  label=f"{lo:g}–{hi:g}" if hi < 5 else f"{lo:g}+ (or no path)")
           for c, lo, hi in zip(colors, bins[:-1], bins[1:])]
handles += [Line2D([], [], color="#9a9a9a", lw=1.5, ls=(0, (3, 2)),
                   label="too few samples (water, parkland)"),
            Line2D([], [], color="#888888", lw=1.5, label="few street crossings / km"),
            Line2D([], [], color="#888888", lw=8, label="many street crossings / km"),
            Line2D([], [], color="#222222", marker="o", lw=0, ms=4, label="street crossing"),
            Line2D([], [], color="#2b6cb0", marker="^", lw=0, ms=6, label="walk-only crossing")]
ax.legend(handles=handles, title="Median detour index\n(walk distance ÷ straight line)",
          loc="lower left", bbox_to_anchor=(1.01, 0), fontsize=9, title_fontsize=10, frameon=True)
ax.set_title("How open are the borders of Essex County's towns?\n"
             "OpenStreetMap walk network, point pairs 300 m apart across each border",
             fontsize=14)
fig.savefig(out / "border_connectivity_map.png", dpi=130, bbox_inches="tight")
print("saved", out / "border_connectivity_map.png")
