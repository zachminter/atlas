"""Recolour the site's other light charts (images/*.svg) for the dark site.

The charts were drawn on white by several scripts. This swaps their neutral
colours (white plate, grey grid, dark text, white marker rings and halos) for
the site's dark tokens and leaves the data colours alone. Charts already drawn
dark (by story_charts.py) are skipped. Run chart_font.py afterwards.

Usage: python dark_charts.py <essexcountyatlas>
"""
import re
import sys
from pathlib import Path

SITE = Path(sys.argv[1])
BG, GRID, AXIS, INK, MUTED = "#262a22", "#3a3f34", "#5d6255", "#eceee6", "#b4b8ab"

# Neutral light-theme colours -> dark tokens. Data hues are not listed, so they stay.
MAP = {
    "#fff": BG, "#ffffff": BG, "white": BG,
    "#f3f3f3": GRID, "#eee": GRID, "#eeeeee": GRID, "#e5e5e5": GRID, "#ddd": GRID, "#e0e0e0": GRID,
    "#bbb": AXIS, "#bbbbbb": AXIS, "#ccc": AXIS, "#999": AXIS, "#999999": AXIS, "#aaa": AXIS,
    "#111": INK, "#111111": INK, "#222": INK, "#222222": INK, "#333": INK, "#333333": INK,
    "#444": INK, "#444444": INK, "#555": MUTED, "#555555": MUTED,
    "#666": MUTED, "#666666": MUTED, "#777": MUTED, "#777777": MUTED, "#888": MUTED, "#888888": MUTED,
    "#878787": MUTED,
    # Dark data hues that vanish on the dark plate: lighter steps of the same hue.
    "#7c2d12": "#f4a582", "#1d6b34": "#7fd18b", "#9a3412": "#f08a4b",
}
ATTR = re.compile(r'\b(fill|stroke|stop-color)="(#[0-9a-fA-F]{3,6}|white)"')
CSS = re.compile(r'\b(fill|stroke|stop-color)\s*:\s*(#[0-9a-fA-F]{3,6}|white)\b')

for svg in sorted((SITE / "images").glob("*.svg")):
    s = svg.read_text(encoding="utf-8")
    if f'fill="{BG}"' in s:
        print("skip (already dark)", svg.name)
        continue
    n = 0

    def sub(m, css=False):
        global n
        c = MAP.get(m.group(2).lower())
        if not c:
            return m.group(0)
        n += 1
        return f"{m.group(1)}:{c}" if css else f'{m.group(1)}="{c}"'

    s = ATTR.sub(sub, s)
    s = CSS.sub(lambda m: sub(m, True), s)
    # A plate with no explicit background gets one, so the chart reads the same in the enlarged view.
    if not re.search(rf'<rect[^>]*fill="{BG}"', s):
        s = re.sub(r"(<svg\b[^>]*>)", rf'\1<rect width="100%" height="100%" fill="{BG}"/>', s, count=1)
    svg.write_text(s, encoding="utf-8")
    print(f"{svg.name}: {n} colours swapped")
