"""Put Raleway on the site: page text, map labels and charts.

Raleway is under the SIL Open Font License 1.1 with the Reserved Font Name
"Raleway". So:
  - the page text uses the original, unmodified font files (fonts/Raleway-*.ttf,
    with fonts/LICENSE-Raleway.txt);
  - the map labels and the charts use converted copies (MapLibre glyph files,
    and small subsets embedded in each chart). Converted copies may not carry
    the reserved name, so they are named "Atlas Sans". They also use Raleway's
    lining (standard-height) figures for the digits, as the pages do with
    font-variant-numeric.

Usage:
  python raleway_fonts.py <essexcountyatlas> <folder with Raleway[wght].ttf,
      Raleway-Italic[wght].ttf, OFL.txt> <build folder>
Writes fonts/Raleway-Roman.ttf, fonts/Raleway-Italic.ttf, fonts/LICENSE-Raleway.txt,
fonts/glyphs/Atlas Sans {Regular,Bold,Italic}/*.pbf in the site, and the static
"Atlas Sans" fonts (for chart_font.py) in the build folder.
"""
import shutil
import subprocess
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

SITE, SRC, BUILD = (Path(a).resolve() for a in sys.argv[1:4])
BUILD.mkdir(parents=True, exist_ok=True)
FONTS = SITE / "fonts"
shutil.copy(SRC / "Raleway[wght].ttf", FONTS / "Raleway-Roman.ttf")
shutil.copy(SRC / "Raleway-Italic[wght].ttf", FONTS / "Raleway-Italic.ttf")
shutil.copy(SRC / "OFL.txt", FONTS / "LICENSE-Raleway.txt")


def static(src, weight, style):
    f = instancer.instantiateVariableFont(TTFont(src), {"wght": weight})
    # Lining figures for the digits (Raleway's default figures are old-style).
    lf = {g: g + ".lf" for g in ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]}
    for t in f["cmap"].tables:
        for cp, g in list(t.cmap.items()):
            if g in lf and lf[g] in f.getGlyphOrder():
                t.cmap[cp] = lf[g]
    name = f["name"]
    for rec in list(name.names):
        if rec.nameID in (1, 3, 4, 6, 16, 17, 21, 22, 25):
            name.removeNames(nameID=rec.nameID)
    full = f"Atlas Sans {style}"
    for nid, val in [(1, "Atlas Sans"), (2, style), (3, full + "; derived from Raleway (OFL)"), (4, full),
                     (6, full.replace(" ", "")), (16, "Atlas Sans"), (17, style)]:
        name.setName(val, nid, 3, 1, 0x409)
    out = BUILD / f"AtlasSans-{style}.ttf"
    f.save(out)
    return out


made = {"Regular": static(SRC / "Raleway[wght].ttf", 400, "Regular"),
        "Bold": static(SRC / "Raleway[wght].ttf", 700, "Bold"),
        "Italic": static(SRC / "Raleway-Italic[wght].ttf", 400, "Italic")}
shutil.copy(SRC / "OFL.txt", BUILD / "OFL.txt")
here = Path(__file__).parent / "glyphs"
for style, path in made.items():
    stack = f"Atlas Sans {style}"
    shutil.rmtree(FONTS / "glyphs" / stack, ignore_errors=True)
    subprocess.run([sys.executable, str(here / "make_glyphs.py"), str(path), stack, str(FONTS / "glyphs")],
                   check=True, cwd=here)
print("done")
