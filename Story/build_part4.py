"""Part 4 of the site story: translucent borders, as a walk around eight
borders in the focus area (Newark, Irvington, Maplewood, South Orange, Orange,
East Orange).

For each border it finds a main street that crosses it near the middle of the
line (OpenStreetMap, from the border analysis's cache), puts a Street View
point on that street about 70 m into each town, facing the line, and gathers
the border's numbers from the site's data:
  essex-fiscal-years.geojson    type (translucent / open and similar), property,
                                income, school money, state aid
  essex-barrier-pieces.geojson  walking across vs nearby walks
  essex-commute-barriers.geojson commutes across vs a random model
  essex-sci-ties.json           Facebook friendships between the ZIP codes on
                                each side, vs what distance predicts
  essex-canopy-borders.geojson  tree canopy within 200 m of the line

Usage: python build_part4.py <essexcountyatlas> <BorderConnectivity/output> <tl_2023_34_cousub.shp>
Writes data/part4-borders.geojson, data/part4-streetview.geojson,
data/part4-borders.csv and stories/part4-borders.yaml.
"""
import json
import math
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import shapely
from shapely.geometry import Point

SITE, BC, COUSUB = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
D = SITE / "data"
FT = 3424
V = "20261222a"

# The walk around the seam, in order.
STOPS = [("Irvington", "Newark"), ("Irvington", "Maplewood"), ("Maplewood", "Newark"),
         ("Maplewood", "South Orange"), ("South Orange", "East Orange"), ("South Orange", "Orange"),
         ("Orange", "East Orange"), ("East Orange", "Newark")]
FOCUS = ["Newark", "Irvington", "Maplewood", "South Orange", "Orange", "East Orange"]
MUNI = {"Orange": "City of Orange"}  # site town names -> essex-municipalities BASENAME

# One or two sentences per stop that the numbers cannot say on their own.
NOTES = {
    ("Irvington", "Newark"): "Irvington's whole eastern side. Springfield Avenue runs straight across it, as it does at the next stop.",
    ("Irvington", "Maplewood"): "Springfield Avenue crosses here too. <a href=\"part2-towns.html\">Part 2</a> tells these two towns' history.",
    ("Maplewood", "Newark"): "A short line between Maplewood and Newark's Vailsburg section.",
    ("Maplewood", "South Orange"): "The two towns share one school district. This is the control case: a long town line with almost no gap in tax base or income.",
    ("South Orange", "East Orange"): "The shortest of the eight. No street crosses it, so the Street View points sit on the nearest street on each side.",
    ("South Orange", "Orange"): "Orange's southern edge against South Orange.",
    ("Orange", "East Orange"): "Two inner towns that look much alike on both sides of the line.",
    ("East Orange", "Newark"): "East Orange's whole eastern side, and the longest of the eight.",
}


# Street View views picked by hand, replacing the computed point on that side:
# (stop, town) -> (panorama id, lat, lng, heading, street; None = the nearest OSM street).
SV_PICKED = {
    (3, "Maplewood"): ("YBqs9S3EDX2p_ASi5l68Ug", 40.7336008, -74.2456132, 294, "Putnam Street"),
    (5, "South Orange"): ("LXY5y4ciFvTgiSb1C_SRcg", 40.7503634, -74.2359071, 189, None),
    (6, "South Orange"): ("Dr3FMFx0AyUaswAGL6JPHA", 40.7508031, -74.2542769, 212, "Scotland Road"),
    (6, "Orange"): ("FRfj2F54XH7iBOpYl_33PA", 40.7685141, -74.2405095, 45, "Scotland Road"),
}
# What every border's measures need from each town: share of residents within
# 500 m of a limited-access highway, the 2020 vacancy rate, and the part of
# school spending per pupil raised by local taxes.
HWY_M = 500


def key(a, b):
    return frozenset([a, b])


def norm(t):
    return {"City of Orange": "Orange"}.get(t, t)


def pair_of(title, sep):
    return key(*[norm(x.strip()) for x in title.split(sep)])


fy = gpd.read_file(D / "essex-fiscal-years.geojson")
fy["pair"] = fy.title.apply(lambda t: pair_of(t, "|"))
canopy = gpd.read_file(D / "essex-canopy-borders.geojson")
canopy["pair"] = canopy.title.apply(lambda t: pair_of(t, "|"))
pieces = gpd.read_file(D / "essex-barrier-pieces.geojson")
pieces = pieces[pieces.kind == "border"].copy()
pieces["pair"] = pieces.name.apply(lambda t: pair_of(t, "|"))
pieces["excess"] = pd.to_numeric(pieces.excess, errors="coerce")
commute = gpd.read_file(D / "essex-commute-barriers.geojson")
commute = commute[commute.kind == "border"].copy()
commute["pair"] = commute.label.apply(lambda t: pair_of(t, "–"))
commute["barrier"] = pd.to_numeric(commute.barrier, errors="coerce")
ties = json.load(open(D / "essex-sci-ties.json"))
zips = gpd.read_file(D / "essex-sci-zips.geojson").to_crs(FT)
muni = gpd.read_file(D / "essex-municipalities.geojson").to_crs(FT)
muni["town"] = muni.BASENAME.apply(norm)
towns = muni.set_index("town").geometry

# Town measures for the summary table.
hwys = gpd.read_file(D / "essex-roads-opened.geojson")
hwys = hwys[hwys.kind == "highway"].to_crs(FT)
near_hwy = hwys.buffer(HWY_M / 0.3048).union_all()
trs = gpd.read_file(D / "essex-tracts-2020.geojson").to_crs(FT)
trs["a0"] = trs.area


def hwy_share(t):
    """Share of the town's residents within 500 m of a limited-access highway (tract people spread by area)."""
    part = trs.assign(geometry=trs.intersection(towns[t]))
    part = part[~part.is_empty]
    people = part.total * part.area / part.a0
    near = part.total * part.intersection(near_hwy).area / part.a0
    return 100 * near.sum() / people.sum()


TT = pd.read_csv(D / "parts-towns.csv")
VAC = TT[TT.year == 2020].set_index("town").vacancy
fis_t = gpd.read_file(D / "essex-fiscal-towns.geojson").set_index("label")
LOCAL_PP = {norm(t): int(__import__("re").findall(r"\$([\d,]+)", fis_t.loc[t, "school_text"])[1].replace(",", ""))
            for t in fis_t.index if fis_t.loc[t, "county"] == "Essex"}
HWY = {t: hwy_share(t) for t in FOCUS}
print("residents within 500 m of a highway:", {t: round(v) for t, v in HWY.items()})

# OSM drive network (cached by the border analysis).
ox.settings.use_cache = True
ox.settings.cache_folder = str(BC / "osm_cache")
# The same area as the border analysis (county + 5,000 ft), so the cached download is used.
cs = gpd.read_file(COUSUB)
essex = cs[(cs.COUNTYFP == "013") & (cs.ALAND > 0)].to_crs(FT).union_all()
area = gpd.GeoSeries([essex.buffer(5000)], crs=FT).to_crs(4326).iloc[0]
G = ox.graph_from_polygon(area, network_type="drive", retain_all=True)
edges = ox.graph_to_gdfs(G, nodes=False).reset_index().to_crs(FT)
edges["nm"] = edges["name"].apply(lambda v: " / ".join(v) if isinstance(v, list) else (v if isinstance(v, str) else ""))
RANK = {"primary": 0, "secondary": 1, "tertiary": 2, "residential": 3, "unclassified": 3}
edges["rank"] = edges.highway.apply(lambda h: min(RANK.get(x, 9) for x in (h if isinstance(h, list) else [h])))
edges = edges[(edges.nm != "") & (edges["rank"] < 9)]
edges = edges[edges.intersects(towns[FOCUS].union_all().buffer(3000))]


def away(p, cross):
    """Label anchor that puts the label on the far side of the point from the crossing."""
    dx, dy = p.x - cross.x, p.y - cross.y
    if abs(dx) >= abs(dy):
        return "left" if dx > 0 else "right"
    return "bottom" if dy > 0 else "top"


def bearing(p, q):
    """Compass heading from p to q (both in EPSG:3424, y = north)."""
    return (math.degrees(math.atan2(q.x - p.x, q.y - p.y)) + 360) % 360


def side_point(street, cross, town_geom):
    """Where the street meets a circle ~70 m (230 ft) around the crossing, inside the town."""
    for d in (230, 300, 170, 120):
        hits = [p for p in shapely.get_parts(street.intersection(cross.buffer(d, 64).exterior))
                if p.geom_type == "Point" and town_geom.buffer(-20).contains(p)]
        if hits:
            return hits[0]
    return None


def zip_on_side(line, town):
    """The ZIP code covering most of the town's side of the border, within 400 m."""
    band = line.buffer(1300).intersection(towns[town])
    z = zips[zips.intersects(band)].copy()
    z["a"] = z.intersection(band).area
    return z.sort_values("a").zip.iloc[-1]


rows, lines, points = [], [], []
for n, (a, b) in enumerate(STOPS, 1):
    k = key(a, b)
    r = fy[fy.pair == k].iloc[0]
    line = gpd.GeoSeries([r.geometry], crs=4326).to_crs(FT).iloc[0]
    mid = line.interpolate(0.5, normalized=True)

    # Main street crossing nearest the middle of the border.
    near = edges[edges.intersects(line)].copy()
    near["cpt"] = [shapely.get_parts(g)[0] for g in near.geometry.intersection(line)]
    near["dist"] = [p.distance(mid) for p in near.cpt]
    near = near.sort_values(["rank", "dist"])
    best = None
    for e in near.itertuples():
        street = edges[edges.nm == e.nm].geometry.union_all()
        pa, pb = side_point(street, e.cpt, towns[a]), side_point(street, e.cpt, towns[b])
        # Where the street changes name at the line, carry on along the street
        # that leaves most directly opposite.
        if (pa is None) != (pb is None):
            have, town_missing = (pa, b) if pa is not None else (pb, a)
            local = edges[edges.intersects(e.cpt.buffer(400))].geometry.union_all()
            opp = Point(2 * e.cpt.x - have.x, 2 * e.cpt.y - have.y)
            cands = [p for d in (230, 170, 120)
                     for p in shapely.get_parts(local.intersection(e.cpt.buffer(d, 64).exterior))
                     if p.geom_type == "Point" and towns[town_missing].buffer(-20).contains(p)]
            if cands:
                best_p = min(cands, key=lambda p: p.distance(opp) / max(p.distance(e.cpt), 1))
                pa, pb = (pa, best_p) if pa is not None else (best_p, pb)
        if pa is not None and pb is not None and e.dist < 0.45 * line.length:
            best = (e.nm.split(" / ")[0], e.cpt, pa, pb)
            break
    if best is None:
        # No main street crosses (a short border): the nearest street on each
        # side, at least 120 ft back from the line, looking toward it.
        side = []
        for t in (a, b):
            st = edges[edges.intersects(towns[t].buffer(-20)) & (edges.distance(mid) < 800)]
            st = st.assign(p=st.geometry.apply(lambda g: g.interpolate(g.project(mid))))
            st = st[st.p.apply(lambda p: towns[t].buffer(-20).contains(p) and p.distance(line) >= 120)]
            st = st.assign(dd=st.p.apply(lambda p: p.distance(mid))).sort_values(["dd"])
            side.append((st.nm.iloc[0], st.p.iloc[0]))
        names = side[0][0] if side[0][0] == side[1][0] else f"{side[0][0]} and {side[1][0]}"
        best = (names, mid, side[0][1], side[1][1])
        print("  no street crosses; nearest streets:", names)
    street_name, cpt, pa, pb = best

    pts = shapely.get_parts(shapely.union_all([p for p in near.cpt]) if len(near) else shapely.Point())
    n_cross = len(shapely.get_parts(shapely.union_all([p.buffer(60) for p in pts]))) if len(near) else 0
    walk = pieces[pieces.pair == k]
    walk_ok = walk[walk.excess >= 0]
    ex = walk_ok.excess.median() if len(walk_ok) else 1
    walk_txt = ("detours about the same as on nearby walks that cross no line" if abs(ex - 1) < 0.02 else
                f"detours {abs(ex - 1) * 100:.0f}% {'longer' if ex > 1 else 'shorter'} than on nearby walks that cross no line")
    if not len(walk_ok):
        walk_txt = "not measured (too few streets cross it)"
    c = commute[commute.pair == k]
    cb = c.barrier.iloc[0] if len(c) else float("nan")
    commute_txt = ("too few commutes to score" if pd.isna(cb) else
                   "about as many as distance predicts" if abs(cb) < 0.02 else
                   f"{abs(cb) * 100:.0f}% {'fewer' if cb > 0 else 'more'} than distance predicts")
    za, zb = zip_on_side(line, a), zip_on_side(line, b)
    tie = ties.get(za, {}).get(zb) or ties.get(zb, {}).get(za)
    can = canopy[canopy.pair == k]
    rows.append(dict(stop=n, a=a, b=b, type=r.quadrant, street=street_name,
                     property_gap=float(r.ev_2026), income_1970=float(r.inc_1970) if r.inc_1970 else None,
                     income_2020=float(r.inc_2020), higher=norm(r.richer), walk=walk_txt, commute=commute_txt,
                     commute_b=cb,
                     miles=line.length / 5280, n_cross=n_cross,
                     canopy_gap=float(can.gap.iloc[0]) if len(can) else None,
                     canopy_rank=int((pd.to_numeric(canopy.gap) > float(can.gap.iloc[0])).sum() + 1) if len(can) else None,
                     zip_a=za, zip_b=zb, friendships=tie, canopy=can.display.iloc[0] if len(can) else "",
                     stays_line=r.stays_line, aid_line=r.aid_line))
    lines.append(dict(stop=n, title=f"{a} – {b}", type=r.quadrant, geometry=line))
    for town, p in ((a, pa), (b, pb)):
        pano, heading, st = None, round(bearing(p, cpt)), street_name
        if (n, town) in SV_PICKED:
            pano, lat, lng, heading, st = SV_PICKED[(n, town)]
            p = gpd.GeoSeries([Point(lng, lat)], crs=4326).to_crs(FT).iloc[0]
            st = st or edges.loc[edges.distance(p).idxmin(), "nm"].split(" / ")[0]
        points.append(dict(stop=n, town=town, street=st, pano=pano, heading=heading,
                           label=f"{town} side", anchor=away(p, cpt), geometry=p))

R = pd.DataFrame(rows)
R.to_csv(D / "part4-borders.csv", index=False)
L = gpd.GeoDataFrame(lines, crs=FT).to_crs(4326)
L["geometry"] = shapely.set_precision(L.geometry.values, 0.00001)
L.to_file(D / "part4-borders.geojson", driver="GeoJSON")
P = gpd.GeoDataFrame(points, crs=FT).to_crs(4326)
P["lat"], P["lng"] = P.geometry.y.round(6), P.geometry.x.round(6)
P.to_file(D / "part4-streetview.geojson", driver="GeoJSON")
pd.set_option("display.width", 250)
print(R[["stop", "a", "b", "type", "street", "property_gap", "income_1970", "income_2020", "walk", "commute",
         "zip_a", "zip_b", "friendships"]].to_string(index=False))

# ---- The story YAML -------------------------------------------------------------
WORD = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven"}
TYPE = {"translucent": ("#6a4ce2", "translucent"), "open, similar": ("#00b894", "open and similar")}


def cam(geom, zoom=None):
    """Camera centre: the middle of the shape's bounding box. The story
    library already pads the map by the text panel's width, so no offset."""
    b = gpd.GeoSeries([geom], crs=FT).to_crs(4326).total_bounds
    return [round(float(b[0] + b[2]) / 2, 5), round(float(b[1] + b[3]) / 2, 5)]


def fit_zoom(geom, px=600, most=15.6):
    """The zoom at which the shape's longer side spans about `px` pixels."""
    x0, y0, x1, y1 = geom.bounds
    lat = gpd.GeoSeries([geom.centroid], crs=FT).to_crs(4326).iloc[0].y
    metres = max(x1 - x0, y1 - y0) * 0.3048
    return round(float(min(most, math.log2(78271.52 * math.cos(math.radians(lat)) * px / metres))), 2)


def ordinal(n):
    return {1: "", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def x(v):
    return f"{v:.1f}&times;"


def sv_link(p):
    pano = f"&pano={p.pano}" if isinstance(p.pano, str) and p.pano else ""
    return (f"https://www.google.com/maps/@?api=1&map_action=pano{pano}&viewpoint={p.lat},{p.lng}"
            f"&heading={p.heading}&pitch=0&fov=90")


def sv_line(r, pa, pb):
    """Street View links; name each side's street when they differ."""
    if pa.street == pb.street:
        return (f'Street View on <b>{pa.street}</b>: <a href="{sv_link(pa)}" target="_blank" rel="noopener">{r.a} side</a> &middot; '
                f'<a href="{sv_link(pb)}" target="_blank" rel="noopener">{r.b} side</a>')
    return (f'Street View: <a href="{sv_link(pa)}" target="_blank" rel="noopener">{r.a} side, {pa.street}</a> &middot; '
            f'<a href="{sv_link(pb)}" target="_blank" rel="noopener">{r.b} side, {pb.street}</a>')


out = []
w = out.append
w("# yaml-language-server: $schema=https://docs.maplibre-yaml.org/schema/latest/scrollytelling.schema.json\n#\n")
w("# Part 4 of the story: translucent borders, as a walk around eight borders.\n")
w("# GENERATED by atlas/Story/build_part4.py: edit that script (its NOTES for the\n")
w("# per-stop text), not this file.\n")
w("type: scrollytelling\nid: part4-borders\ntheme: light\nshowMarkers: false\n\n")
w("config:\n  mapStyle: \"styles/basemap.json?v=1\"\n")
seam = towns[FOCUS].union_all()
SEAM_Z = fit_zoom(L.to_crs(FT).union_all(), px=700)
w(f"  center: {cam(seam, 12.4)}\n  zoom: 12.4\n  interactive: false\n\nlayers:\n")
w(f"""  # Taxable property per resident (same colours as the Translucent borders view).
  - id: towns-value
    type: fill
    source:
      type: geojson
      url: "data/essex-fiscal-towns.geojson?v=20261221w"
    filter: ["==", ["get", "county"], "Essex"]
    paint:
      fill-color:
        - step
        - ["get", "ev_pc"]
        - "#f1eef6"
        - 125000
        - "#d0d1e6"
        - 200000
        - "#a6bddb"
        - 300000
        - "#74a9cf"
        - 450000
        - "#2b8cbe"
      fill-opacity: 1

  - id: town-lines-case
    type: line
    source:
      type: geojson
      url: "data/essex-municipalities-land.geojson?v=20261221u"
    paint:
      line-color: "#1b1e18"
      line-width: 3

  - id: town-lines
    type: line
    source:
      type: geojson
      url: "data/essex-municipalities-land.geojson?v=20261221u"
    paint:
      line-color: "#ffffff"
      line-width: 1.2

""")
for n in range(1, 9):
    w(f"""  - id: glow-{n}
    type: line
    source:
      type: geojson
      url: "data/part4-borders.geojson?v={V}"
    filter: ["==", ["get", "stop"], {n}]
    layout:
      visibility: none
      line-cap: round
      line-join: round
    paint:
      line-color: "#ffd23f"
      line-width: ["interpolate", ["linear"], ["zoom"], 11, 10, 15, 17]

""")
w(f"""  - id: borders
    type: line
    source:
      type: geojson
      url: "data/part4-borders.geojson?v={V}"
    layout:
      line-cap: round
      line-join: round
    paint:
      line-color: ["match", ["get", "type"], "translucent", "#6a4ce2", "#00b894"]
      line-width: ["interpolate", ["linear"], ["zoom"], 11, 4, 15, 9]

""")
w("chapters:\n")
LEGEND = ("      <ul class=\"story-legend one-col\">\n"
          "        <li><span style=\"background:#6a4ce2\"></span>translucent: people cross, the gap stays</li>\n"
          "        <li><span style=\"background:#00b894\"></span>open and similar: people cross, little gap</li>\n"
          "      </ul>\n")
n_tr = (R.type == "translucent").sum()
w(f"""  - id: intro
    title: "Part 4. Translucent borders"
    description: >-
      <p>Parts 1 to 3 showed how Essex County's towns came apart and what the
      split left behind. This part asks what keeps them apart today, when the
      lines between them are mostly ordinary streets.</p>
      <p>A <b>translucent border</b> is a municipal or highway boundary that
      people, traffic, and those who benefit from regional infrastructure are
      able to cross freely, while the disinvestment, concentrated pollution,
      and loss of connectivity that this infrastructure produces remain on one
      side, and the tax base that could address them remains on the other.</p>
      <p>This part examines eight borders between Newark, Irvington,
      Maplewood, South Orange, Orange and East Orange. All eight are open to
      movement. {WORD[n_tr]} of them separate very different places; the other
      {WORD[8 - n_tr].lower()} do not. What distinguishes them is which towns a border separates.</p>
{LEGEND}      <p class="story-note">Towns are shaded by taxable property per
      resident: darker means more.</p>
    center: {cam(L.to_crs(FT).union_all())}
    zoom: {SEAM_Z}
    alignment: left
    layers:
      hide: [glow-1]

  - id: diagram
    title: "What crosses a translucent border, and what stops at it"
    description: >-
      <p>People and traffic cross the line in both directions, and the
      benefits of regional infrastructure flow outward. The tax base and
      investment stop at the line, and the harms of that infrastructure,
      pollution, disinvestment and lost connectivity, stay on one side.</p>
      <p class="story-note">A schematic, not a map. Green arrows cross the
      border; red ones stop at it.</p>
    image: "images/translucent-diagram.svg?v={V}"
    center: {cam(L.to_crs(FT).union_all())}
    zoom: {SEAM_Z}
    alignment: left
    layers:
      hide: [glow-1]

  - id: measures
    title: "Each border is measured for what crosses it and what stays on one side"
    description: >-
      <p>Each stop gives the same measures.</p>
      <p><b>People and traffic cross freely</b>: how many streets cross the
      line, walking across it compared with nearby walks that cross nothing,
      and commutes across it compared with a model that redraws every commute
      at random with the same length.</p>
      <p><b>Harms stay on one side</b>: the share of residents within
      500&nbsp;m of a limited-access highway, the share of homes vacant, and
      tree canopy within 200&nbsp;m of the line.</p>
      <p><b>The tax base stays on the other</b>: taxable property per
      resident, median household income, and how much of school spending
      local taxes raise.</p>
      <p><b>Social ties stop at the line</b>: Facebook friendships between the
      ZIP codes on each side, compared with what the distance between them
      predicts.</p>
      <p>Each stop also names a street that crosses the line, with a Street View
      link on each side, about 70&nbsp;m from the border.</p>
    center: {cam(L.to_crs(FT).union_all())}
    zoom: {SEAM_Z}
    alignment: left
    layers:
      hide: [glow-1]

""")
for r in R.itertuples():
    k = (r.a, r.b)
    col, kind = TYPE[r.type]
    pa = P[(P.stop == r.stop) & (P.town == r.a)].iloc[0]
    pb = P[(P.stop == r.stop) & (P.town == r.b)].iloc[0]
    low = r.b if r.higher == r.a else r.a
    def inc_txt(v, yr):
        hi, lo = (r.higher, low) if v >= 1 else (low, r.higher)
        return (f"about equal in {yr}" if max(v, 1 / v) < 1.1 else f"{hi} {x(max(v, 1 / v))} {lo} in {yr}")
    inc = "; ".join(t for t in [inc_txt(r.income_1970, 1970) if r.income_1970 else "", inc_txt(r.income_2020, 2020)] if t)
    line_txt = f"{r.miles:.1f} miles; {r.n_cross or 'no'} street{'s' if r.n_cross != 1 else ''} cross it"
    canopy_note = f" (the {(ordinal(r.canopy_rank) + ' ').lstrip()}largest gap of {len(canopy)} town borders measured)" if r.canopy_rank and r.canopy_rank <= 10 else ""
    fr = (f"{r.friendships:.2f}&times; what distance predicts (ZIP {r.zip_a} and {r.zip_b})"
          if r.friendships else "no figure for this ZIP pair")
    geom = L[L.stop == r.stop].to_crs(FT).geometry.iloc[0]
    zoom = fit_zoom(geom)
    hide = [h for m in range(1, 9) if m != r.stop
            for h in (f"glow-{m}",)]
    w(f"""  - id: stop-{r.stop}
    title: "Stop {r.stop}: {r.a}–{r.b}, {kind}"
    description: >-
      <p><span class="stop-type" style="background:{col}"></span><b>{kind.capitalize()}.</b>
      {NOTES[k]}</p>
      <ul class="stop-facts">
        <li><b>The line:</b> {line_txt}</li>
        <li><b>Walking across:</b> {r.walk}</li>
        <li><b>Commutes across:</b> {r.commute}</li>
        <li><b>Friendships:</b> {fr}</li>
        <li><b>Property per resident:</b> {"about equal" if r.property_gap < 1.1 else f"{r.higher} {x(r.property_gap)} {low}"}</li>
        <li><b>Median household income:</b> {inc}</li>
        <li><b>{r.aid_line.replace("State share of school revenue:", "State share of school revenue:</b>")}</li>
        <li><b>Tree canopy:</b> {r.canopy.replace("Tree canopy within 200 m: ", "").replace("City of Orange", "Orange") if r.canopy else "not measured"} within 200&nbsp;m{canopy_note}</li>
      </ul>
      <p class="stop-sv">{sv_line(r, pa, pb)}</p>
      <p class="chapter-source">Sources: OpenStreetMap walking network (OSMnx, 2026); LEHD LODES 8, 2024;
      Meta Social Connectedness Index; NJ Table of Equalized Valuations 2026; US Census 1970 and 2020 (NHGIS);
      NJ DOE Taxpayers' Guide 2026; Meta and WRI canopy height.</p>
    center: {cam(geom, zoom)}
    zoom: {zoom}
    alignment: left
    layers:
      show: [glow-{r.stop}]
      hide: [{', '.join(hide)}]

""")
tr = R[R.type == "translucent"]
op = R[R.type != "translucent"]
med = lambda s: f"{np.nanmedian(s):.1f}"
lowside = lambda r: r.b if r.higher == r.a else r.a


def pair_med(g, d, fmt):
    lo = np.nanmedian([d.get(lowside(r)) for r in g.itertuples()])
    hi = np.nanmedian([d.get(r.higher) for r in g.itertuples()])
    return f"{fmt(lo)} vs {fmt(hi)}"


def per_mile(g):
    return f"{np.nanmedian(g.n_cross / g.miles):.0f}"


def fewer(g):
    v = np.nanmedian(g.commute_b)
    return "about as many as predicted" if abs(v) < 0.02 else f"{abs(v) * 100:.0f}% {'fewer' if v > 0 else 'more'} than predicted"


SEC = lambda t: f'        <tr class="sec"><th colspan="3">{t}</th></tr>\n'
pc = lambda v: f"{v:.0f}%"
usd0 = lambda v: f"${v:,.0f}"
w(f"""  - id: pattern
    title: "The four translucent borders all separate the inner towns from South Orange–Maplewood"
    description: >-
      <p>All eight borders are open to movement. They differ in what stays on each side.</p>
      <table class="stop-table summary-table">
        <tr><th></th><th>Translucent ({len(tr)})</th><th>Open, similar ({len(op)})</th></tr>
{SEC("People and traffic cross freely")}        <tr><td>Streets crossing, per mile of line</td><td>{per_mile(tr)}</td><td>{per_mile(op)}</td></tr>
        <tr><td>Commutes across</td><td>{fewer(tr)}</td><td>{fewer(op)}</td></tr>
{SEC("Harms stay on one side (lower-value side vs higher)")}        <tr><td>Residents within 500&nbsp;m of a highway</td><td>{pair_med(tr, HWY, pc)}</td><td>{pair_med(op, HWY, pc)}</td></tr>
        <tr><td>Homes vacant, 2020</td><td>{pair_med(tr, VAC, pc)}</td><td>{pair_med(op, VAC, pc)}</td></tr>
        <tr><td>Tree canopy gap within 200&nbsp;m</td><td>{med(tr.canopy_gap)} pts</td><td>{med(op.canopy_gap)} pts</td></tr>
{SEC("The tax base stays on the other")}        <tr><td>Taxable property per resident</td><td>{med(tr.property_gap)}&times; higher</td><td>{med(op.property_gap)}&times; higher</td></tr>
        <tr><td>School taxes raised locally, per pupil</td><td>{pair_med(tr, LOCAL_PP, usd0)}</td><td>{pair_med(op, LOCAL_PP, usd0)}</td></tr>
{SEC("Social ties stop at the line")}        <tr><td>Facebook friendships vs what distance predicts</td><td>{med(tr.friendships)}&times;</td><td>{med(op.friendships)}&times;</td></tr>
      </table>
      <p>The four translucent borders all run between the inner towns
      (Newark, Irvington, East Orange, Orange) and the South Orange&ndash;Maplewood
      school district. The four borders inside each group separate towns that
      look alike, and their residents are friends across the line at or above
      the rate distance predicts.</p>
      <p>The town line itself does not make a border translucent. The
      translucent borders are those that divide very different tax bases,
      school systems and social networks while remaining open to movement.</p>
      <p class="story-note">Each figure is the median of the borders in that group.
      &ldquo;Lower-value side vs higher&rdquo; compares the town with less taxable
      property per resident with the town with more.</p>
      <p class="chapter-source">Sources: as for each stop; highways, NJ Road Centerline with US Census 2020
      tract populations; vacancy, ACS 2016&ndash;20 (NHGIS).</p>
{LEGEND}    center: {cam(L.to_crs(FT).union_all())}
    zoom: {SEAM_Z}
    alignment: left
    layers:
      hide: [glow-8]

  - id: limits
    title: "These measures locate the gaps; they do not explain them"
    description: >-
      <p>These measures show where the lines are open and where the gaps sit.
      They do not show why. Part 5 sets out what this analysis cannot show and
      how the work continues.</p>
      <p>Every measure here has its own map, county-wide, in the
      <a href="library.html">Map library</a>.</p>
      <p><a class="part-next" href="part5-limitations.html">Continue to Part 5: Limitations and next steps &rarr;</a></p>
    center: {cam(L.to_crs(FT).union_all())}
    zoom: {SEAM_Z}
    alignment: left

footer: >-
  <p>Data: walking network, OpenStreetMap (OSMnx, December 2026). Commutes: Census
  LEHD LODES 8, 2024. Friendships: Meta Social Connectedness Index, ZIP code pairs.
  Property value: NJ Division of Taxation, Table of Equalized Valuations 2026, with
  Census population estimates. School revenue: NJ DOE Taxpayers' Guide to
  Education Spending 2026. Income: US Census 1970 and 2020 (NHGIS). Tree canopy:
  Meta and WRI 1&nbsp;m canopy height. Street View: Google. Town boundaries: Census
  TIGER 2023. Basemap: OpenFreeMap, &copy; OpenStreetMap contributors.</p>
""")
(SITE / "stories" / "part4-borders.yaml").write_text("".join(out), encoding="utf-8")
print("wrote stories/part4-borders.yaml")
