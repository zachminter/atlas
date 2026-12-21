"""Request 2016-20 ACS tract tables for the Part 3 maps from IPUMS NHGIS:
occupancy status (B25002: all housing units, vacant) and median value of
owner-occupied homes (B25077), for New Jersey tracts and the nation.

Usage: python fetch_part3_tracts.py <file holding the NHGIS API key> <output folder>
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
    "datasets": {"2016_2020_ACS5a": {"dataTables": ["B25002", "B25077"], "geogLevels": ["nation", "tract"]}},
    "geographicExtents": ["340"],
    "dataFormat": "csv_header",
    "breakdownAndDataTypeLayout": "single_file",
    "description": "Essex atlas: Part 3 tract vacancy and home value, ACS 2016-20",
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
