// CORE E EDITOR - saving, opening, projects (.pie), autosave, and handing files to Android.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { zipSync, unzipSync, strToU8, strFromU8 } from '../vendor/fflate.js';
import { GIFEncoder, quantize, applyPalette } from '../vendor/gifenc.js';
import { Doc, Layer } from './doc.js';
import { newCanvas, getData, canvasToBlob, blobToCanvas, u8ToBase64, fitLimits, scaleCanvas, sleep } from './util.js';

export const APP_NAME = 'CORE E EDITOR';
export const PROJECT_EXT = 'pie';

// ext -> [label, mime, keeps transparency, gallery-friendly]
export const IMAGE_FORMATS = {
  png: ['PNG', 'image/png', true, true],
  jpg: ['JPEG', 'image/jpeg', false, true],
  webp: ['WEBP', 'image/webp', true, true],
  gif: ['GIF', 'image/gif', true, true],
  tif: ['TIFF', 'image/tiff', true, false],
  bmp: ['BMP', 'image/bmp', false, true],
  ico: ['ICO (icon)', 'image/x-icon', true, false],
  pdf: ['PDF', 'application/pdf', false, false],
};

export const isAndroid = () => !!(window.AndroidBridge && window.AndroidBridge.isAndroid && window.AndroidBridge.isAndroid());

// ------------------------------------------------------------------ classic-script libraries
const loaded = {};
function loadScript(src) {
  if (!loaded[src]) {
    loaded[src] = new Promise((res, rej) => {
      const s = document.createElement('script');
      s.src = src;
      s.onload = res;
      s.onerror = () => { delete loaded[src]; rej(new Error('Could not load ' + src)); };
      document.head.appendChild(s);
    });
  }
  return loaded[src];
}
export async function loadUPNG() { await loadScript('vendor/pako.min.js'); await loadScript('vendor/UPNG.js'); return window.UPNG; }
async function loadUTIF() { await loadScript('vendor/pako.min.js'); await loadScript('vendor/UTIF.js'); return window.UTIF; }

// ------------------------------------------------------------------ encoders
function flatten(src, bg = '#ffffff') {
  const c = newCanvas(src.width, src.height);
  const g = c.getContext('2d');
  g.fillStyle = bg;
  g.fillRect(0, 0, c.width, c.height);
  g.drawImage(src, 0, 0);
  return c;
}

export function gifFromFrames(frames, loop = 0) {
  // frames: [{canvas, delay(seconds)}], loop: 0 = forever, N = play N times
  const enc = GIFEncoder();
  frames.forEach(({ canvas, delay }, i) => {
    // Colors are chosen from the full 16-bit color range (rgb565); see-through pixels get their own
    // palette slot. (The old rgba4444 mode crushed colors to 16 shades per channel - duller GIFs.)
    const { data, width, height } = getData(canvas);
    const clear = [];
    for (let p = 3, i = 0; p < data.length; p += 4, i++) if (data[p] < 128) clear.push(i);
    const palette = quantize(data, clear.length ? 255 : 256, { format: 'rgb565' });
    const index = applyPalette(data, palette, 'rgb565');
    const opts = { palette, delay: Math.round((delay ?? 0.1) * 1000), dispose: 2 };
    if (clear.length) {
      const ti = palette.length;
      palette.push([0, 0, 0]);
      for (const i of clear) index[i] = ti;
      opts.transparent = true;
      opts.transparentIndex = ti;
    }
    if (i === 0) opts.repeat = loop === 0 ? 0 : loop === 1 ? -1 : loop - 1;
    enc.writeFrame(index, width, height, opts);
  });
  enc.finish();
  return new Blob([enc.bytes()], { type: 'image/gif' });
}

function bmpBlob(src) {
  const c = flatten(src);
  const { data, width: w, height: h } = getData(c);
  const row = Math.ceil((w * 3) / 4) * 4;
  const size = 54 + row * h;
  const b = new DataView(new ArrayBuffer(size));
  b.setUint16(0, 0x4d42, true); b.setUint32(2, size, true); b.setUint32(10, 54, true);
  b.setUint32(14, 40, true); b.setInt32(18, w, true); b.setInt32(22, h, true);
  b.setUint16(26, 1, true); b.setUint16(28, 24, true); b.setUint32(34, row * h, true);
  b.setInt32(38, 3780, true); b.setInt32(42, 3780, true);
  for (let y = 0; y < h; y++) {
    let o = 54 + (h - 1 - y) * row;
    for (let x = 0; x < w; x++) {
      const p = (y * w + x) * 4;
      b.setUint8(o++, data[p + 2]); b.setUint8(o++, data[p + 1]); b.setUint8(o++, data[p]);
    }
  }
  return new Blob([b.buffer], { type: 'image/bmp' });
}

async function icoBlob(src) {
  const side = Math.max(src.width, src.height);
  const sq = newCanvas(side, side);
  sq.getContext('2d').drawImage(src, (side - src.width) / 2, (side - src.height) / 2);
  const sizes = [16, 24, 32, 48, 64, 128, 256].filter((s) => s <= Math.max(16, side));
  const pngs = [];
  for (const s of sizes) pngs.push(new Uint8Array(await (await canvasToBlob(scaleCanvas(sq, s, s))).arrayBuffer()));
  const head = 6 + 16 * sizes.length;
  const total = head + pngs.reduce((a, p) => a + p.length, 0);
  const out = new Uint8Array(total);
  const v = new DataView(out.buffer);
  v.setUint16(2, 1, true); v.setUint16(4, sizes.length, true);
  let off = head;
  sizes.forEach((s, i) => {
    const e = 6 + i * 16;
    out[e] = s >= 256 ? 0 : s; out[e + 1] = s >= 256 ? 0 : s;
    v.setUint16(e + 4, 1, true); v.setUint16(e + 6, 32, true);
    v.setUint32(e + 8, pngs[i].length, true); v.setUint32(e + 12, off, true);
    out.set(pngs[i], off);
    off += pngs[i].length;
  });
  return new Blob([out], { type: 'image/x-icon' });
}

async function pdfBlob(src, quality = 0.92) {
  // one page, the size of the image at 96 dpi, with the picture as a JPEG
  const jpg = new Uint8Array(await (await canvasToBlob(flatten(src), 'image/jpeg', quality)).arrayBuffer());
  const w = src.width, h = src.height;
  const pw = (w * 72 / 96).toFixed(2), ph = (h * 72 / 96).toFixed(2);
  const enc = new TextEncoder();
  const parts = [];
  const offsets = [];
  let len = 0;
  const push = (x) => { const u = typeof x === 'string' ? enc.encode(x) : x; parts.push(u); len += u.length; };
  const obj = (n, body) => { offsets[n] = len; push(`${n} 0 obj\n`); body(); push('\nendobj\n'); };
  push('%PDF-1.4\n%\xE2\xE3\xCF\xD3\n');
  obj(1, () => push('<< /Type /Catalog /Pages 2 0 R >>'));
  obj(2, () => push('<< /Type /Pages /Kids [3 0 R] /Count 1 >>'));
  obj(3, () => push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${pw} ${ph}] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>`));
  obj(4, () => {
    push(`<< /Type /XObject /Subtype /Image /Width ${w} /Height ${h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${jpg.length} >>\nstream\n`);
    push(jpg);
    push('\nendstream');
  });
  const content = `q ${pw} 0 0 ${ph} 0 0 cm /Im0 Do Q`;
  obj(5, () => push(`<< /Length ${content.length} >>\nstream\n${content}\nendstream`));
  const xref = len;
  push(`xref\n0 6\n0000000000 65535 f \n${[1, 2, 3, 4, 5].map((n) => String(offsets[n]).padStart(10, '0') + ' 00000 n \n').join('')}`);
  push(`trailer\n<< /Size 6 /Root 1 0 R /Info << /Producer (CORE E EDITOR) >> >>\nstartxref\n${xref}\n%%EOF\n`);
  return new Blob(parts, { type: 'application/pdf' });
}

async function tiffBlob(src) {
  const UTIF = await loadUTIF();
  const { data, width, height } = getData(src);
  return new Blob([UTIF.encodeImage(data, width, height)], { type: 'image/tiff' });
}

/** Encode a still picture. quality 0..1 for JPG/WEBP. */
export async function encodeImage(canvas, ext, quality = 0.92) {
  switch (ext) {
    case 'png': return canvasToBlob(canvas, 'image/png');
    case 'jpg': case 'jpeg': return canvasToBlob(flatten(canvas), 'image/jpeg', quality);
    case 'webp': return canvasToBlob(canvas, 'image/webp', quality);
    case 'gif': return gifFromFrames([{ canvas, delay: 0 }], 0);
    case 'bmp': return bmpBlob(canvas);
    case 'ico': return icoBlob(canvas);
    case 'pdf': return pdfBlob(canvas, quality);
    case 'tif': case 'tiff': return tiffBlob(canvas);
    default: throw new Error('Unsupported file type: ' + ext);
  }
}

// ------------------------------------------------------------------ projects (.pie)
/** opts.videoRefs: leave the video files out and just name them (autosave keeps them separately). */
export async function writeProject(doc, opts = {}) {
  doc.capture();
  const files = {};
  const meta = {
    app: APP_NAME, version: 2, width: doc.width, height: doc.height, active: doc.active, layers: [],
    saved_by: 'CORE E EDITOR for Android',
  };
  for (let i = 0; i < doc.layers.length; i++) {
    const l = doc.layers[i];
    const name = `layer_${String(i).padStart(3, '0')}.png`;
    files[name] = [new Uint8Array(await (await canvasToBlob(l.canvas)).arrayBuffer()), { level: 0 }];
    meta.layers.push({
      file: name, name: l.name, x: l.x, y: l.y, visible: l.visible, opacity: l.opacity, blend: l.blend,
      locked: l.locked, text: l.text, uid: l.uid,
    });
  }
  if (doc.animated) meta.animation = { frames: doc.frames, current: doc.currentFrame, loop: doc.loop };
  if (doc.audioClips.length) {
    const sources = [];
    for (const [sid, src] of Object.entries(doc.usedAudioSources())) {
      const file = `audio/${sid}${src.ext || '.bin'}`;
      files[file] = [src.data, { level: 0 }];
      sources.push({ id: sid, name: src.name, file, ext: src.ext });
    }
    meta.audio = { sources, clips: doc.audioClips };
  }
  if (doc.videoClips.length) {
    const sources = [];
    for (const [sid, src] of Object.entries(doc.usedVideoSources())) {
      const file = `video/${sid}${src.ext || '.mp4'}`;
      const entry = { id: sid, name: src.name, ext: src.ext, w: src.w, h: src.h, fps: src.fps, dur: src.dur };
      if (opts.videoRefs) entry.ref = sid;
      else { files[file] = [new Uint8Array(await src.blob.arrayBuffer()), { level: 0 }]; entry.file = file; }
      sources.push(entry);
    }
    meta.video = { sources, clips: doc.videoClips };
  }
  const prev = doc.composite(null, Math.min(1, 512 / Math.max(doc.width, doc.height)));
  files['preview.png'] = [new Uint8Array(await (await canvasToBlob(prev)).arrayBuffer()), { level: 0 }];
  files['project.json'] = strToU8(JSON.stringify(meta, null, 1));
  return zipSync(files, { level: 6 });
}

/** opts.getVideo(sid) -> Blob: where autosaved videos are kept. */
export async function readProject(bytes, opts = {}) {
  const z = unzipSync(bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes));
  if (!z['project.json']) throw new Error('This is not a CORE E EDITOR project');
  const meta = JSON.parse(strFromU8(z['project.json']));
  const doc = new Doc(meta.width, meta.height, null);
  doc.layers = [];
  for (const m of meta.layers) {
    const canvas = await blobToCanvas(new Blob([z[m.file]], { type: 'image/png' }));
    const l = new Layer(m.name, canvas, m.x, m.y);
    l.visible = m.visible !== false;
    l.opacity = m.opacity ?? 1;
    l.blend = m.blend || 'Normal';
    l.locked = !!m.locked;
    l.text = m.text || null;
    if (m.uid) l.uid = m.uid;
    doc.layers.push(l);
  }
  if (!doc.layers.length) doc.layers.push(new Layer('Layer 1', newCanvas(doc.width, doc.height)));
  doc.active = Math.max(0, Math.min(meta.active ?? doc.layers.length - 1, doc.layers.length - 1));
  doc._counter = doc.layers.length + 1;
  const a = meta.animation;
  if (a && a.frames && a.frames.length) {
    doc.frames = a.frames;
    doc.loop = +a.loop || 0;
    doc.currentFrame = Math.max(0, Math.min(+a.current || 0, doc.frames.length - 1));
    doc.applyFrame(doc.currentFrame);
  }
  const au = meta.audio;
  if (au) {
    for (const src of au.sources || []) {
      if (z[src.file]) doc.audioSources[src.id] = { name: src.name || 'sound', ext: src.ext || ('.' + src.file.split('.').pop()), data: z[src.file] };
    }
    for (const c of au.clips || []) {
      if (!doc.audioSources[c.src]) continue;
      doc.audioClips.push({ id: c.id || Math.random().toString(16).slice(2, 12), src: c.src, start: +c.start || 0, in: +c.in || 0,
        out: +c.out || 0, gain: c.gain ?? 1, fade_in: +c.fade_in || 0, fade_out: +c.fade_out || 0, mute: !!c.mute,
        loop: !!c.loop, loop_from: c.loop_from == null ? null : +c.loop_from, len: c.len ? +c.len : null, link: c.link || null });
    }
  }
  const vi = meta.video;
  if (vi) {
    const mime = (ext) => ({ '.mov': 'video/quicktime', '.webm': 'video/webm', '.mkv': 'video/x-matroska', '.3gp': 'video/3gpp' }[ext] || 'video/mp4');
    for (const src of vi.sources || []) {
      let blob = null;
      if (src.file && z[src.file]) blob = new Blob([z[src.file]], { type: mime(src.ext) });
      else if (src.ref && opts.getVideo) blob = await opts.getVideo(src.ref);
      if (blob) doc.videoSources[src.id] = { name: src.name || 'video', ext: src.ext || '.mp4', blob, w: +src.w || 640, h: +src.h || 360, fps: +src.fps || 30, dur: +src.dur || 0 };
    }
    const tr = (v) => ({ type: (v && v.type) || 'none', dur: +(v && v.dur) || 0 });
    for (const c of vi.clips || []) {
      if (!doc.videoSources[c.src]) continue;
      doc.videoClips.push({ id: c.id || Math.random().toString(16).slice(2, 12), src: c.src, start: +c.start || 0, in: +c.in || 0,
        out: +c.out || 0, fit: c.fit || 'fit', t_in: tr(c.t_in), t_out: tr(c.t_out), hide: !!c.hide, link: c.link || null });
    }
  }
  doc.dirty = false;
  return doc;
}

// ------------------------------------------------------------------ opening pictures
/** Decode a picture file; scales very large photos down so the phone doesn't run out of memory. */
export async function readImage(blob) {
  let c;
  try {
    c = await blobToCanvas(blob);
  } catch (e) {
    if (/tiff?$/i.test(blob.type) || (await sniff(blob)) === 'tif') c = await readTiff(blob);
    else throw new Error("Can't read this picture");
  }
  const s = fitLimits(c.width, c.height);
  return { canvas: s < 1 ? scaleCanvas(c, Math.round(c.width * s), Math.round(c.height * s)) : c, scaled: s < 1 };
}

async function readTiff(blob) {
  const UTIF = await loadUTIF();
  const buf = await blob.arrayBuffer();
  const ifds = UTIF.decode(buf);
  UTIF.decodeImage(buf, ifds[0]);
  const rgba = UTIF.toRGBA8(ifds[0]);
  const img = new ImageData(new Uint8ClampedArray(rgba.buffer, 0, ifds[0].width * ifds[0].height * 4), ifds[0].width, ifds[0].height);
  const c = newCanvas(img.width, img.height);
  c.getContext('2d').putImageData(img, 0, 0);
  return c;
}

export async function sniff(blob) {
  const b = new Uint8Array(await blob.slice(0, 16).arrayBuffer());
  const s = String.fromCharCode(...b);
  if (b[0] === 0x50 && b[1] === 0x4b) return 'zip';
  if (s.startsWith('GIF8')) return 'gif';
  if (b[0] === 0x89 && s.slice(1, 4) === 'PNG') return 'png';
  if (s.startsWith('RIFF') && s.slice(8, 12) === 'WEBP') return 'webp';
  if ((s.startsWith('II*') || s.startsWith('MM\0*'))) return 'tif';
  if (b[0] === 0xff && b[1] === 0xd8) return 'jpg';
  if (s.slice(4, 8) === 'ftyp') return 'mp4';
  if (b[0] === 0x1a && b[1] === 0x45 && b[2] === 0xdf && b[3] === 0xa3) return 'webm';
  if (s.startsWith('RIFF') && s.slice(8, 11) === 'AVI') return 'avi';
  return '';
}

/** Frames of an animated GIF / WEBP / APNG: [{canvas, delay}] or null for a still picture. */
export async function readAnimatedImage(blob, kind) {
  if (typeof ImageDecoder === 'undefined') return null;
  const type = { gif: 'image/gif', webp: 'image/webp', png: 'image/apng' }[kind];
  if (!type) return null;
  try {
    if (!(await ImageDecoder.isTypeSupported(type))) return null;
    const dec = new ImageDecoder({ data: await blob.arrayBuffer(), type });
    await dec.tracks.ready;
    const track = dec.tracks.selectedTrack;
    if (!track || !track.animated || track.frameCount < 2) { dec.close(); return null; }
    const frames = [];
    let s = 1;
    for (let i = 0; i < Math.min(track.frameCount, 500); i++) {
      const { image } = await dec.decode({ frameIndex: i });
      if (i === 0) s = fitLimits(image.displayWidth, image.displayHeight);
      const c = newCanvas(image.displayWidth * s, image.displayHeight * s);
      c.getContext('2d').drawImage(image, 0, 0, c.width, c.height);
      frames.push({ canvas: c, delay: Math.round(((image.duration ?? 100000) / 1e6) * 1000) / 1000 });
      image.close();
    }
    const loops = track.repetitionCount;
    dec.close();
    return { frames, loop: loops === Infinity ? 0 : Math.max(1, (loops || 0) + 1) };
  } catch (e) {
    console.warn('animated decode failed', e);
    return null;
  }
}

/** Duration, size and frame rate of a video. */
export function probeVideo(url) {
  return new Promise((resolve, reject) => {
    const v = document.createElement('video');
    v.muted = true;
    v.preload = 'auto';
    v.playsInline = true;
    v.src = url;
    v.onloadedmetadata = () => resolve({ video: v, w: v.videoWidth, h: v.videoHeight, secs: v.duration || 0 });
    v.onerror = () => reject(new Error("This phone can't read that video"));
  });
}

/** Grab frames from a video: [{canvas, delay}] */
export async function readVideoFrames(video, { fps = 10, maxFrames = 150, maxWidth = 960, start = 0 }, progress) {
  const s = Math.min(1, maxWidth / video.videoWidth);
  const w = Math.max(2, Math.round(video.videoWidth * s)), h = Math.max(2, Math.round(video.videoHeight * s));
  const frames = [];
  const step = 1 / fps;
  const seek = (t) => new Promise((res) => {
    const done = () => { video.removeEventListener('seeked', done); res(); };
    video.addEventListener('seeked', done);
    video.currentTime = t;
  });
  for (let t = start; t < video.duration - 0.0001 && frames.length < maxFrames; t += step) {
    await seek(t);
    const c = newCanvas(w, h);
    c.getContext('2d').drawImage(video, 0, 0, w, h);
    frames.push({ canvas: c, delay: Math.round(step * 1000) / 1000 });
    if (progress && progress(frames.length, Math.min(maxFrames, Math.ceil((video.duration - start) * fps))) === false) break;
  }
  return frames;
}

// ------------------------------------------------------------------ autosave + stored fonts (IndexedDB)
function idb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open('core-e-editor', 2);
    r.onupgradeneeded = () => {
      const names = r.result.objectStoreNames;
      if (!names.contains('kv')) r.result.createObjectStore('kv');
      if (!names.contains('fonts')) r.result.createObjectStore('fonts');
      if (!names.contains('projects')) r.result.createObjectStore('projects');
    };
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}

async function tx(store, mode, fn) {
  const db = await idb();
  return new Promise((res, rej) => {
    const t = db.transaction(store, mode);
    const req = fn(t.objectStore(store));
    t.oncomplete = () => res(req && req.result);
    t.onerror = () => rej(t.error);
  });
}

export const kvSet = (k, v) => tx('kv', 'readwrite', (s) => s.put(v, k)).catch(() => {});
export const kvGet = (k) => tx('kv', 'readonly', (s) => s.get(k)).catch(() => null);
export const kvDel = (k) => tx('kv', 'readwrite', (s) => s.delete(k)).catch(() => {});
export const fontsAll = () => tx('fonts', 'readonly', (s) => s.getAll()).catch(() => []);
export const fontPut = (name, bytes) => tx('fonts', 'readwrite', (s) => s.put({ name, bytes }, name)).catch(() => {});

// ------------------------------------------------------------------ project library: an editable copy of every export
/** Keep an editable project in the app, named after the file that was exported. Same name replaces. */
export async function libPut(name, bytes, preview) {
  const id = name.toLowerCase();
  return tx('projects', 'readwrite', (s) => s.put({ id, name, bytes, preview, time: Date.now() }, id));
}
export async function libList() {
  const all = (await tx('projects', 'readonly', (s) => s.getAll()).catch(() => [])) || [];
  return all.sort((a, b) => b.time - a.time);
}
export const libGet = (id) => tx('projects', 'readonly', (s) => s.get(id)).catch(() => null);
export const libDel = (id) => tx('projects', 'readwrite', (s) => s.delete(id)).catch(() => {});

// ------------------------------------------------------------------ delivering files (Gallery / Files / Share)
const pending = {};
export function onSaveResult(id, ok, msg) {
  const p = pending[id];
  if (p) { delete pending[id]; p({ ok, msg }); }
}

/**
 * Hand a finished file to Android. dest: 'gallery' | 'files' | 'share'.
 * In a normal browser it downloads (or uses the share sheet).
 */
export async function deliver(blob, name, dest = 'files', onProgress) {
  const mime = blob.type || 'application/octet-stream';
  if (isAndroid()) {
    const B = window.AndroidBridge;
    const id = B.saveBegin(name, mime, dest);
    if (!id) return { ok: false, msg: 'Could not start saving' };
    const CH = 384 * 1024;  // multiple of 3 so each chunk is clean base64
    for (let off = 0; off < blob.size; off += CH) {
      const u8 = new Uint8Array(await blob.slice(off, off + CH).arrayBuffer());
      if (!B.saveChunk(id, u8ToBase64(u8))) return { ok: false, msg: 'Saving failed (phone storage full?)' };
      if (onProgress) onProgress(Math.min(1, (off + CH) / blob.size));
      if ((off / CH) % 8 === 7) await sleep(0);
    }
    const result = new Promise((res) => { pending[id] = res; });
    B.saveEnd(id);
    return result;
  }
  if (dest === 'share' && navigator.canShare) {
    const file = new File([blob], name, { type: mime });
    if (navigator.canShare({ files: [file] })) {
      try { await navigator.share({ files: [file], title: name }); return { ok: true, msg: '' }; } catch (e) { return { ok: false, msg: 'Share cancelled' }; }
    }
  }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  return { ok: true, msg: 'Downloaded ' + name };
}
