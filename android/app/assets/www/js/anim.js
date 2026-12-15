// CORE E EDITOR - animation + movie export (WebCodecs encoders built into Android's web engine).
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { Muxer as Mp4Muxer, ArrayBufferTarget as Mp4Target } from '../vendor/mp4-muxer.js';
import { Muxer as WebmMuxer, ArrayBufferTarget as WebmTarget } from '../vendor/webm-muxer.js';
import { zipSync } from '../vendor/fflate.js';
import { gifFromFrames, loadUPNG } from './files.js';
import { newCanvas, getData, canvasToBlob, sleep } from './util.js';
import * as AU from './audio.js';

// key, label, extension, kind, keeps transparency
export const ANIM_FORMATS = [
  ['gif', 'Animated GIF', 'gif', 'image', true],
  ['apng', 'Animated PNG (APNG)', 'png', 'image', true],
  ['mp4', 'MP4 movie (H.264)', 'mp4', 'video', false],
  ['mov', 'MOV movie (H.264)', 'mov', 'video', false],
  ['m4v', 'M4V movie (H.264)', 'm4v', 'video', false],
  ['mkv', 'MKV movie (VP9)', 'mkv', 'video', false],
  ['webm', 'WEBM movie (VP9)', 'webm', 'video', false],
  ['seq_png', 'PNG frames (.zip)', 'zip', 'sequence', true],
  ['seq_jpg', 'JPG frames (.zip)', 'zip', 'sequence', false],
];
export const FORMAT = Object.fromEntries(ANIM_FORMATS.map((f) => [f[0], f]));
export const MIME = { gif: 'image/gif', apng: 'image/png', mp4: 'video/mp4', mov: 'video/quicktime', m4v: 'video/x-m4v', mkv: 'video/x-matroska', webm: 'video/webm', seq_png: 'application/zip', seq_jpg: 'application/zip' };

export class Cancelled extends Error {}

/** Every frame as a picture: [{canvas, delay}]. A still image becomes one 3-second frame. */
export function collectFrames(doc, scale = 1, background = null) {
  if (!doc.animated) return [{ canvas: doc.composite(null, scale, null, background), delay: 3 }];
  doc.capture();
  return doc.frames.map((f, i) => ({ canvas: doc.renderFrame(i, scale, null, background), delay: f.delay }));
}

function even(n) { return Math.max(2, Math.round(n / 2) * 2); }

function onBackground(frames, bg, w, h) {
  return frames.map(({ canvas, delay }) => {
    const c = newCanvas(w, h);
    const g = c.getContext('2d');
    g.fillStyle = bg;
    g.fillRect(0, 0, w, h);
    g.drawImage(canvas, 0, 0, w, h);
    return { canvas: c, delay };
  });
}

/** Which animation frame shows at each video tick (constant frame rate, like the desktop exporter). */
function timeline(frames, fps, repeat) {
  const delays = frames.map((f) => (f.delay > 0 ? f.delay : 1 / fps));
  const total = delays.reduce((a, b) => a + b, 0);
  const ticks = Math.max(1, Math.round(total * fps));
  const order = [];
  for (let r = 0; r < Math.max(1, repeat); r++) {
    let acc = 0, fi = 0;
    for (let k = 0; k < ticks; k++) {
      const t = (k + 0.5) / fps;
      while (fi < frames.length - 1 && t >= acc + delays[fi]) { acc += delays[fi]; fi++; }
      order.push(fi);
    }
  }
  return order;
}

async function pickCodec(list, w, h, fps, bitrate) {
  if (typeof VideoEncoder === 'undefined') return null;
  for (const codec of list) {
    const cfg = { codec, width: w, height: h, bitrate, framerate: fps };
    if (codec.startsWith('avc1')) cfg.avc = { format: 'avc' };
    try {
      const s = await VideoEncoder.isConfigSupported(cfg);
      if (s.supported) return s.config;
    } catch (e) { /* try the next one */ }
  }
  return null;
}

/** Repeat the frames until they last `seconds` (loop forever + sound); the last one is shortened to end exactly there. */
export function loopFramesTo(frames, seconds) {
  const pass = frames.reduce((a, f) => a + Math.max(0, f.delay), 0);
  if (!frames.length || pass <= 0) return frames;
  const out = [];
  let t = 0;
  for (;;) {
    for (const f of frames) {
      const d = Math.max(0, f.delay);
      if (d <= 0) continue;
      if (t + d >= seconds - 1e-6) { out.push({ ...f, delay: seconds - t }); return out; }
      out.push(f);
      t += d;
    }
  }
}

/** Length of one pass of the exported video in seconds (whole video frames). */
export function videoPassSeconds(frames, fps) {
  if (frames.streaming) return frames.seconds;
  const total = frames.reduce((a, f) => a + (f.delay > 0 ? f.delay : 1 / fps), 0);
  return Math.max(1, Math.round(total * fps)) / fps;
}

async function encodeVideo(frames, key, { fps, repeat, quality, background, doc, sound }, progress) {
  const streaming = !!frames.streaming;  // video strip: pictures are made one at a time
  const w0 = streaming ? frames.width : frames[0].canvas.width, h0 = streaming ? frames.height : frames[0].canvas.height;
  const w = even(w0), h = even(h0);
  const flat = streaming ? null : onBackground(frames, background || '#ffffff', w, h);
  if (streaming) repeat = 1;
  const bitrate = Math.round(w * h * fps * (0.03 + 0.17 * (quality / 100)));
  const h264 = ['mp4', 'mov', 'm4v'].includes(key);
  const big = w * h > 1920 * 1088;
  const codecs = h264
    ? (big ? ['avc1.640033', 'avc1.4d0033', 'avc1.420033'] : ['avc1.640028', 'avc1.4d0028', 'avc1.42001f', 'avc1.420028'])
    : ['vp09.00.10.08', 'vp8'];
  const config = await pickCodec(codecs, w, h, fps, bitrate);
  if (!config) {
    throw new Error(h264
      ? "This phone's video engine can't make H.264 video at this size. Try a smaller size, WEBM, or GIF."
      : "This phone's video engine can't make VP9 video. Try MP4 or GIF.");
  }
  // sound from the audio strip
  let snd = null, mixed = null;
  if (sound && doc && AU.hasAudio(doc)) {
    snd = await AU.pickAudioCodec(h264 ? 'mp4' : 'webm');
    if (snd) mixed = await AU.mix(doc, videoPassSeconds(frames, fps) * Math.max(1, repeat) + 0.05);
  }
  let muxer, target;
  if (h264) {
    target = new Mp4Target();
    muxer = new Mp4Muxer({
      target, video: { codec: 'avc', width: w, height: h, frameRate: fps }, fastStart: 'in-memory', firstTimestampBehavior: 'offset',
      ...(snd ? { audio: { codec: snd.name, numberOfChannels: 2, sampleRate: snd.config.sampleRate } } : {}),
    });
  } else {
    target = new WebmTarget();
    muxer = new WebmMuxer({
      target, type: key === 'mkv' ? 'matroska' : 'webm',
      video: { codec: config.codec.startsWith('vp8') ? 'V_VP8' : 'V_VP9', width: w, height: h, frameRate: fps },
      ...(snd ? { audio: { codec: 'A_OPUS', numberOfChannels: 2, sampleRate: snd.config.sampleRate } } : {}),
      firstTimestampBehavior: 'offset',
    });
  }
  if (snd) await AU.encodeAudio(mixed, snd, (chunk, meta) => muxer.addAudioChunk(chunk, meta));
  let failure = null;
  const enc = new VideoEncoder({
    output: (chunk, meta) => muxer.addVideoChunk(chunk, meta),
    error: (e) => { failure = e; },
  });
  enc.configure(config);
  const order = streaming ? { length: frames.length } : timeline(flat, fps, repeat);
  const dur = Math.round(1e6 / fps);
  const evenCanvas = streaming && (w !== w0 || h !== h0) ? newCanvas(w, h) : null;
  for (let k = 0; k < order.length; k++) {
    if (failure) throw failure;
    let pic;
    if (streaming) {
      pic = await frames.get(k);
      if (evenCanvas) { const g = evenCanvas.getContext('2d'); g.drawImage(pic, 0, 0); pic = evenCanvas; }
    } else pic = flat[order[k]].canvas;
    const vf = new VideoFrame(pic, { timestamp: k * dur, duration: dur });
    enc.encode(vf, { keyFrame: k % (fps * 2) === 0 });
    vf.close();
    while (enc.encodeQueueSize > 8) await sleep(4);
    if (progress && progress(k + 1, order.length) === false) { enc.close(); throw new Cancelled('Cancelled'); }
  }
  await enc.flush();
  enc.close();
  if (failure) throw failure;
  muxer.finalize();
  let bytes = new Uint8Array(target.buffer);
  if (key === 'mov') bytes = quickTimeBrand(bytes);
  const blob = new Blob([bytes], { type: MIME[key] });
  blob.soundCodec = snd ? snd.name : (sound && doc && AU.hasAudio(doc) ? 'none' : null);
  return blob;
}

/** Mark the MP4 container as a QuickTime movie (.mov). */
function quickTimeBrand(bytes) {
  const out = bytes.slice();
  if (String.fromCharCode(...out.slice(4, 8)) !== 'ftyp') return out;
  const size = new DataView(out.buffer).getUint32(0);
  const qt = [0x71, 0x74, 0x20, 0x20];
  out.set(qt, 8);                       // major brand
  out.set([0, 0, 2, 0], 12);            // minor version
  for (let o = 16; o + 4 <= size; o += 4) out.set(qt, o);  // compatible brands
  return out;
}

function crc32(bytes) {
  let c, crc = 0xffffffff;
  for (let n = 0; n < bytes.length; n++) {
    c = (crc ^ bytes[n]) & 0xff;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    crc = (crc >>> 8) ^ c;
  }
  return (crc ^ 0xffffffff) >>> 0;
}

async function encodeApng(frames, loop) {
  const UPNG = await loadUPNG();
  const w = frames[0].canvas.width, h = frames[0].canvas.height;
  const bufs = frames.map((f) => getData(f.canvas).data.buffer.slice(0));
  const dels = frames.map((f) => Math.max(10, Math.round((f.delay || 0.1) * 1000)));
  const out = new Uint8Array(UPNG.encode(bufs, w, h, 0, dels));
  // set how many times it plays (acTL num_plays), then fix the chunk checksum
  for (let o = 8; o + 12 <= out.length;) {
    const v = new DataView(out.buffer);
    const len = v.getUint32(o);
    const type = String.fromCharCode(...out.slice(o + 4, o + 8));
    if (type === 'acTL') {
      v.setUint32(o + 12, loop);
      v.setUint32(o + 8 + len, crc32(out.slice(o + 4, o + 8 + len)));
      break;
    }
    o += 12 + len;
  }
  return new Blob([out], { type: 'image/png' });
}

async function encodeSequence(frames, jpg, background) {
  const files = {};
  const digits = Math.max(4, String(frames.length).length);
  for (let i = 0; i < frames.length; i++) {
    let c = frames[i].canvas;
    if (jpg) c = onBackground([frames[i]], background || '#ffffff', c.width, c.height)[0].canvas;
    const b = await canvasToBlob(c, jpg ? 'image/jpeg' : 'image/png', 0.92);
    files[`frame_${String(i + 1).padStart(digits, '0')}.${jpg ? 'jpg' : 'png'}`] = [new Uint8Array(await b.arrayBuffer()), { level: 0 }];
  }
  const lines = frames.map((f, i) => `frame ${i + 1}: ${f.delay}s`).join('\n');
  files['timing.txt'] = new TextEncoder().encode('Frame delays (seconds)\n' + lines + '\n');
  return new Blob([zipSync(files)], { type: 'application/zip' });
}

/**
 * frames: [{canvas, delay}]. opts: {fps, repeat, loop, quality(10..100), background}.
 * progress(done, total) -> return false to cancel.
 */
export async function exportAnimation(frames, key, opts, progress) {
  const o = { fps: 30, repeat: 1, loop: 0, quality: 85, background: '#ffffff', ...opts };
  if (frames.streaming && !['mp4', 'mov', 'm4v', 'webm', 'mkv'].includes(key)) {
    // pictures / GIF: make every picture now (the export sheet keeps these short)
    const list = [];
    for (let i = 0; i < frames.length; i++) {
      const c = await frames.get(i);
      const copy = newCanvas(c.width, c.height);
      copy.getContext('2d').drawImage(c, 0, 0);
      list.push({ canvas: copy, delay: 1 / frames.fps });
      if (progress && progress(i + 1, frames.length * 2) === false) throw new Cancelled('Cancelled');
    }
    frames = list;
  }
  if (key === 'gif') return gifFromFrames(frames, o.loop);
  if (key === 'apng') return encodeApng(frames, o.loop);
  if (key === 'seq_png' || key === 'seq_jpg') return encodeSequence(frames, key === 'seq_jpg', o.background);
  return encodeVideo(frames, key, o, progress);
}

export async function videoSupport() {
  const r = { h264: false, vp9: false, aac: !!(await AU.pickAudioCodec('mp4').catch(() => null)), opus: !!(await AU.pickAudioCodec('webm').catch(() => null)) };
  if (typeof VideoEncoder === 'undefined') return r;
  r.h264 = !!(await pickCodec(['avc1.640028', 'avc1.42001f'], 640, 480, 30, 2e6));
  r.vp9 = !!(await pickCodec(['vp09.00.10.08', 'vp8'], 640, 480, 30, 2e6));
  return r;
}
