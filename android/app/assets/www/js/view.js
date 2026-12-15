// CORE E EDITOR - the canvas: zoom/pan, touch gestures and every drawing / selection tool.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas, cloneCanvas, clamp, rgbToHex } from './util.js';
import * as ops from './ops.js';
import * as S from './selection.js';
import { renderText } from './text.js';

const HANDLE = 26;  // touch radius for crop handles (screen px)

function checker() {
  const c = newCanvas(16, 16);
  const g = c.getContext('2d');
  g.fillStyle = '#ffffff'; g.fillRect(0, 0, 16, 16);
  g.fillStyle = '#cccccc'; g.fillRect(0, 0, 8, 8); g.fillRect(8, 8, 8, 8);
  return c;
}

export class View {
  constructor(app, el) {
    this.app = app;
    this.el = el;
    this.g = el.getContext('2d');
    this.scale = 1;
    this.panX = 20;
    this.panY = 20;
    this.dpr = window.devicePixelRatio || 1;
    this.pointers = new Map();
    this.action = null;     // current one-finger tool action
    this.gesture = null;    // current two-finger gesture
    this.ignore = false;    // after a gesture, ignore fingers until all lift
    this.hover = null;
    this.crop = null;       // {x,y,w,h} in image coordinates while the Crop tool is on
    this.poly = null;       // polygon-lasso points in progress
    this.preview = null;    // selection shape being dragged
    this.ants = 0;
    this.pattern = this.g.createPattern(checker(), 'repeat');
    this._cache = { v: -1, c: null };
    this._raf = 0;
    this.transform = null;  // live two-finger layer transform preview

    el.addEventListener('pointerdown', (e) => this.down(e));
    el.addEventListener('pointermove', (e) => this.move(e));
    el.addEventListener('pointerup', (e) => this.up(e));
    el.addEventListener('pointercancel', (e) => this.up(e, true));
    el.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') { this.hover = null; this.requestRender(); } });
    el.addEventListener('wheel', (e) => this.wheel(e), { passive: false });
    el.addEventListener('contextmenu', (e) => e.preventDefault());
    new ResizeObserver(() => this.resize()).observe(el.parentElement);
    setInterval(() => { if (this.app.selection || this.poly) { this.ants = (this.ants + 1) % 8; this.requestRender(); } }, 130);
  }

  get doc() { return this.app.doc; }

  resize() {
    const r = this.el.parentElement.getBoundingClientRect();
    this.dpr = window.devicePixelRatio || 1;
    const first = !this.cssW;
    this.cssW = r.width; this.cssH = r.height;
    this.el.width = Math.max(1, Math.round(r.width * this.dpr));
    this.el.height = Math.max(1, Math.round(r.height * this.dpr));
    this.el.style.width = r.width + 'px';
    this.el.style.height = r.height + 'px';
    if (first) this.fit();
    this.requestRender();
  }

  // ------------------------------------------------------------ coordinates / zoom
  toDoc(sx, sy) { return { x: (sx - this.panX) / this.scale, y: (sy - this.panY) / this.scale }; }
  toScreen(x, y) { return { x: x * this.scale + this.panX, y: y * this.scale + this.panY }; }

  local(e) {
    const r = this.el.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  fit() {
    if (!this.doc || !this.cssW) return;
    const m = 24;
    const s = Math.min((this.cssW - m) / this.doc.width, (this.cssH - m) / this.doc.height);
    this.scale = clamp(s > 0 ? Math.min(s, 1) : 1, 0.02, 32);
    this.panX = (this.cssW - this.doc.width * this.scale) / 2;
    this.panY = (this.cssH - this.doc.height * this.scale) / 2;
    this.requestRender();
    this.app.onZoom();
  }

  setZoom(z, ax = this.cssW / 2, ay = this.cssH / 2) {
    z = clamp(z, 0.02, 32);
    const d = this.toDoc(ax, ay);
    this.scale = z;
    this.panX = ax - d.x * z;
    this.panY = ay - d.y * z;
    this.requestRender();
    this.app.onZoom();
  }

  wheel(e) {
    e.preventDefault();
    const p = this.local(e);
    if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) >= 40 && !e.shiftKey && e.deltaMode === 0 && !e.deltaX) {
      this.setZoom(this.scale * (e.deltaY < 0 ? 1.15 : 1 / 1.15), p.x, p.y);
    } else {
      this.panX -= e.shiftKey ? e.deltaY : e.deltaX;
      this.panY -= e.shiftKey ? 0 : e.deltaY;
      this.requestRender();
    }
  }

  // ------------------------------------------------------------ tool switching
  setTool(tool) {
    if (this.action) this.cancelAction();
    this.poly = null;
    this.preview = null;
    if (tool === 'crop') {
      const sel = this.app.selection ? S.bounds(this.app.selection, this.doc.width, this.doc.height) : null;
      this.crop = sel || { x: 0, y: 0, w: this.doc.width, h: this.doc.height };
      this.constrainCrop('se');
    } else this.crop = null;
    this.requestRender();
  }

  // ------------------------------------------------------------ pointer handling
  down(e) {
    if (!this.doc) return;
    this.el.setPointerCapture(e.pointerId);
    const p = this.local(e);
    this.pointers.set(e.pointerId, p);
    if (this.ignore) return;
    if (this.pointers.size === 2) {
      if (this.action) this.cancelAction();
      this.startGesture();
      return;
    }
    if (this.pointers.size > 2) return;
    const tool = this.app.tool;
    const pan = e.button === 1 || tool === 'hand' || this.app.spaceDown;
    if (pan) {
      this.action = { kind: 'pan', sx: p.x, sy: p.y, px: this.panX, py: this.panY };
      return;
    }
    this.startTool(e, p);
  }

  move(e) {
    const p = this.local(e);
    if (e.pointerType === 'mouse') this.hover = p;
    if (this.pointers.has(e.pointerId)) this.pointers.set(e.pointerId, p);
    if (this.gesture) { this.updateGesture(); return; }
    if (this.ignore) return;
    const a = this.action;
    if (!a) {
      if (this.hover && ['brush', 'eraser'].includes(this.app.tool)) this.requestRender();
      if (this.poly) { this.poly.cursor = this.toDoc(p.x, p.y); this.requestRender(); }
      return;
    }
    if (a.longPress && Math.hypot(p.x - a.sx, p.y - a.sy) > 10) { clearTimeout(a.longPress); a.longPress = null; }
    a.moved = a.moved || Math.hypot(p.x - a.sx, p.y - a.sy) > 6;
    const events = e.getCoalescedEvents ? e.getCoalescedEvents() : [e];
    this.moveTool(a, p, e, events);
  }

  up(e, cancelled = false) {
    const p = this.local(e);
    this.pointers.delete(e.pointerId);
    if (this.gesture) {
      if (this.pointers.size < 2) { this.endGesture(); this.ignore = this.pointers.size > 0; }
      return;
    }
    if (this.ignore) { if (!this.pointers.size) this.ignore = false; return; }
    const a = this.action;
    if (!a) return;
    if (a.longPress) clearTimeout(a.longPress);
    this.action = null;
    if (cancelled) { this.cancelAction(a); return; }
    this.endTool(a, p, e);
  }

  cancelAction(a = this.action) {
    this.action = null;
    if (!a) return;
    if (a.longPress) clearTimeout(a.longPress);
    if (a.undoOnCancel) {
      this.doc.undo();
      this.doc.redoStack.pop();
      this.app.changed(false);
    }
    if (a.kind === 'crop' && a.start) this.crop = a.start;
    this.preview = null;
    this.requestRender();
  }

  // ------------------------------------------------------------ two-finger gestures
  startGesture() {
    const [a, b] = [...this.pointers.values()];
    const g = {
      mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }, dist: Math.max(1, Math.hypot(b.x - a.x, b.y - a.y)),
      ang: Math.atan2(b.y - a.y, b.x - a.x), scale: this.scale, panX: this.panX, panY: this.panY,
    };
    const l = this.doc.activeLayer;
    if (this.app.tool === 'move' && this.app.opts.pinch === 'layer' && l && !l.locked && l.visible) {
      g.layer = l;
      this.doc.pushUndo();
      this.transform = { layer: l, s: 1, rot: 0, dx: 0, dy: 0 };
      l._hide = true;
      this.doc.touch();
    }
    this.gesture = g;
  }

  updateGesture() {
    const g = this.gesture;
    const pts = [...this.pointers.values()];
    if (pts.length < 2) return;
    const [a, b] = pts;
    const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
    const ratio = Math.hypot(b.x - a.x, b.y - a.y) / g.dist;
    if (g.layer) {
      let rot = Math.atan2(b.y - a.y, b.x - a.x) - g.ang;
      const deg = rot * 180 / Math.PI;
      const snap = Math.round(deg / 90) * 90;
      if (Math.abs(deg - snap) < 4) rot = snap * Math.PI / 180;  // snap to straight angles
      Object.assign(this.transform, { s: ratio, rot, dx: (mid.x - g.mid.x) / this.scale, dy: (mid.y - g.mid.y) / this.scale });
      this.app.status(`Size ${Math.round(ratio * 100)}%  ·  Angle ${Math.round(rot * 180 / Math.PI)}°`);
    } else {
      const z = clamp(g.scale * ratio, 0.02, 32);
      const d = { x: (g.mid.x - g.panX) / g.scale, y: (g.mid.y - g.panY) / g.scale };
      this.scale = z;
      this.panX = mid.x - d.x * z;
      this.panY = mid.y - d.y * z;
      this.app.onZoom();
    }
    this.requestRender();
  }

  endGesture() {
    const g = this.gesture;
    this.gesture = null;
    if (g && g.layer) {
      const t = this.transform;
      this.transform = null;
      const l = t.layer;
      l._hide = false;
      const changed = Math.abs(t.s - 1) > 0.005 || Math.abs(t.rot) > 0.001 || Math.abs(t.dx) >= 0.5 || Math.abs(t.dy) >= 0.5;
      if (!changed) { this.doc.undo(); this.doc.redoStack.pop(); this.app.changed(false); return; }
      this.app.applyLayerTransform(l, t.s, t.rot, t.dx, t.dy);
    }
    this.requestRender();
  }

  // ------------------------------------------------------------ tools
  startTool(e, p) {
    const tool = this.app.tool;
    const d = this.toDoc(p.x, p.y);
    const a = { kind: tool, sx: p.x, sy: p.y, start: null, moved: false, d0: d, last: d, secondary: e.button === 2 };
    this.action = a;
    const pick = (secondary) => this.pick(d, secondary);

    if (tool === 'picker') { pick(a.secondary); return; }
    if ((tool === 'brush' || tool === 'fill') && e.altKey) { pick(a.secondary); a.kind = 'picker'; return; }
    if (tool === 'brush' || tool === 'fill' || tool === 'eraser') {
      // long-press = eyedropper (hold still on a color)
      a.longPress = setTimeout(() => {
        a.longPress = null;
        if (a.moved || this.action !== a) return;
        if (a.kind === 'stroke') this.cancelAction(a);
        this.action = { kind: 'picker', sx: p.x, sy: p.y, moved: false, secondary: false };
        pick(false);
        if (navigator.vibrate) navigator.vibrate(15);
      }, 550);
    }

    if (tool === 'brush' || tool === 'eraser') {
      const l = this.app.editableLayer();
      if (!l) { this.action = null; return; }
      this.doc.pushUndo();
      a.undoOnCancel = true;
      l.text = null;
      const c = this.doc.pixels(l);
      a.kind = 'stroke';
      a.erase = tool === 'eraser';
      a.layer = l;
      a.base = cloneCanvas(c);
      a.buf = newCanvas(c.width, c.height);
      a.tmp = this.app.selection ? newCanvas(c.width, c.height) : null;
      a.clip = this.app.selection ? ops.amountCanvas(S.layerWindow(this.app.selection, this.doc.width, this.doc.height, l), l.w, l.h) : null;
      a.color = a.secondary ? this.app.secondary : this.app.primary;
      this.strokeTo(a, d, d);
      return;
    }
    if (tool === 'move') {
      if (this.app.opts.autoPick || e.ctrlKey || e.metaKey) {
        const idx = this.doc.topmostLayerAt(d.x, d.y);
        if (idx != null && idx !== this.doc.active) { this.doc.active = idx; this.app.changed(false); }
      }
      const sel = this.app.selection;
      const ix = Math.floor(d.x), iy = Math.floor(d.y);
      if (sel && ix >= 0 && iy >= 0 && ix < this.doc.width && iy < this.doc.height && sel[iy * this.doc.width + ix] >= 128) {
        const l = this.app.floatSelection(e.altKey || this.app.opts.moveCopy);
        if (!l) { this.action = null; return; }
        a.layer = l; a.lx = l.x; a.ly = l.y; a.withSel = true; a.undoOnCancel = true;
        return;
      }
      const l = this.app.editableLayer();
      if (!l) { this.action = null; return; }
      this.doc.pushUndo();
      a.undoOnCancel = true;
      a.layer = l; a.lx = l.x; a.ly = l.y;
      return;
    }
    if (tool === 'rect_sel' || tool === 'ellipse_sel' || tool === 'lasso') {
      a.mode = this.app.selMode(e);
      if (tool === 'lasso') this.preview = { kind: 'lasso', pts: [d] };
      return;
    }
    if (tool === 'crop') {
      a.kind = 'crop';
      a.start = { ...this.crop };
      a.handle = this.cropHandle(p);
      if (!a.handle) a.handle = 'new';
      return;
    }
    // wand, fill, magic, text, poly act when the finger lifts (so a second finger can still zoom)
  }

  moveTool(a, p, e, events) {
    const d = this.toDoc(p.x, p.y);
    switch (a.kind) {
      case 'pan':
        this.panX = a.px + p.x - a.sx;
        this.panY = a.py + p.y - a.sy;
        this.requestRender();
        break;
      case 'picker':
        this.pick(d, a.secondary);
        break;
      case 'stroke':
        if (!a.moved) return;
        for (const ev of events) {
          const q = this.local(ev);
          const dd = this.toDoc(q.x, q.y);
          this.strokeTo(a, a.last, dd);
          a.last = dd;
        }
        break;
      case 'move': {
        if (!a.layer) return;
        a.layer.x = a.lx + Math.round(d.x - a.d0.x);
        a.layer.y = a.ly + Math.round(d.y - a.d0.y);
        this.doc.touch();
        this.requestRender();
        break;
      }
      case 'rect_sel':
      case 'ellipse_sel': {
        let x0 = a.d0.x, y0 = a.d0.y, w = d.x - x0, h = d.y - y0;
        if (e.shiftKey && a.mode === 'new' || this.app.opts.square) {
          const s = Math.max(Math.abs(w), Math.abs(h));
          w = Math.sign(w || 1) * s; h = Math.sign(h || 1) * s;
        }
        this.preview = { kind: a.kind === 'rect_sel' ? 'rect' : 'ellipse', r: { x: Math.min(x0, x0 + w), y: Math.min(y0, y0 + h), w: Math.abs(w), h: Math.abs(h) } };
        this.requestRender();
        break;
      }
      case 'lasso':
        if (this.preview) this.preview.pts.push(d);
        this.requestRender();
        break;
      case 'crop':
        this.dragCrop(a, d);
        break;
      default:
        break;
    }
  }

  endTool(a, p, e) {
    const d = this.toDoc(p.x, p.y);
    const tap = !a.moved;
    switch (a.kind) {
      case 'stroke':
        this.app.changed();
        break;
      case 'move':
        if (a.withSel && a.layer && this.app.selection) {
          const dx = a.layer.x - a.lx, dy = a.layer.y - a.ly;
          if (dx || dy) this.app.setSelection(S.shift(this.app.selection, this.doc.width, this.doc.height, dx, dy), true);
        }
        if (tap && !a.withSel) { this.doc.undo(); this.doc.redoStack.pop(); }
        this.app.changed();
        break;
      case 'rect_sel':
      case 'ellipse_sel': {
        const pr = this.preview;
        this.preview = null;
        if (tap || !pr || pr.r.w < 1 || pr.r.h < 1) {
          if (a.mode === 'new') this.app.setSelection(null);
          this.requestRender();
          return;
        }
        const W = this.doc.width, H = this.doc.height;
        const r = { x: Math.round(pr.r.x), y: Math.round(pr.r.y), w: Math.round(pr.r.w), h: Math.round(pr.r.h) };
        this.app.applySelection(pr.kind === 'rect' ? S.rectMask(W, H, r) : S.ellipseMask(W, H, r), a.mode);
        break;
      }
      case 'lasso': {
        const pts = this.preview ? this.preview.pts : [];
        this.preview = null;
        if (tap || pts.length < 3) { if (a.mode === 'new' && tap) this.app.setSelection(null); this.requestRender(); return; }
        this.app.applySelection(S.polygonMask(this.doc.width, this.doc.height, pts), a.mode);
        break;
      }
      case 'crop':
        if (a.handle === 'new' && tap) this.crop = a.start;
        this.requestRender();
        break;
      case 'poly':
        if (!tap) return;
        if (!this.poly) this.poly = { pts: [d], mode: this.app.selMode(e), cursor: d };
        else {
          const f = this.toScreen(this.poly.pts[0].x, this.poly.pts[0].y);
          if (this.poly.pts.length >= 3 && Math.hypot(f.x - p.x, f.y - p.y) < 24) { this.finishPoly(); return; }
          this.poly.pts.push(d);
        }
        this.app.refreshOptions();
        this.requestRender();
        break;
      case 'wand': {
        if (!tap) return;
        const l = this.doc.activeLayer;
        if (!l) return;
        this.app.applySelection(S.wandMask(this.doc.width, this.doc.height, l, Math.floor(d.x), Math.floor(d.y),
          this.app.opts.tolerance, this.app.opts.contiguous), this.app.selMode(e));
        break;
      }
      case 'fill':
      case 'magic': {
        if (!tap) return;
        const l = this.app.editableLayer();
        if (!l) return;
        const x = Math.floor(d.x) - l.x, y = Math.floor(d.y) - l.y;
        if (x < 0 || y < 0 || x >= l.w || y >= l.h) { this.app.toast('Tap inside the selected layer'); return; }
        const limit = this.app.selection ? S.layerWindow(this.app.selection, this.doc.width, this.doc.height, l) : null;
        this.doc.pushUndo();
        l.text = null;
        const out = a.kind === 'fill'
          ? ops.floodFill(l.canvas, x, y, a.secondary ? this.app.secondary : this.app.primary, this.app.opts.tolerance, this.app.opts.contiguous, limit)
          : ops.eraseRegion(l.canvas, x, y, this.app.opts.tolerance, this.app.opts.contiguous, limit);
        this.doc.setPixels(l, out);
        this.app.changed();
        if (a.kind === 'magic') this.app.toast('Erased that color. Raise Tolerance to remove more.');
        break;
      }
      case 'text': {
        if (!tap) return;
        let idx = -1;
        const act = this.doc.activeLayer;
        if (act && act.text && act.visible && act.contains(d.x, d.y)) idx = this.doc.active;
        else {
          for (let i = this.doc.layers.length - 1; i >= 0; i--) {
            const l = this.doc.layers[i];
            if (l.text && l.visible && l.contains(d.x, d.y)) { idx = i; break; }
          }
        }
        this.app.textAt(Math.round(d.x), Math.round(d.y), idx);
        break;
      }
      default:
        break;
    }
    this.requestRender();
  }

  finishPoly() {
    const p = this.poly;
    this.poly = null;
    if (p && p.pts.length >= 3) this.app.applySelection(S.polygonMask(this.doc.width, this.doc.height, p.pts), p.mode);
    this.app.refreshOptions();
    this.requestRender();
  }

  cancelPoly() {
    this.poly = null;
    this.app.refreshOptions();
    this.requestRender();
  }

  pick(d, secondary) {
    const x = Math.floor(d.x), y = Math.floor(d.y);
    if (x < 0 || y < 0 || x >= this.doc.width || y >= this.doc.height) return;
    const px = this.composite().getContext('2d').getImageData(x, y, 1, 1).data;
    if (!px[3]) return;
    this.app.setColor(rgbToHex(px[0], px[1], px[2]), secondary);
  }

  strokeTo(a, from, to) {
    const l = a.layer;
    const g = a.buf.getContext('2d');
    const size = this.app.opts.brushSize;
    g.strokeStyle = g.fillStyle = a.color;
    g.lineCap = 'round';
    g.lineJoin = 'round';
    g.lineWidth = size;
    const fx = from.x - l.x, fy = from.y - l.y, tx = to.x - l.x, ty = to.y - l.y;
    if (fx === tx && fy === ty) {
      g.beginPath(); g.arc(fx, fy, size / 2, 0, Math.PI * 2); g.fill();
    } else {
      g.beginPath(); g.moveTo(fx, fy); g.lineTo(tx, ty); g.stroke();
    }
    let src = a.buf;
    if (a.clip) {  // keep the paint inside the selection
      const tg = a.tmp.getContext('2d');
      tg.globalCompositeOperation = 'copy';
      tg.drawImage(a.buf, 0, 0);
      tg.globalCompositeOperation = 'destination-in';
      tg.drawImage(a.clip, 0, 0);
      tg.globalCompositeOperation = 'source-over';
      src = a.tmp;
    }
    const lg = l.canvas.getContext('2d');
    lg.globalCompositeOperation = 'copy';
    lg.globalAlpha = 1;
    lg.drawImage(a.base, 0, 0);
    lg.globalCompositeOperation = a.erase ? 'destination-out' : 'source-over';
    lg.globalAlpha = this.app.opts.brushOpacity;
    lg.drawImage(src, 0, 0);
    lg.globalAlpha = 1;
    lg.globalCompositeOperation = 'source-over';
    this.doc.touch();
    this.requestRender();
  }

  // ------------------------------------------------------------ crop box
  cropHandle(p) {
    const c = this.crop;
    if (!c) return null;
    const a = this.toScreen(c.x, c.y), b = this.toScreen(c.x + c.w, c.y + c.h);
    const near = (v, t) => Math.abs(v - t) < HANDLE;
    const inX = p.x > a.x - HANDLE && p.x < b.x + HANDLE, inY = p.y > a.y - HANDLE && p.y < b.y + HANDLE;
    const n = near(p.y, a.y) && inX, s = near(p.y, b.y) && inX, w = near(p.x, a.x) && inY, e = near(p.x, b.x) && inY;
    if (n && w) return 'nw'; if (n && e) return 'ne'; if (s && w) return 'sw'; if (s && e) return 'se';
    if (n) return 'n'; if (s) return 's'; if (w) return 'w'; if (e) return 'e';
    if (p.x > a.x && p.x < b.x && p.y > a.y && p.y < b.y) return 'move';
    return null;
  }

  dragCrop(a, d) {
    const s = a.start, dx = d.x - a.d0.x, dy = d.y - a.d0.y;
    let x0 = s.x, y0 = s.y, x1 = s.x + s.w, y1 = s.y + s.h;
    const h = a.handle;
    if (h === 'move') {
      const W = this.doc.width, H = this.doc.height;
      const nx = clamp(s.x + dx, 0, Math.max(0, W - s.w)), ny = clamp(s.y + dy, 0, Math.max(0, H - s.h));
      this.crop = { x: Math.round(nx), y: Math.round(ny), w: s.w, h: s.h };
      this.requestRender();
      return;
    }
    if (h === 'new') { x0 = a.d0.x; y0 = a.d0.y; x1 = d.x; y1 = d.y; }
    else {
      if (h.includes('w')) x0 += dx;
      if (h.includes('e')) x1 += dx;
      if (h.includes('n')) y0 += dy;
      if (h.includes('s')) y1 += dy;
    }
    const nx0 = Math.min(x0, x1), ny0 = Math.min(y0, y1);
    this.crop = { x: nx0, y: ny0, w: Math.abs(x1 - x0), h: Math.abs(y1 - y0) };
    const anchor = h === 'new' ? ((d.x >= a.d0.x ? 'e' : 'w') + (d.y >= a.d0.y ? 's' : 'n')) : h;
    this.constrainCrop(anchor);
    this.requestRender();
  }

  constrainCrop(handle = 'se') {
    const c = this.crop, W = this.doc.width, H = this.doc.height;
    let { x, y, w, h } = c;
    const ratio = this.app.cropRatio();
    if (ratio) {
      if (handle === 'n' || handle === 's') w = h * ratio;
      else if (handle === 'e' || handle === 'w') h = w / ratio;
      else if (w / ratio > h) h = w / ratio; else w = h * ratio;
      if (handle.includes('w')) x = c.x + c.w - w;
      if (handle.includes('n')) y = c.y + c.h - h;
    }
    // keep inside the picture
    if (x < 0) { if (ratio) { const k = (w + x) / w; w *= k; h *= k; } else w += x; x = 0; }
    if (y < 0) { if (ratio) { const k = (h + y) / h; w *= k; h *= k; } else h += y; y = 0; }
    if (x + w > W) { if (ratio) { const k = (W - x) / w; w *= k; h *= k; } else w = W - x; }
    if (y + h > H) { if (ratio) { const k = (H - y) / h; w *= k; h *= k; } else h = H - y; }
    if (ratio && handle.includes('w')) x = c.x + c.w - w;
    if (ratio && handle.includes('n')) y = c.y + c.h - h;
    this.crop = { x: Math.round(clamp(x, 0, W - 1)), y: Math.round(clamp(y, 0, H - 1)), w: Math.max(1, Math.round(w)), h: Math.max(1, Math.round(h)) };
  }

  // ------------------------------------------------------------ drawing the screen
  composite() {
    const key = this.doc.videoClips.length ? `${this.doc.version}|${this.doc.videoTime}|${this.videoTick || 0}` : this.doc.version;
    if (this._cache.v !== key || !this._cache.c) {
      const hidden = this.doc.layers.filter((l) => l._hide);
      const saved = hidden.map((l) => l.visible);
      hidden.forEach((l) => { l.visible = false; });
      this._cache = { v: key, c: this.doc.composite(null, 1, this._cache.c && this._cache.c.width === this.doc.width && this._cache.c.height === this.doc.height ? this._cache.c : null) };
      hidden.forEach((l, i) => { l.visible = saved[i]; });
    }
    return this._cache.c;
  }

  requestRender() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = 0; this.render(); });
  }

  render() {
    const g = this.g, doc = this.doc, k = this.dpr;
    if (!doc) return;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.fillStyle = '#28282b';
    g.fillRect(0, 0, this.el.width, this.el.height);
    const x0 = this.panX * k, y0 = this.panY * k, w = doc.width * this.scale * k, h = doc.height * this.scale * k;
    g.fillStyle = this.pattern;
    g.save();
    g.translate(x0, y0);
    g.fillRect(0, 0, w, h);
    g.restore();
    g.setTransform(this.scale * k, 0, 0, this.scale * k, x0, y0);
    g.imageSmoothingEnabled = this.scale < 2;
    g.imageSmoothingQuality = 'high';
    g.drawImage(this.composite(), 0, 0);
    if (this.transform) {
      const t = this.transform, l = t.layer;
      const cx = l.x + l.w / 2 + t.dx, cy = l.y + l.h / 2 + t.dy;
      g.save();
      g.translate(cx, cy);
      g.rotate(t.rot);
      g.scale(t.s, t.s);
      g.globalAlpha = l.opacity;
      g.drawImage(l.canvas, -l.w / 2, -l.h / 2);
      g.restore();
    }
    const px = 1 / this.scale;
    g.lineWidth = px;
    g.strokeStyle = 'rgba(0,0,0,0.6)';
    g.strokeRect(-px / 2, -px / 2, doc.width + px, doc.height + px);

    const l = doc.activeLayer;
    if (this.app.tool === 'move' && l && !this.transform) {
      g.setLineDash([5 * px, 4 * px]);
      g.strokeStyle = '#29b6f6';
      g.lineWidth = 1.5 * px;
      g.strokeRect(l.x, l.y, l.w, l.h);
      g.setLineDash([]);
    }
    // selection outline (marching ants)
    if (this.app.selOutline) {
      g.lineWidth = px * 1.2;
      g.strokeStyle = '#fff';
      g.setLineDash([]);
      g.stroke(this.app.selOutline);
      g.strokeStyle = '#000';
      g.setLineDash([4 * px, 4 * px]);
      g.lineDashOffset = this.ants * px;
      g.stroke(this.app.selOutline);
      g.setLineDash([]);
      g.lineDashOffset = 0;
    }
    // selection being drawn
    g.strokeStyle = '#29b6f6';
    g.fillStyle = 'rgba(41,182,246,0.15)';
    g.lineWidth = 1.5 * px;
    g.setLineDash([5 * px, 4 * px]);
    const pv = this.preview;
    if (pv && pv.kind === 'rect') { g.fillRect(pv.r.x, pv.r.y, pv.r.w, pv.r.h); g.strokeRect(pv.r.x, pv.r.y, pv.r.w, pv.r.h); }
    if (pv && pv.kind === 'ellipse') {
      g.beginPath();
      g.ellipse(pv.r.x + pv.r.w / 2, pv.r.y + pv.r.h / 2, pv.r.w / 2, pv.r.h / 2, 0, 0, Math.PI * 2);
      g.fill(); g.stroke();
    }
    if (pv && pv.kind === 'lasso' && pv.pts.length > 1) {
      g.beginPath();
      pv.pts.forEach((q, i) => (i ? g.lineTo(q.x, q.y) : g.moveTo(q.x, q.y)));
      g.closePath(); g.fill(); g.stroke();
    }
    if (this.poly) {
      const pts = [...this.poly.pts, this.poly.cursor].filter(Boolean);
      g.beginPath();
      pts.forEach((q, i) => (i ? g.lineTo(q.x, q.y) : g.moveTo(q.x, q.y)));
      g.stroke();
      g.setLineDash([]);
      g.fillStyle = '#fff';
      g.strokeStyle = '#000';
      for (const q of this.poly.pts) { g.beginPath(); g.arc(q.x, q.y, 5 * px, 0, Math.PI * 2); g.fill(); g.stroke(); }
    }
    g.setLineDash([]);
    g.setTransform(1, 0, 0, 1, 0, 0);

    if (this.crop) this.renderCrop(g, k);

    // brush size circle (mouse hover, or while painting)
    const tool = this.app.tool;
    const pt = this.action && this.action.kind === 'stroke' ? null : this.hover;
    if ((tool === 'brush' || tool === 'eraser') && (pt || this.app.showBrushSize)) {
      const c = pt || { x: this.cssW / 2, y: this.cssH / 2 };
      const r = Math.max(1, (this.app.opts.brushSize * this.scale) / 2) * k;
      g.lineWidth = k;
      g.strokeStyle = 'rgba(0,0,0,0.8)';
      g.beginPath(); g.arc(c.x * k, c.y * k, r, 0, Math.PI * 2); g.stroke();
      g.strokeStyle = 'rgba(255,255,255,0.9)';
      g.beginPath(); g.arc(c.x * k, c.y * k, r + k, 0, Math.PI * 2); g.stroke();
    }
  }

  renderCrop(g, k) {
    const c = this.crop;
    const a = this.toScreen(c.x, c.y), b = this.toScreen(c.x + c.w, c.y + c.h);
    const ax = a.x * k, ay = a.y * k, bx = b.x * k, by = b.y * k, W = this.el.width, H = this.el.height;
    g.fillStyle = 'rgba(0,0,0,0.55)';
    g.fillRect(0, 0, W, ay);
    g.fillRect(0, by, W, H - by);
    g.fillRect(0, ay, ax, by - ay);
    g.fillRect(bx, ay, W - bx, by - ay);
    g.strokeStyle = '#fff';
    g.lineWidth = 1.5 * k;
    g.strokeRect(ax, ay, bx - ax, by - ay);
    g.strokeStyle = 'rgba(255,255,255,0.4)';
    g.lineWidth = k;
    for (const t of [1 / 3, 2 / 3]) {
      g.beginPath(); g.moveTo(ax + (bx - ax) * t, ay); g.lineTo(ax + (bx - ax) * t, by); g.stroke();
      g.beginPath(); g.moveTo(ax, ay + (by - ay) * t); g.lineTo(bx, ay + (by - ay) * t); g.stroke();
    }
    // corner handles
    g.strokeStyle = '#fff';
    g.lineWidth = 4 * k;
    const L = Math.min(22 * k, (bx - ax) / 3, (by - ay) / 3);
    for (const [x, y, sx, sy] of [[ax, ay, 1, 1], [bx, ay, -1, 1], [ax, by, 1, -1], [bx, by, -1, -1]]) {
      g.beginPath(); g.moveTo(x, y + sy * L); g.lineTo(x, y); g.lineTo(x + sx * L, y); g.stroke();
    }
    g.font = `${12 * k}px sans-serif`;
    g.fillStyle = '#fff';
    g.fillText(`${c.w} × ${c.h}`, ax + 4 * k, Math.max(14 * k, ay - 6 * k));
  }
}

export function transformLayerCanvas(layer, s, rot) {
  // the layer drawn scaled + rotated around its center; returns {canvas, dx, dy} where dx/dy move the top-left
  const w = layer.w * s, h = layer.h * s;
  const cos = Math.abs(Math.cos(rot)), sin = Math.abs(Math.sin(rot));
  const bw = Math.max(1, Math.ceil(w * cos + h * sin)), bh = Math.max(1, Math.ceil(w * sin + h * cos));
  const c = newCanvas(bw, bh);
  const g = c.getContext('2d');
  g.imageSmoothingQuality = 'high';
  g.translate(bw / 2, bh / 2);
  g.rotate(rot);
  g.drawImage(layer.canvas, -w / 2, -h / 2, w, h);
  return { canvas: c, dx: (layer.w - bw) / 2, dy: (layer.h - bh) / 2 };
}

export { renderText };
