// CORE E EDITOR - pixel operations. (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas, getData, fromData, hexToRgb, rgbToHex, scaleCanvas } from './util.js';

// ------------------------------------------------------------------ regions
/** 0/1 mask of pixels similar to the pixel at (x, y). Max-channel difference <= tolerance. */
export function colorRegion(img, x, y, tolerance, contiguous = true) {
  const { width: w, height: h, data: d } = img;
  const mask = new Uint8Array(w * h);
  x = Math.floor(x); y = Math.floor(y);
  if (x < 0 || y < 0 || x >= w || y >= h) return mask;
  const si = (y * w + x) * 4;
  const sr = d[si], sg = d[si + 1], sb = d[si + 2], sa = d[si + 3];
  const seedClear = sa === 0;
  const tol = tolerance;
  const similar = (p) => {
    const a = d[p + 3];
    if (seedClear && a === 0) return true;
    return Math.abs(d[p] - sr) <= tol && Math.abs(d[p + 1] - sg) <= tol &&
      Math.abs(d[p + 2] - sb) <= tol && Math.abs(a - sa) <= tol;
  };
  if (!contiguous) {
    for (let i = 0, p = 0; i < w * h; i++, p += 4) if (similar(p)) mask[i] = 1;
    return mask;
  }
  // scanline flood fill, 4-connected
  const stack = [x, y];
  while (stack.length) {
    const cy = stack.pop(), cx0 = stack.pop();
    let cx = cx0, row = cy * w;
    if (mask[row + cx] || !similar((row + cx) * 4)) continue;
    while (cx > 0 && !mask[row + cx - 1] && similar((row + cx - 1) * 4)) cx--;
    let upOpen = false, downOpen = false;
    for (; cx < w && !mask[row + cx] && similar((row + cx) * 4); cx++) {
      mask[row + cx] = 1;
      if (cy > 0) {
        const up = row - w + cx;
        const ok = !mask[up] && similar(up * 4);
        if (ok && !upOpen) { stack.push(cx, cy - 1); upOpen = true; } else if (!ok) upOpen = false;
      }
      if (cy < h - 1) {
        const dn = row + w + cx;
        const ok = !mask[dn] && similar(dn * 4);
        if (ok && !downOpen) { stack.push(cx, cy + 1); downOpen = true; } else if (!ok) downOpen = false;
      }
    }
  }
  return mask;
}

/** Soften a 0/1 mask into 0..1 floats (3x3 blur) so cut-outs don't look jagged. */
export function featherMask(mask, w, h) {
  const out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0, n = 0;
      for (let dy = -1; dy <= 1; dy++) {
        const yy = y + dy;
        if (yy < 0 || yy >= h) continue;
        for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx;
          if (xx < 0 || xx >= w) continue;
          s += mask[yy * w + xx]; n++;
        }
      }
      out[y * w + x] = s / n;
    }
  }
  return out;
}

/** Paint `color` over the image with per-pixel strength amount[i] (0..1). Returns a new canvas. */
export function blendColor(src, amount, color) {
  const img = getData(src);
  const d = img.data;
  const c = hexToRgb(color) || { r: 0, g: 0, b: 0 };
  for (let i = 0, p = 0; i < amount.length; i++, p += 4) {
    const a = amount[i];
    if (a <= 0) continue;
    const da = d[p + 3] / 255;
    const oa = a + da * (1 - a);
    d[p] = (c.r * a + d[p] * da * (1 - a)) / oa;
    d[p + 1] = (c.g * a + d[p + 1] * da * (1 - a)) / oa;
    d[p + 2] = (c.b * a + d[p + 2] * da * (1 - a)) / oa;
    d[p + 3] = oa * 255;
  }
  return fromData(img);
}

export function floodFill(src, x, y, color, tolerance, contiguous, limit = null) {
  const img = getData(src);
  const mask = colorRegion(img, x, y, tolerance, contiguous);
  const amount = new Float32Array(mask.length);
  for (let i = 0; i < mask.length; i++) amount[i] = mask[i] * (limit ? limit[i] : 1);
  return blendColor(src, amount, color);
}

/** Make pixels transparent by amount[i] (0..1). Returns a new canvas. */
export function eraseAmount(src, amount) {
  const img = getData(src);
  const d = img.data;
  for (let i = 0, p = 3; i < amount.length; i++, p += 4) if (amount[i] > 0) d[p] = Math.round(d[p] * (1 - amount[i]));
  return fromData(img);
}

export function eraseRegion(src, x, y, tolerance, contiguous, limit = null) {
  const img = getData(src);
  const m = featherMask(colorRegion(img, x, y, tolerance, contiguous), img.width, img.height);
  if (limit) for (let i = 0; i < m.length; i++) m[i] *= limit[i];
  return eraseAmount(src, m);
}

/** A canvas whose alpha is `amount` - used with 'destination-in' to clip drawing to a selection. */
export function amountCanvas(amount, w, h) {
  const img = new ImageData(w, h);
  const d = img.data;
  for (let i = 0, p = 0; i < amount.length; i++, p += 4) {
    d[p] = d[p + 1] = d[p + 2] = 255;
    d[p + 3] = Math.round(amount[i] * 255);
  }
  return fromData(img);
}

/** Use `edited` where amount=1 and `original` where amount=0 (filters limited to a selection). */
export function mergeMasked(original, edited, amount) {
  const o = getData(original), e = getData(edited);
  const od = o.data, ed = e.data;
  for (let i = 0, p = 0; i < amount.length; i++, p += 4) {
    const a = amount[i];
    if (a >= 1) { od[p] = ed[p]; od[p + 1] = ed[p + 1]; od[p + 2] = ed[p + 2]; od[p + 3] = ed[p + 3]; continue; }
    if (a <= 0) continue;
    const oa = od[p + 3] / 255, ea = ed[p + 3] / 255;
    const outA = ea * a + oa * (1 - a);
    if (outA > 0) for (let k = 0; k < 3; k++) od[p + k] = (ed[p + k] * ea * a + od[p + k] * oa * (1 - a)) / outA;
    od[p + 3] = outA * 255;
  }
  return fromData(o);
}

// ------------------------------------------------------------------ background removal
export function removeBackgroundEdges(src, tolerance = 40) {
  const img = getData(src);
  const { width: w, height: h, data: d } = img;
  const removed = new Uint8Array(w * h);
  const pts = [];
  const sx = Math.max(1, Math.floor(w / 40)), sy = Math.max(1, Math.floor(h / 40));
  for (let x = 0; x < w; x += sx) pts.push([x, 0], [x, h - 1]);
  for (let y = 0; y < h; y += sy) pts.push([0, y], [w - 1, y]);
  for (const [x, y] of pts) {
    const i = y * w + x;
    if (removed[i] || d[i * 4 + 3] === 0) continue;
    const m = colorRegion(img, x, y, tolerance, true);
    for (let k = 0; k < m.length; k++) if (m[k]) removed[k] = 1;
  }
  return eraseAmount(src, featherMask(removed, w, h));
}

export function removeColorEverywhere(src, color, tolerance) {
  const img = getData(src);
  const c = hexToRgb(color);
  const d = img.data;
  const m = new Uint8Array(img.width * img.height);
  for (let i = 0, p = 0; i < m.length; i++, p += 4) {
    if (Math.abs(d[p] - c.r) <= tolerance && Math.abs(d[p + 1] - c.g) <= tolerance && Math.abs(d[p + 2] - c.b) <= tolerance) m[i] = 1;
  }
  return eraseAmount(src, featherMask(m, img.width, img.height));
}

let cvPromise = null;
/** Loads OpenCV (about 10 MB) the first time it's needed. */
export function loadOpenCV() {
  if (cvPromise) return cvPromise;
  cvPromise = new Promise((resolve, reject) => {
    // OpenCV's module object is "thenable"; strip that before resolving, or the promise would loop forever.
    let settled = false;
    const ready = (m) => {
      if (settled) return;
      settled = true;
      try { delete m.then; } catch (e) { m.then = undefined; }
      window.cv = m;
      resolve(m);
    };
    const done = () => {
      const c = window.cv;
      if (!c) { reject(new Error('OpenCV did not load')); return; }
      if (c.Mat) { ready(c); return; }
      const prev = c.onRuntimeInitialized;
      c.onRuntimeInitialized = () => { if (prev) prev(); ready(c); };
      const poll = setInterval(() => { if (c.Mat) { clearInterval(poll); ready(c); } }, 100);
      setTimeout(() => { clearInterval(poll); if (!settled) { cvPromise = null; reject(new Error('OpenCV took too long to start')); } }, 60000);
    };
    const s = document.createElement('script');
    s.src = 'vendor/opencv.js';
    s.async = true;
    s.onload = () => setTimeout(done, 0);
    s.onerror = () => { cvPromise = null; reject(new Error('Could not load OpenCV')); };
    document.head.appendChild(s);
  });
  return cvPromise;
}

/** Cut out the subject with OpenCV GrabCut (same method as the desktop app). rect = optional {x,y,w,h}. */
export async function removeBackgroundSmart(src, rect = null, iterations = 5) {
  const cv = await loadOpenCV();
  const w = src.width, h = src.height;
  const scale = Math.min(1, 900 / Math.max(w, h));
  const sw = Math.max(1, Math.round(w * scale)), sh = Math.max(1, Math.round(h * scale));
  // flatten onto white so transparent areas count as background
  const small = newCanvas(sw, sh);
  const g = small.getContext('2d');
  g.fillStyle = '#fff';
  g.fillRect(0, 0, sw, sh);
  g.drawImage(src, 0, 0, sw, sh);
  const rgba = cv.matFromImageData(g.getImageData(0, 0, sw, sh));
  const rgb = new cv.Mat();
  cv.cvtColor(rgba, rgb, cv.COLOR_RGBA2RGB);
  let r;
  if (rect) {
    const rx = Math.max(1, Math.round(rect.x * scale)), ry = Math.max(1, Math.round(rect.y * scale));
    r = new cv.Rect(rx, ry, Math.max(2, Math.min(Math.round(rect.w * scale), sw - rx - 1)),
      Math.max(2, Math.min(Math.round(rect.h * scale), sh - ry - 1)));
  } else {
    const mx = Math.max(2, Math.round(sw * 0.03)), my = Math.max(2, Math.round(sh * 0.03));
    r = new cv.Rect(mx, my, sw - 2 * mx, sh - 2 * my);
  }
  const mask = new cv.Mat(), bgd = new cv.Mat(), fgd = new cv.Mat();
  try {
    cv.grabCut(rgb, mask, r, bgd, fgd, iterations, cv.GC_INIT_WITH_RECT);
    const fg = new Uint8Array(sw * sh);
    for (let i = 0; i < fg.length; i++) fg[i] = mask.data[i] === 1 || mask.data[i] === 3 ? 1 : 0;
    // keep the bigger pieces, drop specks
    const fgMat = cv.matFromArray(sh, sw, cv.CV_8UC1, fg);
    const labels = new cv.Mat(), stats = new cv.Mat(), cents = new cv.Mat();
    const n = cv.connectedComponentsWithStats(fgMat, labels, stats, cents, 8, cv.CV_32S);
    if (n > 1) {
      let biggest = 0;
      for (let i = 1; i < n; i++) biggest = Math.max(biggest, stats.intAt(i, cv.CC_STAT_AREA));
      const keep = new Uint8Array(n);
      for (let i = 1; i < n; i++) keep[i] = stats.intAt(i, cv.CC_STAT_AREA) >= biggest * 0.05 ? 1 : 0;
      const L = labels.data32S;
      for (let i = 0; i < fg.length; i++) fg[i] = keep[L[i]];
    }
    [fgMat, labels, stats, cents].forEach((m) => m.delete());
    // scale the mask back up, soften it, apply as transparency
    const mc = newCanvas(sw, sh);
    const mi = new ImageData(sw, sh);
    for (let i = 0; i < fg.length; i++) { mi.data[i * 4 + 3] = fg[i] * 255; }
    mc.getContext('2d').putImageData(mi, 0, 0);
    const big = newCanvas(w, h);
    const bg = big.getContext('2d');
    bg.imageSmoothingQuality = 'high';
    bg.filter = `blur(${Math.max(1, 1.2 / scale)}px)`;
    bg.drawImage(mc, 0, 0, w, h);
    const out = newCanvas(w, h);
    const og = out.getContext('2d');
    og.drawImage(src, 0, 0);
    og.globalCompositeOperation = 'destination-in';
    og.drawImage(big, 0, 0);
    return out;
  } finally {
    [rgba, rgb, mask, bgd, fgd].forEach((m) => m.delete());
  }
}

// ------------------------------------------------------------------ colors
/** Main colors in an image (k-means). Most common first, as hex strings. */
export function extractPalette(src, k = 8) {
  const s = Math.min(1, 300 / Math.max(src.width, src.height));
  const small = scaleCanvas(src, Math.max(1, src.width * s), Math.max(1, src.height * s));
  const d = getData(small).data;
  const px = [];
  for (let p = 0; p < d.length; p += 4) if (d[p + 3] > 128) px.push([d[p], d[p + 1], d[p + 2]]);
  if (!px.length) return [];
  const uniq = new Set(px.map((c) => (c[0] << 16) | (c[1] << 8) | c[2]));
  k = Math.max(1, Math.min(k, uniq.size));
  // k-means++ start
  let seed = 12345;
  const rand = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff);
  const cent = [px[Math.floor(rand() * px.length)].slice()];
  const dist = (a, b) => (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2;
  while (cent.length < k) {
    const ds = px.map((p) => Math.min(...cent.map((c) => dist(p, c))));
    const tot = ds.reduce((a, b) => a + b, 0);
    let r = rand() * tot, i = 0;
    while (i < ds.length - 1 && (r -= ds[i]) > 0) i++;
    cent.push(px[i].slice());
  }
  const assign = new Int32Array(px.length);
  for (let it = 0; it < 15; it++) {
    for (let i = 0; i < px.length; i++) {
      let best = 0, bd = Infinity;
      for (let j = 0; j < k; j++) { const dd = dist(px[i], cent[j]); if (dd < bd) { bd = dd; best = j; } }
      assign[i] = best;
    }
    const sum = cent.map(() => [0, 0, 0, 0]);
    for (let i = 0; i < px.length; i++) { const s2 = sum[assign[i]]; s2[0] += px[i][0]; s2[1] += px[i][1]; s2[2] += px[i][2]; s2[3]++; }
    sum.forEach((s2, j) => { if (s2[3]) cent[j] = [s2[0] / s2[3], s2[1] / s2[3], s2[2] / s2[3]]; });
  }
  const counts = new Array(k).fill(0);
  for (const a of assign) counts[a]++;
  return cent.map((c, j) => ({ c, n: counts[j] })).sort((a, b) => b.n - a.n).map((o) => rgbToHex(...o.c));
}

// ------------------------------------------------------------------ backgrounds
export function gradientCanvas(w, h, c1, c2, kind = 'vertical') {
  const c = newCanvas(w, h);
  const g = c.getContext('2d');
  let gr;
  if (kind === 'radial') gr = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, Math.max(w, h) * 0.7);
  else if (kind === 'horizontal') gr = g.createLinearGradient(0, 0, w, 0);
  else if (kind === 'diagonal') gr = g.createLinearGradient(0, 0, w, h);
  else gr = g.createLinearGradient(0, 0, 0, h);
  gr.addColorStop(0, c1);
  gr.addColorStop(1, c2);
  g.fillStyle = gr;
  g.fillRect(0, 0, w, h);
  return c;
}

export function noiseTexture(w, h, color, amount = 30) {
  const c = hexToRgb(color);
  const img = new ImageData(w, h);
  const d = img.data;
  for (let p = 0; p < d.length; p += 4) {
    const n = (Math.random() * 2 - 1) * amount;
    d[p] = c.r + n; d[p + 1] = c.g + n; d[p + 2] = c.b + n; d[p + 3] = 255;
  }
  const raw = fromData(img);
  const out = newCanvas(w, h);
  const g = out.getContext('2d');
  g.filter = 'blur(0.6px)';
  g.drawImage(raw, 0, 0);
  g.filter = 'none';
  g.globalCompositeOperation = 'destination-over';
  g.fillStyle = color;
  g.fillRect(0, 0, w, h);
  return out;
}

/** Scale + center-crop an image so it fills w x h. */
export function coverCanvas(src, w, h) {
  const s = Math.max(w / src.width, h / src.height);
  const c = newCanvas(w, h);
  const g = c.getContext('2d');
  g.imageSmoothingQuality = 'high';
  const dw = src.width * s, dh = src.height * s;
  g.drawImage(src, (w - dw) / 2, (h - dh) / 2, dw, dh);
  return c;
}

export function blurredCover(src, w, h, radius = 25) {
  const cov = coverCanvas(src, w, h);
  const c = newCanvas(w, h);
  const g = c.getContext('2d');
  // draw a little larger so the blurred edges don't fade to transparent
  const pad = radius * 2;
  g.filter = `blur(${radius}px)`;
  g.drawImage(cov, -pad, -pad, w + pad * 2, h + pad * 2);
  return c;
}

// ------------------------------------------------------------------ filters
export function cssFilter(src, filter) {
  const c = newCanvas(src.width, src.height);
  const g = c.getContext('2d');
  g.filter = filter;
  g.drawImage(src, 0, 0);
  return c;
}

export const fGrayscale = (src) => cssFilter(src, 'grayscale(1)');
export const fInvert = (src) => cssFilter(src, 'invert(1)');
export const fBlur = (src, r = 4) => cssFilter(src, `blur(${r}px)`);
export const fAdjust = (src, b = 1, c = 1, s = 1, hue = 0) =>
  cssFilter(src, `brightness(${b}) contrast(${c}) saturate(${s}) hue-rotate(${hue}deg)`);

export function fSharpen(src, amount = 1.2) {
  const blurred = getData(cssFilter(src, 'blur(2px)')).data;
  const img = getData(src);
  const d = img.data;
  for (let p = 0; p < d.length; p += 4) {
    for (let k = 0; k < 3; k++) {
      const v = d[p + k], diff = v - blurred[p + k];
      if (Math.abs(diff) > 2) d[p + k] = v + diff * amount;
    }
  }
  return fromData(img);
}
