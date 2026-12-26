#!/usr/bin/env python3
"""Generate shop-data.js from Teddy's live Square Online sitemap.

Same setup as miles2walk.com: Printful pushes each print into Square Online as
one product per painting per format ("Barn on the Hill - Canvas"), with the
sizes as variants. The shop page's buy dialog links to those Square product
pages. Their URLs carry Square-generated ids that can't be guessed and change
if an item is recreated, so this file is generated, never hand-written.

    python3 tools/build-shop-data.py             # fetch sitemap, write shop-data.js
    python3 tools/build-shop-data.py --check     # report only, write nothing
    python3 tools/build-shop-data.py --offline   # no Square yet: write with no links
    python3 tools/build-shop-data.py --sitemap-file saved.xml  # use a saved copy

Worth knowing before you edit:

* A Square product only shows in the sitemap once it has a price. A format
  missing here almost always means "nobody set a price in Square".
* Painting titles on the site and item names in Square can drift apart.
  SLUG_ALIASES maps the Square spelling onto the site spelling.
"""

import argparse
import json
import pathlib
import re
import subprocess
import sys
import unicodedata
import urllib.request

# Set this to Teddy's Square Online address once the store exists,
# e.g. "https://teddyjohnsonart.square.site/sitemap.xml".
SITEMAP = "https://teddy-johnson-art.square.site/sitemap.xml"
REPO = pathlib.Path(__file__).resolve().parent.parent

# Sizes: Teddy's canvases are 11x14 in shape, and the print photos are about
# 2100 to 2800 px on the long side, so 8x10 and 11x14 print sharp (150 dpi or
# better). Add 16x20 and up once there are bigger photos.
# Prices: Miles's ladder (Printful base cost x2, plus a $12 shipping buffer,
# rounded up to the next $5), carried over to these sizes as an estimate.
# Check each against Printful's base cost before launch. Shipping is baked into
# the price, so Square's own shipping must stay at $0 or buyers pay it twice.

FORMATS = [
    {"key": "poster", "label": "Fine Art Poster",
     "blurb": "Museum-quality matte paper, 189 g/m² and 10.3 mil thick. No glare, "
              "rich color, ready to frame however you like.",
     "sizes": [{"size": "8x10", "price": 30}, {"size": "11x14", "price": 35}]},
    {"key": "framed-poster", "label": "Framed Poster",
     "blurb": "The same matte print in a 0.75″ ayous wood frame behind an "
              "acrylite front protector. Hanging hardware included.",
     "sizes": [{"size": "8x10", "price": 55}, {"size": "11x14", "price": 75}]},
    {"key": "colored-frame-poster", "label": "Colored Frame Poster",
     "blurb": "The matte print in a solid pinewood frame with a matte finish, in "
              "8 colors: ocean blue, red, forest green, lilac, orange, mint "
              "green, pink or yellow. Ready to hang.",
     "choose": "frame color and size",
     # Keep keys in step with FRAME_COLORS in make-mockups.py.
     "colors": [{"key": "ocean-blue", "label": "Ocean blue", "hex": "#2e6096"},
                {"key": "red", "label": "Red", "hex": "#b02a28"},
                {"key": "forest-green", "label": "Forest green", "hex": "#2c5238"},
                {"key": "lilac", "label": "Lilac", "hex": "#b6a4ce"},
                {"key": "orange", "label": "Orange", "hex": "#e27a34"},
                {"key": "mint-green", "label": "Mint green", "hex": "#a4d6be"},
                {"key": "pink", "label": "Pink", "hex": "#eca6ba"},
                {"key": "yellow", "label": "Yellow", "hex": "#eec846"}],
     "sizes": [{"size": "8x10", "price": 75}, {"size": "11x14", "price": 85}]},
    {"key": "canvas", "label": "Gallery Canvas",
     "blurb": "1.25″ thick poly-cotton canvas, hand-stretched over solid wood "
              "bars with mounting brackets fitted. Arrives ready to hang.",
     "sizes": [{"size": "8x10", "price": 45}, {"size": "11x14", "price": 55}]},
    {"key": "framed-canvas", "label": "Framed Canvas",
     "blurb": "Canvas set in a 1.25″ pine frame with an open back, so the "
              "painting seems to float. Black or white frame. Wall mount fitted.",
     # Each color is its own Square product ("... - White Framed Canvas"), so
     # the Buy button follows the swatch. Keep keys in step with CANVAS_FRAMES
     # in make-mockups.py.
     "colors": [{"key": "black", "label": "Black", "hex": "#1e1d1c"},
                {"key": "white", "label": "White", "hex": "#efede8"}],
     "link_per_color": True,
     "sizes": [{"size": "8x10", "price": 75}, {"size": "11x14", "price": 105}]},
    {"key": "metal", "label": "Metal Print",
     "blurb": "Aluminium on an MDF frame that hangs half an inch off the wall. "
              "Scratch and fade resistant, with colors that glow.",
     "sizes": [{"size": "8x10", "price": 90}, {"size": "11x14", "price": 120}]},
]

# Square item name slug -> slug used in shop.html's data-art attribute.
SLUG_ALIASES = {
    # "blue-tree-lavender-sky-1": "blue-tree-lavender-sky",
}

# Framed canvas: each painting has a plain "- Framed Canvas" product plus one
# named for the other color ("- White Framed Canvas"). The plain one is black,
# except where listed here.
PLAIN_FRAMED_CANVAS_COLOR = {"under-the-old-oak": "white"}
CANVAS_COLOR_PREFIXES = ("white-", "black-")

FORMAT_SUFFIXES = sorted((f["key"] for f in FORMATS), key=len, reverse=True)


def fetch(url):
    try:
        return subprocess.run(["curl", "-sSf", "--max-time", "60", url],
                              check=True, capture_output=True, text=True).stdout
    except FileNotFoundError:
        with urllib.request.urlopen(url, timeout=60) as r:
            return r.read().decode()
    except subprocess.CalledProcessError as e:
        sys.exit(f"failed to fetch {url}: {e.stderr.strip() or e}")


def parse_cards(html):
    """Pull title, thumbnail and full image out of each catalog card."""
    cards = {}
    pattern = re.compile(
        r'<article class="print-card">.*?<img src="(?P<thumb>[^"]+)".*?'
        r'<h3 class="print-title">(?P<title>.*?)</h3>.*?'
        r'<button class="print-buy"[^>]*data-art="(?P<slug>[^"]+)"'
        r'[^>]*data-full="(?P<full>[^"]+)"', re.S)
    for m in pattern.finditer(html):
        cards[m.group("slug")] = {
            "title": m.group("title").strip().replace("&#39;", "'"),
            "thumb": m.group("thumb"),
            "full": m.group("full"),
            "products": {},
        }
    return cards


def parse_sitemap(xml):
    out = []
    for loc in re.findall(r"<loc>([^<]+)</loc>", xml):
        if "/product/" not in loc:
            continue
        slug = loc.split("/product/", 1)[1].split("/")[0]
        for suffix in FORMAT_SUFFIXES:
            if slug.endswith("-" + suffix):
                base = slug[: -(len(suffix) + 1)]
                if suffix == "framed-canvas":
                    for pre in CANVAS_COLOR_PREFIXES:
                        if base.endswith("-" + pre[:-1]):
                            base = base[: -len(pre)]
                            suffix = "framed-canvas:" + pre[:-1]
                            break
                    else:
                        suffix = ("framed-canvas:" +
                                  PLAIN_FRAMED_CANVAS_COLOR.get(base, "black"))
                out.append((loc, base, suffix))
                break
        else:
            print(f"  ! unrecognised format in URL: {loc}", file=sys.stderr)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only")
    ap.add_argument("--sitemap-file",
                    help="read a saved copy of the sitemap instead of fetching")
    ap.add_argument("--offline", action="store_true",
                    help="skip Square; write data with no product links")
    args = ap.parse_args()

    cards = parse_cards((REPO / "shop.html").read_text())
    print(f"shop.html: {len(cards)} catalog cards")

    if not args.offline:
        if "REPLACE-ME" in SITEMAP:
            sys.exit("Set SITEMAP at the top of this file to Teddy's Square "
                     "Online address first (or run with --offline).")
        xml = (pathlib.Path(args.sitemap_file).read_text() if args.sitemap_file
               else fetch(SITEMAP))
        listings = parse_sitemap(xml)
        print(f"sitemap:   {len(listings)} product listings")
        unmatched = set()
        for url, square_slug, fmt in listings:
            slug = SLUG_ALIASES.get(square_slug, square_slug)
            if slug not in cards:
                unmatched.add(square_slug)
                continue
            cards[slug]["products"][fmt] = url
        # the plain format key points at the first color, for older pages
        for art in cards.values():
            for f in FORMATS:
                if f.get("link_per_color") and f["key"] not in art["products"]:
                    for c in f["colors"]:
                        u = art["products"].get(f"{f['key']}:{c['key']}")
                        if u:
                            art["products"][f["key"]] = u
                            break
        if unmatched:
            print("\n! in Square but not on the shop page "
                  "(add to SLUG_ALIASES, or add the card):", file=sys.stderr)
            for s in sorted(unmatched):
                print(f"    {s}", file=sys.stderr)

    # Per-format mockups from tools/make-mockups.py, one per painting+format
    # (and per frame color), reused across that format's sizes.
    for slug, art in cards.items():
        art["mockups"] = {}
        for f in FORMATS:
            rel = f"images/mockups/{slug}-{f['key']}.webp"
            if (REPO / rel).exists():
                art["mockups"][f["key"]] = rel
            for c in f.get("colors", []):
                rel = f"images/mockups/{slug}-{f['key']}-{c['key']}.webp"
                if (REPO / rel).exists():
                    art["mockups"][f"{f['key']}:{c['key']}"] = rel

    print("\ncoverage:")
    gaps = 0
    for slug, art in sorted(cards.items()):
        missing = [f["key"] for f in FORMATS if f["key"] not in art["products"]]
        missing += [f"{f['key']}:{c['key']}" for f in FORMATS
                    if f.get("link_per_color") for c in f["colors"]
                    if f"{f['key']}:{c['key']}" not in art["products"]]
        nomock = [f["key"] for f in FORMATS if f["key"] not in art["mockups"]]
        gaps += len(missing)
        status = (f"all {len(FORMATS)}" if not missing
                  else f"MISSING {', '.join(missing)}")
        if nomock:
            status += f"  [no mockup: {len(nomock)}]"
        print(f"  {art['title']:<26} {len(art['products'])}/{len(FORMATS)}  {status}")
    print(f"\n{gaps} missing listing(s). Each one shows 'Ask about this print' "
          "instead of a buy link.")

    if args.check:
        return 0 if gaps == 0 else 1

    body = json.dumps({"formats": FORMATS, "art": cards}, indent=1,
                      ensure_ascii=False)
    out = REPO / "shop-data.js"
    out.write_text("/* GENERATED by tools/build-shop-data.py. Do not edit by hand.\n"
                   "   Re-run after any price or product change in Square. */\n"
                   f"window.PRINT_SHOP = {body};\n")
    print(f"\nwrote {out.relative_to(REPO)} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
