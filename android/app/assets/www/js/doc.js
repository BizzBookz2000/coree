// CORE E EDITOR - document model: layers, compositing, undo/redo, animation frames.
// Mirrors the desktop app's model so .pie projects open in both.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas, cloneCanvas, filledCanvas, uid } from './util.js';

export const UNDO_LIMIT = 30;

export const BLENDS = {
  Normal: 'source-over', Multiply: 'multiply', Screen: 'screen', Overlay: 'overlay', Darken: 'darken',
  Lighten: 'lighten', 'Color Dodge': 'color-dodge', 'Color Burn': 'color-burn', 'Hard Light': 'hard-light',
  'Soft Light': 'soft-light', Difference: 'difference', Exclusion: 'exclusion',
};

export class Layer {
  constructor(name, canvas, x = 0, y = 0) {
    this.name = name;
    this.canvas = canvas;
    this.x = Math.round(x);
    this.y = Math.round(y);
    this.visible = true;
    this.opacity = 1;
    this.blend = 'Normal';
    this.locked = false;
    this.text = null;        // text properties for editable text layers
    this.uid = uid();        // stable id so animation frames can refer to this layer
    this.shared = false;     // canvas also referenced by an undo step -> copy before drawing on it
  }

  get w() { return this.canvas.width; }
  get h() { return this.canvas.height; }

  clone(newUid = false) {
    const c = Object.assign(Object.create(Layer.prototype), this);
    c.text = this.text ? { ...this.text } : null;
    if (newUid) c.uid = uid();
    c.shared = true;
    this.shared = true;
    return c;
  }

  state() {
    return { v: this.visible, x: this.x, y: this.y, o: Math.round(this.opacity * 1e4) / 1e4 };
  }

  setState(st) {
    if ('v' in st) this.visible = !!st.v;
    if ('x' in st) this.x = Math.round(st.x);
    if ('y' in st) this.y = Math.round(st.y);
    if ('o' in st) this.opacity = +st.o;
  }

  contains(x, y) {
    return x >= this.x && y >= this.y && x < this.x + this.w && y < this.y + this.h;
  }

  alphaAt(x, y) {
    const lx = Math.floor(x) - this.x, ly = Math.floor(y) - this.y;
    if (lx < 0 || ly < 0 || lx >= this.w || ly >= this.h) return 0;
    return this.canvas.getContext('2d').getImageData(lx, ly, 1, 1).data[3];
  }
}

export class Doc {
  constructor(width = 1080, height = 1080, background = '#FFFFFF') {
    this.width = Math.round(width);
    this.height = Math.round(height);
    this.layers = [];
    this.active = 0;
    this.frames = [];          // [{delay: seconds, states: {layerUid: {v,x,y,o}}}]
    this.currentFrame = 0;
    this.loop = 0;             // 0 = loop forever, N = play N times
    // audio strip: sources are the original sound files, clips place pieces of them in time (seconds)
    this.audioSources = {};    // sid -> {name, ext, data: Uint8Array}
    this.audioClips = [];      // [{id, src, start, in, out, gain, fade_in, fade_out, mute}]
    this.audioVersion = 0;
    // video strip: imported videos play under the layers (above the bottom layer)
    this.videoSources = {};    // sid -> {name, ext, blob, w, h, fps, dur}
    this.videoClips = [];      // [{id, src, start, in, out, fit, t_in: {type, dur}, t_out, hide, link}]
    this.videoTime = 0;        // timeline time the canvas shows the video at (the playhead)
    this.undoStack = [];
    this.redoStack = [];
    this.version = 0;          // bumps on any visible change
    this.contentVersion = 0;   // bumps when pixels or frames change (not when only switching frames)
    this.dirty = false;
    this.name = 'Untitled';    // shown in the title bar
    this.savedAs = null;       // {ext, name} of the last save, for quick Save
    this._counter = 1;
    if (background == null) {
      this.layers.push(new Layer('Layer 1', newCanvas(this.width, this.height)));
      this._counter = 2;
    } else {
      this.layers.push(new Layer('Background', filledCanvas(this.width, this.height, background)));
    }
  }

  touch(content = true) {
    this.version++;
    if (content) this.contentVersion++;
    this.dirty = true;
  }

  get activeLayer() {
    if (!this.layers.length) return null;
    this.active = Math.max(0, Math.min(this.active, this.layers.length - 1));
    return this.layers[this.active];
  }

  nextName() { return 'Layer ' + this._counter++; }

  // ------------------------------------------------------------ copy-on-write pixels
  /** The layer's canvas, ready to draw on (copied first if an undo step still uses it). */
  pixels(layer) {
    if (layer.shared) {
      layer.canvas = cloneCanvas(layer.canvas);
      layer.shared = false;
    }
    return layer.canvas;
  }

  setPixels(layer, canvas) {
    layer.canvas = canvas;
    layer.shared = false;
  }

  // ------------------------------------------------------------ undo / redo
  _snapshot() {
    return {
      w: this.width, h: this.height, layers: this.layers.map((l) => l.clone()), active: this.active,
      frames: JSON.parse(JSON.stringify(this.frames)), cf: this.currentFrame, loop: this.loop,
      clips: JSON.parse(JSON.stringify(this.audioClips)),
      vclips: JSON.parse(JSON.stringify(this.videoClips)),
    };
  }

  _restore(s) {
    this.width = s.w;
    this.height = s.h;
    this.layers = s.layers.map((l) => l.clone());
    this.active = s.active;
    this.frames = JSON.parse(JSON.stringify(s.frames));
    this.currentFrame = s.cf;
    this.loop = s.loop;
    this.videoClips = JSON.parse(JSON.stringify(s.vclips || []));
    if (JSON.stringify(s.clips) !== JSON.stringify(this.audioClips)) {
      this.audioClips = JSON.parse(JSON.stringify(s.clips));
      this.audioVersion++;
    }
    this.touch();
  }

  pushUndo() {
    this.capture();
    this.undoStack.push(this._snapshot());
    if (this.undoStack.length > UNDO_LIMIT) this.undoStack.shift();
    this.redoStack = [];
  }

  undo() {
    if (!this.undoStack.length) return false;
    this.redoStack.push(this._snapshot());
    this._restore(this.undoStack.pop());
    return true;
  }

  redo() {
    if (!this.redoStack.length) return false;
    this.undoStack.push(this._snapshot());
    this._restore(this.redoStack.pop());
    return true;
  }

  // ------------------------------------------------------------ layers (caller pushes undo first)
  addLayer(layer, index = null) {
    if (index == null) index = this.layers.length ? this.active + 1 : 0;
    index = Math.max(0, Math.min(index, this.layers.length));
    this.layers.splice(index, 0, layer);
    this.active = index;
    this.touch();
    return layer;
  }

  addBlankLayer(name, index) {
    return this.addLayer(new Layer(name || this.nextName(), newCanvas(this.width, this.height)), index);
  }

  deleteLayer(index) {
    if (this.layers.length <= 1) this.layers[0] = new Layer(this.nextName(), newCanvas(this.width, this.height));
    else this.layers.splice(index, 1);
    this.active = index > 0 ? Math.max(0, Math.min(index - 1, this.layers.length - 1)) : 0;
    this.touch();
  }

  duplicateLayer(index) {
    const src = this.layers[index];
    const c = src.clone(true);
    c.name = src.name + ' copy';
    c.locked = false;
    for (const f of this.frames) if (f.states[src.uid]) f.states[c.uid] = { ...f.states[src.uid] };
    this.layers.splice(index + 1, 0, c);
    this.active = index + 1;
    this.touch();
    return c;
  }

  moveLayerTo(index, target) {
    target = Math.max(0, Math.min(target, this.layers.length - 1));
    if (index < 0 || index >= this.layers.length || index === target) return false;
    const [l] = this.layers.splice(index, 1);
    this.layers.splice(target, 0, l);
    this.active = target;
    this.touch();
    return true;
  }

  moveLayer(index, delta) {
    const j = index + delta;
    if (j < 0 || j >= this.layers.length) return;
    [this.layers[index], this.layers[j]] = [this.layers[j], this.layers[index]];
    this.active = j;
    this.touch();
  }

  mergeDown(index) {
    if (index <= 0) return;
    const up = this.layers[index], lo = this.layers[index - 1];
    let x0 = lo.x, y0 = lo.y, x1 = lo.x + lo.w, y1 = lo.y + lo.h;
    if (up.visible) {
      x0 = Math.min(x0, up.x); y0 = Math.min(y0, up.y);
      x1 = Math.max(x1, up.x + up.w); y1 = Math.max(y1, up.y + up.h);
    }
    const c = newCanvas(x1 - x0, y1 - y0);
    const g = c.getContext('2d');
    g.drawImage(lo.canvas, lo.x - x0, lo.y - y0);
    if (up.visible) {
      g.globalAlpha = up.opacity;
      g.globalCompositeOperation = BLENDS[up.blend] || 'source-over';
      g.drawImage(up.canvas, up.x - x0, up.y - y0);
    }
    const dx = x0 - lo.x, dy = y0 - lo.y;  // the merged picture starts here, relative to the old lower layer
    this.setPixels(lo, c);
    lo.text = null;
    this.capture();
    for (const f of this.frames) {
      const st = f.states[lo.uid];
      if (st) { st.x += dx; st.y += dy; }
    }
    lo.x = x0; lo.y = y0;
    this.layers.splice(index, 1);
    this.active = index - 1;
    this.touch();
  }

  flatten() {
    const c = this.composite();
    this.layers = [new Layer('Background', c)];
    this.active = 0;
    this.frames = [];
    this.currentFrame = 0;
    this.touch();
  }

  /** Draw the visible layers. `states` = {uid: state} overrides (used for other animation frames). */
  composite(states = null, scale = 1, target = null, background = null, videoT = -1) {
    if (videoT != null && videoT < 0) videoT = this.videoTime;
    let drawVideo = videoT != null && this.videoClips.length > 0 && Doc.videoRender != null;
    const w = Math.max(1, Math.round(this.width * scale)), h = Math.max(1, Math.round(this.height * scale));
    const c = target || newCanvas(w, h);
    const g = c.getContext('2d');
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.globalCompositeOperation = 'source-over';
    g.clearRect(0, 0, c.width, c.height);
    if (background) { g.fillStyle = background; g.fillRect(0, 0, c.width, c.height); }
    g.setTransform(c.width / this.width, 0, 0, c.height / this.height, 0, 0);
    g.imageSmoothingQuality = 'high';
    for (const l of this.layers) {
      const st = states ? states[l.uid] : null;
      const v = st && 'v' in st ? st.v : l.visible;
      const o = st && 'o' in st ? st.o : l.opacity;
      const x = st && 'x' in st ? st.x : l.x;
      const y = st && 'y' in st ? st.y : l.y;
      if (!v || o <= 0) continue;
      g.globalAlpha = o;
      g.globalCompositeOperation = BLENDS[l.blend] || 'source-over';
      g.drawImage(l.canvas, x, y);
      if (drawVideo && l === this.layers[0]) { this._drawVideo(g, videoT); drawVideo = false; }
    }
    if (drawVideo) this._drawVideo(g, videoT);
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.globalAlpha = 1;
    g.globalCompositeOperation = 'source-over';
    return c;
  }

  _drawVideo(g, t) {
    g.save();
    g.globalAlpha = 1;
    g.globalCompositeOperation = 'source-over';
    try { Doc.videoRender(g, this, t); } finally { g.restore(); }
  }

  crop(x, y, w, h) {
    if (w < 1 || h < 1) return;
    this.mapPositions((l, lx, ly) => [lx - x, ly - y]);
    this.width = Math.round(w);
    this.height = Math.round(h);
    this.touch();
  }

  topmostLayerAt(x, y) {
    for (let i = this.layers.length - 1; i >= 0; i--) {
      const l = this.layers[i];
      if (l.visible && l.alphaAt(x, y) > 10) return i;
    }
    return null;
  }

  // ------------------------------------------------------------ positions in every frame
  /** fn(layer, x, y) -> [x, y] for every layer, live and in every frame. Call before resizing layer images. */
  mapPositions(fn) {
    this.capture();
    const byUid = Object.fromEntries(this.layers.map((l) => [l.uid, l]));
    for (const f of this.frames) {
      for (const [id, st] of Object.entries(f.states)) {
        const l = byUid[id];
        if (l) [st.x, st.y] = fn(l, st.x, st.y).map(Math.round);
      }
    }
    for (const l of this.layers) [l.x, l.y] = fn(l, l.x, l.y).map(Math.round);
  }

  shiftLayerEverywhere(layer, dx, dy) {
    this.capture();
    for (const f of this.frames) {
      const st = f.states[layer.uid];
      if (st) { st.x = Math.round(st.x + dx); st.y = Math.round(st.y + dy); }
    }
    layer.x = Math.round(layer.x + dx);
    layer.y = Math.round(layer.y + dy);
  }

  // ------------------------------------------------------------ animation
  get animated() { return this.frames.length > 0; }

  liveStates() {
    return Object.fromEntries(this.layers.map((l) => [l.uid, l.state()]));
  }

  /** Store the layers' current visibility / position / opacity into the current frame. */
  capture() {
    if (!this.frames.length) return;
    this.currentFrame = Math.max(0, Math.min(this.currentFrame, this.frames.length - 1));
    const live = this.liveStates();
    const cur = this.frames[this.currentFrame].states;
    if (JSON.stringify(live) !== JSON.stringify(cur)) {
      this.frames[this.currentFrame].states = live;
      this.contentVersion++;
      this.dirty = true;
    }
  }

  applyFrame(i) {
    const f = this.frames[i];
    if (!f) return;
    for (const l of this.layers) {
      const st = f.states[l.uid];
      if (st) l.setState(st);
    }
    this.version++;
  }

  goToFrame(i, capture = true) {
    if (!this.frames.length) return;
    if (capture) this.capture();
    this.currentFrame = Math.max(0, Math.min(i, this.frames.length - 1));
    this.applyFrame(this.currentFrame);
  }

  startAnimation(delay = 0.2) {
    if (!this.frames.length) {
      this.frames = [{ delay, states: this.liveStates() }];
      this.currentFrame = 0;
      this.touch();
    }
  }

  addFrame() {
    if (!this.frames.length) this.startAnimation();
    this.capture();
    const f = JSON.parse(JSON.stringify(this.frames[this.currentFrame]));
    this.frames.splice(this.currentFrame + 1, 0, f);
    this.currentFrame++;
    this.applyFrame(this.currentFrame);
    this.touch();
  }

  /** New frame after this one that shows its OWN copies of this frame's layers, so it can be painted or changed
   *  without touching the original frame (flip-book style). A bottom layer showing in every frame is a shared
   *  background and isn't copied. Returns how many layers were copied. */
  duplicateFrameWithLayers() {
    if (!this.frames.length) this.startAnimation();
    this.capture();
    const cur = this.frames[this.currentFrame];
    const bottom = this.layers[0];
    const stOf = (l) => cur.states[l.uid] || l.state();
    const shared = !!bottom && this.layers.length > 1 && this.frames.every((f) => (f.states[bottom.uid] || bottom.state()).v);
    const showing = this.layers.filter((l) => stOf(l).v && stOf(l).o > 0 && !(shared && l === bottom));
    const added = JSON.parse(JSON.stringify(cur));
    let top = null;
    for (const l of showing) {
      const c = l.clone(true);
      c.name = `${l.name.split(' (frame ')[0]} (frame ${this.currentFrame + 2})`;
      c.locked = false;
      this.layers.splice(this.layers.indexOf(l) + 1, 0, c);
      const st = { ...stOf(l) };
      for (const f of this.frames) f.states[c.uid] = { ...(f.states[l.uid] || st), v: false };
      added.states[c.uid] = { ...st, v: true };
      added.states[l.uid] = { ...st, v: false };
      top = c;
    }
    this.frames.splice(this.currentFrame + 1, 0, added);
    this.currentFrame++;
    this.applyFrame(this.currentFrame);
    if (top) this.active = this.layers.indexOf(top);
    this.touch();
    return showing.length;
  }

  deleteFrames(indices) {
    this.capture();
    const drop = new Set(indices);
    this.frames = this.frames.filter((_, i) => !drop.has(i));
    if (!this.frames.length) this.currentFrame = 0;
    else {
      this.currentFrame = Math.max(0, Math.min(Math.min(...indices), this.frames.length - 1));
      this.applyFrame(this.currentFrame);
    }
    this.touch();
  }

  /** Drag and drop: put the frames at `indices` before the frame that was at `dest` (dest = length: the end).
   *  Returns their new positions. */
  moveFrames(indices, dest) {
    const idx = [...new Set(indices)].filter((i) => i >= 0 && i < this.frames.length).sort((a, b) => a - b);
    if (!idx.length) return [];
    this.capture();
    const cur = this.frames[this.currentFrame];
    const set = new Set(idx);
    const moving = idx.map((i) => this.frames[i]);
    const rest = this.frames.filter((_, i) => !set.has(i));
    const at = Math.max(0, Math.min(dest - idx.filter((i) => i < dest).length, rest.length));
    const next = [...rest.slice(0, at), ...moving, ...rest.slice(at)];
    if (next.every((f, i) => f === this.frames[i])) return idx;
    this.frames = next;
    this.currentFrame = next.indexOf(cur);
    this.applyFrame(this.currentFrame);
    this.touch();
    return moving.map((_, k) => at + k);
  }

  frameStarts() {
    const out = [];
    let t = 0;
    for (const f of this.frames) { out.push(t); t += Math.max(0, f.delay); }
    out.push(t);
    return out;
  }

  /** Frame showing at timeline time t; past one pass the frames repeat (loops). */
  frameAtTime(t) {
    const s = this.frameStarts(), p = s[s.length - 1];
    if (p > 0 && t >= p) {
      if (this.loop > 0 && t >= p * this.loop) return Math.max(0, this.frames.length - 1);
      t %= p;
    }
    for (let i = 0; i < this.frames.length; i++) if (t < s[i + 1]) return i;
    return Math.max(0, this.frames.length - 1);
  }

  /** How long everything plays: loop forever = frames keep repeating until the sound ends; N times = N passes. */
  timelineEnd() {
    const p = this.animated ? this.totalDuration() : 0;
    if (this.loop > 0) return p * this.loop;
    return Math.max(p, this.audioEnd(), this.videoEnd());
  }

  // ------------------------------------------------------------ video strip (caller pushes undo first)
  videoEnd() { return this.videoClips.reduce((m, c) => (c.hide ? m : Math.max(m, c.start + c.out - c.in)), 0); }

  addVideoSource(name, ext, blob, info) {
    const sid = Math.random().toString(16).slice(2, 14).padEnd(12, '0');
    this.videoSources[sid] = { name, ext: (ext || '').toLowerCase(), blob, w: info.w, h: info.h, fps: info.fps || 30, dur: info.dur };
    return sid;
  }

  addVideoClip(sid, length, start = 0, srcIn = 0) {
    const c = { id: Math.random().toString(16).slice(2, 12).padEnd(10, '0'), src: sid, start: Math.max(0, start), in: Math.max(0, srcIn),
      out: Math.max(0, srcIn) + Math.max(0.05, length), fit: 'fit', t_in: { type: 'none', dur: 0 }, t_out: { type: 'none', dur: 0 }, hide: false, link: null };
    this.videoClips.push(c);
    this.touch();
    return c;
  }

  splitVideoClip(c, t) {
    const len = c.out - c.in, cut = t - c.start;
    if (cut <= 0.02 || cut >= len - 0.02) return null;
    const right = JSON.parse(JSON.stringify(c));
    Object.assign(right, { id: Math.random().toString(16).slice(2, 12).padEnd(10, '0'), start: t, in: c.in + cut, link: null, t_in: { type: 'none', dur: 0 } });
    right.t_out.dur = Math.min(right.t_out.dur, len - cut);
    c.out = c.in + cut;
    c.t_out = { type: 'none', dur: 0 };
    c.t_in.dur = Math.min(c.t_in.dur, cut);
    this.videoClips.splice(this.videoClips.indexOf(c) + 1, 0, right);
    this.touch();
    return right;
  }

  usedVideoSources() {
    const used = new Set(this.videoClips.map((c) => c.src));
    return Object.fromEntries(Object.entries(this.videoSources).filter(([k]) => used.has(k)));
  }

  /** Length of a clip on the timeline: a looping clip repeats until the end (or for its own set length). */
  clipLength(c, end = null) {
    const base = c.out - c.in;
    if (!c.loop) return base;
    if (c.len) return Math.max(0.05, c.len);
    if (end == null) end = this.timelineEnd();
    return Math.max(base, end - c.start);
  }

  static clipSrcTime(c, ct) {
    const base = c.out - c.in;
    if (!c.loop || ct < base) return c.in + ct;
    const lf = c.loop_from == null ? c.in : Math.min(Math.max(0, c.loop_from), c.out - 0.02);
    const seg = Math.max(0.02, c.out - lf);
    return lf + ((ct - base) % seg);
  }

  // ------------------------------------------------------------ audio strip (caller pushes undo first)
  audioChanged() { this.audioVersion++; this.dirty = true; }

  addAudioSource(name, ext, data) {
    const sid = Math.random().toString(16).slice(2, 14).padEnd(12, '0');
    this.audioSources[sid] = { name, ext: (ext || '').toLowerCase(), data };
    return sid;
  }

  addAudioClip(sid, length, start = 0, srcIn = 0) {
    const c = { id: Math.random().toString(16).slice(2, 12).padEnd(10, '0'), src: sid, start: Math.max(0, start), in: Math.max(0, srcIn),
      out: Math.max(0, srcIn) + Math.max(0.01, length), gain: 1, fade_in: 0, fade_out: 0, mute: false, loop: false, loop_from: null, len: null };
    this.audioClips.push(c);
    this.audioChanged();
    return c;
  }

  splitAudioClip(c, t) {
    const len = this.clipLength(c), cut = t - c.start;
    if (cut <= 0.02 || cut >= len - 0.02) return null;
    if (c.loop) {  // the right part starts where the sound is then, and keeps looping from the same loop point
      let sp = Doc.clipSrcTime(c, cut);
      const lf = c.loop_from == null ? c.in : c.loop_from;
      if (c.out - sp < 0.02) sp = lf;
      const right = { ...c, id: Math.random().toString(16).slice(2, 12).padEnd(10, '0'), start: t, in: sp, loop_from: lf, link: null,
        len: c.len ? len - cut : null, fade_in: 0, fade_out: Math.min(c.fade_out, len - cut) };
      c.loop_from = lf;
      c.len = cut;
      c.fade_out = 0;
      c.fade_in = Math.min(c.fade_in, cut);
      this.audioClips.splice(this.audioClips.indexOf(c) + 1, 0, right);
      this.audioChanged();
      return right;
    }
    const right = { ...c, id: Math.random().toString(16).slice(2, 12).padEnd(10, '0'), start: t, in: c.in + cut, link: null, fade_in: 0,
      fade_out: Math.min(c.fade_out, len - cut) };
    c.out = c.in + cut;
    c.fade_out = 0;
    c.fade_in = Math.min(c.fade_in, cut);
    this.audioClips.splice(this.audioClips.indexOf(c) + 1, 0, right);
    this.audioChanged();
    return right;
  }

  /** End of the sound (clips that loop until the end count once). */
  audioEnd() { return this.audioClips.reduce((m, c) => (c.mute ? m : Math.max(m, c.start + this.clipLength(c, 0))), 0); }

  usedAudioSources() {
    const used = new Set(this.audioClips.map((c) => c.src));
    return Object.fromEntries(Object.entries(this.audioSources).filter(([k]) => used.has(k)));
  }

  moveFrame(i, delta) {
    const j = i + delta;
    if (i < 0 || j < 0 || i >= this.frames.length || j >= this.frames.length) return;
    this.capture();
    [this.frames[i], this.frames[j]] = [this.frames[j], this.frames[i]];
    this.currentFrame = j;
    this.applyFrame(j);
    this.touch();
  }

  reverseFrames(indices) {
    this.capture();
    const idx = indices && indices.length > 1 ? [...indices].sort((a, b) => a - b) : this.frames.map((_, i) => i);
    const sub = idx.map((i) => this.frames[i]).reverse();
    idx.forEach((i, k) => { this.frames[i] = sub[k]; });
    this.applyFrame(this.currentFrame);
    this.touch();
  }

  setDelays(indices, delay) {
    for (const i of indices) if (this.frames[i]) this.frames[i].delay = Math.max(0, +delay);
    this.touch();
  }

  /** Insert `steps` in-between frames from frame a to frame b. */
  tween(a, b, steps, position = true, opacity = true) {
    this.capture();
    const fa = this.frames[a], fb = this.frames[b];
    const ids = new Set([...Object.keys(fa.states), ...Object.keys(fb.states)]);
    const added = [];
    for (let k = 1; k <= steps; k++) {
      const t = k / (steps + 1);
      const states = {};
      for (const id of ids) {
        const sa = fa.states[id] || fb.states[id];
        const sb = fb.states[id] || sa;
        const oa = sa.v ? sa.o : 0, ob = sb.v ? sb.o : 0;
        const st = {
          v: sa.v || sb.v,
          x: position ? Math.round(sa.x + (sb.x - sa.x) * t) : sa.x,
          y: position ? Math.round(sa.y + (sb.y - sa.y) * t) : sa.y,
          o: opacity ? Math.round((oa + (ob - oa) * t) * 1e4) / 1e4 : (sa.v ? sa.o : sb.o),
        };
        if (!opacity && sa.v !== sb.v) st.v = t < 0.5 ? sa.v : sb.v;
        states[id] = st;
      }
      added.push({ delay: fa.delay, states });
    }
    this.frames.splice(a + 1, 0, ...added);
    this.currentFrame = a + 1;
    this.applyFrame(this.currentFrame);
    this.touch();
    return added.length;
  }

  framesFromLayers(keepBottom = true, delay = 0.2) {
    const layers = keepBottom && this.layers.length > 1 ? this.layers.slice(1) : this.layers;
    this.frames = layers.map((l) => {
      const states = {};
      for (const o of this.layers) {
        const st = o.state();
        st.v = o === l || (keepBottom && o === this.layers[0]);
        states[o.uid] = st;
      }
      return { delay, states };
    });
    this.currentFrame = 0;
    this.applyFrame(0);
    this.touch();
  }

  frameStates(i) {
    return i === this.currentFrame ? this.liveStates() : this.frames[i].states;
  }

  renderFrame(i, scale = 1, target = null, background = null, videoT = null) {
    if (!this.frames.length) return this.composite(null, scale, target, background, videoT);
    return this.composite(this.frameStates(i), scale, target, background, videoT);
  }

  totalDuration() {
    return this.frames.reduce((s, f) => s + Math.max(0, f.delay), 0);
  }
}

Doc.videoRender = null;  // set by video.js users: fn(ctx, doc, t) draws the video strip at time t
