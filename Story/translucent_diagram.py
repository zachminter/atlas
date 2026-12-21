"""The translucent-border diagram for Part 4 (images/translucent-diagram.svg).

A schematic, not a map: one municipality on each side of a translucent border.
Green arrows cross the border; red ones stop at it. Drawn in the site's dark
colours; run chart_font.py afterwards to embed the site font.

Usage: python translucent_diagram.py <essexcountyatlas>
"""
import sys
from pathlib import Path

SITE = Path(sys.argv[1])
W, H = 640, 420
BG, INK, MUTED = "#262a22", "#eceee6", "#b4b8ab"
CROSS, STOP, BORDER = "#3ecf9a", "#f2795b", "#8b74f0"
MID = W / 2

s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Raleway, sans-serif" font-size="13">',
     f'<rect width="{W}" height="{H}" rx="6" fill="{BG}"/>',
     '<defs>'
     f'<marker id="ac" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
     f'<path d="M0,0 L10,5 L0,10 z" fill="{CROSS}"/></marker>'
     f'<marker id="as" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
     f'<path d="M0,0 L10,5 L0,10 z" fill="{STOP}"/></marker>'
     '</defs>',
     # the two sides
     f'<rect x="16" y="16" width="{MID - 16}" height="{H - 76}" rx="4" fill="{STOP}" fill-opacity="0.08"/>',
     f'<rect x="{MID}" y="16" width="{MID - 16}" height="{H - 76}" rx="4" fill="{CROSS}" fill-opacity="0.08"/>',
     f'<text x="32" y="44" font-size="15" font-weight="700" fill="{INK}">Side bearing the costs</text>',
     f'<text x="{MID + 16}" y="44" font-size="15" font-weight="700" fill="{INK}">Side keeping the tax base</text>']

# the border: an irregular town line
zig = " ".join(f"{MID + (6 if i % 2 else -6)},{16 + i * (H - 76) / 12:.0f}" for i in range(13))
s.append(f'<polyline points="{zig}" fill="none" stroke="{BORDER}" stroke-width="4" stroke-linejoin="round"/>')

# a highway through the costs side
hw = " ".join(f"{x},{78 + (10 if k % 2 else -4)}" for k, x in enumerate(range(36, int(MID) - 30, 42)))
s.append(f'<polyline points="{hw}" fill="none" stroke="#8d9285" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"/>')
s.append(f'<text x="36" y="114" fill="{MUTED}">Highway</text>')


def arrow(y, x1, x2, col, label, lx, anchor="start", stop=False):
    mk = "as" if col == STOP else "ac"
    s.append(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="{col}" stroke-width="2.5" marker-end="url(#{mk})"/>')
    if stop:
        s.append(f'<line x1="{x2 + 2}" y1="{y - 14}" x2="{x2 + 2}" y2="{y + 14}" stroke="{col}" stroke-width="4" stroke-linecap="round"/>')
    s.append(f'<text x="{lx}" y="{y - 10}" text-anchor="{anchor}" fill="{INK}">{label}</text>')


arrow(160, W - 40, 44, CROSS, "Commuters and traffic cross freely", W - 40, "end")
arrow(212, 44, W - 40, CROSS, "Benefits of the highway flow outward", 44)
arrow(264, W - 40, MID + 18, STOP, "Tax base and investment stop at the line", W - 40, "end", stop=True)

# harms contained on the costs side
bx, by, bw, bh = 32, 290, MID - 64, 56
s.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="6" fill="{STOP}" fill-opacity="0.14" stroke="{STOP}" stroke-width="1.5"/>')
s.append(f'<text x="{bx + bw / 2}" y="{by + 23}" text-anchor="middle" font-weight="700" fill="{INK}">Harms stay on this side</text>')
s.append(f'<text x="{bx + bw / 2}" y="{by + 42}" text-anchor="middle" fill="{MUTED}" font-size="12">Pollution, disinvestment, lost connectivity</text>')

# key
ky = H - 30
s.append(f'<line x1="32" y1="{ky}" x2="72" y2="{ky}" stroke="{CROSS}" stroke-width="2.5" marker-end="url(#ac)"/>')
s.append(f'<text x="82" y="{ky + 4}" fill="{MUTED}">Crosses the border</text>')
s.append(f'<line x1="232" y1="{ky}" x2="266" y2="{ky}" stroke="{STOP}" stroke-width="2.5"/>')
s.append(f'<line x1="270" y1="{ky - 9}" x2="270" y2="{ky + 9}" stroke="{STOP}" stroke-width="4" stroke-linecap="round"/>')
s.append(f'<text x="282" y="{ky + 4}" fill="{MUTED}">Stopped at the border</text>')
s.append(f'<line x1="452" y1="{ky}" x2="482" y2="{ky}" stroke="{BORDER}" stroke-width="4"/>')
s.append(f'<text x="492" y="{ky + 4}" fill="{MUTED}">Town line</text>')
s.append("</svg>")
(SITE / "images" / "translucent-diagram.svg").write_text("\n".join(s), encoding="utf-8")
print("wrote images/translucent-diagram.svg")
