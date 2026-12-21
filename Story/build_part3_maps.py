"""Data for three Part 3 maps.

data/part3-tracts-2020.geojson  2020 tracts (the site's essex-tracts-2020 shapes):
    vacancy  share of housing units vacant, ACS 2016-20 (B25002), percent
    hv       median value of owner-occupied homes / US median (B25077); null where
             the ACS publishes no median (too few owner-occupied homes)
data/part3-school-local.geojson  Essex towns with the local-tax part of school
    spending per pupil (from essex-fiscal-towns.geojson, NJ DOE Taxpayers' Guide).

Usage: python build_part3_maps.py <essexcountyatlas> <folder with the NHGIS extract from fetch_part3_tracts.py>
"""
import re
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

SITE, H = Path(sys.argv[1]), Path(sys.argv[2])
D = SITE / "data"

tr = pd.read_csv(next(H.glob("*_tract.csv")), skiprows=[1], dtype=str, encoding="latin1")
tr = tr[(tr.STATEA == "34") & (tr.COUNTYA == "013")].copy()
for c in ("AMUEE001", "AMUEE003", "AMWBE001"):
    tr[c] = pd.to_numeric(tr[c], errors="coerce")
us = pd.read_csv(next(H.glob("*_nation.csv")), skiprows=[1], dtype=str, encoding="latin1")
US_VALUE = float(us.AMWBE001.iloc[0])
tr["tract"] = tr.TRACTA.astype(int)
tr["vacancy"] = (100 * tr.AMUEE003 / tr.AMUEE001).where(tr.AMUEE001 > 0).round(1)
tr["hv"] = (tr.AMWBE001 / US_VALUE).round(2)
tr["units"] = tr.AMUEE001

g = gpd.read_file(D / "essex-tracts-2020.geojson")[["tract", "geometry"]]
g["tract"] = g.tract.astype(int)
g = g.merge(tr[["tract", "units", "vacancy", "hv"]], on="tract", how="left")
miss = g.vacancy.isna().sum()
g.to_file(D / "part3-tracts-2020.geojson", driver="GeoJSON")
print(f"US median home value 2016-20: ${US_VALUE:,.0f}; {len(g)} tracts, {miss} without vacancy, "
      f"{g.hv.isna().sum()} without a median value")

f = gpd.read_file(D / "essex-fiscal-towns.geojson")
f = f[f.county == "Essex"].copy()
f["local_pp"] = f.school_text.map(lambda t: int(re.findall(r"\$([\d,]+)", t)[1].replace(",", "")))
f[["label", "local_pp", "school_text", "geometry"]].to_file(D / "part3-school-local.geojson", driver="GeoJSON")
print(f.sort_values("local_pp")[["label", "local_pp"]].to_string(index=False))
