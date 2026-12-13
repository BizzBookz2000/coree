// CORE E EDITOR - shared helpers. (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];
export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r()));

export function newCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
}

export function cloneCanvas(src) {
  const c = newCanvas(src.width, src.height);
  c.getContext('2d').drawImage(src, 0, 0);
  return c;
}

export function filledCanvas(w, h, color) {
  const c = newCanvas(w, h);
  if (color) {
    const g = c.getContext('2d');
    g.fillStyle = color;
    g.fillRect(0, 0, c.width, c.height);
  }
  return c;
}

export function getData(c, x = 0, y = 0, w = c.width, h = c.height) {
  return c.getContext('2d', { willReadFrequently: true }).getImageData(x, y, w, h);
}

export function fromData(imgData) {
  const c = newCanvas(imgData.width, imgData.height);
  c.getContext('2d').putImageData(imgData, 0, 0);
  return c;
}

export function uid() {
  const r = crypto.randomUUID ? crypto.randomUUID().replace(/-/g, '') : (Math.random().toString(16).slice(2) + Date.now().toString(16));
  return r.slice(0, 12);
}

export function debounce(fn, ms) {
  let t = null;
  const d = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  d.cancel = () => clearTimeout(t);
  d.flush = (...a) => { clearTimeout(t); fn(...a); };
  return d;
}

// ------------------------------------------------------------------ colors
export function hexToRgb(hex) {
  let h = String(hex || '').trim().replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  if (!/^[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$/.test(h)) return null;
  return { r: parseInt(h.slice(0, 2), 16), g: parseInt(h.slice(2, 4), 16), b: parseInt(h.slice(4, 6), 16) };
}

export const rgbToHex = (r, g, b) => '#' + [r, g, b].map((v) => clamp(Math.round(v), 0, 255).toString(16).padStart(2, '0')).join('').toUpperCase();

export function rgbToHsv(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b), d = max - min;
  let h = 0;
  if (d) {
    if (max === r) h = ((g - b) / d) % 6;
    else if (max === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
    if (h < 0) h += 360;
  }
  return { h, s: max ? d / max : 0, v: max };
}

export function hsvToRgb(h, s, v) {
  const c = v * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = v - c;
  let r = 0, g = 0, b = 0;
  if (h < 60) [r, g, b] = [c, x, 0];
  else if (h < 120) [r, g, b] = [x, c, 0];
  else if (h < 180) [r, g, b] = [0, c, x];
  else if (h < 240) [r, g, b] = [0, x, c];
  else if (h < 300) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  return { r: Math.round((r + m) * 255), g: Math.round((g + m) * 255), b: Math.round((b + m) * 255) };
}

export function normHex(hex) {
  const c = hexToRgb(hex);
  return c ? rgbToHex(c.r, c.g, c.b) : null;
}

// ------------------------------------------------------------------ files
export function canvasToBlob(c, type = 'image/png', quality) {
  return new Promise((resolve, reject) => c.toBlob((b) => (b ? resolve(b) : reject(new Error('Could not encode image'))), type, quality));
}

export async function blobToCanvas(blob) {
  const bmp = await createImageBitmap(blob, { imageOrientation: 'from-image', premultiplyAlpha: 'none' });
  const c = newCanvas(bmp.width, bmp.height);
  c.getContext('2d').drawImage(bmp, 0, 0);
  bmp.close && bmp.close();
  return c;
}

export function fileExt(name) {
  const m = /\.([^.\/\\]+)$/.exec(name || '');
  return m ? m[1].toLowerCase() : '';
}

export function baseName(name) {
  return String(name || 'image').replace(/^.*[\\/]/, '').replace(/\.[^.]+$/, '') || 'image';
}

export function u8ToBase64(u8) {
  let s = '';
  const step = 0x8000;
  for (let i = 0; i < u8.length; i += step) s += String.fromCharCode.apply(null, u8.subarray(i, i + step));
  return btoa(s);
}

export function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Big images use a lot of phone memory; anything larger than this is scaled down on open.
export const MAX_SIDE = 4800;
export const MAX_PIXELS = 18e6;

export function fitLimits(w, h) {
  let s = Math.min(1, MAX_SIDE / Math.max(w, h));
  if (w * h * s * s > MAX_PIXELS) s = Math.sqrt(MAX_PIXELS / (w * h));
  return s;
}

export function scaleCanvas(src, w, h, smooth = true) {
  const c = newCanvas(w, h);
  const g = c.getContext('2d');
  g.imageSmoothingEnabled = smooth;
  g.imageSmoothingQuality = 'high';
  // step down in halves for big reductions so it stays sharp
  let cur = src;
  while (smooth && cur.width / 2 > w && cur.height / 2 > h) {
    const half = newCanvas(Math.ceil(cur.width / 2), Math.ceil(cur.height / 2));
    const hg = half.getContext('2d');
    hg.imageSmoothingQuality = 'high';
    hg.drawImage(cur, 0, 0, half.width, half.height);
    cur = half;
  }
  g.drawImage(cur, 0, 0, c.width, c.height);
  return c;
}

export function trimCanvas(c) {
  // crop away fully transparent borders: returns {canvas, x, y} or null if empty
  const d = getData(c).data;
  const w = c.width, h = c.height;
  let x0 = w, y0 = h, x1 = -1, y1 = -1;
  for (let y = 0; y < h; y++) {
    const row = y * w * 4;
    for (let x = 0; x < w; x++) {
      if (d[row + x * 4 + 3]) {
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        y1 = y;
      }
    }
  }
  if (x1 < 0) return null;
  const out = newCanvas(x1 - x0 + 1, y1 - y0 + 1);
  out.getContext('2d').drawImage(c, -x0, -y0);
  return { canvas: out, x: x0, y: y0 };
}
