"""Springfield Avenue's centreline in Essex County, from the cached
OpenStreetMap drive network (the same OSM download as the border analysis).

Usage: python get_springfield_ave.py <tl_2023_34_cousub.shp> <BorderConnectivity/output> <out.geojson>
"""
import sys
from pathlib import Path

import geopandas as gpd
import osmnx as ox
from shapely.ops import linemerge, unary_union

cous, bc, outp = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
ox.settings.use_cache = True
ox.settings.cache_folder = str(bc / "osm_cache")
cs = gpd.read_file(cous)
towns = cs[(cs.COUNTYFP == "013") & (cs.ALAND > 0)].copy()
towns["town"] = towns.NAME.replace({"South Orange Village": "South Orange"})
towns = towns.to_crs(3424)
essex = towns.union_all()
area = gpd.GeoSeries([essex.buffer(5000)], crs=3424).to_crs(4326).iloc[0]
G = ox.graph_from_polygon(area, network_type="drive", retain_all=True)
e = ox.graph_to_gdfs(G, nodes=False).reset_index()
nm = e["name"].apply(lambda v: " ".join(v) if isinstance(v, list) else (v or ""))
s = e[nm.str.contains("Springfield Avenue")].to_crs(3424)
line = linemerge(unary_union(list(s.geometry)))
parts = gpd.GeoDataFrame(geometry=[line], crs=3424).explode(index_parts=False)
parts = gpd.overlay(parts, towns[["town", "geometry"]], how="intersection", keep_geom_type=True)
parts = parts.dissolve("town").reset_index()
parts["miles"] = (parts.length / 5280).round(2)
print(parts[["town", "miles"]].to_string(index=False))
parts.to_crs(4326).to_file(outp, driver="GeoJSON")
