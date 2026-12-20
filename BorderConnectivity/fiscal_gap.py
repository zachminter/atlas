"""Fiscal gap across each measured border, for the "translucent borders" 2x2.

A translucent border is physically open (easy to walk across) but separates
towns with very different tax bases. This script puts a fiscal measure on both
sides of every border in output/borders.csv, so each border can be placed on
a 2x2 of physical openness (walking detour) against fiscal gap.

Inputs (all in fiscal_inputs/, downloaded December 2026):
  2025TEV.pdf          NJ Division of Taxation, Amended Table of Equalized
                       Valuations 2025 (certified Oct 1 2025, amended by Tax
                       Court Jan 30 2026). Column 6 = net equalized valuation,
                       i.e. the full market value of taxable property.
  2025taxrates.pdf     NJ Division of Taxation, 2025 General and Effective
                       Tax Rates.
  2025AvgResStat.pdf   NJ Division of Taxation, 2025 average residential
                       (Class 2) assessment and tax bill.
  Total_Spending.xlsx, Vital_Statistics_TGES26.xlsx
                       NJ DOE Taxpayers' Guide to Education Spending 2026:
                       total spending per pupil 2024-25 and the share of
                       district revenue from local taxes.
  nhgis0010_*_NJ.csv   IPUMS NHGIS: 2020 Census P.L. 94-171 (P1 total
                       population) and ACS 2020-2024 5-year (B01003 population,
                       B19013 median household income, B19301 per capita
                       income), county subdivisions, trimmed to New Jersey.

Needs pdftotext (poppler; comes with Git for Windows' ucrt64) and pandas,
openpyxl, matplotlib.

Outputs (output/):
  town_fiscal.csv      one row per town (the 42 towns on the borders)
  border_fiscal.csv    borders.csv + both sides' fiscal values, gaps, quadrant
  translucent_2x2.png  scatter of detour vs fiscal gap
"""
import json
import math
import re
import subprocess
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
IN = HERE / "fiscal_inputs"
OUT = HERE / "output"

# Thresholds for the 2x2. "Open" matches the green classes on the Borders
# page (walking detour under 1.5x the straight line). "Big gap" = one side has
# at least 1.5x the taxable property value per resident of the other.
OPEN_DETOUR = 1.5
BIG_GAP = 1.5

NJ_COUNTY = {"02": "Bergen", "07": "Essex", "09": "Hudson", "14": "Morris",
             "16": "Passaic", "20": "Union"}

# Name in the Division of Taxation tables, where "TOWN " prefix matching
# within the county would be wrong or ambiguous.
TAX_NAME = {"City of Orange": "ORANGE CITY TWP", "Chatham": "CHATHAM BORO",
            "South Orange": "SOUTH ORANGE VILLAGE TWP"}

# School district(s) serving each town: (county, DOE district code, grades).
# Towns whose elementary district sends grades 7-12 or 9-12 to a regional
# district get both, weighted by the number of grades each covers. Lincoln
# Park and East Newark pay high-school tuition out of their own budgets (DOE
# type "K-12|K-8"), so they need no second district.
WEST_ESSEX = ("Essex", 5630, 6)          # West Essex Regional, grades 7-12
HANOVER_PARK = ("Morris", 1990, 4)       # Hanover Park Regional, 9-12
PASSAIC_VALLEY = ("Passaic", 3990, 4)    # Passaic Valley Regional, 9-12
SCHOOL = {
    "Belleville": [("Essex", 250, 13)], "Bloomfield": [("Essex", 410, 13)],
    "Caldwell": [("Essex", 660, 13)], "West Caldwell": [("Essex", 660, 13)],
    "Cedar Grove": [("Essex", 760, 13)], "East Orange": [("Essex", 1210, 13)],
    "Essex Fells": [("Essex", 1400, 7), WEST_ESSEX],
    "Fairfield": [("Essex", 1465, 7), WEST_ESSEX],
    "North Caldwell": [("Essex", 3630, 7), WEST_ESSEX],
    "Roseland": [("Essex", 4530, 7), WEST_ESSEX],
    "Glen Ridge": [("Essex", 1750, 13)], "Irvington": [("Essex", 2330, 13)],
    "Livingston": [("Essex", 2730, 13)], "Millburn": [("Essex", 3190, 13)],
    "Montclair": [("Essex", 3310, 13)], "Newark": [("Essex", 3570, 13)],
    "Nutley": [("Essex", 3750, 13)], "City of Orange": [("Essex", 3880, 13)],
    "Maplewood": [("Essex", 4900, 13)], "South Orange": [("Essex", 4900, 13)],
    "Verona": [("Essex", 5370, 13)], "West Orange": [("Essex", 5680, 13)],
    "Lyndhurst": [("Bergen", 2860, 13)], "North Arlington": [("Bergen", 3600, 13)],
    "Bayonne": [("Hudson", 220, 13)], "East Newark": [("Hudson", 1200, 13)],
    "Harrison": [("Hudson", 2060, 13)], "Jersey City": [("Hudson", 2390, 13)],
    "Kearny": [("Hudson", 2410, 13)], "Chatham": [("Morris", 785, 13)],
    "East Hanover": [("Morris", 1190, 9), HANOVER_PARK],
    "Florham Park": [("Morris", 1530, 9), HANOVER_PARK],
    "Lincoln Park": [("Morris", 2650, 13)], "Montville": [("Morris", 3340, 13)],
    "Clifton": [("Passaic", 900, 13)],
    "Little Falls": [("Passaic", 2700, 9), PASSAIC_VALLEY],
    "Wayne": [("Passaic", 5570, 13)], "Elizabeth": [("Union", 1320, 13)],
    "Hillside": [("Union", 2190, 13)], "Springfield": [("Union", 5000, 13)],
    "Summit": [("Union", 5090, 13)], "Union": [("Union", 5290, 13)],
}


def pdf_lines(name):
    # -raw keeps each row's numbers on the same line as its name; -layout
    # shifts the tax-rate table by one row.
    txt = subprocess.run(["pdftotext", "-raw", str(IN / name), "-"],
                         capture_output=True, text=True, check=True).stdout
    return txt.splitlines()


def num(s):
    return float(s.replace("$", "").replace(",", ""))


# --- Division of Taxation tables ------------------------------------------
tev = {}   # code -> (name, assessed, ratio, net equalized valuation)
for ln in pdf_lines("2025TEV.pdf"):
    m = re.match(r"^(\d{4}) (.+?)\**\s+([\d,]+) ([\d.]+) [\d,]+ [\d,]+ [\d,]+ ([\d,]+)$", ln)
    if m:
        tev[m[1]] = (m[2].strip(), num(m[3]), float(m[4]), num(m[5]))

avgres = {}  # code -> (avg assessment, avg tax bill)
for ln in pdf_lines("2025AvgResStat.pdf"):
    m = re.match(r"^(\d{4}) (.+?) [\d,]+ (\$[\d,]+) (\$[\d,]+) ", ln)
    if m:
        avgres[m[1]] = (num(m[3]), num(m[4]))

rates = {}   # (county, NAME) -> (general, effective)
county = None
for ln in pdf_lines("2025taxrates.pdf"):
    m = re.match(r"^(\w[\w ]*?) County$", ln.strip())
    if m:
        county = m[1]
        continue
    m = re.match(r"^([A-Z][A-Z .'-]+?) ([\d.]+) ([\d.]+)$", ln.strip())
    if m and county:
        rates[(county, m[1])] = (float(m[2]), float(m[3]))


def find_code(town, cty):
    want = TAX_NAME.get(town, town.upper())
    cc = {v: k for k, v in NJ_COUNTY.items()}[cty]
    hits = [c for c, v in tev.items() if c[:2] == cc and
            (v[0] == want or v[0].startswith(want + " "))]
    assert len(hits) == 1, (town, hits)
    return hits[0]


# --- Census (NHGIS) --------------------------------------------------------
def nhgis(pattern):
    f = next(IN.glob(pattern))
    d = pd.read_csv(f, skiprows=[1], dtype=str, encoding="latin-1")
    d["GEOID"] = "34" + d["COUNTYA"].str.zfill(3) + d["COUSUBA"].str.zfill(5)
    return d.set_index("GEOID")


pl = nhgis("*ds248_2020*_NJ.csv")
acs = nhgis("*ds272_20245*_NJ.csv")

# --- DOE school spending ----------------------------------------------------
ts = pd.read_excel(IN / "Total_Spending.xlsx", header=1)
ts = ts.iloc[:, [0, 1, 9]]
ts.columns = ["county", "code", "pp"]
vs = pd.read_excel(IN / "Vital_Statistics_TGES26.xlsx", header=1)
vs = vs.iloc[:, [1, 2, 6]]
vs.columns = ["county", "code", "local_share"]
school = (ts[pd.to_numeric(ts.code, errors="coerce").notna()]
          .assign(code=lambda d: d.code.astype(int))
          .merge(vs.assign(code=lambda d: pd.to_numeric(d.code, errors="coerce")),
                 on=["county", "code"], how="left")
          .set_index(["county", "code"]))


def school_values(town):
    parts = SCHOOL[town]
    w = sum(g for *_, g in parts)
    pp = sum(float(school.loc[(c, k), "pp"]) * g for c, k, g in parts) / w
    local = sum(float(school.loc[(c, k), "pp"]) * float(school.loc[(c, k), "local_share"]) * g
                for c, k, g in parts) / w
    return pp, local


# --- One row per town ---------------------------------------------------------
towns = json.load(open(OUT / "towns.geojson"))["features"]
rows = []
for f in towns:
    p = f["properties"]
    t, cty, geoid = p["town"], p["county"], p["GEOID"]
    code = find_code(t, cty)
    name, assessed, ratio, ev = tev[code]
    gen, eff = rates[(cty, name)]
    avg_ass, avg_bill = avgres[code]
    pop = float(acs.loc[geoid, "AUO6E001"])
    pp, local_pp = school_values(t)
    rows.append(dict(
        town=t, county=cty, GEOID=geoid, cd_code=code, tax_name=name,
        pop_2020=int(pl.loc[geoid, "U7B001"]), pop_acs=int(pop),
        median_hh_income=float(acs.loc[geoid, "AURUE001"]),
        per_capita_income=float(acs.loc[geoid, "AUSYE001"]),
        equalized_value=ev, ev_per_capita=round(ev / pop),
        assessment_ratio=ratio, general_tax_rate=gen, effective_tax_rate=eff,
        avg_home_value=round(avg_ass / (ratio / 100)), avg_tax_bill=avg_bill,
        school_pp=round(pp), school_local_pp=round(local_pp)))
town = pd.DataFrame(rows).sort_values(["county", "town"])
town.to_csv(OUT / "town_fiscal.csv", index=False)
T = town.set_index("town")

# --- Borders ----------------------------------------------------------------
b = pd.read_csv(OUT / "borders.csv")


def ratio(col, r):
    a, c = T.at[r.town_a, col], T.at[r.town_b, col]
    return max(a, c) / min(a, c)


for col, short in [("ev_per_capita", "ev_pc"), ("median_hh_income", "income"),
                   ("avg_tax_bill", "bill"), ("school_local_pp", "school_local")]:
    b[f"{short}_a"] = b.town_a.map(T[col])
    b[f"{short}_b"] = b.town_b.map(T[col])
    b[f"{short}_ratio"] = b.apply(lambda r: round(ratio(col, r), 2), axis=1)
b["eff_rate_diff"] = (b.town_a.map(T.effective_tax_rate) -
                      b.town_b.map(T.effective_tax_rate)).abs().round(3)
b["richer_side"] = b.apply(lambda r: r.town_a if r.ev_pc_a >= r.ev_pc_b else r.town_b, axis=1)
b["poorer_side"] = b.apply(lambda r: r.town_b if r.richer_side == r.town_a else r.town_a, axis=1)
b["same_school_district"] = b.apply(lambda r: SCHOOL[r.town_a] == SCHOOL[r.town_b], axis=1)


def quadrant(r):
    if r.low_confidence or pd.isna(r.detour_median):
        return "not measured"
    open_ = r.detour_median < OPEN_DETOUR
    big = r.ev_pc_ratio >= BIG_GAP
    return {(True, True): "translucent", (True, False): "open, similar",
            (False, True): "closed, unequal", (False, False): "closed, similar"}[(open_, big)]


b["quadrant"] = b.apply(quadrant, axis=1)
b.to_csv(OUT / "border_fiscal.csv", index=False)

# --- Report -------------------------------------------------------------------
pd.set_option("display.width", 200)
print(town[["town", "county", "pop_acs", "ev_per_capita", "effective_tax_rate",
            "avg_tax_bill", "median_hh_income", "school_pp", "school_local_pp"]].to_string(index=False))
print()
print(b.quadrant.value_counts().to_string())
m = b[b.quadrant != "not measured"]
print(f"\n{len(m)} measured borders; corr(log detour, log EV gap) = "
      f"{m.detour_median.apply(math.log).corr(m.ev_pc_ratio.apply(math.log)):.2f}")
cols = ["town_a", "town_b", "detour_median", "walk_per_km", "ev_pc_ratio",
        "income_ratio", "school_local_ratio", "richer_side", "quadrant"]
print(m.sort_values(["quadrant", "ev_pc_ratio"], ascending=[True, False])[cols].to_string(index=False))

# --- Chart ---------------------------------------------------------------------
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

COL = {"translucent": "#7b3294", "open, similar": "#1a9850",
       "closed, unequal": "#d73027", "closed, similar": "#999999"}
fig, ax = plt.subplots(figsize=(10, 7.5))
for q, g in m.groupby("quadrant"):
    ax.scatter(g.detour_median, g.ev_pc_ratio, s=40, c=COL[q], label=f"{q} ({len(g)})",
               edgecolor="white", linewidth=0.6, zorder=3)
# Label the translucent borders and the largest gaps elsewhere; the rest are
# in border_fiscal.csv.
lab = m[(m.quadrant == "translucent") | (m.ev_pc_ratio >= 2.3)]
# Hand-placed labels where the default (left of translucent points, right of
# the rest) collides: (dx, dy) in points, and alignment.
NUDGE = {"East Orange | Glen Ridge": (5, -2, "left"), "Newark | Bloomfield": (5, -2, "left"),
         "Little Falls | North Caldwell": (5, 2, "left"),
         "West Orange | Millburn": (-5, 5, "right"), "East Orange | South Orange": (5, 3, "left")}
for _, r in lab.iterrows():
    t = f"{r.poorer_side} | {r.richer_side}"
    left = r.quadrant == "translucent"
    dx, dy, ha = NUDGE.get(t, (-5, -2, "right") if left else (5, -2, "left"))
    ax.annotate(t, (r.detour_median, r.ev_pc_ratio), fontsize=6.5, color="#333",
                textcoords="offset points", xytext=(dx, dy), ha=ha)
for x, y, t in [(1.02, 5.6, "TRANSLUCENT: open, fiscally divided"),
                (5.4, 5.6, "CLOSED, UNEQUAL"), (1.02, 0.97, "OPEN, SIMILAR"),
                (5.4, 0.97, "CLOSED, SIMILAR")]:
    ax.text(x, y, t, fontsize=8, color="#555", weight="bold",
            ha="left" if x < 2 else "right", va="top" if y > 2 else "bottom")
ax.axvline(OPEN_DETOUR, color="#666", lw=0.8, ls="--")
ax.axhline(BIG_GAP, color="#666", lw=0.8, ls="--")
ax.set_xscale("log")
ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
ax.set_yscale("log")
ax.set_xticks([1, 1.5, 2, 3, 5])
ax.set_xticklabels(["1", "1.5", "2", "3", "5"])
ax.set_yticks([1, 1.5, 2, 3, 4])
ax.set_yticklabels(["1×", "1.5×", "2×", "3×", "4×"])
ax.set_xlabel("Walking detour to cross the border (× straight-line distance)  →  more closed")
ax.set_xlim(0.95, 5.6)
ax.set_ylim(0.95, 5.8)
ax.set_ylabel("Fiscal gap: taxable property value per resident, richer ÷ poorer side")
ax.set_title("Translucent borders: physically open, fiscally divided\n"
             "Essex County municipal borders (OSM streets 2026; NJ Table of Equalized Valuations 2025; ACS 2020–24)",
             fontsize=10)
ax.legend(frameon=False, fontsize=8, loc="upper right", bbox_to_anchor=(0.99, 0.9), title="labels: poorer | richer side", title_fontsize=7)
ax.grid(alpha=0.2, which="both")
fig.tight_layout()
fig.savefig(OUT / "translucent_2x2.png", dpi=200)
print("\nwrote", OUT / "town_fiscal.csv", OUT / "border_fiscal.csv", OUT / "translucent_2x2.png")
