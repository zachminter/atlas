"""Request ACS 2020-2024 5-year block-group tables for New Jersey from IPUMS
NHGIS and download the result.

Tables: B25044 Tenure by Vehicles Available, B19013 Median Household Income,
B01003 Total Population, B25003 Tenure.

Usage: python fetch_acs.py <file holding the NHGIS API key> <output folder>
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


ext = call(API, {
    "datasets": {"2020_2024_ACS5a": {"dataTables": ["B25044", "B19013", "B01003", "B25003"],
                                     "geogLevels": ["blck_grp"]}},
    "geographicExtents": ["340"],
    "dataFormat": "csv_header",
    "breakdownAndDataTypeLayout": "single_file",
    "description": "Essex atlas step 5: vehicles available by block group",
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
