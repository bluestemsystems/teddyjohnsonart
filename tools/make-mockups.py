#!/usr/bin/env python3
"""Make the website's print mockups and watermark the website photos.

For every painting this renders one picture per print format (poster, framed
poster, colored frame poster in each of its 8 colors, canvas, framed canvas,
metal) from the clean print file, so the Buy box can show the painting in the
format a buyer picks. Every picture gets a faint "teddyjohnsonart.com"
watermark across the art.

It also watermarks the painting photos the site shows (images/painting-*.jpg,
hero.jpg, band.jpg), always starting from the clean copies, so running it
twice never stacks two watermarks.

    python3 tools/make-mockups.py
    python3 tools/make-mockups.py --prints DIR --clean DIR

--prints  folder of clean print files named <painting-slug>.jpg
          (default /mnt/project-files/teddy-print-files)
--clean   folder of the site's unwatermarked photos
          (default /mnt/project-files/teddy-site/images-clean)

The print files that Printful prints from are never touched, and must stay
free of any watermark. Keep the clean photos out of this repo too, or the
watermark protects nothing.

Writes images/mockups/<slug>-<format>.webp (and, for colored frames and
framed canvas, <slug>-<format>-<color>.webp), then run build-shop-data.py.
--format framed-canvas renders just that format and leaves the photos alone.
The frames and colors are drawn to match Printful's product specs, so they
are close but not a photograph: frame colors in particular vary by screen.
"""

import argparse
import pathlib
import random

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

REPO = pathlib.Path(__file__).resolve().parent.parent
OUT = REPO / "images" / "mockups"
FONT = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
MARK = "teddyjohnsonart.com"
# Wren asked (Dec 18) for no watermark on the homepage header photo.
KEEP_CLEAN = {"hero.jpg"}

SIZE = 1000          # square output, in px
ART_W = 640          # long side of a 14 in print, in px
PX_PER_IN = ART_W / 14

# Keep keys and order in step with the "colors" list in build-shop-data.py.
FRAME_COLORS = [
    ("ocean-blue", (46, 96, 150)),
    ("red", (176, 42, 40)),
    ("forest-green", (44, 82, 56)),
    ("lilac", (182, 164, 206)),
    ("orange", (226, 122, 52)),
    ("mint-green", (164, 214, 190)),
    ("pink", (236, 166, 186)),
    ("yellow", (238, 200, 70)),
]

# Framed canvas comes in black or white at Printful (Wren, Dec 26: offer both).
# Keep keys in step with the framed-canvas "colors" in build-shop-data.py.
# (key, frame rgb, rgb of the frame's inside seen in the float gap)
CANVAS_FRAMES = [
    ("black", (30, 29, 28), (18, 17, 16)),
    ("white", (238, 236, 231), (214, 211, 205)),
]

random.seed(7)


# ---------- building blocks ----------

def watermark(img, scale=1.0):
    """Faint site address across the middle of the art."""
    img = img.convert("RGB")
    w, h = img.size
    size = max(12, int(w * 0.07 * scale))
    font = ImageFont.truetype(FONT, size)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    box = d.textbbox((0, 0), MARK, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    x, y = (w - tw) / 2 - box[0], (h - th) / 2 - box[1]
    off = max(1, size // 30)
    d.text((x + off, y + off), MARK, font=font, fill=(0, 0, 0, 40))
    d.text((x, y), MARK, font=font, fill=(255, 255, 255, 92))
    return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def corner_mark(img):
    """Small address in the lower right, for wide banner crops."""
    img = img.convert("RGBA")
    w, h = img.size
    size = max(14, int(min(w, h * 3) * 0.022))
    font = ImageFont.truetype(FONT, size)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    box = d.textbbox((0, 0), MARK, font=font)
    pad = size
    x, y = w - (box[2] - box[0]) - pad - box[0], h - (box[3] - box[1]) - pad - box[1]
    d.text((x + 1, y + 1), MARK, font=font, fill=(0, 0, 0, 70))
    d.text((x, y), MARK, font=font, fill=(255, 255, 255, 150))
    return Image.alpha_composite(img, layer).convert("RGB")


def noise(size, amount, blur=0.0):
    n = Image.effect_noise(size, 64).point(lambda v: 128 + (v - 128) * amount / 64)
    return n.filter(ImageFilter.GaussianBlur(blur)) if blur else n


def wall():
    top, bottom = (238, 233, 224), (219, 211, 198)
    g = Image.new("RGB", (1, SIZE))
    for y in range(SIZE):
        t = y / (SIZE - 1)
        g.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    bg = g.resize((SIZE, SIZE))
    tex = noise((SIZE, SIZE), 6, 0.6).convert("RGB")
    bg = ImageChops.overlay(bg, tex)
    # soft light from the upper left
    light = Image.radial_gradient("L").resize((SIZE * 2, SIZE * 2))
    light = light.crop((SIZE // 2, SIZE // 2, SIZE * 3 // 2, SIZE * 3 // 2))
    light = light.point(lambda v: 255 - v * 0.10)
    return ImageChops.multiply(bg, Image.merge("RGB", [light] * 3))


def fit_art(src, w, h):
    """Crop the print file to w:h around its center and resize."""
    sw, sh = src.size
    if sw / sh > w / h:
        nw = int(sh * w / h)
        src = src.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
    else:
        nh = int(sw * h / w)
        src = src.crop((0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh))
    return src.resize((w, h), Image.LANCZOS)


def drop_shadow(canvas, box, offset, blur, opacity, spread=0):
    x0, y0, x1, y1 = box
    m = Image.new("L", canvas.size, 0)
    ImageDraw.Draw(m).rectangle((x0 - spread + offset[0], y0 - spread + offset[1],
                                 x1 + spread + offset[0], y1 + spread + offset[1]),
                                fill=int(255 * opacity))
    m = m.filter(ImageFilter.GaussianBlur(blur))
    canvas.paste(Image.new("RGB", canvas.size, (40, 34, 28)), (0, 0), m)


def wood(size, color, grain=10):
    """Flat frame stock with a faint vertical grain."""
    w, h = size
    base = Image.new("RGB", size, color)
    streak = noise((max(1, w // 6), h), grain, 0).resize(size, Image.BILINEAR)
    streak = streak.filter(ImageFilter.GaussianBlur((3, 0.5)))
    return ImageChops.overlay(base, streak.convert("RGB"))


def frame(canvas, box, t, color, grain=10):
    """Mitred-looking frame of width t around box (the art's rectangle)."""
    x0, y0, x1, y1 = box
    ox0, oy0, ox1, oy1 = x0 - t, y0 - t, x1 + t, y1 + t
    stock = wood((ox1 - ox0, oy1 - oy0), color, grain)
    mask = Image.new("L", stock.size, 255)
    ImageDraw.Draw(mask).rectangle((t, t, t + (x1 - x0) - 1, t + (y1 - y0) - 1), fill=0)
    canvas.paste(stock, (ox0, oy0), mask)
    d = ImageDraw.Draw(canvas, "RGBA")
    # light on the top and left faces, shade on the bottom and right
    d.polygon([(ox0, oy0), (ox1, oy0), (x1, y0), (x0, y0)], fill=(255, 255, 255, 26))
    d.polygon([(ox0, oy0), (x0, y0), (x0, y1), (ox0, oy1)], fill=(255, 255, 255, 14))
    d.polygon([(ox0, oy1), (x0, y1), (x1, y1), (ox1, oy1)], fill=(0, 0, 0, 34))
    d.polygon([(ox1, oy0), (ox1, oy1), (x1, y1), (x1, y0)], fill=(0, 0, 0, 22))
    d.rectangle((ox0, oy0, ox1 - 1, oy1 - 1), outline=(0, 0, 0, 60))
    d.rectangle((x0 - 1, y0 - 1, x1, y1), outline=(0, 0, 0, 90))


def inner_shade(canvas, box, depth=6, alpha=70):
    """Shadow the frame casts on the art just inside its lip."""
    x0, y0, x1, y1 = box
    layer = Image.new("L", (x1 - x0, y1 - y0), 0)
    d = ImageDraw.Draw(layer)
    for i in range(depth):
        a = int(alpha * (1 - i / depth) ** 2)
        d.line((0, i, x1 - x0, i), fill=a)
        d.line((i, 0, i, y1 - y0), fill=a)
    canvas.paste(Image.new("RGB", layer.size, (0, 0, 0)), (x0, y0), layer)


def glare(canvas, box, strength=22):
    """A soft diagonal reflection, as on glazing or a glossy surface."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    g = Image.linear_gradient("L").rotate(-35, expand=True).resize((w, h))
    g = g.point(lambda v: int(strength * max(0.0, 1 - v / 150) ** 1.6))
    g = g.filter(ImageFilter.GaussianBlur(max(w, h) / 25))
    canvas.paste(Image.new("RGB", (w, h), (255, 255, 255)), (x0, y0), g)


def art_box(w_in=14, h_in=11):
    w, h = int(w_in * PX_PER_IN), int(h_in * PX_PER_IN)
    x0, y0 = (SIZE - w) // 2, (SIZE - h) // 2 - 20
    return (x0, y0, x0 + w, y0 + h)


# ---------- the formats ----------

def poster(art):
    c = wall()
    box = art_box()
    drop_shadow(c, box, (0, 5), 9, 0.34)
    drop_shadow(c, box, (0, 1), 2, 0.25)
    c.paste(art, box[:2])
    glare(c, box, 10)
    return c


def framed(art, color, grain=10, t_in=0.75):
    c = wall()
    box = art_box()
    t = int(t_in * PX_PER_IN)
    outer = (box[0] - t, box[1] - t, box[2] + t, box[3] + t)
    drop_shadow(c, outer, (4, 12), 18, 0.46)
    drop_shadow(c, outer, (1, 3), 4, 0.30)
    c.paste(art, box[:2])
    inner_shade(c, box, 7, 80)
    glare(c, box, 26)
    frame(c, box, t, color, grain)
    return c


def canvas_wrap(art, depth_px=16):
    """Gallery-wrapped canvas seen a touch from the right: its side shows."""
    c = wall()
    box = art_box()
    x0, y0, x1, y1 = box
    drop_shadow(c, (x0, y0, x1 + depth_px, y1 + depth_px // 2), (8, 16), 20, 0.48)
    # canvas weave
    weave = noise(art.size, 9, 0.4).convert("RGB")
    face = ImageChops.overlay(art, weave)
    c.paste(face, (x0, y0))
    # right side: the image wraps round the bars, so continue its last column
    side = art.crop((art.width - 6, 0, art.width, art.height)).resize((depth_px, art.height))
    side = ImageEnhance.Brightness(side).enhance(0.62)
    sm = Image.new("L", (depth_px, art.height + depth_px // 2), 0)
    ImageDraw.Draw(sm).polygon([(0, 0), (depth_px, depth_px // 2),
                                (depth_px, art.height + depth_px // 2), (0, art.height)], fill=255)
    side_full = Image.new("RGB", sm.size)
    side_full.paste(side.resize(sm.size), (0, 0))
    c.paste(side_full, (x1, y0), sm)
    d = ImageDraw.Draw(c, "RGBA")
    d.line((x1, y0, x1, y1), fill=(255, 255, 255, 40))
    glare(c, box, 8)
    return c


def framed_canvas(art, rgb=(30, 29, 28), inside=(18, 17, 16)):
    c = wall()
    box = art_box()
    gap, t = 13, int(0.42 * PX_PER_IN)
    gbox = (box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap)
    outer = (gbox[0] - t, gbox[1] - t, gbox[2] + t, gbox[3] + t)
    drop_shadow(c, outer, (5, 14), 20, 0.48)
    d = ImageDraw.Draw(c)
    d.rectangle(gbox, fill=inside)
    weave = noise(art.size, 9, 0.4).convert("RGB")
    # the canvas floats: a little shadow in the gap below and right of it
    drop_shadow(c, box, (3, 5), 4, 0.6)
    c.paste(ImageChops.overlay(art, weave), box[:2])
    frame(c, gbox, t, rgb, 8)
    return c


def metal(art):
    c = wall()
    box = art_box()
    # hangs half an inch off the wall, so a deeper, softer shadow
    drop_shadow(c, box, (10, 20), 24, 0.50)
    a = ImageEnhance.Color(art).enhance(1.10)
    a = ImageEnhance.Contrast(a).enhance(1.06)
    c.paste(a, box[:2])
    glare(c, box, 46)
    d = ImageDraw.Draw(c, "RGBA")
    d.rectangle((box[0], box[1], box[2] - 1, box[3] - 1), outline=(255, 255, 255, 70))
    return c


def save(img, path):
    # trim the spare wall so the art fills more of the Buy box
    img = img.crop((110, 90, SIZE - 110, SIZE - 130))
    img.save(path, "WEBP", quality=82, method=6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prints", default="/mnt/project-files/teddy-print-files")
    ap.add_argument("--clean", default="/mnt/project-files/teddy-site/images-clean")
    ap.add_argument("--only", action="append", default=[],
                    help="limit to these print slugs / photo name prefixes (repeatable); "
                         "use it when adding one painting so the others aren't rewritten")
    ap.add_argument("--format", action="append", default=[],
                    help="only render these formats (e.g. framed-canvas); "
                         "skips the site photos too")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    prints = sorted(pathlib.Path(args.prints).glob("*.jpg"))
    if not prints:
        raise SystemExit(f"no print files in {args.prints}")
    bw, bh = art_box()[2] - art_box()[0], art_box()[3] - art_box()[1]
    for p in prints:
        slug = p.stem
        if args.only and slug not in args.only:
            continue
        art = watermark(fit_art(Image.open(p).convert("RGB"), bw, bh))
        want = lambda k: not args.format or k in args.format
        if want("poster"):
            save(poster(art), OUT / f"{slug}-poster.webp")
        if want("framed-poster"):
            save(framed(art, (24, 23, 22), 8), OUT / f"{slug}-framed-poster.webp")
        if want("colored-frame-poster"):
            for i, (key, rgb) in enumerate(FRAME_COLORS):
                img = framed(art, rgb, 7, 0.75)
                save(img, OUT / f"{slug}-colored-frame-poster-{key}.webp")
                if i == 0:
                    save(img, OUT / f"{slug}-colored-frame-poster.webp")
        if want("canvas"):
            save(canvas_wrap(art), OUT / f"{slug}-canvas.webp")
        if want("framed-canvas"):
            for i, (key, rgb, inside) in enumerate(CANVAS_FRAMES):
                img = framed_canvas(art, rgb, inside)
                save(img, OUT / f"{slug}-framed-canvas-{key}.webp")
                if i == 0:
                    save(img, OUT / f"{slug}-framed-canvas.webp")
        if want("metal"):
            save(metal(art), OUT / f"{slug}-metal.webp")
        print(f"  mockups: {slug}")

    if args.format:
        return
    clean = pathlib.Path(args.clean)
    for src in sorted(clean.glob("*.jpg")):
        if args.only and not any(src.name.startswith(o) for o in args.only):
            continue
        if src.name in KEEP_CLEAN:
            (REPO / "images" / src.name).write_bytes(src.read_bytes())
            print(f"  left clean: images/{src.name}")
            continue
        img = Image.open(src).convert("RGB")
        out = corner_mark(img) if src.name in ("band.jpg",) else watermark(img)
        out.save(REPO / "images" / src.name, "JPEG", quality=86, optimize=True,
                 progressive=True)
        print(f"  watermarked: images/{src.name}")


if __name__ == "__main__":
    main()
