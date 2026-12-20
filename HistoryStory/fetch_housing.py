"""Request home value and vacancy tables, 1960-2020, from IPUMS NHGIS and
download the result (Irvington & Maplewood story, home values and vacancy).

Home value: 1960 printed-report value of property (NBT61, tracts), 1970
value distribution (NT46A), 1980 and 1990 median value, 2000 median value of
owner-occupied units (NH085A), ACS 2006-10 and 2016-20 median value (B25077).
Vacancy: 1960 printed-report vacancy (NBT44) and total units (NBT41); time
series A43 (occupancy status, 1970-2020, nominal: each census's own
tracts and towns).
Tracts and towns in New Jersey, and the nation.

Usage: python fetch_housing.py <file holding the NHGIS API key> <output folder>
The key is read from the file and sent only to api.ipums.org.
"""
import io
import json
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

key = open(sys.argv[1]).read().strip().split()[-1]
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
API = "https://api.ipums.org/extracts?collection=nhgis&version=2"


def call(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": key, "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:1000]}")


G = ["nation", "cty_sub", "tract"]
ext = call(API, {
    "datasets": {
        "1960_tPH": {"dataTables": ["NBT61", "NBT44", "NBT41"], "geogLevels": ["tract"]},
        "1970_Cnt2": {"dataTables": ["NT46A"], "geogLevels": G},
        "1980_STF1": {"dataTables": ["NT39"], "geogLevels": G},
        "1990_STF1": {"dataTables": ["NH23B"], "geogLevels": G},
        "2000_SF3a": {"dataTables": ["NH085A"], "geogLevels": G},
        "2006_2010_ACS5a": {"dataTables": ["B25077"], "geogLevels": G},
        "2016_2020_ACS5a": {"dataTables": ["B25077"], "geogLevels": G},
    },
    "timeSeriesTables": {"A43": {"geogLevels": G}},
    "timeSeriesTableLayout": "time_by_column_layout",
    "geographicExtents": ["340"],
    "dataFormat": "csv_header",
    "breakdownAndDataTypeLayout": "single_file",
    "description": "Essex atlas: home value and vacancy 1960-2020",
})
n = ext["number"]
print("extract", n, flush=True)
while True:
    st = call(f"https://api.ipums.org/extracts/{n}?collection=nhgis&version=2")
    if st["status"] == "completed":
        break
    if st["status"] in ("failed", "canceled"):
        sys.exit(f"extract {st['status']}")
    time.sleep(15)
url = st["downloadLinks"]["tableData"]["url"]
req = urllib.request.Request(url, headers={"Authorization": key})
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req, timeout=300).read()))
for name in z.namelist():
    if name.endswith(".csv"):
        (out / Path(name).name).write_bytes(z.read(name))
        print("saved", Path(name).name)
