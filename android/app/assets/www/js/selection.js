// CORE E EDITOR - selections, stored as an image-sized 8-bit mask
// (0 = not selected, 255 = selected, in-between = soft edge), like the desktop app.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas, getData } from './util.js';
import { colorRegion } from './ops.js';

function paintMask(w, h, draw) {
  const c = newCanvas(w, h);
  const g = c.getContext('2d', { willReadFrequently: true });
  g.fillStyle = '#fff';
  draw(g);
  const d = g.getImageData(0, 0, w, h).data;
  const m = new Uint8Array(w * h);
  for (let i = 0; i < m.length; i++) m[i] = d[i * 4 + 3];
  return m;
}

export function rectMask(w, h, r) {
  const m = new Uint8Array(w * h);
  const x0 = Math.max(0, Math.round(r.x)), y0 = Math.max(0, Math.round(r.y));
  const x1 = Math.min(w, Math.round(r.x + r.w)), y1 = Math.min(h, Math.round(r.y + r.h));
  for (let y = y0; y < y1; y++) m.fill(255, y * w + x0, y * w + x1);
  return m;
}

export const ellipseMask = (w, h, r) => paintMask(w, h, (g) => {
  g.beginPath();
  g.ellipse(r.x + r.w / 2, r.y + r.h / 2, Math.abs(r.w / 2), Math.abs(r.h / 2), 0, 0, Math.PI * 2);
  g.fill();
});

export const polygonMask = (w, h, pts) => paintMask(w, h, (g) => {
  if (pts.length < 3) return;
  g.beginPath();
  g.moveTo(pts[0].x, pts[0].y);
  for (const p of pts.slice(1)) g.lineTo(p.x, p.y);
  g.closePath();
  g.fill('nonzero');
});

/** Put a layer-local mask onto a w x h canvas mask at (ox, oy), clipping what falls outside. */
export function place(local, lw, lh, ox, oy, w, h) {
  const out = new Uint8Array(w * h);
  const x0 = Math.max(0, ox), y0 = Math.max(0, oy);
  const x1 = Math.min(w, ox + lw), y1 = Math.min(h, oy + lh);
  for (let y = y0; y < y1; y++) {
    const src = (y - oy) * lw - ox;
    for (let x = x0; x < x1; x++) out[y * w + x] = local[src + x];
  }
  return out;
}

export function wandMask(w, h, layer, x, y, tolerance, contiguous) {
  const region = colorRegion(getData(layer.canvas), x - layer.x, y - layer.y, tolerance, contiguous);
  for (let i = 0; i < region.length; i++) region[i] *= 255;
  return place(region, layer.w, layer.h, layer.x, layer.y, w, h);
}

export function contentMask(w, h, layer) {
  const d = getData(layer.canvas).data;
  const local = new Uint8Array(layer.w * layer.h);
  for (let i = 0; i < local.length; i++) local[i] = d[i * 4 + 3];
  return place(local, layer.w, layer.h, layer.x, layer.y, w, h);
}

const any = (m) => { for (let i = 0; i < m.length; i++) if (m[i]) return true; return false; };

/** mode: 'new' | 'add' | 'subtract' | 'intersect'. Returns null for an empty selection. */
export function combine(cur, add, mode) {
  let out;
  if (!cur || mode === 'new' || cur.length !== add.length) out = add;
  else {
    out = new Uint8Array(cur.length);
    for (let i = 0; i < out.length; i++) {
      out[i] = mode === 'add' ? Math.max(cur[i], add[i])
        : mode === 'subtract' ? Math.max(0, cur[i] - add[i]) : Math.min(cur[i], add[i]);
    }
  }
  return any(out) ? out : null;
}

export function invert(mask, w, h) {
  if (!mask) return new Uint8Array(w * h).fill(255);
  const out = new Uint8Array(mask.length);
  for (let i = 0; i < out.length; i++) out[i] = 255 - mask[i];
  return any(out) ? out : null;
}

/** 0..1 amounts covering the layer's own pixels (0 where the layer sticks out past the canvas). */
export function layerWindow(mask, w, h, layer) {
  const lw = layer.w, lh = layer.h;
  const out = new Float32Array(lw * lh);
  const x0 = Math.max(0, layer.x), y0 = Math.max(0, layer.y);
  const x1 = Math.min(w, layer.x + lw), y1 = Math.min(h, layer.y + lh);
  for (let y = y0; y < y1; y++) {
    const dst = (y - layer.y) * lw - layer.x;
    for (let x = x0; x < x1; x++) out[dst + x] = mask[y * w + x] / 255;
  }
  return out;
}

export function bounds(mask, w, h) {
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) {
    const row = y * w;
    let rowHas = false;
    for (let x = 0; x < w; x++) {
      if (mask[row + x]) {
        rowHas = true;
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
      }
    }
    if (rowHas) { if (y < y0) y0 = y; y1 = y; }
  }
  return x1 < 0 ? null : { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
}

export function shift(mask, w, h, dx, dy) {
  const out = new Uint8Array(w * h);
  for (let y = Math.max(0, dy); y < Math.min(h, h + dy); y++) {
    const sy = y - dy;
    for (let x = Math.max(0, dx); x < Math.min(w, w + dx); x++) out[y * w + x] = mask[sy * w + x - dx];
  }
  return any(out) ? out : null;
}

export function crop(mask, w, h, r) {
  const out = new Uint8Array(r.w * r.h);
  for (let y = 0; y < r.h; y++) {
    const sy = y + r.y;
    if (sy < 0 || sy >= h) continue;
    for (let x = 0; x < r.w; x++) {
      const sx = x + r.x;
      if (sx >= 0 && sx < w) out[y * r.w + x] = mask[sy * w + sx];
    }
  }
  return any(out) ? out : null;
}

export function feather(mask, w, h, radius) {
  const c = newCanvas(w, h);
  const img = new ImageData(w, h);
  for (let i = 0; i < mask.length; i++) img.data[i * 4 + 3] = mask[i];
  c.getContext('2d').putImageData(img, 0, 0);
  const b = newCanvas(w, h);
  const g = b.getContext('2d', { willReadFrequently: true });
  g.filter = `blur(${radius}px)`;
  g.drawImage(c, 0, 0);
  const d = g.getImageData(0, 0, w, h).data;
  const out = new Uint8Array(w * h);
  for (let i = 0; i < out.length; i++) out[i] = d[i * 4 + 3];
  return any(out) ? out : null;
}

/** Marching-ants outline: the pixel edges between selected (>=128) and unselected pixels, as a Path2D. */
export function outline(mask, w, h) {
  const p = new Path2D();
  const sel = (x, y) => x >= 0 && y >= 0 && x < w && y < h && mask[y * w + x] >= 128;
  // horizontal edges: between row y-1 and row y
  for (let y = 0; y <= h; y++) {
    let start = -1;
    for (let x = 0; x <= w; x++) {
      const edge = x < w && sel(x, y - 1) !== sel(x, y);
      if (edge && start < 0) start = x;
      else if (!edge && start >= 0) { p.moveTo(start, y); p.lineTo(x, y); start = -1; }
    }
  }
  // vertical edges: between column x-1 and column x
  for (let x = 0; x <= w; x++) {
    let start = -1;
    for (let y = 0; y <= h; y++) {
      const edge = y < h && sel(x - 1, y) !== sel(x, y);
      if (edge && start < 0) start = y;
      else if (!edge && start >= 0) { p.moveTo(x, start); p.lineTo(x, y); start = -1; }
    }
  }
  return p;
}
