"""Selections, stored as a canvas-sized 8-bit mask (0 = not selected, 255 = selected, in-between = soft edge).

A mask (instead of a vector shape) keeps add / subtract / invert / magic-wand selections exact and fast.
The marching-ants outline shown on screen is traced from the mask."""
import math

import numpy as np
import cv2

from PySide6.QtCore import Qt, QPointF, QRectF, QRect
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPolygonF, QColor

from . import imageops


# ------------------------------------------------------------------ making masks
def _paint(w, h, draw):
    img = QImage(max(1, w), max(1, h), QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255))
    draw(p)
    p.end()
    return np.ascontiguousarray(imageops.qimage_to_rgba(img)[:, :, 3])


def rect_mask(w, h, r):
    r = QRect(r).normalized()
    m = np.zeros((h, w), np.uint8)
    x0, y0 = max(0, r.x()), max(0, r.y())
    x1, y1 = min(w, r.x() + r.width()), min(h, r.y() + r.height())
    if x1 > x0 and y1 > y0:
        m[y0:y1, x0:x1] = 255
    return m


def ellipse_mask(w, h, r):
    return _paint(w, h, lambda p: p.drawEllipse(QRectF(QRect(r).normalized())))


def polygon_mask(w, h, points):
    if len(points) < 3:
        return np.zeros((h, w), np.uint8)
    poly = QPolygonF([QPointF(pt) for pt in points])
    return _paint(w, h, lambda p: p.drawPolygon(poly, Qt.WindingFill))


def wand_mask(w, h, layer, x, y, tolerance, contiguous):
    """Magic wand on the active layer at canvas point (x, y)."""
    arr = imageops.qimage_to_rgba(layer.image)
    region = imageops.color_region(arr, int(x) - layer.x, int(y) - layer.y, tolerance, contiguous)
    return place(region.astype(np.uint8) * 255, layer.x, layer.y, w, h)


def content_mask(w, h, layer, threshold=0):
    """Everything that isn't transparent on a layer."""
    arr = imageops.qimage_to_rgba(layer.image)
    return place(arr[:, :, 3] * (arr[:, :, 3] > threshold), layer.x, layer.y, w, h)


def place(local, ox, oy, w, h):
    """Put a layer-local mask onto a w x h canvas mask at (ox, oy), clipping what falls outside."""
    out = np.zeros((h, w), np.uint8)
    lh, lw = local.shape
    x0, y0 = max(0, ox), max(0, oy)
    x1, y1 = min(w, ox + lw), min(h, oy + lh)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = local[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
    return out


# ------------------------------------------------------------------ combining / reading
def combine(current, new, mode):
    """mode: 'new' | 'add' | 'subtract' | 'intersect'. Returns None for an empty selection."""
    if current is None or mode == "new" or current.shape != new.shape:
        out = new
    elif mode == "add":
        out = np.maximum(current, new)
    elif mode == "subtract":
        out = (current.astype(np.int16) - new).clip(0, 255).astype(np.uint8)
    else:
        out = np.minimum(current, new)
    return out if out.any() else None


def invert(mask, w, h):
    if mask is None:
        return np.full((h, w), 255, np.uint8)
    out = 255 - mask
    return out if out.any() else None


def layer_window(mask, layer):
    """Float 0..1 mask covering the layer's own pixels (zero where the layer sticks out past the canvas)."""
    h, w = mask.shape
    lw, lh = layer.image.width(), layer.image.height()
    out = np.zeros((lh, lw), np.float32)
    x0, y0 = max(0, layer.x), max(0, layer.y)
    x1, y1 = min(w, layer.x + lw), min(h, layer.y + lh)
    if x1 > x0 and y1 > y0:
        out[y0 - layer.y:y1 - layer.y, x0 - layer.x:x1 - layer.x] = mask[y0:y1, x0:x1] / 255.0
    return out


def bounds(mask):
    """Canvas QRect around the selected pixels, or None."""
    ys = np.flatnonzero(mask.any(axis=1))
    xs = np.flatnonzero(mask.any(axis=0))
    if len(xs) == 0:
        return None
    return QRect(int(xs[0]), int(ys[0]), int(xs[-1] - xs[0] + 1), int(ys[-1] - ys[0] + 1))


def shift(mask, dx, dy):
    """Move the selection by (dx, dy) pixels."""
    h, w = mask.shape
    out = np.zeros_like(mask)
    sx0, sy0 = max(0, -dx), max(0, -dy)
    sx1, sy1 = min(w, w - dx), min(h, h - dy)
    if sx1 > sx0 and sy1 > sy0:
        out[sy0 + dy:sy1 + dy, sx0 + dx:sx1 + dx] = mask[sy0:sy1, sx0:sx1]
    return out


def crop(mask, r):
    h, w = mask.shape
    out = np.zeros((r.height(), r.width()), np.uint8)
    x0, y0 = max(0, r.x()), max(0, r.y())
    x1, y1 = min(w, r.x() + r.width()), min(h, r.y() + r.height())
    if x1 > x0 and y1 > y0:
        out[y0 - r.y():y1 - r.y(), x0 - r.x():x1 - r.x()] = mask[y0:y1, x0:x1]
    return out if out.any() else None


def feather(mask, radius):
    if radius <= 0:
        return mask
    k = int(radius * 2) * 2 + 1
    return cv2.GaussianBlur(mask, (k, k), radius)


def outline(mask):
    """Marching-ants outline of the selection (canvas coordinates)."""
    m = (mask >= 128).astype(np.uint8)
    if not m.any():
        return QPainterPath()
    big = np.pad(cv2.resize(m, (m.shape[1] * 2, m.shape[0] * 2), interpolation=cv2.INTER_NEAREST), 1)
    contours, _ = cv2.findContours(big, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    path = QPainterPath()
    for c in contours:
        if len(c) < 2:
            continue
        pts = c[:, 0, :].astype(np.float64)
        pts = (pts - 1 + 0.5) / 2.0  # doubled-grid pixel centres -> original coordinates (within 1/4 px of the edge)
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        path.closeSubpath()
    return path
