"""Draw every chart on the site (images/*.svg) in Raleway.

Charts are shown as <img>, and an image can't use the page's fonts, so each
chart carries its own copy: a subset of "Atlas Sans" (Raleway converted by
raleway_fonts.py, lining figures) holding only the characters that chart uses,
embedded as WOFF2 in a <style> block. Raleway is under the SIL Open Font
License 1.1, which allows embedding in documents; converted copies use another
name because "Raleway" is a Reserved Font Name.

Run it again after any script rewrites a chart (it replaces its own block).

Usage: python chart_font.py <essexcountyatlas> <folder with AtlasSans-Regular.ttf, AtlasSans-Bold.ttf>
"""
import base64
import html
import io
import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

SITE, BUILD = Path(sys.argv[1]), Path(sys.argv[2])
FAMILY = "Atlas Sans"
NOTICE = ("Atlas Sans: Raleway, Copyright 2010 The Raleway Project Authors (impallari@gmail.com), "
          "with Reserved Font Name Raleway; converted and subset; SIL Open Font License 1.1, "
          "https://openfontlicense.org")


def woff2(font_file, chars):
    f = TTFont(font_file)
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga"]
    opts.name_IDs = ["*"]
    s = subset.Subsetter(opts)
    s.populate(text=chars)
    s.subset(f)
    buf = io.BytesIO()
    f.flavor = "woff2"
    f.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


for svg in sorted((SITE / "images").glob("*.svg")):
    s = svg.read_text(encoding="utf-8")
    s = re.sub(r'<style id="atlas-font">.*?</style>', "", s, flags=re.S)
    texts = re.findall(r"<text\b[^>]*>(.*?)</text>", s, flags=re.S)
    if not texts:
        continue
    chars = "".join(html.unescape(re.sub(r"<[^>]+>", "", t)) for t in texts)
    chars = "".join(sorted(set(chars + " ")))
    bold = re.search(r'font-weight="(600|700|bold)"', s) is not None
    faces = [("400", woff2(BUILD / "AtlasSans-Regular.ttf", chars))]
    if bold:
        faces.append(("700", woff2(BUILD / "AtlasSans-Bold.ttf", chars)))
    style = (f'<style id="atlas-font">/* {NOTICE} */' +
             "".join(f"@font-face{{font-family:'{FAMILY}';font-weight:{w};"
                     f"src:url(data:font/woff2;base64,{b}) format('woff2')}}" for w, b in faces) +
             "</style>")
    s = re.sub(r'font-family="[^"]*"', f"font-family=\"'{FAMILY}', sans-serif\"", s)
    s = re.sub(r"(<svg\b[^>]*>)", lambda m: m.group(1) + style, s, count=1)
    svg.write_text(s, encoding="utf-8")
    print(f"{svg.name}: {len(chars)} characters, {'regular + bold' if bold else 'regular'}, {svg.stat().st_size // 1024} KB")
