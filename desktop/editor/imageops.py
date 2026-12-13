"""Pixel operations: conversions, flood fill, background removal, palettes, filters, backgrounds."""
import numpy as np
import cv2
from PIL import Image, ImageFilter, ImageEnhance

from PySide6.QtCore import Qt, QPointF
from PySide6.QtGui import QImage, QPainter, QColor, QLinearGradient, QRadialGradient, QBrush

from .document import FMT, blank_image


# ---------------------------------------------------------------- conversions
def qimage_to_rgba(img):
    """QImage -> numpy (h, w, 4) uint8, straight (non-premultiplied) alpha."""
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=h * bpl)
    return buf.reshape(h, bpl)[:, : w * 4].reshape(h, w, 4).copy()


def rgba_to_qimage(arr):
    arr = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w = arr.shape[:2]
    img = QImage(arr.tobytes(), w, h, w * 4, QImage.Format_RGBA8888)
    return img.convertToFormat(FMT)  # convert makes a deep copy


def qimage_to_pil(img):
    return Image.fromarray(qimage_to_rgba(img), "RGBA")


def pil_to_qimage(pil):
    return rgba_to_qimage(np.asarray(pil.convert("RGBA")))


# ---------------------------------------------------------------- region helpers
def color_region(arr, x, y, tolerance, contiguous=True):
    """Boolean mask of pixels similar to the pixel at (x, y)."""
    h, w = arr.shape[:2]
    if not (0 <= x < w and 0 <= y < h):
        return np.zeros((h, w), bool)
    seed = arr[y, x].astype(np.int16)
    diff = np.abs(arr.astype(np.int16) - seed).max(axis=2)
    if seed[3] == 0:  # seed is transparent: match any transparent pixel
        diff = np.where(arr[:, :, 3] == 0, 0, diff)
    similar = diff <= tolerance
    if not contiguous:
        return similar
    _, labels = cv2.connectedComponents(similar.astype(np.uint8), connectivity=4)
    return labels == labels[y, x]


def flood_fill(img, x, y, color, tolerance=32, contiguous=True, limit=None):
    """Fill the matching area. `limit` = optional 0..1 float mask (an active selection) the fill stays inside."""
    arr = qimage_to_rgba(img)
    mask = color_region(arr, x, y, tolerance, contiguous)
    c = QColor(color)
    if limit is None:
        arr[mask] = (c.red(), c.green(), c.blue(), c.alpha())
        return rgba_to_qimage(arr)
    return blend_color(arr, mask.astype(np.float32) * limit, c)


def blend_color(arr, amount, color):
    """Paint `color` over an RGBA array with per-pixel strength `amount` (0..1)."""
    c = QColor(color)
    a = amount[:, :, None].astype(np.float32)
    src = np.array([c.red(), c.green(), c.blue(), 255], np.float32)
    rgb_a = arr[:, :, 3:4].astype(np.float32) / 255.0
    out_a = a + rgb_a * (1 - a)
    rgb = (src[:3] * a + arr[:, :, :3].astype(np.float32) * rgb_a * (1 - a)) / np.maximum(out_a, 1e-6)
    res = np.dstack([rgb, out_a * 255.0]).clip(0, 255).astype(np.uint8)
    return rgba_to_qimage(res)


def erase_region(img, x, y, tolerance=32, contiguous=True, limit=None):
    arr = qimage_to_rgba(img)
    mask = color_region(arr, x, y, tolerance, contiguous)
    mask = feather(mask)
    if limit is not None:
        mask = mask * limit
    arr[:, :, 3] = (arr[:, :, 3] * (1.0 - mask)).astype(np.uint8)
    return rgba_to_qimage(arr)


def erase_mask(img, amount):
    """Make pixels transparent where amount (0..1 float, image-sized) is 1."""
    arr = qimage_to_rgba(img)
    arr[:, :, 3] = (arr[:, :, 3] * (1.0 - amount)).round().astype(np.uint8)
    return rgba_to_qimage(arr)


def keep_mask(img, amount):
    """Keep only the pixels where amount (0..1) is set - everything else becomes transparent."""
    return erase_mask(img, 1.0 - amount)


def mask_qimage(amount):
    """0..1 float mask -> white QImage whose alpha is the mask (for QPainter clipping)."""
    a = (np.clip(amount, 0, 1) * 255).round().astype(np.uint8)
    arr = np.dstack([np.full(a.shape + (3,), 255, np.uint8), a])
    return rgba_to_qimage(arr)


def merge_masked(original, edited, amount):
    """Use `edited` pixels where amount=1 and `original` where amount=0 (filters limited to a selection)."""
    o = qimage_to_rgba(original).astype(np.float32)
    e = qimage_to_rgba(edited).astype(np.float32)
    a = amount[:, :, None]
    oa, ea = o[:, :, 3:4] / 255.0, e[:, :, 3:4] / 255.0
    out_a = ea * a + oa * (1 - a)
    rgb = (e[:, :, :3] * ea * a + o[:, :, :3] * oa * (1 - a)) / np.maximum(out_a, 1e-6)
    return rgba_to_qimage(np.dstack([rgb, out_a * 255.0]).clip(0, 255).round().astype(np.uint8))


def feather(mask, radius=1):
    """Soft 0..1 version of a boolean mask so cut-outs don't look jagged."""
    m = mask.astype(np.float32)
    if radius > 0:
        k = radius * 2 + 1
        m = cv2.GaussianBlur(m, (k, k), 0)
    return np.clip(m, 0.0, 1.0)


# ---------------------------------------------------------------- background removal
def ai_available():
    try:
        import rembg  # noqa: F401
        return True
    except Exception:
        return False


def remove_background_ai(img):
    from rembg import remove
    out = remove(qimage_to_pil(img))
    return pil_to_qimage(out)


def remove_background_grabcut(img, rect=None, iterations=5):
    """Subject extraction with OpenCV GrabCut (no AI model needed).
    rect = (x, y, w, h) around the subject in image coords, or None for 'whole image minus margin'."""
    arr = qimage_to_rgba(img)
    h, w = arr.shape[:2]
    scale = min(1.0, 900.0 / max(w, h))
    small = cv2.resize(arr, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]
    alpha = small[:, :, 3:4].astype(np.float32) / 255.0
    bgr = (small[:, :, 2::-1].astype(np.float32) * alpha + 255 * (1 - alpha)).astype(np.uint8)
    bgr = np.ascontiguousarray(bgr)
    if rect is None:
        mx, my = max(2, int(sw * 0.03)), max(2, int(sh * 0.03))
        r = (mx, my, sw - 2 * mx, sh - 2 * my)
    else:
        r = tuple(int(v * scale) for v in rect)
        r = (max(1, r[0]), max(1, r[1]), max(2, min(r[2], sw - r[0] - 1)), max(2, min(r[3], sh - r[1] - 1)))
    mask = np.zeros((sh, sw), np.uint8)
    bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, mask, r, bgd, fgd, iterations, cv2.GC_INIT_WITH_RECT)
    fg = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    # keep the largest blobs, drop specks
    n, labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n > 1:
        biggest = stats[1:, cv2.CC_STAT_AREA].max()
        keep = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= biggest * 0.05]
        fg = np.isin(labels, keep).astype(np.uint8)
    soft = cv2.resize(fg.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    soft = cv2.GaussianBlur(soft, (5, 5), 0)
    arr[:, :, 3] = (arr[:, :, 3] * np.clip(soft, 0, 1)).astype(np.uint8)
    return rgba_to_qimage(arr)


def remove_background_edges(img, tolerance=40):
    """Remove every region touching the image border that matches the border colors.
    Great for photos on plain / studio / white backgrounds."""
    arr = qimage_to_rgba(img)
    h, w = arr.shape[:2]
    removed = np.zeros((h, w), bool)
    border = [(x, 0) for x in range(0, w, max(1, w // 40))] + [(x, h - 1) for x in range(0, w, max(1, w // 40))] + \
             [(0, y) for y in range(0, h, max(1, h // 40))] + [(w - 1, y) for y in range(0, h, max(1, h // 40))]
    for x, y in border:
        if removed[y, x] or arr[y, x, 3] == 0:
            continue
        removed |= color_region(arr, x, y, tolerance, True)
    soft = feather(removed, 1)
    arr[:, :, 3] = (arr[:, :, 3] * (1.0 - soft)).astype(np.uint8)
    return rgba_to_qimage(arr)


# ---------------------------------------------------------------- colors
def extract_palette(img, count=8):
    """Dominant colors via k-means. Returns list of QColor, most common first."""
    arr = qimage_to_rgba(img)
    px = arr.reshape(-1, 4)
    px = px[px[:, 3] > 128][:, :3]
    if len(px) == 0:
        return []
    if len(px) > 40000:
        px = px[np.random.default_rng(0).choice(len(px), 40000, replace=False)]
    k = int(min(count, len(np.unique(px, axis=0))))
    if k < 1:
        return []
    data = px.astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, labels, centers = cv2.kmeans(data, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.flatten(), minlength=k)
    order = np.argsort(-counts)
    return [QColor(int(centers[i][0]), int(centers[i][1]), int(centers[i][2])) for i in order]


# ---------------------------------------------------------------- backgrounds
def gradient_image(w, h, c1, c2, kind="vertical"):
    img = blank_image(w, h)
    p = QPainter(img)
    if kind == "radial":
        g = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.7)
    elif kind == "horizontal":
        g = QLinearGradient(0, 0, w, 0)
    elif kind == "diagonal":
        g = QLinearGradient(0, 0, w, h)
    else:
        g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.fillRect(0, 0, w, h, QBrush(g))
    p.end()
    return img


def noise_texture(w, h, color, amount=40, seed=None):
    rng = np.random.default_rng(seed)
    c = QColor(color)
    base = np.array([c.red(), c.green(), c.blue()], np.int16)
    noise = rng.integers(-amount, amount + 1, size=(h, w, 1), dtype=np.int16)
    rgb = np.clip(base + noise, 0, 255).astype(np.uint8)
    rgb = cv2.GaussianBlur(rgb, (3, 3), 0)
    arr = np.dstack([rgb, np.full((h, w), 255, np.uint8)])
    return rgba_to_qimage(arr)


def blurred_cover(img, w, h, radius=25):
    """Scale an image to cover w x h, then blur it (nice 'blurred photo' background)."""
    pil = qimage_to_pil(img).convert("RGB")
    s = max(w / pil.width, h / pil.height)
    pil = pil.resize((max(1, int(pil.width * s)), max(1, int(pil.height * s))), Image.LANCZOS)
    left, top = (pil.width - w) // 2, (pil.height - h) // 2
    pil = pil.crop((left, top, left + w, top + h)).filter(ImageFilter.GaussianBlur(radius))
    return pil_to_qimage(pil)


def cover_image(img, w, h):
    """Scale + center-crop an image so it fills w x h."""
    src = img.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    return src.copy((src.width() - w) // 2, (src.height() - h) // 2, w, h).convertToFormat(FMT)


# ---------------------------------------------------------------- filters
def _apply_rgb(img, fn):
    pil = qimage_to_pil(img)
    a = pil.getchannel("A")
    rgb = fn(pil.convert("RGB")).convert("RGB")
    rgb.putalpha(a)
    return pil_to_qimage(rgb)


def f_grayscale(img):
    return _apply_rgb(img, lambda p: p.convert("L"))


def f_invert(img):
    arr = qimage_to_rgba(img)
    arr[:, :, :3] = 255 - arr[:, :, :3]
    return rgba_to_qimage(arr)


def f_blur(img, radius=4):
    pil = qimage_to_pil(img)
    return pil_to_qimage(pil.filter(ImageFilter.GaussianBlur(radius)))


def f_sharpen(img):
    return _apply_rgb(img, lambda p: p.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=2)))


def f_adjust(img, brightness=1.0, contrast=1.0, saturation=1.0):
    def fn(p):
        p = ImageEnhance.Brightness(p).enhance(brightness)
        p = ImageEnhance.Contrast(p).enhance(contrast)
        return ImageEnhance.Color(p).enhance(saturation)
    return _apply_rgb(img, fn)


def f_hue_shift(img, degrees):
    arr = qimage_to_rgba(img)
    hsv = cv2.cvtColor(np.ascontiguousarray(arr[:, :, :3]), cv2.COLOR_RGB2HSV)
    hsv[:, :, 0] = ((hsv[:, :, 0].astype(np.int16) + int(degrees / 2)) % 180).astype(np.uint8)
    arr[:, :, :3] = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
    return rgba_to_qimage(arr)


# ---------------------------------------------------------------- saving
# extension -> (label, keeps transparency)
SAVE_FORMATS = [
    (".png", "PNG", True),
    (".jpg", "JPEG", False),
    (".jpeg", "JPEG", False),
    (".gif", "GIF", True),
    (".tif", "TIFF", True),
    (".tiff", "TIFF", True),
    (".bmp", "BMP", False),
    (".webp", "WEBP", True),
    (".ico", "ICO (Windows icon)", True),
    (".pdf", "PDF", False),
]
SAVE_EXTS = {e for e, _, _ in SAVE_FORMATS}
LOSSY_EXTS = {".jpg", ".jpeg", ".webp"}


def _flatten(pil, background=(255, 255, 255)):
    bg = Image.new("RGB", pil.size, background)
    bg.paste(pil, mask=pil.getchannel("A"))
    return bg


def save_image(img, path, quality=92):
    """Save a QImage to any common format, keeping transparency where the format allows it."""
    import os
    ext = os.path.splitext(path)[1].lower()
    pil = qimage_to_pil(img)  # RGBA
    if ext == ".png":
        pil.save(path, "PNG", optimize=True)
    elif ext in (".jpg", ".jpeg"):
        _flatten(pil).save(path, "JPEG", quality=int(quality), optimize=True, subsampling=0 if quality >= 90 else 2)
    elif ext == ".gif":
        alpha = np.asarray(pil.getchannel("A"))
        pal = _flatten(pil).quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
        if (alpha < 128).any():
            idx = np.asarray(pal).copy()
            idx[alpha < 128] = 255
            out = Image.fromarray(idx, "P")
            p = pal.getpalette()[:765]
            out.putpalette(p + [0] * (768 - len(p)))
            out.save(path, "GIF", transparency=255)
        else:
            pal.save(path, "GIF")
    elif ext in (".tif", ".tiff"):
        pil.save(path, "TIFF", compression="tiff_lzw")
    elif ext == ".bmp":
        _flatten(pil).save(path, "BMP")
    elif ext == ".webp":
        pil.save(path, "WEBP", quality=int(quality), method=4)
    elif ext == ".ico":
        sizes = [s for s in (16, 24, 32, 48, 64, 128, 256) if s <= max(pil.size)] or [16]
        side = max(pil.size)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(pil, ((side - pil.width) // 2, (side - pil.height) // 2))
        square.save(path, "ICO", sizes=[(s, s) for s in sizes])
    elif ext == ".pdf":
        _flatten(pil).save(path, "PDF", resolution=96.0)
    else:
        raise ValueError("Unsupported file type: %s" % (ext or "(none)"))
