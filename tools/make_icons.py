"""Az app ikonjainak (PNG, ICO) legenerálása Pillow-val, az icon.svg-vel egyező rajzolattal.

Futtatás:  python tools/make_icons.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "app" / "static" / "icons"
SS = 4  # túlmintavételezés a sima élekért
BASE = 512


def lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def hexc(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def cubic(p0, p1, p2, p3, n=60):
    pts = []
    for i in range(n + 1):
        t = i / n
        mt = 1 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def gradient(size, c0, c1, radial=True):
    """Radiális háttér: a bal felső sarok világosabb."""
    img = Image.new("RGB", (size, size))
    px = img.load()
    cx, cy, r = size * 0.30, size * 0.20, size * 0.95 * 1.2
    for y in range(size):
        for x in range(size):
            t = min(1.0, ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5 / r) if radial else y / size
            px[x, y] = lerp(c0, c1, t)
    return img


def vgradient(w, h, c0, c1):
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        d.line([(0, y), (w, y)], fill=lerp(c0, c1, y / max(1, h - 1)))
    return img


def draw_icon(px: int, *, rounded: bool, content_scale: float = 1.0) -> Image.Image:
    S = px * SS
    k = S / BASE
    bg = gradient(S // 4, hexc("#a8344a"), hexc("#5e1420")).resize((S, S), Image.BICUBIC)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    if rounded:
        mask = Image.new("L", (S, S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=round(112 * k), fill=255)
        img.paste(bg, (0, 0), mask)
    else:
        img.paste(bg, (0, 0))

    # A tartalom koordinátái a 512-es tervben, középre skálázva (maskable ikonnál kisebbre).
    def T(x, y):
        return ((256 + (x - 256) * content_scale) * k, (256 + (y - 256) * content_scale) * k)

    def R(x0, y0, x1, y1):
        a, b = T(x0, y0), T(x1, y1)
        return [a[0], a[1], b[0], b[1]]

    rr = lambda r: r * k * content_scale  # noqa: E731
    gold_top, gold_bot = hexc("#f0c766"), hexc("#c48f2c")

    def gold_fill(shape_mask):
        bbox = shape_mask.getbbox()
        if not bbox:
            return
        g = vgradient(bbox[2] - bbox[0], bbox[3] - bbox[1], gold_top, gold_bot)
        img.paste(g, (bbox[0], bbox[1]), shape_mask.crop(bbox))

    # masni
    for sign in (-1, 1):
        pts = cubic((256, 186), (256 + sign * -42, 118), (256 + sign * -106, 112), (256 + sign * -104, 152)) + \
              cubic((256 + sign * -104, 152), (256 + sign * -102, 186), (256 + sign * -42, 192), (256, 186))
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).polygon([T(*p) for p in pts], fill=255)
        gold_fill(m)

    d = ImageDraw.Draw(img)
    d.rounded_rectangle(R(140, 254, 372, 418), radius=rr(18), fill=hexc("#f7ead8"))
    d.rounded_rectangle(R(118, 196, 394, 266), radius=rr(18), fill=hexc("#fff8ee"))
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shade).rectangle(R(140, 266, 372, 282), fill=(0, 0, 0, 20))
    img.alpha_composite(shade)

    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rectangle(R(234, 196, 278, 418), fill=255)
    gold_fill(m)
    d = ImageDraw.Draw(img)
    cx, cy = T(256, 188)
    d.ellipse([cx - rr(20), cy - rr(20), cx + rr(20), cy + rr(20)], fill=hexc("#e3b04c"))

    return img.resize((px, px), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        draw_icon(size, rounded=True).save(OUT / f"icon-{size}.png", optimize=True)
    # Androidos maskable: kitöltött háttér, a tartalom a biztonsági zónán belül.
    draw_icon(512, rounded=False, content_scale=0.78).save(OUT / "icon-maskable-512.png", optimize=True)
    # iOS: nem lehet átlátszó, maga kerekíti a sarkokat.
    draw_icon(180, rounded=False, content_scale=0.9).convert("RGB").save(OUT / "apple-touch-icon.png", optimize=True)
    draw_icon(32, rounded=True).save(OUT / "icon-32.png", optimize=True)
    draw_icon(64, rounded=True).save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    print("Ikonok kész:", sorted(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
