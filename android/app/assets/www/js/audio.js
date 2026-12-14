// CORE E EDITOR for Android - audio strip: decode, waveforms, mix (volume + fades), preview playback, encode.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
export const RATE = 44100;
export const PEAK_RATE = 200;
export const AUDIO_EXTS = ['mp3', 'wav', 'm4a', 'aac', 'ogg', 'oga', 'opus', 'flac', 'webm', 'mp4', 'mov', '3gp', 'amr'];

const buffers = {};   // sid -> AudioBuffer
const peaksCache = {};
let ctx = null;

export function audioContext() {
  if (!ctx) ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: RATE });
  return ctx;
}

/** Sound file bytes -> AudioBuffer (cached per source). */
export async function decodeSource(doc, sid) {
  if (buffers[sid]) return buffers[sid];
  const src = doc.audioSources[sid];
  if (!src) throw new Error('Missing sound');
  const copy = src.data.slice().buffer;  // decodeAudioData detaches its input
  const buf = await audioContext().decodeAudioData(copy);
  buffers[sid] = buf;
  return buf;
}

export async function decodeBytes(bytes) {
  return audioContext().decodeAudioData(bytes.slice().buffer);
}

export function bufferFor(sid) { return buffers[sid] || null; }

export async function decodeAll(doc) {
  for (const sid of Object.keys(doc.usedAudioSources())) {
    try { await decodeSource(doc, sid); } catch (e) { console.warn('audio decode failed', e); }
  }
}

export function peaksFor(sid) {
  if (peaksCache[sid]) return peaksCache[sid];
  const b = buffers[sid];
  if (!b) return null;
  const step = Math.max(1, Math.round(b.sampleRate / PEAK_RATE));
  const n = Math.floor(b.length / step);
  const out = new Float32Array(Math.max(1, n));
  const chans = [];
  for (let c = 0; c < b.numberOfChannels; c++) chans.push(b.getChannelData(c));
  for (let i = 0; i < n; i++) {
    let m = 0;
    for (const ch of chans) for (let k = i * step, e = k + step; k < e; k++) { const v = ch[k] < 0 ? -ch[k] : ch[k]; if (v > m) m = v; }
    out[i] = m;
  }
  let mx = 0;
  for (const v of out) if (v > mx) mx = v;
  out.max = mx;
  peaksCache[sid] = out;
  return out;
}

export function hasAudio(doc) {
  return doc.audioClips.some((c) => !c.mute && doc.audioSources[c.src]);
}

/** Mix every clip into one stereo AudioBuffer `seconds` long. The sound runs straight through while the frames loop;
 *  clips past the end are cut and clips that loop until the end fill up to it. */
export async function mix(doc, seconds) {
  await decodeAll(doc);
  const len = Math.max(1, Math.round(seconds * RATE));
  const off = new OfflineAudioContext(2, len, RATE);
  for (const c of doc.audioClips) {
    const b = buffers[c.src];
    if (c.mute || !b || c.start >= seconds) continue;
    const full = doc.clipLength(c, seconds);
    const dur = Math.min(full, seconds - c.start);
    if (dur <= 0) continue;
    const s = off.createBufferSource();
    s.buffer = b;
    if (c.loop) {  // plays in -> out once, then repeats loop point -> out
      s.loop = true;
      s.loopStart = c.loop_from == null ? c.in : Math.min(c.loop_from, c.out - 0.02);
      s.loopEnd = c.out;
    }
    const g = off.createGain();
    const t0 = c.start, t1 = t0 + dur;
    const vol = Math.max(0, c.gain ?? 1);
    const at = (t) => {
      let e = vol;
      if (c.fade_in > 0 && t < c.fade_in) e *= t / c.fade_in;
      if (c.fade_out > 0 && t > full - c.fade_out) e *= Math.max(0, (full - t) / c.fade_out);
      return e;
    };
    g.gain.setValueAtTime(at(0), t0);
    if (c.fade_in > 0) g.gain.linearRampToValueAtTime(at(Math.min(c.fade_in, dur)), t0 + Math.min(c.fade_in, dur));
    if (c.fade_out > 0 && full - c.fade_out < dur) {
      g.gain.setValueAtTime(at(full - c.fade_out), t0 + Math.max(0, full - c.fade_out));
      g.gain.linearRampToValueAtTime(at(dur), t1);
    }
    s.connect(g).connect(off.destination);
    if (c.loop) s.start(t0, c.in, dur); else s.start(t0, c.in, Math.min(dur, c.out - c.in));
  }
  return off.startRendering();
}

// ------------------------------------------------------------------ preview playback
let mixKey = null, mixBuf = null, node = null, startedAt = 0, startedFrom = 0;

export async function preparePreview(doc) {
  if (!hasAudio(doc)) { mixBuf = null; return false; }
  const key = `${doc.audioVersion}|${doc.timelineEnd().toFixed(4)}|${doc.loop}|${Object.keys(doc.audioSources).join(',')}`;
  if (key !== mixKey) {
    mixBuf = await mix(doc, doc.timelineEnd() + 0.25);
    mixKey = key;
  }
  return true;
}

export function startPreview(t) {
  stopPreview();
  if (!mixBuf) return;
  const ac = audioContext();
  if (ac.state === 'suspended') ac.resume();
  node = ac.createBufferSource();
  node.buffer = mixBuf;
  node.connect(ac.destination);
  startedAt = ac.currentTime;
  startedFrom = t;
  node.start(0, Math.max(0, Math.min(t, mixBuf.duration)));
}

/** Where the sound is (seconds), or null when not playing. */
export function previewTime() {
  if (!node) return null;
  return startedFrom + (audioContext().currentTime - startedAt);
}

export function stopPreview() {
  if (node) { try { node.stop(); } catch (e) { /* already stopped */ } node.disconnect(); node = null; }
}

export function forget(sid) {
  if (sid) { delete buffers[sid]; delete peaksCache[sid]; } else { for (const k in buffers) delete buffers[k]; for (const k in peaksCache) delete peaksCache[k]; }
  mixKey = null;
}

// ------------------------------------------------------------------ WAV (for sound taken from a video)
export function wavBytes(buffer, from = 0, seconds = null) {
  const sr = buffer.sampleRate, ch = Math.min(2, buffer.numberOfChannels);
  const a = Math.max(0, Math.round(from * sr));
  const b = Math.min(buffer.length, seconds == null ? buffer.length : a + Math.round(seconds * sr));
  const n = Math.max(0, b - a);
  const out = new DataView(new ArrayBuffer(44 + n * ch * 2));
  const str = (o, s) => { for (let i = 0; i < s.length; i++) out.setUint8(o + i, s.charCodeAt(i)); };
  str(0, 'RIFF'); out.setUint32(4, 36 + n * ch * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
  out.setUint32(16, 16, true); out.setUint16(20, 1, true); out.setUint16(22, ch, true); out.setUint32(24, sr, true);
  out.setUint32(28, sr * ch * 2, true); out.setUint16(32, ch * 2, true); out.setUint16(34, 16, true);
  str(36, 'data'); out.setUint32(40, n * ch * 2, true);
  const data = [];
  for (let c = 0; c < ch; c++) data.push(buffer.getChannelData(c));
  let o = 44;
  for (let i = a; i < b; i++) for (let c = 0; c < ch; c++) { const v = Math.max(-1, Math.min(1, data[c][i])); out.setInt16(o, v < 0 ? v * 32768 : v * 32767, true); o += 2; }
  return new Uint8Array(out.buffer);
}

// ------------------------------------------------------------------ encoding for movies (WebCodecs AudioEncoder)
/** Best sound codec for a container: {codec, config} or null. mp4 prefers AAC, webm/mkv use Opus. */
export async function pickAudioCodec(container) {
  if (typeof AudioEncoder === 'undefined') return null;
  const list = container === 'mp4' ? [['aac', 'mp4a.40.2'], ['opus', 'opus']] : [['opus', 'opus']];
  for (const [name, codec] of list) {
    const config = { codec, sampleRate: name === 'opus' ? 48000 : RATE, numberOfChannels: 2, bitrate: 160000 };
    try {
      const s = await AudioEncoder.isConfigSupported(config);
      if (s.supported) return { name, config: s.config };
    } catch (e) { /* next */ }
  }
  return null;
}

/** Encode an AudioBuffer, handing chunks to addChunk(chunk, meta). */
export async function encodeAudio(buffer, picked, addChunk) {
  let src = buffer;
  if (picked.config.sampleRate !== buffer.sampleRate) {  // Opus wants 48 kHz
    const off = new OfflineAudioContext(2, Math.ceil(buffer.duration * picked.config.sampleRate), picked.config.sampleRate);
    const s = off.createBufferSource();
    s.buffer = buffer;
    s.connect(off.destination);
    s.start();
    src = await off.startRendering();
  }
  let failure = null;
  const enc = new AudioEncoder({ output: (chunk, meta) => addChunk(chunk, meta), error: (e) => { failure = e; } });
  enc.configure(picked.config);
  const sr = src.sampleRate, block = 4096;
  const L = src.getChannelData(0), R = src.numberOfChannels > 1 ? src.getChannelData(1) : L;
  for (let i = 0; i < src.length; i += block) {
    if (failure) throw failure;
    const n = Math.min(block, src.length - i);
    const planar = new Float32Array(n * 2);
    planar.set(L.subarray(i, i + n), 0);
    planar.set(R.subarray(i, i + n), n);
    const ad = new AudioData({ format: 'f32-planar', sampleRate: sr, numberOfFrames: n, numberOfChannels: 2, timestamp: Math.round(i / sr * 1e6), data: planar });
    enc.encode(ad);
    ad.close();
    while (enc.encodeQueueSize > 16) await new Promise((r) => setTimeout(r, 2));
  }
  await enc.flush();
  enc.close();
  if (failure) throw failure;
}
