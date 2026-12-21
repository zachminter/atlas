"""Put the story's menu on every page of the site.

Home, the five parts and the Map library. Each part page marks itself as
current; every map page marks "Map library", since that is where it lives now.
Part pages also get the part bar under the header.

Usage: python site_nav.py <essexcountyatlas>
"""
import re
import sys
from pathlib import Path

SITE = Path(sys.argv[1])
PARTS = [("part1-history.html", "1", "How Essex came apart"),
         ("part2-towns.html", "2", "The focus towns"),
         ("part3-outcomes.html", "3", "What the split left"),
         ("part4-borders.html", "4", "Translucent borders"),
         ("part5-limitations.html", "5", "Limitations and next steps")]
OTHER = {"index.html": None, "library.html": "library.html"}


def nav(current):
    cur = lambda href: ' aria-current="page"' if href == current else ""
    links = [f'        <a href="./"{cur("index.html")}>Home</a>']
    links += [f'        <a href="{h}"{cur(h)}><span class="part-num">{n}.</span>{t}</a>' for h, n, t in PARTS]
    links.append(f'        <a href="library.html"{cur("library.html")}>Map library</a>')
    return '<nav class="site-nav" aria-label="Site">\n' + "\n".join(links) + "\n      </nav>"


def part_bar(page):
    idx = [h for h, _, _ in PARTS].index(page)
    a = []
    for i, (h, n, t) in enumerate(PARTS):
        attr = ' aria-current="page"' if i == idx else (' class="done"' if i < idx else "")
        a.append(f'    <a href="{h}"{attr} title="Part {n}: {t}"></a>')
    return '  <nav class="part-bar" aria-label="Parts of the story">\n' + "\n".join(a) + "\n  </nav>\n"


for f in sorted(SITE.glob("*.html")):
    html = f.read_text(encoding="utf-8")
    if '<nav class="site-nav"' not in html:
        continue
    page = f.name
    current = page if page in OTHER or page in [h for h, _, _ in PARTS] else "library.html"
    html = re.sub(r'<nav class="site-nav"[^>]*>.*?</nav>', nav(current), html, count=1, flags=re.S)
    # The site name no longer marks the home page (the Home link does).
    html = html.replace('<a class="site-name" href="./" aria-current="page">', '<a class="site-name" href="./">')
    html = re.sub(r'  <nav class="part-bar".*?</nav>\n', "", html, flags=re.S)
    if page in [h for h, _, _ in PARTS]:
        html = html.replace('  <script src="js/header-height.js"></script>\n',
                            '  <script src="js/header-height.js"></script>\n' + part_bar(page), 1)
    f.write_text(html, encoding="utf-8")
    print("menu:", page, "->", current)
