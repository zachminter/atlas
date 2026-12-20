"""Give every segment of the user's MajorRoadways layer an opening date.

Input
  MajorRoadways.shp      the user's own selection of Essex County roads from
                         the NJ Road Centerline file (NJOGIS): highways, their
                         ramps and the main arterials they chose to keep.
  nj-highways.geojson    the statewide highway sections with opening dates
                         already on the site's Highways page (OpenStreetMap
                         lines; dates from Wikipedia and NYCRoads).
Output
  essex-roads-opened.geojson   one feature per segment, with
      road        display name (e.g. "Interstate 280")
      kind        highway | ramp | arterial
      section     which stretch it belongs to
      opened      year the segment opened (draw it from this year on);
                  null for arterials (older streets, always drawn)
      date_text   the opening date as the sources give it
      confidence  exact | announced | approx | unknown
      source      where the date comes from

How dates are assigned
  * Highways (ROADCLASS S1100) take the date of the nearest section of the
    same road in nj-highways.geojson, then the newer findings below override.
  * I-280: west of the Garden State Parkway it opened as one 12-mile stretch,
    announced for June 22, 1973 (NYT, June 12, 1973). Between the Parkway and
    the 1950s Route 58 approach in Newark it opened between 1967 (Parkway
    ramps partly opened Oct 13, 1967) and 1973: drawn from 1967, approximate.
  * I-78: Route 24 to Springfield Ave (Route 124) opened July 3, 1974
    (AARoads); the rest, through Irvington and Newark, was unfinished in June
    1976 (NYT, June 13, 1976) and complete by May 27, 1977 (NJ Turnpike
    history): drawn from 1977, approximate.
  * Route 21 freeway stages (AARoads): William St to Roosevelt Ave, Belleville,
    Dec 12, 1958; on to Highfield Lane, Nutley, Dec 18, 1959; Riverside Ave,
    Newark, to William St, Dec 23, 1964. McCarter Highway downtown 1934-36.
  * Ramps (S1630) take the date of the nearest dated highway.
  * Arterials (S1200, other than Routes 1&9, 21 and 24) are older streets.

Usage: python build_highway_dates.py MajorRoadways.shp nj-highways.geojson OUT.geojson
"""
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely import STRtree
from shapely.geometry import LineString, Point
from shapely.ops import linemerge, nearest_points

FT = 3424  # NJ State Plane (US feet), for distances

src_path, njh_path, out_path = sys.argv[1:4]
g = gpd.read_file(src_path).to_crs(FT)
njh = gpd.read_file(njh_path).to_crs(FT)

g["route"] = g.SHLD_TYPE.fillna("") + " " + g.SHLD_NUM.fillna("").astype(str)
g["mid"] = g.geometry.interpolate(0.5, normalized=True)
mid_ll = gpd.GeoSeries(g["mid"], crs=FT).to_crs(4326)
g["lon"], g["lat"] = mid_ll.x, mid_ll.y

ROADS = {  # route key in MajorRoadways -> road name in nj-highways
    "GSP 151": "Garden State Parkway",
    "INT 280": "I-280",
    "INT 78": "I-78",
    "INT 80": "I-80",
}
NAMES = {"GSP": "Garden State Parkway", "TPK": "New Jersey Turnpike", "INT 280": "Interstate 280",
         "INT 78": "Interstate 78", "INT 80": "Interstate 80", "STR 21": "Route 21",
         "STR 24": "Route 24", "USR 1": "US Routes 1 & 9"}


def nearest_section(geom, cands):
    d = cands.geometry.distance(geom)
    return cands.loc[d.idxmin()], d.min()


rows = []
for i, s in g.iterrows():
    rec = dict(road=s.PRIMENAME, kind=None, section="", opened=None, date_text="",
               confidence="", source="")
    r = s.route.strip()
    rc = s.ROADCLASS
    if rc == "S1100":
        rec["kind"] = "highway"
        if s.SHLD_TYPE == "GSP":
            cands = njh[njh.road == "Garden State Parkway"]
            rec["road"] = NAMES["GSP"]
        elif s.SHLD_TYPE == "TPK":
            cands = njh[njh.road.str.contains("Turnpike")]
            rec["road"] = NAMES["TPK"]
        elif r == "INT 280":
            cands = njh[njh.road == "I-280"]
            rec["road"] = NAMES[r]
        elif r == "INT 78":
            cands = njh[njh.road.str.startswith("I-78")]
            rec["road"] = NAMES[r]
        elif r == "INT 80":
            cands = njh[njh.road == "I-80"]
            rec["road"] = NAMES[r]
        else:
            raise SystemExit(f"unexpected highway {r} {s.PRIMENAME}")
        sec, dist = nearest_section(s.mid, cands)
        rec.update(section=sec.section, opened=int(sec.opened), date_text=sec.date_text,
                   confidence=sec.confidence, source=sec.source)
    elif rc == "S1630":
        rec["kind"] = "ramp"
    else:
        rec["kind"] = "arterial"
    rows.append(rec)

out = gpd.GeoDataFrame(pd.DataFrame(rows), geometry=g.geometry.values, crs=FT)
out["route"] = g.route.str.strip().values
out["lon"], out["lat"] = g.lon.values, g.lat.values

# ---- I-280: split the "Essex Freeway" stretch at the Parkway ---------------
gsp = g[(g.SHLD_TYPE == "GSP") & (g.ROADCLASS == "S1100")].union_all()
i280 = g[(g.route == "INT 280") & (g.ROADCLASS == "S1100")].union_all()
x = gpd.GeoSeries([gsp.intersection(i280).centroid], crs=FT).to_crs(4326)[0]
GSP_LON = x.x
sel = (out.route == "INT 280") & (out.kind == "highway") & out.section.str.startswith("Essex Freeway")
west = sel & (out.lon < GSP_LON)
east = sel & (out.lon >= GSP_LON)
out.loc[west, ["section", "opened", "date_text", "confidence", "source"]] = [
    "Essex Freeway, East Orange to Parsippany (the Oranges, West Orange, Livingston, Roseland)", 1973,
    "June 22, 1973 (opening date announced by Governor Cahill)", "announced",
    "New York Times, June 12, 1973, p. 94 (\"280 Freeway Due to Open June 22\"); "
    "NYT, Apr. 29, 1973, p. 90"]
out.loc[east, ["section", "opened", "date_text", "confidence", "source"]] = [
    "Essex Freeway, Newark to the Garden State Parkway", 1967,
    "between 1967 and 1973 (ramps at the Parkway partly opened Oct. 13, 1967; exact date not found)",
    "approx",
    "Garden State Parkway history (Wikipedia); NYT, Jan. 13, 1966, p. 46; NYT, June 12, 1973, p. 94"]

# ---- I-78: split at Route 124 (Springfield Ave) -------------------------------
# The layer's Route 124 is only its Millburn part, so the interchange with
# Springfield Ave (Springfield/Union) is fixed by hand: the I-78 pieces west of
# it are the ones that run past Millburn's southern tip.
R124_LON = -74.295
sel = (out.route == "INT 78") & (out.kind == "highway") & ~out.section.str.contains("Newark Bay")
out.loc[sel & (out.lon < R124_LON), ["section", "opened", "date_text", "confidence", "source"]] = [
    "Route 24 to Springfield Avenue (Route 124)", 1974,
    "July 3, 1974 (section ends approximate)", "approx",
    "AARoads Wiki, Interstate 78 in New Jersey"]
out.loc[sel & (out.lon >= R124_LON), ["section", "opened", "date_text", "confidence", "source"]] = [
    "Springfield Avenue (Route 124) through Irvington and Newark to the Turnpike", 1977,
    "by May 27, 1977 (still unfinished in June 1976; exact date not found)", "approx",
    "NYT, June 13, 1976, p. 335 (\"End of Impasse On I-78 Sought\"); New Jersey Turnpike history (Wikipedia)"]

# ---- Route 21: freeway stages by latitude along the Passaic -------------------
R21 = [  # (lat from, lat to, section, opened, date_text, confidence, source)
    (0, 40.7343, "McCarter Highway, south of Market Street", 1934, "1934", "exact",
     "New Jersey Route 21 (Wikipedia)"),
    (40.7343, 40.7501, "McCarter Highway, Market Street to Clay Street", 1936, "1936", "exact",
     "New Jersey Route 21 (Wikipedia)"),
    (40.7501, 40.7680, "Clay Street to Riverside Avenue, Newark", 1964,
     "by December 23, 1964 (exact date not found)", "approx", "AARoads Wiki, New Jersey Route 21"),
    (40.7680, 40.7855, "Riverside Avenue, Newark, to William Street, Belleville", 1964,
     "December 23, 1964", "exact", "AARoads Wiki, New Jersey Route 21"),
    (40.7855, 40.8001, "Belleville bypass, William Street to Roosevelt Avenue", 1958,
     "December 12, 1958", "exact", "AARoads Wiki, New Jersey Route 21"),
    (40.8001, 99, "Roosevelt Avenue, Belleville, to Highfield Lane, Nutley", 1959,
     "December 18, 1959", "exact", "AARoads Wiki, New Jersey Route 21"),
]
sel = out.route == "STR 21"
out.loc[sel, "kind"] = "highway"
out.loc[sel, "road"] = NAMES["STR 21"]
for lo, hi, *vals in R21:
    m = sel & (out.lat >= lo) & (out.lat < hi)
    out.loc[m, ["section", "opened", "date_text", "confidence", "source"]] = vals

# ---- Route 24 freeway and US 1&9: from nj-highways ---------------------------
for key, njname in [("STR 24", "Route 24"), ("USR 1", "US 1/9")]:
    sel = out.route == key
    cands = njh[njh.road.str.startswith(njname)]
    out.loc[sel, "kind"] = "highway"
    out.loc[sel, "road"] = NAMES[key]
    for i in out.index[sel]:
        sec, _ = nearest_section(g.loc[i, "mid"], cands)
        out.loc[i, ["section", "opened", "date_text", "confidence", "source"]] = [
            sec.section, int(sec.opened), sec.date_text, sec.confidence, sec.source]
# Route 24: the freeway sources disagree (1972 vs 1976); part opened with I-78.
sel = out.route == "STR 24"
out.loc[sel, ["section", "opened", "date_text", "confidence", "source"]] = [
    "Route 24 freeway, Millburn and Springfield", 1974,
    "built 1967-1976; the part meeting I-78 opened July 3, 1974 (sources give 1972 and 1976 for completion)",
    "approx", "AARoads Wiki, Interstate 78 in New Jersey; New Jersey Routes 24 and 124 (Wikipedia)"]

# ---- Ramps ---------------------------------------------------------------------
# A ramp can't open before the roads it joins. If its name names highways
# ("FR I-78 EB to RT 1 SB"), it takes the latest opening among the nearest
# sections of those highways; otherwise the date of the nearest dated highway.
import re
RAMP_NAMES = [
    (r"\bI[- ]?78\b|\bRT ?78\b|\b78 ?(EB|WB)|0{4}78_", "Interstate 78"),
    (r"\bI[- ]?280\b|\b280\b", "Interstate 280"),
    (r"\bGSP\b|PARKWAY|\bPKWY\b", "Garden State Parkway"),
    (r"TRPK|\bTPK|TURNPIKE|TRNPK", "New Jersey Turnpike"),
    (r"\bNJ ?21\b|\bRT ?21\b", "Route 21"),
    (r"1&9|\bUS ?1\b|\bRT ?1\b", "US Routes 1 & 9"),
    (r"\bNJ ?24\b|\bRT ?24\b", "Route 24"),
    (r"\bI[- ]?80\b", "Interstate 80"),
]
dated = out[(out.kind == "highway") & out.opened.notna()]
for i in out.index[out.kind == "ramp"]:
    geom = g.loc[i, "mid"]
    name = str(g.loc[i, "PRIMENAME"]).upper()
    named = [road for pat, road in RAMP_NAMES if re.search(pat, name)]
    picks = []
    for road in named or [None]:
        cand = dated if road is None else dated[dated.road == road]
        if cand.empty:
            continue
        d = cand.geometry.distance(geom)
        if d.min() <= 8000:  # feet (~2.4 km); ignore a named road that is not nearby
            picks.append((cand.loc[d.idxmin()], d.min()))
    if not picks:
        d = dated.geometry.distance(geom)
        if d.min() > 1000:  # ~300 m from any dated highway: ramp between older streets
            out.loc[i, "kind"] = "arterial"
            continue
        picks = [(dated.loc[d.idxmin()], d.min())]
    h = max(picks, key=lambda p: p[0].opened)[0]
    out.loc[i, ["road", "section", "opened", "date_text", "confidence", "source"]] = [
        f"Ramp: {g.loc[i, 'PRIMENAME']}", f"{h.road}, {h.section}", h.opened,
        f"with {h.road} ({h.date_text})", h.confidence, h.source]

# ---- Arterials ----------------------------------------------------------------
art = out.kind == "arterial"
out.loc[art, ["section", "date_text", "confidence", "source"]] = [
    "older street", "older than the highways", "", "NJ Road Centerline (NJOGIS)"]

# ---- Close small gaps -----------------------------------------------------------
# The source layer has ~230 road ends that stop 3-130 ft short of the next road
# (short intersection / bridge pieces dropped when it was cut from the statewide
# centerline). Extend each such end to the nearest road: to that road's end if one
# is within reach, otherwise onto the line itself (adding a vertex there so the
# two really share a point).
GAP_FT = 130
out = out[~out.geometry.is_empty].copy()
out["geometry"] = [linemerge(gm) if gm.geom_type == "MultiLineString" else gm
                   for gm in out.geometry]
out = out.explode(index_parts=False).reset_index(drop=True)
# simplify (~3 ft) before closing gaps, so the joins added below survive
out["geometry"] = out.geometry.simplify(3)
# the source also holds a few 1-cm slivers (2-point stubs); drop them
out = out[~out.geometry.is_empty & (out.geometry.length >= 1)]
geoms = dict(out.geometry.items())


def ends(gm):
    c = list(gm.coords)
    return [(0, Point(c[0])), (-1, Point(c[-1]))]


def insert_vertex(line, pt):
    c = list(line.coords)
    d = line.project(pt)
    acc = 0.0
    for k in range(len(c) - 1):
        seg = LineString(c[k:k + 2]).length
        if acc + seg >= d:
            if Point(c[k]).distance(pt) < 0.5 or Point(c[k + 1]).distance(pt) < 0.5:
                return line
            return LineString(c[:k + 1] + [pt.coords[0]] + c[k + 1:])
        acc += seg
    return line


closed = 0
for _ in range(2):  # second pass picks up ends whose partner moved in the first
    ids = list(geoms)
    tree = STRtree([geoms[i] for i in ids])
    for i in ids:
        for which, p in ends(geoms[i]):
            near = [ids[j] for j in tree.query(p.buffer(GAP_FT))]
            others = [k for k in near if k != i]
            if not others or min(geoms[k].distance(p) for k in others) < 1:
                continue  # already connected (or nothing nearby)
            # prefer another road's end, else the nearest point on a road
            cand_ends = [(q.distance(p), k, q) for k in others for _, q in ends(geoms[k])
                         if q.distance(p) <= GAP_FT]
            best_line = min(others, key=lambda k: geoms[k].distance(p))
            dl = geoms[best_line].distance(p)
            if dl > GAP_FT:
                continue
            if cand_ends and min(cand_ends)[0] <= dl * 1.5 + 5:
                _, k, target = min(cand_ends, key=lambda t: t[0])
            else:
                k = best_line
                target = geoms[k].interpolate(geoms[k].project(p))
                geoms[k] = insert_vertex(geoms[k], target)
            c = list(geoms[i].coords)
            c = [target.coords[0]] + c if which == 0 else c + [target.coords[0]]
            geoms[i] = LineString(c)
            closed += 1
    for i, gm in geoms.items():
        out.loc[i, "geometry"] = gm
print(f"closed {closed} gaps of up to {GAP_FT} ft")

out["opened"] = out.opened.astype("Int64")
out = out.drop(columns=["lon", "lat", "route"]).to_crs(4326)
out.to_file(out_path, driver="GeoJSON", COORDINATE_PRECISION=6)

# ---- Report --------------------------------------------------------------------
print(f"Parkway crosses I-280 at lon {GSP_LON:.4f}; I-78 meets Route 124 at lon {R124_LON:.4f}")
o = out.copy()
o["km"] = o.to_crs(FT).length * 0.0003048
print(o[o.kind != "arterial"].groupby(["road", "section", "opened", "confidence"], dropna=False)
      .km.sum().round(2).reset_index().query("km > 0.3").to_string())
print(o.groupby("kind").km.sum().round(1).to_dict())
print("ramps:", o[o.kind == "ramp"].groupby("opened").km.sum().round(1).to_dict())
