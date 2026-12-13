"""Draws the CORE E EDITOR launcher icon at every Android size (legacy + adaptive)."""
import os, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

RES = sys.argv[1] if len(sys.argv) > 1 else "app/res"
FONT_CANDIDATES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                   "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"]
FONT = next((f for f in FONT_CANDIDATES if os.path.exists(f)), None)


def gradient(size, c1, c2):
    g = Image.new("RGBA", (size, size))
    px = g.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,)
    return g


def mark(size):
    """The 'CE' monogram on a transparent square, art fills ~62% of it."""
    S = size * 4
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    font = ImageFont.truetype(FONT, int(S * 0.42)) if FONT else ImageFont.load_default()
    text = "CE"
    d = ImageDraw.Draw(img)
    bb = d.textbbox((0, 0), text, font=font)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).text(((S - w) / 2 - bb[0], (S - h) / 2 - bb[1] - S * 0.02), text, font=font, fill=255)
    grad = gradient(S, (66, 165, 245), (240, 98, 146))
    # brush-stroke underline
    ImageDraw.Draw(mask).rounded_rectangle((S * 0.22, S * 0.70, S * 0.78, S * 0.76), radius=S * 0.03, fill=255)
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(S * 0.02)).point(lambda v: v * 0.6))
    img = Image.alpha_composite(img, shadow.transform((S, S), Image.AFFINE, (1, 0, -S * 0.01, 0, 1, -S * 0.015)))
    grad.putalpha(mask)
    img = Image.alpha_composite(img, grad)
    return img.resize((size, size), Image.LANCZOS)


def legacy(size):
    S = size * 4
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bg = Image.new("RGBA", (S, S), (23, 23, 26, 255))
    m = Image.new("L", (S, S), 0)
    ImageDraw.Draw(m).rounded_rectangle((S * 0.04, S * 0.04, S * 0.96, S * 0.96), radius=S * 0.22, fill=255)
    base.paste(bg, (0, 0), m)
    base = Image.alpha_composite(base, mark(S))
    return base.resize((size, size), Image.LANCZOS)


DENS = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
for name, k in DENS.items():
    d = os.path.join(RES, "mipmap-" + name)
    os.makedirs(d, exist_ok=True)
    legacy(int(48 * k)).save(os.path.join(d, "ic_launcher.png"))
    fg = Image.new("RGBA", (int(108 * k),) * 2, (0, 0, 0, 0))
    m = mark(int(66 * k))
    fg.paste(m, ((fg.width - m.width) // 2,) * 2, m)
    fg.save(os.path.join(d, "ic_launcher_fg.png"))
d = os.path.join(RES, "mipmap-anydpi-v26")
os.makedirs(d, exist_ok=True)
open(os.path.join(d, "ic_launcher.xml"), "w").write(
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '    <background android:drawable="@color/icon_bg" />\n'
    '    <foreground android:drawable="@mipmap/ic_launcher_fg" />\n'
    '</adaptive-icon>\n')
legacy(512).save(os.path.join(os.path.dirname(RES.rstrip("/")) or ".", "icon-512.png"))
print("icons written")
