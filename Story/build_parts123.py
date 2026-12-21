"""Parts 1-3 of the site story: stories/part1-history.yaml, part2-towns.yaml,
part3-outcomes.yaml. Run build_parts123_data.py first: the numbers in the text
come from data/parts-towns.csv and data/parts-county.csv, so they follow the data.

Historical facts not in the data are cited in each part's footer (Wikipedia
articles on each town, Interstate 280, the 1967 Newark riots, redlining and
the Home Owners' Loan Corporation, Newark Light Rail).

Usage: python build_parts123.py <essexcountyatlas>
"""
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

SITE = Path(sys.argv[1])
D = SITE / "data"
V = "20261222a"
FT = 3424
FOCUS = ["Newark", "Irvington", "East Orange", "Orange", "Maplewood", "South Orange"]
INNER, OUTER = FOCUS[:4], FOCUS[4:]
T = pd.read_csv(D / "parts-towns.csv")
C = pd.read_csv(D / "parts-county.csv").set_index("year")
POP = pd.read_csv(D / "essex-towns-population-1930-2020.csv").set_index("municipality")
val = lambda t, y, f: T[(T.town == t) & (T.year == y)][f].iloc[0]
now = T[T.year == 2020].set_index("town")
pct = lambda v: f"{v:.1f}%" if 99.5 <= v < 100 else f"{v:.0f}%"
x = lambda v: f"{v:.1f}&times;"
usd = lambda v: f"${v:,.0f}"


def first_minority(t):
    d = T[(T.town == t) & T.pct_white.notna()].sort_values("year")
    hit = d[d.pct_white < 50]
    return int(hit.year.iloc[0]) if len(hit) else None


# HOLC grades by town: share of each town's graded land in each grade.
holc = gpd.read_file(D / "essex-redlining.geojson").to_crs(FT)
holc["geometry"] = holc.geometry.make_valid()
holc["combined_s"] = pd.to_numeric(holc.combined_s)
holc = holc[holc.combined_s > 0]
muni = gpd.read_file(D / "essex-municipalities-land.geojson").to_crs(FT)
muni["geometry"] = muni.geometry.make_valid()
muni["town"] = muni.BASENAME.replace({"City of Orange": "Orange"})
H = {}
for t in FOCUS:
    g = muni[muni.town == t].union_all()
    parts = {s: holc[holc.combined_s == s].union_all().intersection(g).area for s in holc.combined_s}
    tot = sum(parts.values())
    H[t] = dict(best=100 * sum(a for s, a in parts.items() if s <= 1.5) / tot,
                red=100 * sum(a for s, a in parts.items() if s >= 3.5) / tot)

# ---- Layers ------------------------------------------------------------------------------
RACE = """      fill-color:
        - step
        - [get, pct_white]
        - "#7d7d7d"
        - 0
        - "#f1eef6"
        - 20
        - "#bdc9e1"
        - 40
        - "#74a9cf"
        - 60
        - "#2b8cbe"
        - 80
        - "#045a8d"
      fill-opacity: 1
      fill-outline-color: "rgba(255,255,255,0.6)"
"""
INCOME = """      fill-color:
        - step
        - [get, ratio]
        - "#7d7d7d"
        - 0
        - "#8c510a"
        - 0.5
        - "#d8b365"
        - 0.75
        - "#f6e8c3"
        - 0.9
        - "#f5f5f5"
        - 1.1
        - "#c7eae5"
        - 1.5
        - "#5ab4ac"
        - 2
        - "#01665e"
      fill-opacity: 1
      fill-outline-color: "rgba(120,120,120,0.35)"
"""


def fill(id_, url, paint, filt=None):
    f = f"    filter: {filt}\n" if filt else ""
    return f"""  - id: {id_}
    type: fill
    source:
      type: geojson
      url: "{url}"
{f}    layout:
      visibility: none
    paint:
{paint}
"""


def glow(id_, filt, case=False):
    """A named highway: a crisp yellow line; with case=True, its thin dark edge (drawn underneath)."""
    return f"""  - id: {id_ + ("-case" if case else "")}
    type: line
    source:
      type: geojson
      url: "data/essex-roads-opened.geojson?v=20261219b"
    filter: {filt}
    layout:
      visibility: none
      line-cap: round
      line-join: round
    paint:
      line-color: "{"#1b1e18" if case else "#ffd23f"}"
      line-width: ["interpolate", ["linear"], ["zoom"], 10, {4.5 if case else 2.5}, 14, {9 if case else 6}]

"""


def hw(id_, year):
    return f"""  - id: {id_}
    type: line
    source:
      type: geojson
      url: "data/essex-roads-opened.geojson?v=20261219b"
    filter: ["all", ["==", ["get", "kind"], "highway"], ["<=", ["coalesce", ["get", "opened"], 0], {year}]]
    layout:
      visibility: none
      line-cap: round
      line-join: round
    paint:
      line-color: "#b9bdb0"
      line-width: ["interpolate", ["linear"], ["zoom"], 10, 1.6, 14, 4]

"""


L = {
    "founded": fill("founded", f"data/part1-founded.geojson?v={V}", """      fill-color:
        - match
        - [get, era]
        - "1666"
        - "#08306b"
        - "1798-1813"
        - "#2171b5"
        - "1839-1869"
        - "#6baed6"
        - "1874-1899"
        - "#c6dbef"
        - "1902-1908"
        - "#f7fbff"
        - "#dddddd"
      fill-opacity: 1
"""),
    "redlining": fill("redlining", "data/essex-redlining.geojson?v=20261221u", """      fill-color:
        - case
        - ["==", ["get", "combined_s"], 1]
        - "#4a7c45"
        - ["==", ["get", "combined_s"], 1.5]
        - "#2166ac"
        - ["==", ["get", "combined_s"], 2]
        - "#7ab3c1"
        - ["==", ["get", "combined_s"], 2.5]
        - "#b5efe6"
        - ["==", ["get", "combined_s"], 3]
        - "#ffff80"
        - ["==", ["get", "combined_s"], 3.5]
        - "#e0a46c"
        - ["==", ["get", "combined_s"], 4]
        - "#d4666a"
        - "rgba(0,0,0,0)"
      fill-opacity: 1
      fill-outline-color: "rgba(0,0,0,0)"
"""),
    **{f"race-{y}": fill(f"race-{y}", f"data/essex-tracts-{y}.geojson?v=20261220s", RACE) for y in (1960, 1970, 1980, 2020)},
    "majority": fill("majority", "data/story-majority.geojson?v=20261221u", """      fill-color:
        - match
        - [coalesce, [get, first_year], 0]
        - 1940
        - "#3f007d"
        - 1960
        - "#3f007d"
        - 1970
        - "#54278f"
        - 1980
        - "#756bb1"
        - 1990
        - "#9e9ac8"
        - 2000
        - "#bcbddc"
        - 2010
        - "#dadaeb"
        - 2020
        - "#efedf5"
        - "#f6efd6"
      fill-opacity: 1
      fill-outline-color: "rgba(120,120,120,0.4)"
"""),
    **{f"income-{y}": fill(f"income-{y}", f"data/essex-income-{y}.geojson?v=20261220s", INCOME) for y in (1970, 2020)},
    "value": fill("value", "data/essex-fiscal-towns.geojson?v=20261221w", filt='["==", ["get", "county"], "Essex"]', paint="""      fill-color:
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
"""),
    "canopy": fill("canopy", "data/essex-canopy-towns.geojson?v=20261221u", """      fill-color:
        - step
        - [get, pct]
        - "#edf8e9"
        - 10
        - "#c7e9c0"
        - 20
        - "#a1d99b"
        - 30
        - "#74c476"
        - 40
        - "#41ab5d"
        - 50
        - "#238b45"
        - 60
        - "#005a32"
      fill-opacity: 1
"""),
    "nocar": fill("nocar", "data/essex-access-bg.geojson?v=20261221u", """      fill-color:
        - step
        - [get, nocar]
        - "#f2f0f7"
        - 5
        - "#dadaeb"
        - 10
        - "#bcbddc"
        - 20
        - "#9e9ac8"
        - 30
        - "#756bb1"
        - 45
        - "#54278f"
      fill-opacity: 1
      fill-outline-color: "rgba(255,255,255,0.35)"
"""),
    "hw-band": f"""  - id: hw-band
    type: line
    source:
      type: geojson
      url: "data/part2-highway-band.geojson?v={V}"
    layout:
      visibility: none
    paint:
      line-color: "#f47230"
      line-width: 1.6

""",
    "sfave-tracts": """  - id: sfave-tracts
    type: line
    source:
      type: geojson
      url: "data/story-springfield-tracts.geojson?v=20261221t"
    layout:
      visibility: none
    paint:
      line-color: "#7a1fa2"
      line-width: 2
      line-dasharray: [2, 1.5]

""",
    "town-lines": """  - id: town-lines
    type: line
    source:
      type: geojson
      url: "data/essex-municipalities-land.geojson?v=20261221u"
    paint:
      line-color: "rgba(255,255,255,0.45)"
      line-width: 0.9

""",
    "focus-lines": """  - id: focus-lines
    type: line
    source:
      type: geojson
      url: "data/essex-municipalities-land.geojson?v=20261221u"
    filter: ["in", ["get", "BASENAME"], ["literal", ["Newark", "Irvington", "East Orange", "City of Orange", "Maplewood", "South Orange"]]]
    paint:
      line-color: "#ffffff"
      line-width: 2.2

""",
    # A dark edge under the white focus-town lines, so they read on light fills too.
    "focus-lines-case": """  - id: focus-lines-case
    type: line
    source:
      type: geojson
      url: "data/essex-municipalities-land.geojson?v=20261221u"
    filter: ["in", ["get", "BASENAME"], ["literal", ["Newark", "Irvington", "East Orange", "City of Orange", "Maplewood", "South Orange"]]]
    paint:
      line-color: "#1b1e18"
      line-width: 4.2

""",
    "glow-gsp": glow("glow-gsp", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Garden State Parkway"]]'),
    "glow-gsp-case": glow("glow-gsp", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Garden State Parkway"]]', case=True),
    "glow-280": glow("glow-280", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Interstate 280"]]'),
    "glow-280-case": glow("glow-280", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Interstate 280"]]', case=True),
    "glow-78": glow("glow-78", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Interstate 78"]]'),
    "glow-78-case": glow("glow-78", '["all", ["==", ["get", "kind"], "highway"], ["==", ["get", "road"], "Interstate 78"]]', case=True),
    "hw-1956": hw("hw-1956", 1956),
    "hw-1977": hw("hw-1977", 1977),
    "sfave": """  - id: sfave
    type: line
    source:
      type: geojson
      url: "data/story-springfield-ave.geojson?v=20261219a"
    layout:
      visibility: none
      line-cap: round
    paint:
      line-color: "#7a1fa2"
      line-width: 4.5

""",
    "founded-labels": f"""  - id: founded-labels
    type: symbol
    source:
      type: geojson
      url: "data/part1-founded-labels.geojson?v={V}"
    layout:
      visibility: none
      text-field: ["get", "label"]
      text-font: ["Noto Sans Bold"]
      text-size: 12
      text-allow-overlap: true
    paint:
      text-color: "#111111"
      text-halo-color: "rgba(255,255,255,0.95)"
      text-halo-width: 2

""",
}
SNAPS = [1797, 1813, 1840, 1869, 1908]
# data/part1-lineage*.geojson: Millburn carries family "Millburn" from 1857 (its own colour, not
# Springfield Township's grey), and the 1908 label reads Nutley (Franklin Township took the name in 1902).
FAM = {"Newark": "#1f4e9c", "Orange": "#f47230", "Bloomfield": "#008a17", "Caldwell": "#f2a600",
       "Springfield": "#b8b8b8", "Millburn": "#9467bd"}


def _tint(h, w=0.5):
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(c + (255 - c) * w) for c in (r, g, b))


def _match(cols):
    return '["match", ["get", "family"], ' + ", ".join(f'"{k}", "{c}"' for k, c in cols.items()) + ', "#dddddd"]'


MATCH_FULL = _match(FAM)
MATCH_TINT = _match({k: _tint(c) for k, c in FAM.items()})
for y in SNAPS:
    L[f"lin-{y}"] = fill(f"lin-{y}", f"data/part1-lineage.geojson?v={V}", f"""      fill-color: ["case", ["==", ["get", "new"], 1], {MATCH_FULL}, {MATCH_TINT}]
      fill-opacity: 1
""", filt=f'["==", ["get", "snap"], {y}]')
    L[f"lin-line-{y}"] = f"""  - id: lin-line-{y}
    type: line
    source:
      type: geojson
      url: "data/part1-lineage.geojson?v={V}"
    filter: ["==", ["get", "snap"], {y}]
    layout:
      visibility: none
    paint:
      line-color: "#ffffff"
      line-width: 2.2

"""
    L[f"lin-lab-{y}"] = f"""  - id: lin-lab-{y}
    type: symbol
    source:
      type: geojson
      url: "data/part1-lineage-labels.geojson?v={V}"
    filter: ["==", ["get", "snap"], {y}]
    layout:
      visibility: none
      text-field: ["get", "text"]
      text-font: ["Noto Sans Bold"]
      text-size: 12
      text-allow-overlap: true
    paint:
      text-color: "#111111"
      text-halo-color: "rgba(255,255,255,0.95)"
      text-halo-width: 2

"""
LIN_LAYERS = [f"{k}-{y}" for y in SNAPS for k in ("lin",)] + [f"lin-line-{y}" for y in SNAPS]
LIN_LABELS = [f"lin-lab-{y}" for y in SNAPS]
LIN_NOTE = '<p class="story-note">Drawn on today\'s town lines; the old lines differed in places.</p>'


def lin(y):
    return [f"lin-{y}", f"lin-line-{y}", f"lin-lab-{y}"]


FOCUS_NAMES = [("NEWARK", -74.195, 40.742), ("IRVINGTON", -74.235, 40.726), ("EAST ORANGE", -74.211, 40.766),
               ("ORANGE", -74.236, 40.771), ("MAPLEWOOD", -74.274, 40.733), ("SOUTH ORANGE", -74.262, 40.749)]
L["focus-names"] = """  - id: focus-names
    type: symbol
    source:
      type: geojson
      data:
        type: FeatureCollection
        features:
""" + "".join(f"""          - type: Feature
            properties: {{ name: "{n}" }}
            geometry: {{ type: Point, coordinates: [{lo}, {la}] }}
""" for n, lo, la in FOCUS_NAMES) + """    layout:
      text-field: ["get", "name"]
      text-font: ["Noto Sans Bold"]
      text-size: 14
      text-letter-spacing: 0.12
    paint:
      text-color: "#111111"
      text-halo-color: "rgba(255,255,255,0.9)"
      text-halo-width: 2

"""

ND = "#7d7d7d"  # no data, on every map


def nd_step(prop, stops):
    """A step colour ramp that paints features without a number in the no-data grey."""
    flat = ", ".join(f'"{c}"' if i % 2 == 0 else str(c) for i, c in enumerate(stops))
    return f'["case", ["==", ["typeof", ["get", "{prop}"]], "number"], ["step", ["get", "{prop}"], {flat}], "{ND}"]'


def fill_flow(id_, url, color, filt=None, outline="rgba(255,255,255,0.3)"):
    f = f"    filter: {filt}\n" if filt else ""
    return f"""  - id: {id_}
    type: fill
    source:
      type: geojson
      url: "{url}"
{f}    layout:
      visibility: none
    paint:
      fill-color: {color}
      fill-opacity: 1
      fill-outline-color: "{outline}"

"""


# The county under every data map: wherever a map has no feature, this grey shows (no data).
L["nodata"] = fill_flow("nodata", "data/essex-municipalities-land.geojson?v=20261221u", f'"{ND}"', outline=ND)
VAC_STOPS = ["#fff5eb", 3, "#fdd0a2", 6, "#fdae6b", 10, "#f16913", 15, "#a63603"]
L["vacancy-2020"] = fill_flow("vacancy-2020", f"data/part3-tracts-2020.geojson?v={V}", nd_step("vacancy", VAC_STOPS))
HV_STOPS = ["#8c510a", 0.5, "#d8b365", 0.75, "#f6e8c3", 0.9, "#f5f5f5", 1.1, "#c7eae5", 1.5, "#5ab4ac", 2, "#01665e"]
L["homevalue-2020"] = fill_flow("homevalue-2020", f"data/part3-tracts-2020.geojson?v={V}", nd_step("hv", HV_STOPS))
SCH_STOPS = ["#f1eef6", 5000, "#bdc9e1", 15000, "#74a9cf", 20000, "#2b8cbe", 23000, "#045a8d"]
L["school-local"] = fill_flow("school-local", f"data/part3-school-local.geojson?v={V}", nd_step("local_pp", SCH_STOPS))
# HOLC, county view: whole grades only; averaged grades in one neutral tone (shown in full for Newark).
L["redlining-all"] = L["redlining"].replace("id: redlining\n", "id: redlining-all\n")
L["redlining"] = L["redlining"].replace('        - "rgba(0,0,0,0)"\n', '        - "rgba(0,0,0,0)"\n', 1)
for half in ("1.5", "2.5", "3.5"):
    i = L["redlining"].index(f'["==", ["get", "combined_s"], {half}]')
    j = L["redlining"].index("\n", L["redlining"].index("\n", i) + 1)  # the colour line after it
    line = L["redlining"][L["redlining"].index("\n", i) + 1:j]
    L["redlining"] = L["redlining"].replace(f'["==", ["get", "combined_s"], {half}]\n{line}',
                                            f'["==", ["get", "combined_s"], {half}]\n        - "#9a9f90"', 1)
DATA = {"redlining", "redlining-all", "race-1960", "race-1970", "race-1980", "race-2020", "majority", "income-1970",
        "income-2020", "value", "canopy", "nocar", "vacancy-2020", "homevalue-2020", "school-local"}
CASED = {"glow-gsp", "glow-280", "glow-78", "focus-lines"}

ALL_TOGGLE = [k for k in L if k not in ("town-lines", "focus-lines", "focus-lines-case", "focus-names")]

# ---- Legends -------------------------------------------------------------------------------
def legend(items, one=False, nodata=False):
    cls = "story-legend one-col" if one else "story-legend"
    items = list(items) + ([(ND, "no data")] if nodata else [])
    return (f'      <ul class="{cls}">\n' + "".join(f'        <li><span style="background:{c}"></span>{t}</li>\n' for c, t in items)
            + "      </ul>\n")


LG_RACE = legend([("#045a8d", "80&ndash;100% white"), ("#2b8cbe", "60&ndash;80%"), ("#74a9cf", "40&ndash;60%"),
                  ("#bdc9e1", "20&ndash;40%"), ("#f1eef6", "under 20%")], nodata=True)
LG_INC = legend([("#01665e", "2&times; US median or more"), ("#5ab4ac", "1.5&ndash;2&times;"), ("#c7eae5", "1.1&ndash;1.5&times;"),
                 ("#f5f5f5", "about the US median"), ("#f6e8c3", "0.75&ndash;0.9&times;"), ("#d8b365", "0.5&ndash;0.75&times;"),
                 ("#8c510a", "under half")], nodata=True)
LG_HOLC = legend([("#4a7c45", "A &ldquo;Best&rdquo;"), ("#7ab3c1", "B &ldquo;Still desirable&rdquo;"),
                  ("#ffff80", "C &ldquo;Declining&rdquo;"), ("#d4666a", "D &ldquo;Hazardous&rdquo;"),
                  ("#9a9f90", "averaged grade (see the Newark close-up)"), (ND, "not graded")])
LG_HOLC_ALL = legend([("#4a7c45", "1 A &ldquo;Best&rdquo;"), ("#2166ac", "1.5"), ("#7ab3c1", "2 B &ldquo;Still desirable&rdquo;"),
                      ("#b5efe6", "2.5"), ("#ffff80", "3 C &ldquo;Declining&rdquo;"), ("#e0a46c", "3.5"),
                      ("#d4666a", "4 D &ldquo;Hazardous&rdquo;"), (ND, "not graded")])
LG_MAJ = legend([("#54278f", "by 1970"), ("#756bb1", "1980"), ("#9e9ac8", "1990"), ("#bcbddc", "2000"),
                 ("#dadaeb", "2010"), ("#efedf5", "2020"), ("#f6efd6", "still majority white")])
def fam_legend(millburn):
    """Each family in two shades: darker = formed since the last map, lighter = already there."""
    rows = [("Newark", "Newark"), ("Orange", "from Orange"), ("Bloomfield", "from Bloomfield"),
            ("Caldwell", "from Caldwell Township")]
    rows.append(("Millburn", "Millburn, from Springfield Township (1857)") if millburn
                else ("Springfield", "Springfield Township (now Union County)"))
    return ('      <ul class="story-legend one-col fam-legend">\n' + "".join(
        f'        <li><span style="background:{FAM[k]}"></span><span style="background:{_tint(FAM[k])}"></span>{t}</li>\n'
        for k, t in rows) + "      </ul>\n"
            + '      <p class="story-note">Left swatch: formed since the last map. Right: formed earlier.</p>\n')


# ---- Writer -------------------------------------------------------------------------------------
def story(path, sid, title_comment, layers, center, zoom, chapters, footer):
    out = ["# yaml-language-server: $schema=https://docs.maplibre-yaml.org/schema/latest/scrollytelling.schema.json\n#\n",
           f"# {title_comment}\n# GENERATED by atlas/Story/build_parts123.py: edit that script, not this file.\n",
           f"type: scrollytelling\nid: {sid}\ntheme: light\nshowMarkers: false\n\n",
           f'config:\n  mapStyle: "styles/basemap.json?v=1"\n  center: {center}\n  zoom: {zoom}\n  interactive: false\n\nlayers:\n']
    expand = lambda ks: [k2 for k in ks for k2 in ([k + "-case", k] if k in CASED else [k])]
    layers = (["nodata"] if DATA & set(layers) else []) + expand(layers)
    out += [L[k] for k in layers]
    out.append("chapters:\n")
    toggles = [k for k in layers if k in ALL_TOGGLE]
    for ch in chapters:
        want = expand(ch.get("show", []))
        if DATA & set(want):
            want = ["nodata"] + want
        show = [k for k in want if k in layers]
        hide = [k for k in toggles if k not in show]
        img = f'    image: "{ch["image"]}?v={V}"\n' if ch.get("image") else ""
        out.append(f"""  - id: {ch["id"]}
    title: "{ch["title"]}"
    description: >-
{ch["text"]}{img}    center: {ch.get("center", center)}
    zoom: {ch.get("zoom", zoom)}
    alignment: left
    layers:
      show: [{", ".join(show)}]
      hide: [{", ".join(hide)}]

""")
    out.append(f"footer: >-\n{footer}")
    (SITE / "stories" / path).write_text("".join(out), encoding="utf-8")
    print("wrote", path)


def p(*paras):
    """Paragraphs as indented HTML for a YAML folded block."""
    return "".join(f"      {s}\n" if s.lstrip().startswith("<") else f"      <p>{s}</p>\n" for s in paras)


def nxt(n, title):
    return f'<p><a class="part-next" href="{["", "part1-history.html", "part2-towns.html", "part3-outcomes.html", "part4-borders.html"][n]}">Continue to Part {n}: {title} &rarr;</a></p>'


def deeper(*links):
    return '<p class="go-deeper">Go deeper in the Map library: ' + " &middot; ".join(f'<a href="{h}">{t}</a>' for h, t in links) + "</p>"


def src(s):
    """The source line at the foot of a chapter that gives a figure."""
    return f'<p class="chapter-source">Source: {s}</p>'


xt = lambda v: f"{v:.1f}\u00d7"   # for titles, which are plain text (no HTML entities)
S_POP = "US Census, town totals 1930&ndash;2020."
S_HIST = "Snyder, <i>The Story of New Jersey's Civil Boundaries</i>, via Wikipedia municipal histories."
S_NHGIS = lambda years: f"US Census {years}, tract data via IPUMS NHGIS."
S_HOLC = "HOLC maps, 1935&ndash;40, via Mapping Inequality (University of Richmond)."
S_HWY = "NJ Road Centerline; opening dates from the <i>New York Times</i>, AARoads and published histories."


# ================================ PART 1 ============================================
cty = POP.loc["Essex County total"]
nw = POP.loc["Newark"]
share30 = 100 * nw["1930"] / cty["1930"]
share20 = 100 * nw["2020"] / cty["2020"]
nw_peak_drop = 100 * (1 - nw["1990"] / nw["1950"])
rest = lambda y: cty[str(y)] - nw[str(y)]
_lost = [(t, 100 * (1 - POP.loc[t, "1990"] / POP.loc[t, "1950"])) for t in POP.index
         if t not in ("Newark", "Essex County total") and POP.loc[t, "1990"] < POP.loc[t, "1950"]]
_lost.sort(key=lambda d: -d[1])
LOST = ("; ".join(f"{t.replace('City of ', '')} lost {v:.0f}%" for t, v in _lost) if _lost else "every town grew")
COUNTY_C, COUNTY_Z = [-74.245, 40.787], 10.55
FOC_C, FOC_Z = [-74.226, 40.747], 12.0
first = {t: first_minority(t) for t in FOCUS}

part1 = [
    dict(id="intro", title="Part 1. How Essex came apart", text=p(
        f"Essex County comprises 22 towns and cities. In 2020 its population was {cty['2020']:,} people. In 1930, {share30:.0f}% lived in one city: Newark. By 2020 it was {share20:.0f}%.",
        "The towns share streets, rail lines and highways. Over the twentieth century some became predominantly Black and lower-income while others remained predominantly white and higher-income. This chapter traces that divergence county-wide: how the municipal boundaries were drawn, how the region grew, and when the towns diverged.",
        '<p class="story-note">Scroll to advance. Each part ends with a link to the next.</p>',
        src(S_POP)),
         show=[]),
    dict(id="lineage-1797", title="Before 1798, Newark Township covered nearly all of Essex", text=p(
        "Newark was settled in 1666. Until 1798 Newark Township covered nearly all of what is now Essex County: the Oranges, Irvington, Maplewood, South Orange, Bloomfield, Montclair, Belleville, Nutley and the hills to the west. Only Millburn, then part of Springfield Township, lay outside it.",
        fam_legend(False), LIN_NOTE, src(S_HIST)),
         show=lin(1797)),
    dict(id="lineage-1813", title="1798–1813: Caldwell, Orange, Bloomfield and Livingston separate", text=p(
        "Caldwell Township (today's Fairfield) formed in 1798 from the western hills. Orange left Newark Township in 1806 and Bloomfield in 1812. Livingston came out of Caldwell Township in 1813.",
        "Each colour is a branch: the towns that later split from Orange, from Bloomfield and from Caldwell Township.",
        fam_legend(False), LIN_NOTE, src(S_HIST)),
         show=lin(1813)),
    dict(id="lineage-1840", title="1834–1840: Clinton Township and Belleville separate", text=p(
        "In 1834 Orange's southern part became Clinton Township: the land that is now Irvington and Maplewood. Belleville left Bloomfield in 1839. Newark became a city in 1836.",
        fam_legend(False), LIN_NOTE, src(S_HIST)),
         show=lin(1840)),
    dict(id="lineage-1869", title="1857–1869: Orange divides into four municipalities", text=p(
        "Millburn formed from Springfield Township in 1857. In 1861 South Orange Township (today's Maplewood) formed from Clinton Township and Orange. East Orange and West Orange left Orange in 1863. Montclair left Bloomfield in 1868, and South Orange became a village inside South Orange Township in 1869.",
        "The Oranges divided over local disputes about the cost of paid police, fire and street departments.",
        fam_legend(True), LIN_NOTE, src(S_HIST)),
         show=lin(1869)),
    dict(id="lineage-1908", title="1874–1908: the county reaches its present 22 municipalities", text=p(
        "Irvington became a village in 1874, Nutley (as Franklin Township) the same year. The Caldwell branch split into Caldwell, Verona Township (now Cedar Grove), North Caldwell, Essex Fells, West Caldwell and Verona; Glen Ridge left Bloomfield in 1895, and Roseland left Livingston in 1908. The rest of Clinton Township went to Newark in 1902.",
        "By 1908 the county had the 22 municipalities it has today. South Orange began as a village inside South Orange Township in 1869 and became fully independent of the township in 1904. The rest of the township, which kept the South Orange name, was renamed Maplewood in 1922. That is why the two neighbouring towns share a school district and a history but have separate governments.",
        fam_legend(True), LIN_NOTE, src(S_HIST)),
         show=lin(1908)),
    dict(id="split", title="One town fragmented into many", text=p(
        "Newark was settled in 1666. Its land took in what are now the Oranges, Bloomfield, Montclair, Belleville and Nutley. Over the next 250 years that land was divided again and again.",
        "Orange left Newark Township in 1806, Bloomfield in 1812. In the 1860s Orange itself split into Orange, East Orange, West Orange and South Orange Township (now Maplewood), after local disputes over the cost of paid police, fire and street departments. South Orange broke off as a village in 1869. Glen Ridge left Bloomfield in 1895: residents on the hill complained of unpaved roads, no water or sewers, and schools miles away. Roseland, in 1908, was the last.",
        "Newark took some land back (Clinton Township in 1902, Vailsburg in 1905), but in 1904 Bloomfield turned down a &ldquo;Greater Newark&rdquo;. The lines on this map are mostly over a century old.",
        legend([("#08306b", "Newark, settled 1666"), ("#2171b5", "1798&ndash;1813"), ("#6baed6", "1839&ndash;1869"),
                ("#c6dbef", "1874&ndash;1899"), ("#f7fbff", "1902&ndash;1908")]),
        '<p class="story-note">Year each town first became its own municipality.</p>',
        src(S_HIST)),
         show=["founded", "founded-labels"]),
    dict(id="connected", title="Separate governments, one rail and streetcar network", text=p(
        "The separate towns remained one region. The Morris &amp; Essex railroad reached Orange in 1836. Horsecars ran up Main Street from Newark to Orange from 1862 and along South Orange Avenue from 1865; the lines were electrified in the 1890s. Newark's City Subway opened in 1935.",
        f"Residents commonly lived in one town and worked in another, with Newark as the centre: in 1950 it still had {nw['1950']:,} residents. The city then lost population for four decades, {nw_peak_drop:.0f}% between 1950 and 1990. The other 21 towns together gained {rest(1990) - rest(1950):,} residents over the same years, though not every town grew: {LOST}.",
        deeper(("essex-population.html", "Population by decade")),
        src(S_POP + " Transit history: Wikipedia, Newark Light Rail and municipal histories.")),
         image="images/part1-population.svg", show=["founded"]),
    dict(id="redlining", title="1930s: HOLC graded Newark and the inner towns lowest", text=p(
        "Between 1935 and 1940 the federal Home Owners' Loan Corporation (HOLC) mapped neighbourhoods by mortgage risk: A &ldquo;Best&rdquo; (green), B &ldquo;Still desirable&rdquo; (blue), C &ldquo;Declining&rdquo; (yellow) and D &ldquo;Hazardous&rdquo; (red). The grades took residents' race into account, and Black neighbourhoods were disproportionately graded D.",
        "The Federal Housing Administration, which insured mortgages from 1934, advised lenders to avoid &ldquo;inharmonious racial groups&rdquo;. From 1945 to 1959 African Americans received less than 2% of federally insured home loans. Historians continue to debate how far the HOLC maps themselves shaped lending; at minimum they record how federal appraisers assessed each place.",
        f"In Essex the D grades were concentrated in Newark and the inner towns. Of the graded land, {pct(H['Newark']['red'])} of Newark's and {pct(H['Irvington']['red'])} of Irvington's was graded D or close to it, against {pct(H['Maplewood']['red'])} of Maplewood's and {pct(H['South Orange']['red'])} of South Orange's. {pct(H['Maplewood']['best'])} of Maplewood's and {pct(H['South Orange']['best'])} of South Orange's was graded A.",
        LG_HOLC,
        src(S_HOLC + " FHA figures: Wikipedia, Redlining.")),
         show=["redlining"]),
    dict(id="newark-1959", title="1959: Newark's planners marked the same neighbourhoods for clearance", text=p(
        "Two decades after the HOLC survey, the Newark Central Planning Board scored every block in the city for &ldquo;blight&rdquo; and sorted it into areas for conservation, rehabilitation and clearance (the 1959 map beside this text).",
        "The blocks it marked for clearance lie in the Central Ward and the neighbourhoods around downtown: the same ground the HOLC had graded lowest, and where, in 1960, most of Newark's Black residents lived (next map). The planners' &ldquo;blight&rdquo; designation coincides with the predominantly Black parts of the city.",
        "On this close-up the half grades (1.5, 2.5, 3.5) are areas where the HOLC grade was averaged with the 1959 score, to show how planners in both periods assessed the same space.",
        LG_HOLC_ALL,
        '<div class="side-figure" hidden><img src="images/newark-urban-renewal-1959.jpg?v=1" width="1400" height="1871" '
        'alt="1959 map of Newark titled Urban Renewal, Newark, New Jersey, shading each block by a weighted penalty score; the clearance blocks, in red, fill the Central Ward and the areas around downtown.">'
        '<p>Urban Renewal &ndash; Newark, New Jersey, October 1959. Source: Newark Central Planning Board.</p></div>',
        src(S_HOLC + " 1959 scores: Newark Central Planning Board, <i>Urban Renewal &ndash; Newark, New Jersey</i>, October 1959.")),
         show=["redlining-all"], center=[-74.102, 40.728], zoom=11.9),
    dict(id="race-1960", title="1960: most tracts under 60% white were in Newark", text=p(
        f"In 1960 Essex County was {pct(C.loc[1960, 'county_white'])} white. Newark was {pct(C.loc[1960, 'newark_white'])} white, the other 21 towns together {pct(C.loc[1960, 'rest_white'])}.",
        "Darker blue means a higher share of white residents. Of the 47 tracts under 60% white, 37 were in Newark; the rest were in East Orange, Montclair and Orange.",
        LG_RACE, src(S_NHGIS("1960"))),
         show=["race-1960"]),
    dict(id="highways", title="1951–1977: the highways cross the inner towns, not Maplewood or South Orange", text=p(
        "The New Jersey Turnpike opened along Newark's eastern edge in 1951 and the Garden State Parkway through the inner suburbs in 1955. Interstate 280 opened west from Newark in 1973, Route 24 in 1974, and I-78 through Newark and Irvington by 1977.",
        "I-280 was built through the centres of Orange, East Orange and Newark, and its construction demolished much of their historic downtowns. The highways pass through the older, denser towns; none crosses Maplewood or South Orange.",
        legend([("#b9bdb0", "limited-access highways open by 1977"), ("#ffd23f", "Parkway, I-280, I-78")], one=True),
        deeper(("essex-highways.html", "Highways"), ("essex-borders.html", "Borders")),
        src(S_HWY)),
         show=["race-1960", "hw-1977", "glow-gsp", "glow-280", "glow-78"]),
    dict(id="uprising", title=f"1960–1970: Newark fell from {pct(C.loc[1960, 'newark_white'])} to {pct(C.loc[1970, 'newark_white'])} white", text=p(
        "From July 12 to 17, 1967, an uprising in Newark left at least 26 people dead. Looting spread along Springfield Avenue, the Central Ward's main business street. Out-migration from Newark continued in the years that followed, much of it to neighbouring Irvington.",
        f"Between 1960 and 1970 the county went from {pct(C.loc[1960, 'county_white'])} to {pct(C.loc[1970, 'county_white'])} white, and Newark from {pct(C.loc[1960, 'newark_white'])} to {pct(C.loc[1970, 'newark_white'])}.",
        LG_RACE, src(S_NHGIS("1960 and 1970") + " Events: Wikipedia, 1967 Newark riots.")),
         show=["race-1970", "hw-1977"]),
    dict(id="majority", title="Tracts became majority non-white outward from Newark, decade by decade", text=p(
        "Each 2020 tract is coloured by the first census in which fewer than half its residents were counted as white.",
        f"Newark crossed by {first['Newark']}, East Orange by {first['East Orange']}, Orange by {first['Orange']}, Irvington by {first['Irvington']}. The change moved outward from Newark through the towns the highways crossed, and by 2020 had reached Bloomfield, Belleville and parts of Montclair and West Orange. Maplewood and South Orange, beside Newark and Irvington, were still majority white in 2020; only their tracts along those town lines had crossed.",
        LG_MAJ, src(S_NHGIS("1970–2020"))),
         show=["majority", "hw-1977"]),
    dict(id="income-2020", title="2020: Difference in incomes across the county compared to the US median", text=p(
        f"By 2020 Essex was {pct(C.loc[2020, 'county_white'])} white. Incomes divide along the same lines: the inner towns sit below the US median, the western and northern suburbs well above it.",
        "Part 2 examines the six towns around Newark's western edge, where that division is sharpest.",
        LG_INC,
        nxt(2, "The focus towns"),
        deeper(("essex-race.html", "Race by decade"), ("essex-income.html", "Income by decade"), ("essex-education.html", "Education by decade")),
        src(S_NHGIS("2020") + " Income: tract median household income as a share of the US median.")),
         show=["income-2020", "focus-lines"]),
]
story("part1-history.yaml", "part1-history", "Part 1 of the story: how Essex County came apart (county-wide).",
      ["founded", *[f"lin-{y}" for y in SNAPS], "redlining", "redlining-all", "race-1960", "race-1970", "majority", "income-2020",
       "town-lines", *[f"lin-line-{y}" for y in SNAPS], "hw-1977", "glow-gsp", "glow-280", "glow-78", "founded-labels",
       *LIN_LABELS],
      COUNTY_C, COUNTY_Z, part1, """  <p>Data: US Census 1930&ndash;2020 (NHGIS tracts from 1960; town totals for every year).
  HOLC grades: the 1930s HOLC maps of Newark and Essex County (Mapping Inequality). Highways: the
  atlas's selection from the NJ Road Centerline, dated from the <i>New York Times</i>, AARoads and
  published histories. History: Wikipedia articles on each municipality (citing Snyder, <i>The Story of
  New Jersey's Civil Boundaries</i>), Newark Light Rail, Redlining, Home Owners' Loan Corporation,
  Interstate 280 (New Jersey) and the 1967 Newark riots, read December 2026. Basemap: OpenFreeMap,
  &copy; OpenStreetMap contributors.</p>
""")
# The "how the parts fit" chapter text mentions Montclair etc. from the majority map; the
# highway chapter's last sentence comes from the data (no Parkway, I-280 or I-78 land in either town).
assert now.loc["Maplewood", "highway_land"] == 0 and now.loc["South Orange", "highway_land"] == 0

# ================================ PART 2 ============================================
rows = "".join(
    f"<tr><td>{t}</td><td>{POP.loc[t, '2020']:,}</td><td>{pct(val(t, 1960, 'pct_white'))} &rarr; {pct(val(t, 2020, 'pct_white'))}</td>"
    f"<td>{x(val(t, 1970, 'income_ratio'))} &rarr; {x(val(t, 2020, 'income_ratio'))}</td></tr>" for t in FOCUS)
TABLE = (f'<table class="stop-table"><tr><th>Town</th><th>Population, 2020</th><th>White, 1960 &rarr; 2020</th>'
         f'<th>Income/US median, 1970 &rarr; 2020</th></tr>{rows}</table>')
hwl = {t: now.loc[t, "highway_land"] for t in FOCUS}
part2 = [
    dict(id="intro", title="Part 2. The focus towns", text=p(
        "Six towns meet around Newark's western edge: Newark, Irvington, East Orange and Orange, and beside them Maplewood and South Orange, which share one school district. In 1960 all six were mostly white, and all but Newark had median incomes above the US median.",
        TABLE,
        f"By 2020 the four inner towns were at most {max(val(t, 2020, 'pct_white') for t in INNER):.0f}% white and below the US median income. Maplewood and South Orange were just over half white, with median incomes more than twice the US median. This part compares the six towns from 1960 to 2020.",
        src(S_NHGIS("1960–2020") + " Income: median household income as a share of the US median.")),
         show=["focus-lines"]),
    dict(id="race-1960", title="1960: all six towns were mostly white", text=p(
        f"In 1960 Irvington was {pct(val('Irvington', 1960, 'pct_white'))} white, Maplewood {pct(val('Maplewood', 1960, 'pct_white'))}, South Orange {pct(val('South Orange', 1960, 'pct_white'))}, Orange {pct(val('Orange', 1960, 'pct_white'))}, East Orange {pct(val('East Orange', 1960, 'pct_white'))} and Newark {pct(val('Newark', 1960, 'pct_white'))}.",
        "The chart follows each town from 1940. The white share in the four inner towns falls steeply in turn, each about a decade after the one before. Maplewood and South Orange change later and more slowly.",
        LG_RACE, src("US Census 1940 and 1950 printed volumes; 1960&ndash;2020 tract data via IPUMS NHGIS.")),
         image="images/part2-white.svg", show=["race-1960", "focus-names"]),
    dict(id="highways", title="Highways run through four of the six towns; none crosses Maplewood or South Orange", text=p(
        "Orange outline: land within a quarter mile of a limited-access highway.",
        f"Irvington: {pct(hwl['Irvington'])} of the town (the Parkway and I-78). East Orange: {pct(hwl['East Orange'])} (the Parkway and I-280). Newark: {pct(hwl['Newark'])}. Orange: {pct(hwl['Orange'])} (I-280). Maplewood and South Orange: none.",
        "I-280 was built through downtown Orange and East Orange, where many commercial buildings and Victorian houses were demolished. East Orange's Greenwood section lies between I-280 and the Parkway.",
        legend([("#ffd23f", "Parkway, I-280, I-78"), ("#f47230", "within &frac14; mile (outline)")], one=True),
        deeper(("essex-borders.html", "Borders: how much highways split each town")),
        src(S_HWY + " Town areas: Census TIGER 2023. History: Wikipedia, Interstate 280 (New Jersey) and East Orange, New Jersey.")),
         show=["hw-band", "hw-1977", "glow-gsp", "glow-280", "glow-78", "focus-names"]),
    dict(id="majority", title=f"The four inner towns became majority non-white by {max(first[t] for t in INNER)}; Maplewood and South Orange did not", text=p(
        f"Town by town: Newark by {first['Newark']}, East Orange by {first['East Orange']}, Orange by {first['Orange']}, Irvington by {first['Irvington']}. Maplewood ({pct(val('Maplewood', 2020, 'pct_white'))} white in 2020) and South Orange ({pct(val('South Orange', 2020, 'pct_white'))}) never did.",
        "Inside Maplewood and South Orange, the tracts that did change are those beside Irvington, Newark and East Orange, mostly within a few blocks of the town line.",
        LG_MAJ, src(S_NHGIS("1960–2020"))),
         show=["majority", "hw-1977", "focus-names"]),
    dict(id="race-2020", title=f"2020: the inner towns are {min(val(t, 2020, 'pct_white') for t in INNER):.0f}–{max(val(t, 2020, 'pct_white') for t in INNER):.0f}% white; Maplewood and South Orange just over half", text=p(
        f"Irvington is {val('Irvington', 2020, 'pct_white'):.1f}% white, East Orange {val('East Orange', 2020, 'pct_white'):.0f}%, Orange {val('Orange', 2020, 'pct_white'):.0f}%, Newark {val('Newark', 2020, 'pct_white'):.0f}%. Maplewood and South Orange are a little over half white, and their least white neighbourhoods are those along the inner towns.",
        LG_RACE,
        deeper(("essex-race.html", "Race by decade")),
        src(S_NHGIS("2020"))),
         show=["race-2020", "focus-names"]),
    dict(id="income-1970", title="1970: Irvington and East Orange near the US median income; Maplewood and South Orange well above", text=p(
        f"In 1970 Irvington and East Orange were close to the US median ({x(val('Irvington', 1970, 'income_ratio'))} and {x(val('East Orange', 1970, 'income_ratio'))}). Maplewood was at {x(val('Maplewood', 1970, 'income_ratio'))}, South Orange at {x(val('South Orange', 1970, 'income_ratio'))}.",
        LG_INC, src(S_NHGIS("1970") + " Median income as a share of the US median, weighted by population.")),
         image="images/part2-income.svg", show=["income-1970", "focus-names"]),
    dict(id="income-2020", title=f"2020: the Irvington–Maplewood income gap grew from {xt(val('Maplewood', 1970, 'income_ratio') / val('Irvington', 1970, 'income_ratio'))} to {xt(val('Maplewood', 2020, 'income_ratio') / val('Irvington', 2020, 'income_ratio'))}", text=p(
        f"By 2020 the four inner towns were all below the US median, from {x(val('Newark', 2020, 'income_ratio'))} in Newark to {x(val('East Orange', 2020, 'income_ratio'))} in East Orange. Maplewood was at {x(val('Maplewood', 2020, 'income_ratio'))} and South Orange at {x(val('South Orange', 2020, 'income_ratio'))}.",
        f"The ratio of Maplewood's median income to Irvington's went from {x(val('Maplewood', 1970, 'income_ratio') / val('Irvington', 1970, 'income_ratio'))} in 1970 to {x(val('Maplewood', 2020, 'income_ratio') / val('Irvington', 2020, 'income_ratio'))} in 2020.",
        LG_INC,
        deeper(("essex-income.html", "Income by decade"), ("essex-story.html", "Irvington and Maplewood, in detail")),
        src(S_NHGIS("1970 and 2020") + " Median income as a share of the US median, weighted by population.")),
         show=["income-2020", "focus-names"]),
    dict(id="holc", title="The 1930s HOLC grades divided these towns along the same lines", text=p(
        f"{pct(H['Maplewood']['best'])} of Maplewood's graded land and {pct(H['South Orange']['best'])} of South Orange's was graded A or close to it; none of the four inner towns had more than {pct(max(H[t]['best'] for t in INNER))}.",
        "Several of the boundaries between high and low grades follow town lines that in 2020 separate the largest income differences. Part 3 compares what each side has today.",
        LG_HOLC,
        nxt(3, "What the split left"),
        src(S_HOLC)),
         show=["redlining", "focus-names"]),
]
story("part2-towns.yaml", "part2-towns", "Part 2 of the story: the six focus towns.",
      ["redlining", "race-1960", "race-2020", "majority", "income-1970", "income-2020", "hw-band",
       "town-lines", "focus-lines", "hw-1977", "glow-gsp", "glow-280", "glow-78", "focus-names"],
      FOC_C, FOC_Z, part2, """  <p>Data: US Census 1940&ndash;2020 (printed volumes for 1940 and 1950; NHGIS tracts from 1960,
  summed to towns). Income: 1950 town figures; from 1960 tract medians as a share of the US median,
  weighted by population. HOLC grades: Mapping Inequality. Highways: the atlas's selection from the NJ
  Road Centerline. History: Wikipedia, Interstate 280 (New Jersey) and East Orange, New Jersey, read
  December 2026. Basemap: OpenFreeMap, &copy; OpenStreetMap contributors.</p>
""")

# ================================ PART 3 ============================================
sf = pd.read_csv(D / "story-springfield.csv")
sfn = pd.read_csv(D / "story-springfield-now.csv").set_index("town")
inner_txt = lambda f, fmt: ", ".join(f"{t} {fmt(now.loc[t, f])}" for t in INNER)
# 2016-20 tract maps (build_part3_maps.py): tracts go to the town holding their interior point.
_tr = gpd.read_file(D / "part3-tracts-2020.geojson").to_crs(FT)
_pt = _tr.assign(geometry=_tr.representative_point())
_tr = gpd.sjoin(_pt, muni[["town", "geometry"]], predicate="within")
TR = {t: _tr[_tr.town == t] for t in FOCUS}
n_tr = lambda t: len(TR[t])
hv_above = lambda t: int((TR[t].hv > 1).sum())
vac10 = lambda t: int((TR[t].vacancy >= 10).sum())
US_HV = 229800
part3 = [
    dict(id="intro", title="Part 3. What the split left", text=p(
        "Parts 1 and 2 traced who lived where. This part compares the six towns on income, housing, the tax base, school revenue, tree canopy and car ownership, mostly for 2020. The same division appears on each measure: Newark, Irvington, East Orange and Orange on one side, Maplewood and South Orange on the other.",
        '<p class="story-note">These maps describe differences. They do not, on their own, establish what caused them.</p>'),
         show=["focus-lines", "focus-names"]),
    dict(id="income", title="Median household income is about three times higher in Maplewood and South Orange", text=p(
        f"Median household income: {inner_txt('income', usd)}. Maplewood {usd(now.loc['Maplewood', 'income'])}, South Orange {usd(now.loc['South Orange', 'income'])}.",
        LG_INC, src("American Community Survey 2020&ndash;24, 5-year estimates.")),
         show=["income-2020", "focus-names"]),
    dict(id="home-value", title=f"Home values: Maplewood's premium over Irvington grew from {xt(val('Maplewood', 1960, 'home_value') / val('Irvington', 1960, 'home_value'))} to {xt(val('Maplewood', 2020, 'home_value') / val('Irvington', 2020, 'home_value'))}", text=p(
        f"In 1960 a typical home in Maplewood was worth {x(val('Maplewood', 1960, 'home_value') / val('Irvington', 1960, 'home_value'))} one in Irvington. By 2020 it was {x(val('Maplewood', 2020, 'home_value') / val('Irvington', 2020, 'home_value'))}.",
        "All six towns follow the regional housing market, including the late-1980s boom and the 2008 crash, but Maplewood and South Orange remain well above the other four throughout. In 2020 homes in Irvington and East Orange were worth less than the US median.",
        f"The map shows each tract's median home value in 2016&ndash;20 against the US median of {usd(US_HV)}. Every tract in Maplewood ({hv_above('Maplewood')} of {n_tr('Maplewood')}) and South Orange ({hv_above('South Orange')} of {n_tr('South Orange')}) is above it; in Irvington {hv_above('Irvington')} of {n_tr('Irvington')} are, and in East Orange {hv_above('East Orange')} of {n_tr('East Orange')}.",
        legend([("#01665e", "2&times; US median or more"), ("#5ab4ac", "1.5&ndash;2&times;"), ("#c7eae5", "1.1&ndash;1.5&times;"),
                ("#f5f5f5", "about the US median"), ("#f6e8c3", "0.75&ndash;0.9&times;"), ("#d8b365", "0.5&ndash;0.75&times;"),
                ("#8c510a", "under half")], nodata=True),
        src("US Census 1960&ndash;2000 and ACS 2006&ndash;10 and 2016&ndash;20, via IPUMS NHGIS. Median value of owner-occupied homes; map: ACS 2016&ndash;20 tracts.")),
         image="images/part3-home-value.svg", show=["homevalue-2020", "focus-names"]),
    dict(id="vacancy", title="Vacancy rose in the inner towns after 1980 and stayed low in Maplewood and South Orange", text=p(
        f"In 1960 between {pct(min(val(t, 1960, 'vacancy') for t in FOCUS))} and {pct(max(val(t, 1960, 'vacancy') for t in FOCUS))} of homes stood empty in the six towns. From 1980 vacancy climbed in the inner towns, to {pct(min(val(t, 2010, 'vacancy') for t in INNER))}&ndash;{pct(max(val(t, 2010, 'vacancy') for t in INNER))} in 2010 after the foreclosure crisis. Maplewood and South Orange stayed at or under {pct(max(val(t, y, 'vacancy') for t in OUTER for y in (2010, 2020)))}.",
        f"The map shows vacancy by tract in 2016&ndash;20. In Irvington {vac10('Irvington')} of {n_tr('Irvington')} tracts and in East Orange {vac10('East Orange')} of {n_tr('East Orange')} had 10% or more of their homes vacant; in Maplewood {vac10('Maplewood')} of {n_tr('Maplewood')} and in South Orange {vac10('South Orange')} of {n_tr('South Orange')}.",
        legend([("#a63603", "15% or more of homes vacant"), ("#f16913", "10&ndash;15%"), ("#fdae6b", "6&ndash;10%"),
                ("#fdd0a2", "3&ndash;6%"), ("#fff5eb", "under 3%")], nodata=True),
        '<p class="story-note">Vacant units include homes for sale or rent and homes held off the market.</p>',
        src("US Census 1960&ndash;2000 and ACS 2006&ndash;10 and 2016&ndash;20, via IPUMS NHGIS; map: ACS 2016&ndash;20 tracts.")),
         image="images/part3-vacancy.svg", show=["vacancy-2020", "focus-names"]),
    dict(id="tax-base", title="Taxable property per resident is about three times higher in Maplewood and South Orange", text=p(
        f"Taxable property per resident: {inner_txt('ev_pc', usd)}. Maplewood {usd(now.loc['Maplewood', 'ev_pc'])}, South Orange {usd(now.loc['South Orange', 'ev_pc'])}.",
        "Municipalities fund schools, police and streets largely from this base. The inner towns levy higher effective tax rates (2.9&ndash;3.8% in Irvington, East Orange and Orange, against about 2.4&ndash;2.5% in Maplewood and South Orange) and rely more on state aid.",
        legend([("#2b8cbe", "$450,000 or more per resident"), ("#74a9cf", "$300,000&ndash;450,000"), ("#a6bddb", "$200,000&ndash;300,000"),
                ("#d0d1e6", "$125,000&ndash;200,000"), ("#f1eef6", "under $125,000")], one=True),
        deeper(("essex-fiscal.html", "Fiscal gap")),
        src("NJ Division of Taxation, Table of Equalized Valuations 2026, with Census population estimates; effective tax rates 2025.")),
         show=["value", "focus-names"]),
    dict(id="schools", title="Spending per pupil is similar; the state supplies most of it in the inner districts", text=p(
        f"Spending per pupil is not lower in the inner towns: {inner_txt('per_pupil', usd)}, against {usd(now.loc['Maplewood', 'per_pupil'])} in the South Orange&ndash;Maplewood district.",
        f"The sources differ. Local taxes give the South Orange&ndash;Maplewood district {usd(now.loc['Maplewood', 'local_per_pupil'])} per pupil; Newark, Irvington, East Orange and Orange raise {usd(min(now.loc[t, 'local_per_pupil'] for t in INNER))}&ndash;{usd(max(now.loc[t, 'local_per_pupil'] for t in INNER))}. The state pays {now.loc[INNER, 'state_aid_share'].min():.0f}&ndash;{now.loc[INNER, 'state_aid_share'].max():.0f}% of the inner districts' school revenue, against {now.loc['Maplewood', 'state_aid_share']:.0f}% in South Orange&ndash;Maplewood.",
        "The map shows the part of each district's spending per pupil that its own property taxes raise. The four inner districts raise under $5,000 per pupil locally; most of the county's other districts raise $20,000 or more.",
        legend([("#045a8d", "$23,000 or more per pupil from local taxes"), ("#2b8cbe", "$20,000&ndash;23,000"),
                ("#74a9cf", "$15,000&ndash;20,000"), ("#bdc9e1", "$5,000&ndash;15,000"), ("#f1eef6", "under $5,000")], one=True),
        src("NJ Department of Education, Taxpayers' Guide to Education Spending 2026.")),
         show=["school-local", "focus-names"]),
    dict(id="canopy", title="Tree canopy is higher in Maplewood and South Orange than in the inner towns", text=p(
        f"Tree canopy covers {pct(now.loc['Maplewood', 'canopy'])} of Maplewood and {pct(now.loc['South Orange', 'canopy'])} of South Orange. In the inner towns: {inner_txt('canopy', pct)}.",
        legend([("#005a32", "60% or more"), ("#238b45", "50&ndash;60%"), ("#41ab5d", "40&ndash;50%"), ("#74c476", "30&ndash;40%"),
                ("#a1d99b", "20&ndash;30%"), ("#c7e9c0", "10&ndash;20%"), ("#edf8e9", "under 10%")], nodata=True),
        deeper(("essex-canopy.html", "Tree canopy, border by border")),
        src("Meta and World Resources Institute, 1&nbsp;m global canopy height map.")),
         show=["canopy", "focus-names"]),
    dict(id="cars", title="More households lack a car in the inner towns", text=p(
        f"Households with no car: {inner_txt('nocar', pct)}. Maplewood {pct(now.loc['Maplewood', 'nocar'])}, South Orange {pct(now.loc['South Orange', 'nocar'])}.",
        "Libraries, pools and most schools are run by each municipality, so for households without a car, access depends largely on what their own town provides within walking distance.",
        legend([("#54278f", "45% or more of households"), ("#756bb1", "30&ndash;45%"), ("#9e9ac8", "20&ndash;30%"),
                ("#bcbddc", "10&ndash;20%"), ("#dadaeb", "5&ndash;10%"), ("#f2f0f7", "under 5%")], nodata=True),
        deeper(("essex-access.html", "Car and walk access")),
        src("American Community Survey 2020&ndash;24, 5-year estimates.")),
         show=["nocar", "focus-names"]),
    dict(id="springfield", title="Springfield Avenue: incomes along the avenue are lower than the rest of each town", text=p(
        "Springfield Avenue is the old main road west from downtown Newark, through Irvington into Maplewood. In July 1967 much of the uprising's damage was along it.",
        f"In 2020 the tracts along the avenue had lower incomes than the rest of their town in all three towns. More households along it have no car: {sfn.loc['Newark', 'nocar_along'] * 100:.0f}% in Newark and {sfn.loc['Irvington', 'nocar_along'] * 100:.0f}% in Irvington. In Maplewood the avenue is where the town is most mixed, and its tree canopy is {sfn.loc['Maplewood', 'canopy_along'] * 100:.0f}%, against {sfn.loc['Maplewood', 'canopy_town'] * 100:.0f}% for Maplewood as a whole.",
        "The avenue runs continuously across both town lines, but the street itself changes at each one. At the Maplewood–Irvington line, the Maplewood side has a narrower roadway, street trees, brick-lined sidewalks and its own business-district signs and lighting. On the Irvington side the road widens, the trees thin out, the sidewalks are plain concrete, and the signs, lighting and storefronts change. Part 4 examines eight such borders: what crosses them and what remains on one side.",
        '<div class="side-figure" hidden><img src="images/springfield-ave-maplewood-irvington.jpg?v=1" width="1600" height="770" '
        'alt="Aerial view of Springfield Avenue at the Maplewood&ndash;Irvington line, marked in red: on the Maplewood side, street trees and brick-edged sidewalks; on the Irvington side, a wider roadway, fewer trees and plain concrete.">'
        '<p>Springfield Avenue at the town line (red): Maplewood on the left, Irvington on the right. Imagery: Google Earth.</p></div>',
        nxt(4, "Translucent borders"),
        deeper(("essex-story.html", "Irvington and Maplewood, in detail")),
        src("Income: US Census 2020 tracts via IPUMS NHGIS. Households without a car: ACS 2020&ndash;24 block groups. Canopy: Meta and WRI.")),
         image="images/story-springfield.svg", show=["income-2020", "sfave", "sfave-tracts"],
         center=[-74.235, 40.733], zoom=12.6),
]
story("part3-outcomes.yaml", "part3-outcomes", "Part 3 of the story: what the split left (outcomes in the focus towns).",
      ["income-2020", "homevalue-2020", "vacancy-2020", "value", "school-local", "canopy", "nocar", "sfave-tracts", "town-lines", "focus-lines", "hw-1977",
       "sfave", "focus-names"],
      FOC_C, FOC_Z, part3, """  <p>Data: home value and vacancy, US Census 1960&ndash;2000 and ACS 2006&ndash;10 and 2016&ndash;20
  (NHGIS; town tables from 1970, tract brackets for 1960). Household income and households without a car:
  ACS 2020&ndash;24. Taxable property: NJ Division of Taxation, Table of Equalized Valuations 2026, with
  Census population estimates; effective tax rates 2025. School money: NJ DOE Taxpayers' Guide to
  Education Spending 2026. Tree canopy: Meta and WRI 1&nbsp;m canopy height. Basemap: OpenFreeMap,
  &copy; OpenStreetMap contributors.</p>
""")
