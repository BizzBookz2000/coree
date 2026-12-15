// CORE E EDITOR for Android - video strip: imported videos as clips on the timeline, drawn under the layers
// with transitions. Uses the phone's own video player (a hidden <video> per video).
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas } from './util.js';

export const TRANSITIONS = [['none', 'None'], ['fade', 'Fade (black)'], ['dissolve', 'Dissolve'], ['wipe', 'Wipe'], ['slide', 'Slide'], ['zoom', 'Zoom']];
export const TRANSITION_NAMES = Object.fromEntries(TRANSITIONS);
export const VIDEO_EXTS = ['mp4', 'mov', 'm4v', 'webm', 'mkv', '3gp', 'avi'];

const els = {};      // sid -> <video>
const thumbs = {};   // sid -> {step, list: [canvas]}
let onFrame = null;  // called when a seek finished and the picture can be redrawn
export function setRedraw(fn) { onFrame = fn; }

function element(doc, sid) {
  if (els[sid]) return els[sid];
  const src = doc.videoSources[sid];
  const v = document.createElement('video');
  v.muted = true;
  v.playsInline = true;
  v.preload = 'auto';
  v.crossOrigin = 'anonymous';
  v.src = URL.createObjectURL(src.blob);
  v._want = 0;
  v.addEventListener('seeked', () => { v._seeking = false; if (onFrame) onFrame(); });
  v.addEventListener('loadeddata', () => { if (onFrame) onFrame(); });
  els[sid] = v;
  return v;
}

function waitEvent(v, name, ms = 8000) {
  return new Promise((res) => {
    const t = setTimeout(done, ms);
    function done() { clearTimeout(t); v.removeEventListener(name, done); res(); }
    v.addEventListener(name, done);
  });
}

/** Size, length of a video file (Blob). */
export async function readInfo(blob) {
  const v = document.createElement('video');
  v.muted = true; v.preload = 'metadata'; v.playsInline = true;
  v.src = URL.createObjectURL(blob);
  await waitEvent(v, 'loadedmetadata', 15000);
  const info = { w: v.videoWidth, h: v.videoHeight, dur: isFinite(v.duration) ? v.duration : 0, fps: 30 };
  URL.revokeObjectURL(v.src);
  if (!info.w || !info.dur) throw new Error("This phone can't play that video");
  return info;
}

/** Little pictures along the clip for the strip. */
export async function makeThumbs(doc, sid, progress) {
  if (thumbs[sid]) return thumbs[sid];
  const src = doc.videoSources[sid];
  const v = element(doc, sid);
  if (v.readyState < 2) await waitEvent(v, 'loadeddata');
  const n = Math.max(2, Math.min(60, Math.ceil(src.dur / 0.5)));
  const step = src.dur / n;
  const th = 40, tw = Math.max(8, Math.round(th * src.w / Math.max(1, src.h)));
  const list = [];
  for (let i = 0; i < n; i++) {
    v.currentTime = Math.min(src.dur - 0.01, i * step + step / 2);
    await waitEvent(v, 'seeked', 4000);
    const c = newCanvas(tw, th);
    try { c.getContext('2d').drawImage(v, 0, 0, tw, th); } catch (e) { /* not ready */ }
    list.push(c);
    if (progress) progress((i + 1) / n);
  }
  thumbs[sid] = { step, list };
  return thumbs[sid];
}

export function thumbAt(sid, srcT) {
  const t = thumbs[sid];
  if (!t) return null;
  return t.list[Math.max(0, Math.min(t.list.length - 1, Math.floor(srcT / t.step)))];
}

export function hasThumbs(sid) { return !!thumbs[sid]; }

export function forget(sid) {
  for (const k of sid ? [sid] : Object.keys(els)) {
    const v = els[k];
    if (v) { v.pause(); URL.revokeObjectURL(v.src); v.removeAttribute('src'); v.load(); }
    delete els[k];
    delete thumbs[k];
  }
}

// ------------------------------------------------------------------ timing
export const clipLen = (c) => c.out - c.in;

export function activeClips(doc, t) {
  return doc.videoClips.filter((c) => !c.hide && doc.videoSources[c.src] && c.start <= t && t < c.start + clipLen(c))
    .sort((a, b) => a.start - b.start);  // later clip on top: overlapping = dissolve
}

/** Point every video at time t. playing=true lets them run on by themselves (only nudged when they drift). */
export function syncTo(doc, t, playing = false) {
  const live = new Set();
  for (const c of activeClips(doc, t)) {
    const v = element(doc, c.src);
    live.add(c.src);
    const want = c.in + (t - c.start);
    if (playing) {
      if (Math.abs(v.currentTime - want) > 0.3 || v.paused) { v.currentTime = want; }
      if (v.paused) v.play().catch(() => {});
    } else {
      if (!v.paused) v.pause();
      if (Math.abs(v.currentTime - want) > 0.02 && !(v._seeking && Math.abs(v._want - want) < 0.02)) {
        v._want = want; v._seeking = true; v.currentTime = want;
      }
    }
  }
  for (const [sid, v] of Object.entries(els)) if (!live.has(sid) && !v.paused) v.pause();
}

export function pauseAll() { for (const v of Object.values(els)) if (!v.paused) v.pause(); }

/** Seek every active video exactly to t and wait until the pictures are there (for exporting). */
export async function seekExact(doc, t) {
  const waits = [];
  for (const c of activeClips(doc, t)) {
    const v = element(doc, c.src);
    if (v.readyState < 2) waits.push(waitEvent(v, 'loadeddata'));
    const want = Math.min(c.in + (t - c.start), (doc.videoSources[c.src].dur || 1e9) - 0.001);
    if (Math.abs(v.currentTime - want) > 1e-3) { v.currentTime = want; waits.push(waitEvent(v, 'seeked', 5000)); }
  }
  await Promise.all(waits);
}

// ------------------------------------------------------------------ drawing
function targetRect(doc, c) {
  const src = doc.videoSources[c.src];
  const W = doc.width, H = doc.height, iw = Math.max(1, src.w), ih = Math.max(1, src.h);
  const s = (c.fit === 'fill' ? Math.max : Math.min)(W / iw, H / ih);
  const w = iw * s, h = ih * s;
  return [(W - w) / 2, (H - h) / 2, w, h];
}

function transition(c, ct) {
  const L = clipLen(c);
  let op = 1, dx = 0, sc = 1, wipe = null, black = 0;
  for (const [key, entering] of [['t_in', true], ['t_out', false]]) {
    const tr = c[key] || {};
    if (!tr.type || tr.type === 'none' || !(tr.dur > 0)) continue;
    let k = entering ? ct / tr.dur : (L - ct) / tr.dur;
    if (k >= 1) continue;
    k = Math.max(0, k);
    if (tr.type === 'dissolve') op *= k;
    else if (tr.type === 'fade') black = Math.max(black, 1 - k);
    else if (tr.type === 'slide') dx += (1 - k) * (entering ? 1 : -1);
    else if (tr.type === 'zoom') { sc *= 0.6 + 0.4 * k; op *= k; }
    else if (tr.type === 'wipe') wipe = entering ? [0, k] : [1 - k, 1];
  }
  return { op, dx, sc, wipe, black };
}

/** Draw the video strip at time t into g (already in document coordinates). */
export function render(g, doc, t) {
  for (const c of activeClips(doc, t)) {
    const v = els[c.src];
    if (!v || v.readyState < 2) { element(doc, c.src); continue; }
    const ct = t - c.start;
    let [x, y, w, h] = targetRect(doc, c);
    const tr = transition(c, ct);
    if (tr.op <= 0) continue;
    const W = doc.width, H = doc.height;
    g.save();
    g.beginPath();
    if (tr.wipe) g.rect(W * tr.wipe[0], 0, W * (tr.wipe[1] - tr.wipe[0]), H); else g.rect(0, 0, W, H);
    g.clip();
    if (tr.sc !== 1) { const cx = x + w / 2, cy = y + h / 2; w *= tr.sc; h *= tr.sc; x = cx - w / 2; y = cy - h / 2; }
    x += tr.dx * W;
    g.globalAlpha = tr.op;
    g.globalCompositeOperation = 'source-over';
    try { g.drawImage(v, x, y, w, h); } catch (e) { /* frame not ready */ }
    if (tr.black > 0) { g.globalAlpha = tr.black; g.fillStyle = '#000'; g.fillRect(x, y, w, h); }
    g.restore();
  }
}

/** The exported picture sequence when there are video clips: one picture every 1/fps of the timeline,
 *  made one at a time (so long videos never sit in memory all at once). */
export function timelineFrames(doc, fps, scale, seconds, background) {
  const n = Math.max(1, Math.round(seconds * fps));
  const w = Math.max(1, Math.round(doc.width * scale)), h = Math.max(1, Math.round(doc.height * scale));
  const target = newCanvas(w, h);
  return {
    streaming: true, length: n, width: w, height: h, seconds: n / fps, fps,
    async get(i) {
      const t = i / fps;
      await seekExact(doc, t);
      const fi = doc.animated ? doc.frameAtTime(t) : 0;
      if (doc.animated) doc.renderFrame(fi, scale, target, background, t); else doc.composite(null, scale, target, background, t);
      return target;
    },
  };
}
