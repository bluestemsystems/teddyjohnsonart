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

# One example photo per format: Printful's mockups of Teddy's own paintings,
# as Printful pushed them to his Square Online store (Square's image CDN).
EX = "https://156676413.cdn6.editmysite.com/uploads/1/5/6/6/156676413/"
FORMATS = [
    {"key": "poster", "label": "Fine Art Poster",
     "blurb": "Museum-quality matte paper, 189 g/m² and 10.3 mil thick. No glare, "
              "rich color, ready to frame however you like.",
     "example": {"src": EX + "AB7DJ6SGYRUCTPAZSU4RWCLU.jpeg?width=640", "alt": "Watching the Fence Line as an unframed fine art poster"},
     "sizes": [{"size": "8x10", "price": 30}, {"size": "11x14", "price": 35}]},
    {"key": "framed-poster", "label": "Framed Poster",
     "blurb": "The same matte print in a 0.75″ ayous wood frame behind an "
              "acrylite front protector. Hanging hardware included.",
     "example": {"src": EX + "WKYIJ36V6GJCMEDVZWWHKZC5.jpeg?width=640", "alt": "Blue Tree, Lavender Sky as a black framed poster"},
     "sizes": [{"size": "8x10", "price": 55}, {"size": "11x14", "price": 75}]},
    {"key": "colored-frame-poster", "label": "Colored Frame Poster",
     "blurb": "The matte print in a solid pinewood frame with a matte finish, in "
              "8 colors: ocean blue, red, forest green, lilac, orange, mint "
              "green, pink or yellow. Ready to hang.",
     "choose": "frame color and size",
     "example": {"src": EX + "ZLNJGEYGRQSO4GIIC3MQ7YGC.jpeg?width=640", "alt": "Barn on the Hill as a colored frame poster"},
     "sizes": [{"size": "8x10", "price": 75}, {"size": "11x14", "price": 85}]},
    {"key": "canvas", "label": "Gallery Canvas",
     "blurb": "1.25″ thick poly-cotton canvas, hand-stretched over solid wood "
              "bars with mounting brackets fitted. Arrives ready to hang.",
     "example": {"src": EX + "WXXDFSA5SZEPGUKG6CQVFNLZ.jpeg?width=640", "alt": "Pink Sky Reverie as a gallery canvas hanging on a wood wall"},
     "sizes": [{"size": "8x10", "price": 45}, {"size": "11x14", "price": 55}]},
    {"key": "framed-canvas", "label": "Framed Canvas",
     "blurb": "Canvas set in a 1.25″ pine frame with an open back, so the "
              "painting seems to float. Wall mount fitted.",
     "example": {"src": EX + "2YUSDATYRFQNOCZPL4P76A7Q.jpeg?width=640", "alt": "The Wanderer as a framed canvas"},
     "sizes": [{"size": "8x10", "price": 75}, {"size": "11x14", "price": 105}]},
    {"key": "metal", "label": "Metal Print",
     "blurb": "Aluminium on an MDF frame that hangs half an inch off the wall. "
              "Scratch and fade resistant, with colors that glow.",
     "example": {"src": EX + "CXXC5D2GYWGGRNDFS5FTDWNR.jpeg?width=640", "alt": "Cabin in Bloom as a metal print"},
     "sizes": [{"size": "8x10", "price": 90}, {"size": "11x14", "price": 120}]},
]

# Square item name slug -> slug used in shop.html's data-art attribute.
SLUG_ALIASES = {
    # "blue-tree-lavender-sky-1": "blue-tree-lavender-sky",
}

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
                out.append((loc, slug[: -(len(suffix) + 1)], suffix))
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
        if unmatched:
            print("\n! in Square but not on the shop page "
                  "(add to SLUG_ALIASES, or add the card):", file=sys.stderr)
            for s in sorted(unmatched):
                print(f"    {s}", file=sys.stderr)

    # Per-format mockups from Printful (tools/fetch-mockups.py), one per
    # painting+format, reused across that format's sizes.
    for slug, art in cards.items():
        art["mockups"] = {}
        for f in FORMATS:
            rel = f"images/mockups/{slug}-{f['key']}.webp"
            if (REPO / rel).exists():
                art["mockups"][f["key"]] = rel

    print("\ncoverage:")
    gaps = 0
    for slug, art in sorted(cards.items()):
        missing = [f["key"] for f in FORMATS if f["key"] not in art["products"]]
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
