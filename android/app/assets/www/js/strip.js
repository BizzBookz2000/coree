// CORE E EDITOR for Android - film strip dragging, the audio strip, time-based playback with sound,
// keyboard control, layer dragging and the "My projects" library.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { App, store, DELAYS } from './app.js';
import * as AU from './audio.js';
import * as F from './files.js';
import { h, toast, hint, openSheet, ask, menuItem, icon, confirmSheet } from './ui.js';
import { $, clamp, baseName, fileExt, nextFrame, escapeHtml, canvasToBlob } from './util.js';

const timeText = (t) => { t = Math.max(0, t); return `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`; };
const uid = () => Math.random().toString(16).slice(2, 12).padEnd(10, '0');

// =================================================================== audio strip view (a canvas timeline)
class AudioStripView {
  constructor(app) {
    this.app = app;
    this.pps = 60;        // CSS pixels per second
    this.offset = 0;      // horizontal scroll, CSS px
    this.selected = null; // clip id
    this.drag = null;
    this.RULER = 18;
    this.canvas = h('canvas', { class: 'astrip', tabindex: 0 });
    const c = this.canvas;
    c.addEventListener('pointerdown', (e) => this.down(e));
    c.addEventListener('pointermove', (e) => this.move(e));
    c.addEventListener('pointerup', (e) => this.up(e));
    c.addEventListener('pointercancel', () => { this.drag = null; });
    c.addEventListener('dblclick', (e) => { const cl = this.clipAt(e.offsetX, e.offsetY); if (cl) { this.selected = cl.id; this.app.audioVolume(); } });
    c.addEventListener('wheel', (e) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) this.zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.offsetX);
      else { this.offset = clamp(this.offset + (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY), 0, this.maxOffset()); this.draw(); }
    }, { passive: false });
    new ResizeObserver(() => this.draw()).observe(c);
  }

  get doc() { return this.app.doc; }
  xOf(t) { return t * this.pps - this.offset + 4; }
  tOf(x) { return Math.max(0, (x + this.offset - 4) / this.pps); }
  width() { return this.canvas.clientWidth || 300; }
  contentWidth() { return (Math.max(this.doc.animated ? this.doc.totalDuration() : 0, this.doc.audioEnd()) + 2) * this.pps + 8; }
  maxOffset() { return Math.max(0, this.contentWidth() - this.width()); }
  clip(id = this.selected) { return this.doc.audioClips.find((c) => c.id === id) || null; }
  rect(c) { return [this.xOf(c.start), this.xOf(c.start + c.out - c.in), this.RULER + 3, this.canvas.clientHeight - 3]; }
  clipAt(x, y) {
    if (y < this.RULER) return null;
    for (let i = this.doc.audioClips.length - 1; i >= 0; i--) {
      const c = this.doc.audioClips[i];
      const [x0, x1] = this.rect(c);
      if (x >= x0 - 4 && x <= x1 + 4) return c;
    }
    return null;
  }

  fit() {
    const total = Math.max(this.doc.animated ? this.doc.totalDuration() : 0, this.doc.audioEnd(), 1);
    this.pps = clamp((this.width() - 30) / total, 8, 400);
    this.offset = 0;
    this.draw();
  }

  zoom(f, ax = null) {
    if (ax == null) ax = this.xOf(this.app.playhead);
    const t = this.tOf(ax);
    this.pps = clamp(this.pps * f, 4, 800);
    this.offset = clamp(t * this.pps + 4 - ax, 0, this.maxOffset());
    this.draw();
  }

  ensureVisible(t) {
    const x = this.xOf(t);
    if (x < 0 || x > this.width() - 10) this.offset = clamp(t * this.pps - this.width() / 3, 0, this.maxOffset());
  }

  snap(t, exclude, free) {
    if (free) return t;
    const c = [0, this.app.playhead];
    if (this.doc.animated) c.push(...this.doc.frameStarts());
    for (const k of this.doc.audioClips) if (k.id !== exclude) c.push(k.start, k.start + k.out - k.in);
    let best = t, bd = 1e9;
    for (const s of c) { const d = Math.abs(s - t); if (d < bd) { bd = d; best = s; } }
    return bd * this.pps <= 10 ? best : t;
  }

  draw() {
    const c = this.canvas, d = this.doc;
    const W = c.clientWidth, H = c.clientHeight;
    if (!W || !H) return;
    const dpr = window.devicePixelRatio || 1;
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    const g = c.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.fillStyle = '#26262a'; g.fillRect(0, 0, W, H);
    g.fillStyle = '#34343a'; g.fillRect(0, 0, W, this.RULER);
    const total = d.animated ? d.totalDuration() : 0;
    if (d.animated) {
      const st = d.frameStarts(), cf = d.currentFrame;
      g.fillStyle = '#465f8c';
      g.fillRect(this.xOf(st[cf]), 0, Math.max(2, (st[cf + 1] - st[cf]) * this.pps), this.RULER);
      g.fillStyle = '#7f90b0';
      for (let i = 0; i < st.length - 1; i++) { const x = this.xOf(st[i]); if (x >= 0 && x <= W) g.fillRect(x, this.RULER - 6, 1, 6); }
      const xe = this.xOf(total);
      if (xe < W) {
        g.fillStyle = 'rgba(0,0,0,0.3)'; g.fillRect(Math.max(0, xe), this.RULER, W, H);
        g.strokeStyle = '#e65a5a'; g.setLineDash([4, 3]); g.beginPath(); g.moveTo(xe + 0.5, 0); g.lineTo(xe + 0.5, H); g.stroke(); g.setLineDash([]);
      }
    }
    const step = [0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300].find((s) => s * this.pps >= 50) || 600;
    g.fillStyle = '#aaa'; g.font = '10px sans-serif';
    for (let t = Math.floor(this.offset / this.pps / step) * step; this.xOf(t) < W; t += step) {
      const x = this.xOf(t);
      g.fillRect(x, 0, 1, 5);
      g.fillText(`${+t.toFixed(2)}s`, x + 3, 12);
    }
    if (!d.audioClips.length) {
      g.fillStyle = '#999'; g.font = '12px sans-serif';
      g.fillText('♪ No sound yet - tap Add sound. It plays with the frames and goes into MP4 / MOV / WEBM exports.', 8, this.RULER + (H - this.RULER) / 2 + 4);
    }
    for (const cl of d.audioClips) {
      const [x0, x1, y0, y1] = this.rect(cl);
      if (x1 < 0 || x0 > W) continue;
      const sel = cl.id === this.selected;
      g.fillStyle = cl.mute ? '#5a5a60' : (sel ? '#28968c' : '#1f7068');
      g.beginPath(); g.roundRect(x0, y0, Math.max(3, x1 - x0), y1 - y0, 5); g.fill();
      const pk = AU.peaksFor(cl.src);
      const len = cl.out - cl.in, mid = (y0 + y1) / 2, half = (y1 - y0) / 2 - 3;
      if (pk) {
        const norm = 1 / Math.max(0.125, pk.max || 1);
        g.fillStyle = cl.mute ? '#999' : '#c8f0e6';
        for (let x = Math.max(Math.floor(x0), 0); x < Math.min(x1, W); x++) {
          const ct = (x - x0) / this.pps;
          const i0 = Math.floor((cl.in + ct) * AU.PEAK_RATE), i1 = Math.max(i0 + 1, Math.floor((cl.in + ct + 1 / this.pps) * AU.PEAK_RATE));
          if (i0 >= pk.length) break;
          let v = 0;
          for (let i = i0; i < i1 && i < pk.length; i++) if (pk[i] > v) v = pk[i];
          let env = cl.gain ?? 1;
          if (cl.fade_in > 0 && ct < cl.fade_in) env *= ct / cl.fade_in;
          if (cl.fade_out > 0 && ct > len - cl.fade_out) env *= Math.max(0, (len - ct) / cl.fade_out);
          const a = Math.max(1, Math.min(1, v * env * norm) * half);
          g.fillRect(x, mid - a, 1, a * 2);
        }
      }
      const fi = this.xOf(cl.start + cl.fade_in), fo = this.xOf(cl.start + len - cl.fade_out);
      g.fillStyle = 'rgba(0,0,0,0.35)'; g.strokeStyle = 'rgba(255,255,255,0.8)';
      if (cl.fade_in > 0) { g.beginPath(); g.moveTo(x0, y0); g.lineTo(fi, y0); g.lineTo(x0, y1); g.closePath(); g.fill(); g.beginPath(); g.moveTo(x0, y1); g.lineTo(fi, y0); g.stroke(); }
      if (cl.fade_out > 0) { g.beginPath(); g.moveTo(fo, y0); g.lineTo(x1, y0); g.lineTo(x1, y1); g.closePath(); g.fill(); g.beginPath(); g.moveTo(fo, y0); g.lineTo(x1, y1); g.stroke(); }
      if (sel) {
        g.fillStyle = '#fff';
        g.fillRect(fi - 5, y0, 10, 10); g.fillRect(fo - 5, y0, 10, 10);
        g.strokeStyle = '#ffcc33'; g.lineWidth = 2; g.beginPath(); g.roundRect(x0, y0, Math.max(3, x1 - x0), y1 - y0, 5); g.stroke(); g.lineWidth = 1;
      }
      const src = d.audioSources[cl.src];
      const vol = Math.round((cl.gain ?? 1) * 100);
      g.save(); g.beginPath(); g.rect(x0, y0, Math.max(0, x1 - x0 - 4), y1 - y0); g.clip();
      g.fillStyle = '#fff'; g.font = '11px sans-serif';
      g.fillText(`${cl.mute ? '🔇 ' : ''}${src ? src.name : '?'}${vol !== 100 ? `  ${vol}%` : ''}`, x0 + 6, y1 - 5);
      g.restore();
    }
    const px = this.xOf(this.app.playhead);
    g.fillStyle = '#ff5050'; g.fillRect(px - 1, 0, 2, H);
    g.beginPath(); g.moveTo(px - 6, 0); g.lineTo(px + 6, 0); g.lineTo(px, 8); g.fill();
  }

  down(e) {
    this.app.stripFocus = 'audio';
    const x = e.offsetX, y = e.offsetY;
    const c = this.clipAt(x, y);
    this.canvas.setPointerCapture(e.pointerId);
    if (y < this.RULER) { this.drag = { mode: 'scrub' }; this.app.seek(this.tOf(x)); return; }
    if (!c) { this.drag = { mode: 'pan', x, off: this.offset, moved: false }; return; }
    const wasSel = this.selected === c.id;
    this.selected = c.id;
    this.app.audioSelChanged();
    const [x0, x1, y0] = this.rect(c);
    const len = c.out - c.in;
    const fi = this.xOf(c.start + c.fade_in), fo = this.xOf(c.start + len - c.fade_out);
    const touch = e.pointerType !== 'mouse';
    const edge = touch ? 14 : 7;
    let mode = 'move';
    if (wasSel && y <= y0 + 16 && Math.abs(x - fi) <= 10) mode = 'fade_in';
    else if (wasSel && y <= y0 + 16 && Math.abs(x - fo) <= 10) mode = 'fade_out';
    else if (Math.abs(x - x0) <= edge && x - x0 < (x1 - x0) / 3) mode = 'trim_l';
    else if (Math.abs(x - x1) <= edge && x1 - x < (x1 - x0) / 3) mode = 'trim_r';
    this.drag = { mode, x, orig: { ...c }, clip: c, undo: false, at: Date.now() };
    clearTimeout(this.lp);
    if (touch) this.lp = setTimeout(() => { if (this.drag && !this.drag.undo) { this.drag = null; this.app.audioClipMenu(); } }, 550);
    this.draw();
  }

  move(e) {
    const d = this.drag;
    const x = e.offsetX;
    if (!d) {
      if (e.pointerType === 'mouse') {
        const c = this.clipAt(x, e.offsetY);
        let cur = 'default';
        if (c) { const [x0, x1] = this.rect(c); cur = Math.abs(x - x0) <= 7 || Math.abs(x - x1) <= 7 ? 'ew-resize' : 'grab'; }
        this.canvas.style.cursor = cur;
      }
      return;
    }
    if (d.mode === 'scrub') { this.app.seek(this.tOf(x)); return; }
    if (d.mode === 'pan') {
      if (Math.abs(x - d.x) > 4) d.moved = true;
      this.offset = clamp(d.off - (x - d.x), 0, this.maxOffset());
      this.draw();
      return;
    }
    const c = d.clip, o = d.orig;
    if (!d.undo) {
      if (Math.abs(x - d.x) < 4) return;
      clearTimeout(this.lp);
      const cur = { ...c };
      Object.assign(c, o);
      this.doc.pushUndo();
      Object.assign(c, cur);
      d.undo = true;
    }
    const dt = (x - d.x) / this.pps, free = e.altKey, len = o.out - o.in;
    const b = AU.bufferFor(c.src);
    const srcLen = b ? b.duration : o.out;
    if (d.mode === 'move') {
      let s = Math.max(0, o.start + dt);
      let s2 = this.snap(s, c.id, free);
      if (s2 === s) { const e2 = this.snap(s + len, c.id, free); if (e2 - len >= 0) s2 = e2 - len; }
      c.start = Math.max(0, s2);
    } else if (d.mode === 'trim_l') {
      const ns = this.snap(Math.max(0, o.start + dt), c.id, free);
      const ni = clamp(o.in + (ns - o.start), 0, o.out - 0.05);
      c.in = ni; c.start = Math.max(0, o.start + (ni - o.in)); c.fade_in = Math.min(c.fade_in, c.out - c.in);
    } else if (d.mode === 'trim_r') {
      const ne = this.snap(o.start + len + dt, c.id, free);
      c.out = clamp(o.in + ne - o.start, o.in + 0.05, srcLen); c.fade_out = Math.min(c.fade_out, c.out - c.in);
    } else if (d.mode === 'fade_in') c.fade_in = +clamp(o.fade_in + dt, 0, len - c.fade_out).toFixed(3);
    else if (d.mode === 'fade_out') c.fade_out = +clamp(o.fade_out - dt, 0, len - c.fade_in).toFixed(3);
    this.doc.audioChanged();
    this.app.audioSelChanged(false);
    this.draw();
  }

  up(e) {
    clearTimeout(this.lp);
    const d = this.drag;
    this.drag = null;
    if (!d) return;
    if (d.mode === 'pan' && !d.moved) { this.selected = null; this.app.audioSelChanged(); this.app.seek(this.tOf(e.offsetX)); }
    if (d.undo) { this.app.updateTitle(); this.app.autosave(); }
  }
}

// =================================================================== App methods
Object.assign(App.prototype, {
  // ---------------------------------------------------------------- film strip: drag frames to reorder
  attachFrameDrag(el, i, host) {
    let sx = 0, sy = 0, pid = null, drag = null, timer = 0;
    const cleanup = () => {
      if (drag) { drag.ghost.remove(); drag.mark.remove(); cancelAnimationFrame(drag.raf); el.classList.remove('dragging'); }
      drag = null; pid = null; clearTimeout(timer);
    };
    const slotAt = (x) => {
      let slot = 0;
      [...host.querySelectorAll('.frame')].forEach((f, k) => { const r = f.getBoundingClientRect(); if (x > r.left + r.width / 2) slot = k + 1; });
      return slot;
    };
    const place = (x, y) => {
      drag.ghost.style.left = `${x - drag.ghost.offsetWidth / 2}px`;
      drag.ghost.style.top = `${y - drag.ghost.offsetHeight / 2}px`;
      const frames = host.querySelectorAll('.frame');
      drag.slot = slotAt(x);
      const hr = host.getBoundingClientRect();
      let mx;
      if (drag.slot < frames.length) mx = frames[drag.slot].getBoundingClientRect().left - 4;
      else mx = frames[frames.length - 1].getBoundingClientRect().right + 2;
      drag.mark.style.left = `${clamp(mx, hr.left, hr.right - 3)}px`;
      drag.mark.style.top = `${hr.top}px`;
      drag.mark.style.height = `${hr.height}px`;
      drag.x = x;
    };
    el.addEventListener('pointerdown', (e) => {
      if (e.button > 0) return;
      this.stripFocus = 'frames';
      sx = e.clientX; sy = e.clientY; pid = e.pointerId;
      timer = setTimeout(() => {
        if (drag) return;
        this.selFrames.has(i) ? this.selFrames.delete(i) : this.selFrames.add(i);
        this.selFrames.add(this.doc.currentFrame);
        el._long = true;
        this.renderFrames();
        if (navigator.vibrate) navigator.vibrate(15);
      }, 500);
    });
    el.addEventListener('pointermove', (e) => {
      if (pid !== e.pointerId) return;
      const dx = e.clientX - sx, dy = e.clientY - sy;
      if (!drag) {
        const mouse = e.pointerType === 'mouse';
        if ((mouse && Math.hypot(dx, dy) > 6) || (!mouse && Math.abs(dy) > 12 && Math.abs(dy) > Math.abs(dx))) {
          clearTimeout(timer);
          this.stopPlay();
          try { el.setPointerCapture(pid); } catch (err) { /* ok */ }
          const rows = this.selFrames.has(i) && this.selFrames.size > 1 ? [...this.selFrames].sort((a, b) => a - b) : [i];
          const ghost = el.cloneNode(true);
          ghost.className = 'frame ghost';
          const src = el.querySelector('canvas'), dst = ghost.querySelector('canvas');
          if (src && dst) dst.getContext('2d').drawImage(src, 0, 0);
          if (rows.length > 1) ghost.append(h('b', { class: 'count' }, String(rows.length)));
          const mark = h('div', { class: 'dropmark' });
          document.body.append(ghost, mark);
          el.classList.add('dragging');
          drag = { rows, ghost, mark, slot: i, x: e.clientX };
          const tick = () => {  // scroll the strip when the finger is near its ends
            if (!drag) return;
            const r = host.getBoundingClientRect();
            if (drag.x < r.left + 40) host.scrollLeft -= 10;
            else if (drag.x > r.right - 40) host.scrollLeft += 10;
            place(drag.x, parseFloat(drag.ghost.style.top) + drag.ghost.offsetHeight / 2);
            drag.raf = requestAnimationFrame(tick);
          };
          place(e.clientX, e.clientY);
          drag.raf = requestAnimationFrame(tick);
        } else if (Math.abs(dx) > 10 || Math.abs(dy) > 10) { clearTimeout(timer); }
        return;
      }
      e.preventDefault();
      place(e.clientX, e.clientY);
    });
    el.addEventListener('pointerup', () => {
      clearTimeout(timer);
      if (drag) {
        const { rows, slot } = drag;
        el._long = true;  // don't treat the drop as a tap
        cleanup();
        this.moveFrames(rows, slot);
        return;
      }
      pid = null;
    });
    el.addEventListener('pointercancel', cleanup);
    el.addEventListener('pointerleave', () => { if (!drag) clearTimeout(timer); });
  },

  moveFrames(rows, slot) {
    const d = this.doc;
    if (!d.animated || !rows.length) return;
    const idx = [...rows].sort((a, b) => a - b);
    const contiguous = idx.every((v, k) => k === 0 || v === idx[k - 1] + 1);
    if (contiguous && (slot === idx[0] || slot === idx[idx.length - 1] + 1)) { this.renderFrames(); return; }
    this.stopPlay();
    d.pushUndo();
    const now = d.moveFrames(idx, slot);
    this.selFrames = new Set(now.length > 1 ? now : []);
    this.changed();
    hint(`Moved ${now.length > 1 ? `${now.length} frames` : 'frame'} to position ${now[0] + 1}`);
  },

  // ---------------------------------------------------------------- audio strip
  buildAudioStrip() {
    const tb = (ic, label, fn, cls = 'tb') => h('button', { class: cls, html: icon(ic), title: label, 'aria-label': label, onclick: fn });
    const chip = (ic, text, label, fn) => h('button', { class: 'chip', html: icon(ic) + text, title: label, onclick: fn });
    this.astrip = new AudioStripView(this);
    this.volRange = h('input', { type: 'range', min: 0, max: 200, value: 100, title: 'Volume of the selected clip' });
    this.volRange.addEventListener('pointerdown', () => { if (this.astrip.clip()) this.doc.pushUndo(); });
    this.volRange.oninput = () => {
      const c = this.astrip.clip();
      this.volLabel.textContent = `${this.volRange.value}%`;
      if (c) { c.gain = this.volRange.value / 100; this.doc.audioChanged(); this.astrip.draw(); }
    };
    this.volRange.onchange = () => { this.updateTitle(); this.autosave(); };
    this.volLabel = h('span', { class: 'animinfo' }, '100%');
    this.audioInfo = h('span', { class: 'animinfo' });
    this.muteBtn = tb('volume-x', 'Mute / unmute the clip', () => this.audioMute());
    const box = h('div', { class: 'audiobox' },
      h('div', { class: 'animrow' },
        chip('music', 'Add sound', 'Add a sound file at the playhead (MP3, WAV, M4A…)', () => this.addAudioPick()),
        tb('scissors', 'Split the clip at the red playhead', () => this.audioSplit()),
        chip('trending-up', 'Fade in', 'Fade the clip in (tap again to remove). Drag the white square to change it', () => this.audioFade('in')),
        chip('trending-down', 'Fade out', 'Fade the clip out (tap again to remove). Drag the white square to change it', () => this.audioFade('out')),
        tb('volume-1', 'Lower the volume', () => this.audioNudge(-0.1)),
        this.volRange,
        tb('volume-2', 'Raise the volume', () => this.audioNudge(0.1)),
        this.volLabel, this.muteBtn,
        tb('trash-2', 'Delete the clip', () => this.audioDelete()),
        tb('ellipsis-vertical', 'More sound options', () => this.audioClipMenu()),
        this.audioInfo,
        tb('zoom-out', 'Zoom out the timeline', () => this.astrip.zoom(0.8)),
        tb('maximize', 'Fit the whole timeline', () => this.astrip.fit()),
        tb('zoom-in', 'Zoom in the timeline', () => this.astrip.zoom(1.25))),
      this.astrip.canvas);
    box.hidden = !store.get('showAudio', true);
    this.audioBox = box;
    this.audioSelChanged();
    return box;
  },

  toggleAudioStrip() {
    if (!this.audioBox) return;
    this.audioBox.hidden = !this.audioBox.hidden;
    store.set('showAudio', !this.audioBox.hidden);
    if (!this.audioBox.hidden) this.astrip.draw();
    this.view.resize();
  },

  audioSelChanged(redraw = true) {
    if (!this.astrip) return;
    const c = this.astrip.clip();
    if (this.astrip.selected && !c) this.astrip.selected = null;
    this.volRange.disabled = !c;
    this.volRange.value = Math.round(((c && c.gain) ?? 1) * 100);
    this.volLabel.textContent = `${this.volRange.value}%`;
    this.muteBtn.classList.toggle('on', !!(c && c.mute));
    const n = this.doc.audioClips.length;
    this.audioInfo.textContent = c ? `${timeText(c.start)} – ${timeText(c.start + c.out - c.in)}` : (n ? `${n} clip${n === 1 ? '' : 's'}` : '');
    if (redraw) this.astrip.draw();
  },

  targetClip() {
    let c = this.astrip && this.astrip.clip();
    if (!c) {
      const under = this.doc.audioClips.filter((k) => k.start <= this.playhead && this.playhead < k.start + k.out - k.in);
      c = under.length ? under[under.length - 1] : (this.doc.audioClips.length === 1 ? this.doc.audioClips[0] : null);
      if (c && this.astrip) this.astrip.selected = c.id;
    }
    if (!c) toast('Tap a sound clip on the audio strip first');
    return c;
  },

  audioEdited(msg) {
    this.doc.audioChanged();
    this.audioSelChanged();
    this.updateTitle();
    this.autosave();
    if (msg) hint(msg);
  },

  addAudioPick() {
    this.pickFile('#fAudio', 'audio/*,video/*', async (files) => this.addAudioFiles(files, this.doc.audioClips.length ? this.playhead : 0));
  },

  async addAudioFiles(files, start = 0) {
    this.stopPlay();
    const d = this.doc;
    let added = 0;
    for (const f of files) {
      let bytes, buf;
      try {
        if (f.size > 150 * 1048576) throw new Error('That file is too big for the phone (over 150 MB)');
        bytes = new Uint8Array(await f.arrayBuffer());
        hint('Reading sound…', 20000);
        buf = await AU.decodeBytes(bytes);
        hint('', 1);
      } catch (e) {
        hint('', 1);
        toast(`Couldn't read ${f.name}: ${e.message || 'not a sound file this phone can play'}`, 5000);
        continue;
      }
      let ext = '.' + (fileExt(f.name) || 'bin');
      if (['.mp4', '.mov', '.m4v', '.webm', '.mkv', '.3gp'].includes(ext) || bytes.length > 25 * 1048576) {
        bytes = AU.wavBytes(buf);  // keep just the sound of a video
        ext = '.wav';
      }
      if (!added) { d.pushUndo(); if (!d.animated) d.startAnimation(); }
      const sid = d.addAudioSource(f.name.replace(/\.[^.]+$/, '') + ext, ext, bytes);
      await AU.decodeSource(d, sid);
      const c = d.addAudioClip(sid, buf.duration, start);
      start += buf.duration;
      this.astrip.selected = c.id;
      added++;
    }
    if (!added) return;
    this.toggleAnimBar(true);
    if (this.audioBox.hidden) this.toggleAudioStrip();
    this.changed();
    this.astrip.fit();
    const total = d.totalDuration();
    toast(d.audioEnd() > total + 0.05
      ? `Sound added. It's ${timeText(d.audioEnd())} long but the frames last ${timeText(total)} - only the part under the frames plays and exports.`
      : 'Sound added - tap Play to hear it with the frames', 5000);
    this.audioEdited();
  },

  audioSplit() {
    const d = this.doc, t = this.playhead;
    const sel = this.astrip.clip();
    const inside = (c) => c.start < t && t < c.start + c.out - c.in;
    const targets = sel && inside(sel) ? [sel] : d.audioClips.filter(inside);
    if (!targets.length) { toast('Move the red playhead over a clip (tap the ruler), then split'); return; }
    this.stopPlay();
    d.pushUndo();
    let right = null;
    for (const c of targets) right = d.splitAudioClip(c, t) || right;
    if (right) this.astrip.selected = right.id;
    this.audioEdited(`Split at ${timeText(t)}`);
  },

  audioFade(which) {
    const c = this.targetClip();
    if (!c) return;
    this.stopPlay();
    this.doc.pushUndo();
    const len = c.out - c.in, key = which === 'in' ? 'fade_in' : 'fade_out', other = which === 'in' ? 'fade_out' : 'fade_in';
    if (c[key] > 0) { c[key] = 0; this.audioEdited(`Fade ${which} removed`); return; }
    c[key] = +Math.max(0.05, Math.min(1, len / 3, len - c[other])).toFixed(3);
    this.audioEdited(`Fade ${which}: ${c[key].toFixed(1)} s - drag the white square to change it`);
  },

  audioNudge(delta) {
    const c = this.targetClip();
    if (!c) return;
    this.doc.pushUndo();
    c.gain = +clamp((c.gain ?? 1) + delta, 0, 2).toFixed(2);
    this.audioEdited(`Volume ${Math.round(c.gain * 100)}%`);
  },

  async audioVolume() {
    const c = this.targetClip();
    if (!c) return;
    const v = await ask('Clip volume', [{ key: 'v', label: 'Volume (100% = as recorded)', type: 'range', min: 0, max: 200, value: Math.round((c.gain ?? 1) * 100), suffix: '%' }]);
    if (!v) return;
    this.doc.pushUndo();
    c.gain = v.v / 100;
    this.audioEdited(`Volume ${v.v}%`);
  },

  audioMute() {
    const c = this.targetClip();
    if (!c) return;
    this.doc.pushUndo();
    c.mute = !c.mute;
    this.audioEdited(c.mute ? 'Clip muted' : 'Clip unmuted');
  },

  audioDelete() {
    const c = this.astrip && this.astrip.clip();
    if (!c) { toast('Tap a sound clip on the audio strip first'); return; }
    this.stopPlay();
    this.doc.pushUndo();
    this.doc.audioClips.splice(this.doc.audioClips.indexOf(c), 1);
    this.astrip.selected = null;
    this.audioEdited('Clip deleted (Undo brings it back)');
  },

  audioDuplicate() {
    const c = this.targetClip();
    if (!c) return;
    this.doc.pushUndo();
    const n = { ...c, id: uid(), start: c.start + c.out - c.in };
    this.doc.audioClips.push(n);
    this.astrip.selected = n.id;
    this.audioEdited('Clip duplicated');
  },

  audioToPlayhead() {
    const c = this.targetClip();
    if (!c) return;
    this.doc.pushUndo();
    c.start = this.playhead;
    this.audioEdited();
  },

  audioClipMenu() {
    const c = this.astrip && this.astrip.clip();
    const s = openSheet({ title: c ? (this.doc.audioSources[c.src] || {}).name || 'Sound clip' : 'Sound', body: h('div', { class: 'menugrid' },
      menuItem('Add sound…', 'music', () => { s.close(); this.addAudioPick(); }),
      c ? menuItem('Split at playhead', 'scissors', () => { s.close(); this.audioSplit(); }) : null,
      c ? menuItem(c.fade_in > 0 ? 'Remove fade in' : 'Fade in', 'trending-up', () => { s.close(); this.audioFade('in'); }) : null,
      c ? menuItem(c.fade_out > 0 ? 'Remove fade out' : 'Fade out', 'trending-down', () => { s.close(); this.audioFade('out'); }) : null,
      c ? menuItem('Volume…', 'volume-2', () => { s.close(); this.audioVolume(); }) : null,
      c ? menuItem(c.mute ? 'Unmute' : 'Mute', 'volume-x', () => { s.close(); this.audioMute(); }) : null,
      c ? menuItem('Start at playhead', 'skip-back', () => { s.close(); this.audioToPlayhead(); }) : null,
      c ? menuItem('Duplicate clip', 'copy', () => { s.close(); this.audioDuplicate(); }) : null,
      c ? menuItem('Delete clip', 'trash-2', () => { s.close(); this.audioDelete(); }) : null,
      menuItem(this.audioBox && !this.audioBox.hidden ? 'Hide audio strip' : 'Show audio strip', 'audio-lines', () => { s.close(); this.toggleAudioStrip(); }),
    ), buttons: [] });
    s.body.append(h('div', { class: 'note' }, 'Drag a clip to move it (it snaps to frames and the playhead). Drag its ends to trim. ' +
      'When a clip is selected, drag the white squares on its top corners to fade. Tap the ruler to move the playhead. Hold a clip for this menu.'));
  },

  // ---------------------------------------------------------------- playhead + time-based playback with sound
  seek(t) {
    const d = this.doc;
    if (!d.animated) return;
    t = Math.max(0, t);
    if (this.playing) {
      this.playT0 = Math.min(t, Math.max(0, d.totalDuration() - 0.001));
      this.playClock = performance.now();
      AU.startPreview(this.playT0);
      return;
    }
    this.playhead = t;
    const i = d.frameAtTime(t);
    if (i !== d.currentFrame) { d.goToFrame(i); this.changed(false); } else { this.renderAnimControls(); if (this.astrip) this.astrip.draw(); }
  },

  syncPlayhead() {
    const d = this.doc;
    if (!d.animated || this.playing) return;
    const st = d.frameStarts(), cf = d.currentFrame;
    if (!(st[cf] <= this.playhead && this.playhead < st[cf + 1])) this.playhead = st[cf];
  },

  togglePlay() { this.playing ? this.stopPlay() : this.play(); },

  async play() {
    const d = this.doc;
    const total = d.animated ? d.totalDuration() : 0;
    if (!d.animated || (d.frames.length < 2 && !AU.hasAudio(d)) || total <= 0) { toast('Add at least 2 frames (with a delay) to play'); return; }
    d.capture();
    const st = d.frameStarts();
    this.syncPlayhead();
    let t = st[d.currentFrame] <= this.playhead && this.playhead < st[d.currentFrame + 1] ? this.playhead : st[d.currentFrame];
    if (d.currentFrame === d.frames.length - 1 && d.frames.length > 1) t = 0;
    this.playing = true;  // set before the await so a second tap doesn't start twice
    try {
      if (AU.hasAudio(d)) { hint('Getting the sound ready…', 15000); await AU.preparePreview(d); hint('', 1); }
    } catch (e) { hint('', 1); toast("Sound can't play: " + (e.message || e), 4000); }
    if (!this.playing) return;
    this.playStarts = st;
    this.playsLeft = d.loop;
    this.playT0 = t;
    this.playClock = performance.now();
    $('#view').style.pointerEvents = 'none';
    this.renderAnimControls();
    AU.startPreview(t);
    const tick = () => {
      if (!this.playing) return;
      const stt = this.playStarts, tot = stt[stt.length - 1];
      let now = this.playT0 + (performance.now() - this.playClock) / 1000;
      const at = AU.previewTime();
      if (at != null && at < tot && Math.abs(at - now) > 0.08) { this.playT0 += at - now; now = at; }
      if (now >= tot) {
        if (this.playsLeft === 1) { this.stopPlay(); return; }
        if (this.playsLeft > 1) this.playsLeft--;
        now = tot > 0 ? (now - tot) % tot : 0;
        this.playT0 = now;
        this.playClock = performance.now();
        AU.startPreview(now);
      }
      this.playhead = now;
      let i = 0;
      while (i < d.frames.length - 1 && now >= stt[i + 1]) i++;
      if (i !== d.currentFrame) {
        d.goToFrame(i, false);
        this.view.requestRender();
        markFrame(i);
      }
      if (this.animInfo) this.animInfo.textContent = `${i + 1} / ${d.frames.length} · ${timeText(now)} / ${timeText(tot)}`;
      if (this.astrip && !this.audioBox.hidden) { this.astrip.ensureVisible(now); this.astrip.draw(); }
      this.playRaf = requestAnimationFrame(tick);
    };
    this.playRaf = requestAnimationFrame(tick);
  },

  /** Pause: stays on the frame that's showing. */
  stopPlay() {
    if (!this.playing) return;
    this.playing = false;
    cancelAnimationFrame(this.playRaf);
    AU.stopPreview();
    $('#view').style.pointerEvents = '';
    this.doc.goToFrame(this.doc.currentFrame, false);
    this.changed(false);
  },

  // ---------------------------------------------------------------- keyboard on the strips
  stripKey(e) {
    const k = e.key, mod = e.ctrlKey || e.metaKey, d = this.doc;
    if (!this.stripFocus || $('#animbar').hidden) return false;
    if (k === ' ') { e.preventDefault(); this.togglePlay(); return true; }
    if (this.stripFocus === 'frames') {
      if (k === 'ArrowLeft' || k === 'ArrowRight') {
        e.preventDefault();
        if (mod) this.moveFrame(k === 'ArrowLeft' ? -1 : 1); else this.goFrame(d.currentFrame + (k === 'ArrowLeft' ? -1 : 1));
        return true;
      }
      if (k === 'Home') { this.goFrame(0); return true; }
      if (k === 'End') { this.goFrame(d.frames.length - 1); return true; }
      if (k === 'Delete' || k === 'Backspace') { e.preventDefault(); this.deleteFrames(); return true; }
      if (k === 'Enter') { this.setDelayFromSelect('other'); return true; }
      if (k === 'Insert' || k === '+') { this.newFrame(); return true; }
    } else if (this.stripFocus === 'audio') {
      const lk = k.toLowerCase();
      if (lk === 's' && !mod) { this.audioSplit(); return true; }
      if (lk === 'm' && !mod) { this.audioMute(); return true; }
      if (k === 'ArrowUp') { e.preventDefault(); this.audioNudge(0.1); return true; }
      if (k === 'ArrowDown') { e.preventDefault(); this.audioNudge(-0.1); return true; }
      if (k === 'ArrowLeft' || k === 'ArrowRight') { e.preventDefault(); this.goFrame(d.currentFrame + (k === 'ArrowLeft' ? -1 : 1)); return true; }
      if (k === 'Delete' || k === 'Backspace') { e.preventDefault(); this.audioDelete(); return true; }
      if (k === '+' || k === '=') { this.astrip.zoom(1.25); return true; }
      if (k === '-') { this.astrip.zoom(0.8); return true; }
    }
    return false;
  },

  // ---------------------------------------------------------------- layers: drag the grip to restack
  attachLayerDrag(grip, row, list, index) {
    let pid = null, mark = null, target = null;
    const rowsEls = () => [...list.querySelectorAll('.lrow')];
    grip.addEventListener('pointerdown', (e) => {
      e.stopPropagation();
      e.preventDefault();
      pid = e.pointerId;
      grip.setPointerCapture(pid);
      row.classList.add('dragging');
      mark = h('div', { class: 'dropmark h' });
      document.body.append(mark);
      target = null;
    });
    grip.addEventListener('pointermove', (e) => {
      if (pid !== e.pointerId) return;
      const els = rowsEls();
      let slot = 0;  // gap between rows, counted from the top
      els.forEach((r, k) => { const b = r.getBoundingClientRect(); if (e.clientY > b.top + b.height / 2) slot = k + 1; });
      const lr = list.getBoundingClientRect();
      const y = slot < els.length ? els[slot].getBoundingClientRect().top - 2 : els[els.length - 1].getBoundingClientRect().bottom;
      Object.assign(mark.style, { left: `${lr.left}px`, width: `${lr.width}px`, top: `${y}px` });
      if (e.clientY < lr.top + 30) list.scrollTop -= 8; else if (e.clientY > lr.bottom - 30) list.scrollTop += 8;
      target = slot;
    });
    const end = () => {
      if (pid == null) return;
      pid = null;
      row.classList.remove('dragging');
      if (mark) mark.remove();
      if (target == null) return;
      const n = this.doc.layers.length;
      const srcRow = n - 1 - index;
      const newRow = target - (srcRow < target ? 1 : 0);
      if (newRow !== srcRow) {
        this.doc.pushUndo();
        if (this.doc.moveLayerTo(index, n - 1 - newRow)) this.changed();
      }
    };
    grip.addEventListener('pointerup', end);
    grip.addEventListener('pointercancel', () => { target = null; end(); });
  },

  // ---------------------------------------------------------------- My projects: an editable copy of every export
  keepProjects() { return store.get('keepProjects', true); },

  async keepProjectCopy(fileName) {
    if (!this.keepProjects()) return false;
    try {
      const bytes = await F.writeProject(this.doc);
      const d = this.doc;
      const s = Math.min(1, 160 / Math.max(d.width, d.height));
      const prev = await canvasToBlob(d.composite(null, s), 'image/jpeg', 0.8);
      await F.libPut(fileName, bytes, prev);
      return true;
    } catch (e) { console.warn('keep project failed', e); return false; }
  },

  async showProjects() {
    const list = await F.libList();
    const body = h('div');
    const s = openSheet({ title: 'My projects', body, buttons: [{ label: 'Close' }] });
    body.append(h('label', { class: 'check' },
      h('input', { type: 'checkbox', checked: this.keepProjects(), onchange: (e) => store.set('keepProjects', e.target.checked) }),
      'Keep an editable project here every time I save a picture or a movie'));
    if (!list.length) { body.append(h('div', { class: 'note' }, 'Nothing yet. Save or export something and an editable copy (layers, frames and sound) appears here.')); return; }
    const grid = h('div', { class: 'projlist' });
    for (const p of list) {
      const img = h('img', { alt: '' });
      if (p.preview) img.src = URL.createObjectURL(p.preview);
      grid.append(h('div', { class: 'proj' }, img,
        h('div', { class: 'pname' }, p.name, h('small', {}, new Date(p.time).toLocaleString())),
        h('button', { class: 'chip primary', onclick: async () => {
          s.close();
          if (!(await this.confirmReplace())) return;
          const doc = await F.readProject(p.bytes);
          doc.name = baseName(p.name);
          doc.savedAs = null;
          this.setDocument(doc);
          toast(`Opened the project for ${p.name}`);
        } }, 'Open'),
        h('button', { class: 'tb', html: icon('download'), title: 'Save as a .pie project file', onclick: async () => {
          const r = await F.deliver(new Blob([p.bytes], { type: 'application/octet-stream' }), `${baseName(p.name)}.pie`, 'files');
          this.saveToast(r);
        } }),
        h('button', { class: 'tb', html: icon('trash-2'), title: 'Delete', onclick: async () => {
          if (!(await confirmSheet('Delete project', `Delete the editable project for <b>${escapeHtml(p.name)}</b>? The saved picture or movie is not touched.`, 'Delete', 'danger'))) return;
          await F.libDel(p.id);
          s.close();
          this.showProjects();
        } })));
    }
    body.append(grid);
  },

  /** Opening a picture or movie that has an editable project kept for it: offer the project. */
  async projectFor(name) {
    if (!name) return null;
    const p = await F.libGet(name.toLowerCase());
    return p && p.bytes ? p : null;
  },
});

function markFrame(i) {
  const host = document.getElementById('frames');
  if (!host) return;
  [...host.querySelectorAll('.frame')].forEach((el, k) => el.classList.toggle('cur', k === i));
  const cur = host.querySelectorAll('.frame')[i];
  if (cur) cur.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

export { AudioStripView, timeText };
