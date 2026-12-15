// CORE E EDITOR for Android - commands (ported from the desktop app) + files, menus and Android hooks.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { App, store, TOOL, CROP_RATIOS, DELAYS, LOOPS, NEW_PRESETS, APP_NAME, APP_VERSION, COPYRIGHT } from './app.js';
import { Doc, Layer } from './doc.js';
import { transformLayerCanvas } from './view.js';
import * as ops from './ops.js';
import * as S from './selection.js';
import * as F from './files.js';
import * as A from './anim.js';
import * as AU from './audio.js';
import * as V from './video.js';
import './strip.js';
import { renderText, DEFAULT_TEXT, BUILTIN_FONTS } from './text.js';
import {
  h, toast, hint, openSheet, closeTopSheet, sheetOpen, closeAllSheets, ask, choose, confirmSheet,
  progressSheet, pickColor, menuItem, icon, field,
} from './ui.js';
import {
  $, newCanvas, cloneCanvas, filledCanvas, getData, clamp, normHex, baseName, fileExt, trimCanvas,
  scaleCanvas, nextFrame, escapeHtml, fitLimits,
} from './util.js';

const busy = async (msg, fn) => {
  hint(msg, 60000);
  await nextFrame(); await nextFrame();
  try { return await fn(); } finally { hint('', 1); }
};

Object.assign(App.prototype, {
  // ================================================================== basics
  editableLayer() {
    const l = this.doc.activeLayer;
    if (!l) return null;
    if (l.locked) { toast(`"${l.name}" is locked - unlock it in Layers`); return null; }
    if (!l.visible) { toast(`"${l.name}" is hidden - show it to edit`); return null; }
    return l;
  },

  undo() {
    if (this.playing) this.stopPlay();
    if (this.doc.undo()) { this.afterUndo(); hint('Undo'); } else hint('Nothing to undo');
  },

  redo() {
    if (this.doc.redo()) { this.afterUndo(); hint('Redo'); }
  },

  afterUndo() {
    if (this.selection && this.selection.length !== this.doc.width * this.doc.height) this.setSelection(null);
    if (this.view.crop) this.view.setTool('crop');
    this.changed();
  },

  setDocument(doc) {
    this.stopPlay();
    if (this.doc && this.doc !== doc) V.forget();
    this.doc = doc;
    this.setSelection(null);
    this.selFrames.clear();
    this.view._cache = { v: -1, c: null };
    this.view.setTool(this.tool);
    this.view.fit();
    this.changed(false);
    if (doc.animated) this.toggleAnimBar(true);
    // strip pictures for a project's videos
    const sids = Object.keys(doc.usedVideoSources());
    if (sids.length) (async () => { for (const sid of sids) { await V.makeThumbs(doc, sid).catch(() => {}); if (this.vstrip) this.vstrip.draw(); } this.showVideoTime(); })();
  },

  commit(msg) {
    this.doc.touch();
    this.changed();
    if (msg) toast(msg);
  },

  // ================================================================== layers
  newLayer() { this.doc.pushUndo(); this.doc.addBlankLayer(); this.commit(); },

  deleteLayer() { this.doc.pushUndo(); this.doc.deleteLayer(this.doc.active); this.commit('Layer deleted (Undo brings it back)'); },

  duplicateLayer() { this.doc.pushUndo(); this.doc.duplicateLayer(this.doc.active); this.commit(); },

  moveLayer(delta) { this.doc.pushUndo(); this.doc.moveLayer(this.doc.active, delta); this.commit(); },

  mergeDown() {
    if (this.doc.active === 0) { toast('Nothing below this layer to merge into'); return; }
    this.doc.pushUndo(); this.doc.mergeDown(this.doc.active); this.commit();
  },

  flatten() { this.doc.pushUndo(); this.doc.flatten(); this.commit('Flattened into one layer'); },

  centerLayer() {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    l.x = Math.round((this.doc.width - l.w) / 2); l.y = Math.round((this.doc.height - l.h) / 2);
    this.commit();
  },

  fitLayer() {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    const s = Math.min(this.doc.width / l.w, this.doc.height / l.h);
    if (l.text) { l.text.size = Math.max(4, Math.round(l.text.size * s)); this.doc.setPixels(l, renderText(l.text)); }
    else this.doc.setPixels(l, scaleCanvas(l.canvas, Math.max(1, Math.round(l.w * s)), Math.max(1, Math.round(l.h * s))));
    l.x = Math.round((this.doc.width - l.w) / 2); l.y = Math.round((this.doc.height - l.h) / 2);
    this.commit();
  },

  /** Resize/rotate a layer around its center. Undo must already be pushed. dx, dy also move it (this frame only). */
  applyLayerTransform(l, s, rot, dx = 0, dy = 0) {
    const ow = l.w, oh = l.h;
    if (l.text && Math.abs(rot) < 0.01) {
      l.text = { ...l.text, size: Math.max(4, Math.round(l.text.size * s)) };
      this.doc.setPixels(l, renderText(l.text));
    } else {
      const t = transformLayerCanvas(l, s, rot);
      this.doc.setPixels(l, t.canvas);
      l.text = null;
    }
    this.doc.shiftLayerEverywhere(l, (ow - l.w) / 2, (oh - l.h) / 2);
    l.x = Math.round(l.x + dx); l.y = Math.round(l.y + dy);
    this.commit();
  },

  async scaleLayer() {
    const l = this.editableLayer(); if (!l) return;
    const v = await ask('Resize layer', [{ key: 'p', label: 'Size', type: 'range', min: 1, max: 400, value: 100, suffix: '%' }]);
    if (!v || v.p === 100) return;
    this.doc.pushUndo();
    this.applyLayerTransform(l, v.p / 100, 0);
  },

  async rotateLayer() {
    const l = this.editableLayer(); if (!l) return;
    const v = await ask('Rotate layer', [{ key: 'a', label: 'Angle (clockwise)', type: 'range', min: -180, max: 180, value: 15, suffix: '°' }]);
    if (!v || !v.a) return;
    this.doc.pushUndo();
    this.applyLayerTransform(l, 1, (v.a * Math.PI) / 180);
  },

  flipLayer(horizontal) {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    const c = newCanvas(l.w, l.h);
    const g = c.getContext('2d');
    g.translate(horizontal ? l.w : 0, horizontal ? 0 : l.h);
    g.scale(horizontal ? -1 : 1, horizontal ? 1 : -1);
    g.drawImage(l.canvas, 0, 0);
    this.doc.setPixels(l, c);
    l.text = null;
    this.commit();
  },

  fillPrimary() {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    if (this.selection) {
      this.doc.setPixels(l, ops.blendColor(l.canvas, S.layerWindow(this.selection, this.doc.width, this.doc.height, l), this.primary));
    } else {
      const g = this.doc.pixels(l).getContext('2d');
      g.fillStyle = this.primary;
      g.fillRect(0, 0, l.w, l.h);
    }
    l.text = null;
    this.commit();
  },

  clearLayer() {
    if (this.selection) { this.deleteSelection(); return; }
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    this.doc.setPixels(l, newCanvas(l.w, l.h));
    l.text = null;
    this.commit('Layer cleared');
  },

  // ================================================================== selection: cut / copy / paste
  needSelection(what) {
    if (!this.selection) toast(`Select something first (Box, Oval, Lasso, Polygon or Magic wand), then ${what}`);
    return this.selection;
  },

  piece(layer, mask) {
    const amount = S.layerWindow(mask, this.doc.width, this.doc.height, layer);
    const kept = ops.eraseAmount(layer.canvas, amount.map((a) => 1 - a));
    const t = trimCanvas(kept);
    return t ? { canvas: t.canvas, x: layer.x + t.x, y: layer.y + t.y } : null;
  },

  async toSystemClipboard(canvas) {
    try {
      if (navigator.clipboard && window.ClipboardItem) {
        const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
      }
    } catch (e) { /* app clipboard still works */ }
  },

  copy() {
    const m = this.needSelection('Copy'); const l = this.doc.activeLayer;
    if (!m || !l) return null;
    const p = this.piece(l, m);
    if (!p) { toast(`The selected area of "${l.name}" is empty`); return null; }
    this.clip = p;
    this.toSystemClipboard(p.canvas);
    toast(`Copied ${p.canvas.width}×${p.canvas.height} - Paste puts it on a new layer`);
    return p;
  },

  cut() {
    const m = this.needSelection('Cut'); const l = this.editableLayer();
    if (!m || !l) return null;
    const p = this.piece(l, m);
    if (!p) { toast(`The selected area of "${l.name}" is empty`); return null; }
    this.clip = p;
    this.toSystemClipboard(p.canvas);
    this.doc.pushUndo();
    this.doc.setPixels(l, ops.eraseAmount(l.canvas, S.layerWindow(m, this.doc.width, this.doc.height, l)));
    l.text = null;
    this.commit(`Cut ${p.canvas.width}×${p.canvas.height} - Paste puts it back on a new layer`);
    return p;
  },

  deleteSelection() {
    const m = this.needSelection('Delete'); const l = this.editableLayer();
    if (!m || !l) return;
    this.doc.pushUndo();
    this.doc.setPixels(l, ops.eraseAmount(l.canvas, S.layerWindow(m, this.doc.width, this.doc.height, l)));
    l.text = null;
    this.commit('Deleted the selected part');
  },

  async paste() {
    if (this.clip) {
      this.doc.pushUndo();
      this.doc.addLayer(new Layer('Pasted piece', cloneCanvas(this.clip.canvas), this.clip.x, this.clip.y), this.doc.active + 1);
      this.commit('Pasted in its original spot - use Move to place it');
      return;
    }
    try {
      const items = await navigator.clipboard.read();
      for (const it of items) {
        const type = it.types.find((t) => t.startsWith('image/'));
        if (type) { const { canvas } = await F.readImage(await it.getType(type)); this.addImageLayer(canvas, 'Pasted'); return; }
      }
    } catch (e) { /* no permission / nothing there */ }
    toast('Nothing to paste - Copy or Cut something first');
  },

  cutToLayer(quiet = false) {
    const m = this.needSelection('use Cut to new layer'); const l = this.editableLayer();
    if (!m || !l) return null;
    const p = this.piece(l, m);
    if (!p) { toast(`The selected area of "${l.name}" is empty`); return null; }
    this.doc.pushUndo();
    this.doc.setPixels(l, ops.eraseAmount(l.canvas, S.layerWindow(m, this.doc.width, this.doc.height, l)));
    l.text = null;
    const nl = this.doc.addLayer(new Layer('Cut piece', p.canvas, p.x, p.y), this.doc.active + 1);
    if (!quiet) this.commit('Cut onto its own layer - drag it with Move');
    return nl;
  },

  copyToLayer(quiet = false) {
    if (!this.selection) { this.duplicateLayer(); return this.doc.activeLayer; }
    const l = this.doc.activeLayer;
    const p = l && this.piece(l, this.selection);
    if (!p) { toast('The selected area is empty'); return null; }
    this.doc.pushUndo();
    const nl = this.doc.addLayer(new Layer('Copied piece', p.canvas, p.x, p.y), this.doc.active + 1);
    if (!quiet) this.commit('Copied onto its own layer');
    return nl;
  },

  /** Move tool dragged inside a selection: lift the piece onto its own layer so it can move. */
  floatSelection(copy) {
    const l = copy ? this.copyToLayer(true) : this.cutToLayer(true);
    if (l) { this.doc.touch(); this.changed(); }
    return l;
  },

  selectAll() { this.setSelection(S.invert(null, this.doc.width, this.doc.height)); },
  selectInverse() { this.setSelection(S.invert(this.selection, this.doc.width, this.doc.height)); },
  selectLayerContent() { const l = this.doc.activeLayer; if (l) this.setSelection(S.contentMask(this.doc.width, this.doc.height, l)); },

  async featherSelection() {
    const m = this.needSelection('soften its edge'); if (!m) return;
    const v = await ask('Soften selection edge', [{ key: 'r', label: 'Soften by', type: 'range', min: 1, max: 100, value: 5, suffix: 'px' }]);
    if (v) this.setSelection(await busy('Softening…', () => S.feather(m, this.doc.width, this.doc.height, v.r)));
  },

  cropToSelection() {
    const m = this.needSelection('crop to it'); if (!m) return;
    const W = this.doc.width, H = this.doc.height;
    const r = S.bounds(m, W, H);
    this.doc.pushUndo();
    this.doc.crop(r.x, r.y, r.w, r.h);
    this.finishCrop(`Cropped to the selection (${r.w}×${r.h})`, m, r, W, H);
  },

  // ================================================================== crop / image
  applyCrop() {
    const c = this.view.crop;
    if (!c || c.w < 2 || c.h < 2) return;
    const m = this.selection;
    const oldW = this.doc.width, oldH = this.doc.height;
    this.doc.pushUndo();
    this.doc.crop(c.x, c.y, c.w, c.h);
    this.finishCrop(`Cropped to ${c.w}×${c.h}`, m, c, oldW, oldH);
  },

  finishCrop(msg, mask, r, oldW = null, oldH = null) {
    const W = oldW ?? this.doc.width, H = oldH ?? this.doc.height;
    this.setSelection(mask && mask.length === W * H ? S.crop(mask, W, H, r) : null, true);
    this.view._cache = { v: -1, c: null };
    this.view.setTool(this.tool);
    this.view.fit();
    this.commit(msg);
  },

  cropToLayer() {
    const l = this.doc.activeLayer; if (!l) return;
    const t = trimCanvas(l.canvas);
    if (!t) { toast('That layer is empty'); return; }
    const W = this.doc.width, H = this.doc.height, m = this.selection;
    const r = { x: l.x + t.x, y: l.y + t.y, w: t.canvas.width, h: t.canvas.height };
    this.doc.pushUndo();
    this.doc.crop(r.x, r.y, r.w, r.h);
    this.finishCrop('Cropped to the layer', m, r, W, H);
  },

  async resizeImage() {
    const d = this.doc;
    const v = await ask('Resize picture', [
      { key: 'w', label: 'New width (height keeps the shape)', type: 'number', min: 1, max: 8000, value: d.width, suffix: 'px' },
    ]);
    if (!v || v.w === d.width) return;
    const s = v.w / d.width;
    const nh = Math.max(1, Math.round(d.height * s));
    if (fitLimits(v.w, nh) < 1) { toast('That is too big for a phone - try a smaller size'); return; }
    d.pushUndo();
    await busy('Resizing…', () => {
      d.mapPositions((l, x, y) => [x * s, y * s]);
      for (const l of d.layers) {
        if (l.text) { l.text = { ...l.text, size: Math.max(4, Math.round(l.text.size * s)) }; d.setPixels(l, renderText(l.text)); }
        else d.setPixels(l, scaleCanvas(l.canvas, Math.max(1, Math.round(l.w * s)), Math.max(1, Math.round(l.h * s))));
      }
      d.width = Math.round(v.w); d.height = nh;
    });
    this.setSelection(null);
    this.view.fit();
    this.commit();
  },

  async canvasSize() {
    const d = this.doc;
    const v = await ask('Canvas size', [
      { key: 'w', label: 'Width', type: 'number', min: 1, max: 8000, value: d.width, suffix: 'px' },
      { key: 'h', label: 'Height', type: 'number', min: 1, max: 8000, value: d.height, suffix: 'px' },
    ], { note: 'Adds or trims space around the picture, keeping it centered.' });
    if (!v) return;
    d.pushUndo();
    const dx = Math.round((v.w - d.width) / 2), dy = Math.round((v.h - d.height) / 2);
    d.mapPositions((l, x, y) => [x + dx, y + dy]);
    d.width = Math.round(v.w); d.height = Math.round(v.h);
    this.setSelection(null);
    this.view.fit();
    this.commit();
  },

  rotateImage(deg) {
    const d = this.doc;
    d.pushUndo();
    const W = d.width, H = d.height;
    d.mapPositions((l, x, y) => (deg === 90 ? [H - (y + l.h), x] : [y, W - (x + l.w)]));
    for (const l of d.layers) {
      const c = newCanvas(l.h, l.w);
      const g = c.getContext('2d');
      g.translate(c.width / 2, c.height / 2);
      g.rotate((deg * Math.PI) / 180);
      g.drawImage(l.canvas, -l.w / 2, -l.h / 2);
      d.setPixels(l, c);
      l.text = null;
    }
    d.width = H; d.height = W;
    this.setSelection(null);
    this.view.fit();
    this.commit();
  },

  flipImage(horizontal) {
    const d = this.doc;
    d.pushUndo();
    d.mapPositions((l, x, y) => (horizontal ? [d.width - (x + l.w), y] : [x, d.height - (y + l.h)]));
    for (const l of d.layers) {
      const c = newCanvas(l.w, l.h);
      const g = c.getContext('2d');
      g.translate(horizontal ? l.w : 0, horizontal ? 0 : l.h);
      g.scale(horizontal ? -1 : 1, horizontal ? 1 : -1);
      g.drawImage(l.canvas, 0, 0);
      d.setPixels(l, c);
      l.text = null;
    }
    this.setSelection(null);
    this.commit();
  },

  // ================================================================== text
  async textAt(x, y, idx) {
    if (idx >= 0) { this.doc.active = idx; this.changed(false); this.editText(); return; }
    const props = await this.textDialog({ ...this.lastText, color: this.primary, text: this.lastText.text || 'Your text' }, 'Add text');
    if (!props || !props.text.trim()) return;
    this.lastText = { ...props };
    store.set('lastText', this.lastText);
    this.doc.pushUndo();
    const c = renderText(props);
    const pad = Math.max(2, Math.floor(props.size / 5));
    const l = new Layer(props.text.split('\n')[0].slice(0, 24) || 'Text', c, x - pad, y - pad - Math.floor(props.size / 2));
    l.text = props;
    this.doc.addLayer(l, this.doc.layers.length);
    this.commit('Text added - drag it with Move, tap it with Text to change it');
  },

  async editText() {
    const l = this.doc.activeLayer;
    if (!l || !l.text) { toast('The selected layer is not a text layer'); return; }
    const props = await this.textDialog(l.text, 'Edit text');
    if (!props) return;
    this.doc.pushUndo();
    const cx = l.x + l.w / 2, oldW = l.w;
    l.text = props;
    this.doc.setPixels(l, renderText(props));
    if (props.align === 'center') l.x = Math.round(cx - l.w / 2);
    else if (props.align === 'right') l.x = Math.round(l.x + oldW - l.w);
    l.name = props.text.split('\n')[0].slice(0, 24) || 'Text';
    this.lastText = { ...props };
    store.set('lastText', this.lastText);
    this.commit();
  },

  textDialog(start, title) {
    return new Promise((resolve) => {
      const p = { ...DEFAULT_TEXT, ...start };
      const prev = h('div', { class: 'textprev' });
      const draw = () => { prev.innerHTML = ''; if (p.text.trim()) prev.append(renderText({ ...p, size: Math.min(p.size, 72) })); };
      const get = {};
      const fonts = [...BUILTIN_FONTS, ...this.userFonts.map((f) => [f, f + ' (imported)'])];
      if (!fonts.find(([v]) => v === p.family)) fonts.push([p.family, p.family]);
      const body = h('div', {},
        field({ key: 'text', label: 'Text', type: 'textarea', value: p.text, onInput: (v) => { p.text = v; draw(); } }, get),
        prev,
        field({ key: 'family', label: 'Font', type: 'select', value: p.family, options: fonts, onInput: (v) => { p.family = v; draw(); } }, get),
        h('button', { class: 'chip', html: icon('file-down') + 'Import a font file (.ttf / .otf)', onclick: async () => {
          const name = await this.importFont();
          if (name) { p.family = name; s.close(); resolve(await this.textDialog(p, title)); }
        } }),
        field({ key: 'size', label: 'Size', type: 'range', min: 6, max: 600, value: p.size, suffix: 'px', onInput: (v) => { p.size = v; draw(); } }, get),
        h('div', { class: 'row' }, ...['bold', 'italic', 'underline', 'shadow'].map((k) => h('button', {
          class: 'chip' + (p[k] ? ' on' : ''), onclick: (e) => { p[k] = !p[k]; e.currentTarget.classList.toggle('on', p[k]); draw(); },
          html: (k !== 'shadow' ? icon(k) : '') + k[0].toUpperCase() + k.slice(1),
        }))),
        field({ key: 'align', label: 'Align', type: 'segmented', value: p.align, options: [['left', 'Left'], ['center', 'Center'], ['right', 'Right']], onInput: (v) => { p.align = v; draw(); } }, get),
        field({ key: 'color', label: 'Color', type: 'color', value: p.color, onInput: (v) => { p.color = v; draw(); } }, get),
        field({ key: 'outline', label: 'Outline thickness', type: 'range', min: 0, max: 40, value: p.outline, suffix: 'px', onInput: (v) => { p.outline = v; draw(); } }, get),
        field({ key: 'outline_color', label: 'Outline color', type: 'color', value: p.outline_color, onInput: (v) => { p.outline_color = v; draw(); } }, get),
      );
      let result = null;
      const s = openSheet({
        title, body,
        buttons: [{ label: 'Cancel' }, { label: 'Done', kind: 'primary', onClick: () => { result = { ...p, size: Math.round(p.size), outline: Math.round(p.outline) }; } }],
        onClose: () => resolve(result),
      });
      draw();
      document.fonts && document.fonts.ready.then(draw);
    });
  },

  async loadFonts() {
    const list = await F.fontsAll();
    for (const f of list || []) {
      try {
        const face = new FontFace(f.name, f.bytes);
        await face.load();
        document.fonts.add(face);
        if (!this.userFonts.includes(f.name)) this.userFonts.push(f.name);
      } catch (e) { /* skip a broken font */ }
    }
  },

  importFont() {
    return new Promise((resolve) => {
      this.pickFile('#fAny', '', async ([file]) => {
        try {
          const bytes = await file.arrayBuffer();
          const name = baseName(file.name).replace(/[-_]+/g, ' ').trim() || 'My font';
          const face = new FontFace(name, bytes);
          await face.load();
          document.fonts.add(face);
          await F.fontPut(name, bytes);
          if (!this.userFonts.includes(name)) this.userFonts.push(name);
          toast(`Font "${name}" added - pick it in the Text tool`);
          resolve(name);
        } catch (e) {
          toast("That file isn't a font CORE E EDITOR can use (.ttf, .otf, .woff)");
          resolve(null);
        }
      }, () => resolve(null));
    });
  },

  // ================================================================== backgrounds
  isPlainBackground(l) {
    if (l.text || l.x > 0 || l.y > 0 || l.x + l.w < this.doc.width || l.y + l.h < this.doc.height) return false;
    const d = getData(l.canvas).data;
    if (d[3] !== 255) return false;
    for (let p = 4; p < d.length; p += 4) if (d[p] !== d[0] || d[p + 1] !== d[1] || d[p + 2] !== d[2] || d[p + 3] !== 255) return false;
    return true;
  },

  insertBottom(name, canvas) {
    const d = this.doc;
    d.pushUndo();
    const l = new Layer(name, canvas);
    if (this.isPlainBackground(d.layers[0])) {  // a plain one-color background gets swapped out
      d.layers[0] = l;
      d.active = 0;
      d.touch();
      this.commit(name + ' replaced the plain background');
    } else {
      d.addLayer(l, 0);
      this.commit(name + ' added behind everything');
    }
    return l;
  },

  addSolidBackground(color = this.primary) {
    this.insertBottom('Background ' + color, filledCanvas(this.doc.width, this.doc.height, color));
  },

  async addBackgroundColor() {
    const c = await pickColor(this.primary, 'Background color');
    if (c) this.addSolidBackground(c);
  },

  addGradientBackground(kind) {
    this.insertBottom('Gradient', ops.gradientCanvas(this.doc.width, this.doc.height, this.primary, this.secondary, kind));
  },

  async addNoiseBackground() {
    const v = await ask('Texture background', [{ key: 'a', label: 'Grain (uses the main color)', type: 'range', min: 1, max: 120, value: 30 }]);
    if (v) this.insertBottom('Texture', await busy('Making texture…', () => ops.noiseTexture(this.doc.width, this.doc.height, this.primary, v.a)));
  },

  addBackgroundImage() {
    this.pickFile('#fLayer', 'image/*', async ([f]) => {
      const { canvas } = await F.readImage(f);
      this.insertBottom('BG ' + baseName(f.name), ops.coverCanvas(canvas, this.doc.width, this.doc.height));
    });
  },

  async addBlurredBackground() {
    const l = this.doc.activeLayer;
    const v = await ask('Blurred photo background', [{ key: 'r', label: 'Blur', type: 'range', min: 1, max: 150, value: 25 }],
      { note: 'Uses the selected layer, scaled to fill the picture and blurred.' });
    if (v) this.insertBottom('Blurred BG', await busy('Blurring…', () => ops.blurredCover(l ? l.canvas : this.doc.composite(), this.doc.width, this.doc.height, v.r)));
  },

  addPaintBackground() {
    this.doc.pushUndo();
    this.doc.addLayer(new Layer('Paint BG', newCanvas(this.doc.width, this.doc.height)), 0);
    this.commit('Empty background layer added - paint on it with Brush and Fill');
    this.selectTool('brush');
  },

  transparentBackground() {
    if (this.doc.layers.length === 1) {
      toast('Only one layer - use Remove background, then save as PNG to keep it see-through', 4500);
      return;
    }
    this.doc.pushUndo();
    this.doc.layers[0].visible = false;
    this.commit('Bottom layer hidden - save as PNG, GIF, WEBP or TIFF to keep it see-through');
  },

  async removeBgSmart() {
    const l = this.editableLayer(); if (!l) return;
    const prog = progressSheet('Removing background', false);
    prog.set(0.15, 'Loading the cut-out engine (first time takes a few seconds)…');
    try {
      await ops.loadOpenCV();
      prog.set(0.5, 'Finding the subject…');
      await nextFrame();
      const out = await ops.removeBackgroundSmart(l.canvas);
      this.doc.pushUndo();
      this.doc.setPixels(l, out);
      l.text = null;
      prog.close();
      this.commit('Background removed. Undo if it went wrong; touch up with Eraser or Magic eraser.');
    } catch (e) {
      prog.close();
      toast('Could not remove the background: ' + e.message, 5000);
    }
  },

  async removeBgEdges() {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    this.doc.setPixels(l, await busy('Removing plain background…', () => ops.removeBackgroundEdges(l.canvas, Math.max(10, this.opts.tolerance))));
    l.text = null;
    this.commit('Plain background removed. Change Tolerance (Magic eraser options) and retry if needed.');
  },

  async removeColorEverywhere() {
    const l = this.editableLayer(); if (!l) return;
    this.doc.pushUndo();
    this.doc.setPixels(l, await busy('Removing color…', () => ops.removeColorEverywhere(l.canvas, this.primary, this.opts.tolerance)));
    l.text = null;
    this.commit(`Removed ${this.primary} from the layer`);
  },

  // ================================================================== colors
  async extractColors(layerOnly = false, canvas = null) {
    const src = canvas || (layerOnly && this.doc.activeLayer ? this.doc.activeLayer.canvas : this.doc.composite());
    const v = await ask('Extract colors', [{ key: 'n', label: 'How many colors?', type: 'range', min: 1, max: 32, value: 8 }]);
    if (!v) return;
    const cols = await busy('Finding colors…', () => ops.extractPalette(src, v.n));
    let added = 0;
    for (const c of cols) if (this.addPalette(c, true)) added++;
    this.refreshPanels();
    if (cols.length) this.setColor(cols[0], false, true);
    toast(`Found ${cols.length} colors (${added} new) - tap one in Colors to reuse it`);
  },

  // ================================================================== filters
  limitToSelection(l, original, edited) {
    return this.selection ? ops.mergeMasked(original, edited, S.layerWindow(this.selection, this.doc.width, this.doc.height, l)) : edited;
  },

  async applyFilter(fn, ...args) {
    const l = this.editableLayer(); if (!l) return;
    const out = await busy('Working…', () => fn(l.canvas, ...args));
    this.doc.pushUndo();
    this.doc.setPixels(l, this.limitToSelection(l, l.canvas, out));
    l.text = null;
    this.commit();
  },

  async blurDialog() {
    const v = await ask('Blur', [{ key: 'r', label: 'Amount', type: 'range', min: 1, max: 100, value: 4, suffix: 'px' }]);
    if (v) this.applyFilter(ops.fBlur, v.r);
  },

  adjustDialog() {
    const l = this.editableLayer(); if (!l) return;
    const orig = l.canvas;
    const vals = { b: 100, c: 100, s: 100, hue: 0 };
    let raf = 0;
    const live = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        l.canvas = ops.fAdjust(orig, vals.b / 100, vals.c / 100, vals.s / 100, vals.hue);
        this.doc.touch();
        this.view.requestRender();
      });
    };
    const get = {};
    const mk = (key, label, min, max) => field({ key, label, type: 'range', min, max, value: vals[key], onInput: (v) => { vals[key] = v; live(); } }, get);
    let ok = false;
    openSheet({
      title: 'Brightness · Contrast · Color',
      body: h('div', {}, mk('b', 'Brightness', 0, 200), mk('c', 'Contrast', 0, 200), mk('s', 'Saturation', 0, 300), mk('hue', 'Hue shift', -180, 180)),
      buttons: [{ label: 'Cancel' }, { label: 'Apply', kind: 'primary', onClick: () => { ok = true; } }],
      onClose: () => {
        cancelAnimationFrame(raf);
        const edited = ops.fAdjust(orig, vals.b / 100, vals.c / 100, vals.s / 100, vals.hue);
        l.canvas = orig;
        if (ok) {
          this.doc.pushUndo();
          this.doc.setPixels(l, this.limitToSelection(l, orig, edited));
          l.text = null;
          this.commit();
        } else { this.doc.touch(); this.view.requestRender(); }
      },
    });
  },

  // ================================================================== animation
  goFrame(i) {
    if (!this.doc.animated) return;
    this.stopPlay();
    this.doc.goToFrame(clamp(i, 0, this.doc.frames.length - 1));
    this.playhead = this.frameTime(this.doc.currentFrame);
    if (this.astrip) this.astrip.ensureVisible(this.playhead);
    this.changed(false);
  },

  newFrame() {
    this.stopPlay();
    const first = !this.doc.animated;
    this.doc.pushUndo();
    this.doc.addFrame();
    this.selFrames.clear();
    this.changed();
    toast(first ? 'Animation started: frame 1 is the picture as it was. You are on frame 2 - move, hide or fade layers to change it.'
      : `Frame ${this.doc.currentFrame + 1} added - move, show/hide or fade layers to change it`, 5000);
  },

  duplicateFrameLayers() {
    this.stopPlay();
    this.doc.pushUndo();
    const n = this.doc.duplicateFrameWithLayers();
    this.selFrames.clear();
    this.toggleAnimBar(true);
    this.changed();
    toast(`Frame ${this.doc.currentFrame + 1} has its own copy of ${n} layer${n === 1 ? '' : 's'} - paint or change it without affecting frame ${this.doc.currentFrame}`, 5000);
  },

  deleteFrames() {
    if (!this.doc.animated) return;
    this.stopPlay();
    const rows = this.selectedFrames();
    this.doc.pushUndo();
    this.doc.deleteFrames(rows);
    this.selFrames.clear();
    this.changed();
  },

  moveFrame(delta) {
    if (!this.doc.animated) return;
    this.stopPlay();
    this.doc.pushUndo();
    this.doc.moveFrame(this.doc.currentFrame, delta);
    this.changed();
  },

  reverseFrames() {
    if (!this.doc.animated) return;
    this.doc.pushUndo();
    this.doc.reverseFrames(this.selectedFrames());
    this.changed();
  },

  async setDelayFromSelect(val) {
    let v = +val;
    if (val === 'other') {
      const r = await ask('Frame delay', [{ key: 'd', label: 'Seconds to show the frame', type: 'number', min: 0, max: 600, step: 0.01, value: this.doc.frames[this.doc.currentFrame].delay }]);
      if (!r) { this.renderAnimControls(); return; }
      v = r.d;
    }
    this.doc.pushUndo();
    this.doc.setDelays(this.selectedFrames(), v);
    this.changed();
  },

  async setLoopFromSelect(val) {
    let v = +val;
    if (val === 'other') {
      const r = await ask('Loop', [{ key: 'n', label: 'Play how many times?', type: 'number', min: 1, max: 1000, value: Math.max(1, this.doc.loop) }]);
      if (!r) { this.renderAnimControls(); return; }
      v = r.n;
    }
    this.doc.loop = v;
    this.doc.touch();
    this.changed();
  },

  async allDelays() {
    if (!this.doc.animated) { toast('There are no frames yet'); return; }
    const r = await ask('Delay for every frame', [{ key: 'd', label: 'Seconds per frame', type: 'number', min: 0, max: 600, step: 0.01, value: this.doc.frames[0].delay }]);
    if (!r) return;
    this.doc.pushUndo();
    this.doc.setDelays(this.doc.frames.map((_, i) => i), r.d);
    this.changed();
  },

  async tween() {
    const d = this.doc;
    if (!d.animated || d.frames.length < 2) {
      toast('Tween needs 2 frames: add a frame, move or fade a layer, then Tween fills in the steps between', 5000);
      return;
    }
    this.stopPlay();
    const sel = [...this.selFrames].sort((a, b) => a - b);
    const cur = d.currentFrame, last = d.frames.length - 1;
    const targets = [];
    if (sel.length === 2) targets.push(['sel', `Between frames ${sel[0] + 1} and ${sel[1] + 1}`]);
    if (cur < last) targets.push(['next', 'With the next frame']);
    if (cur > 0) targets.push(['prev', 'With the previous frame']);
    if (cur === last) targets.push(['first', 'Back to the first frame (smooth loop)']);
    const v = await ask('Tween', [
      { key: 't', label: 'Make in-between frames', type: 'select', options: targets, value: targets[0][0] },
      { key: 'n', label: 'Frames to add', type: 'range', min: 1, max: 60, value: 5 },
      { key: 'p', label: 'Movement', type: 'checkbox', value: true },
      { key: 'o', label: 'Fading (opacity)', type: 'checkbox', value: true },
    ]);
    if (!v) return;
    const [a, b] = { sel: [sel[0], sel[1]], next: [cur, cur + 1], prev: [cur - 1, cur], first: [last, 0] }[v.t];
    d.pushUndo();
    const n = d.tween(a, b, v.n, v.p, v.o);
    this.selFrames.clear();
    this.changed();
    toast(`Added ${n} in-between frames`);
  },

  async framesFromLayers() {
    const d = this.doc;
    if (d.layers.length < 2) { toast('Frames from layers needs at least 2 layers'); return; }
    const keep = await choose('Frames from layers', `Keep the bottom layer (<b>${escapeHtml(d.layers[0].name)}</b>) showing in every frame as a background?`,
      [{ label: 'Cancel', value: null }, { label: 'No', value: 'no' }, { label: 'Yes, keep it', value: 'yes', kind: 'primary' }]);
    if (!keep) return;
    this.stopPlay();
    d.pushUndo();
    d.framesFromLayers(keep === 'yes');
    this.toggleAnimBar(true);
    this.changed();
    toast(`Made ${d.frames.length} frames - tap Play`);
  },

  async deleteAnimation() {
    if (!this.doc.animated) return;
    if (!(await confirmSheet('Delete animation', `Remove all ${this.doc.frames.length} frames? Your layers stay as they look now.`, 'Delete', 'danger'))) return;
    this.stopPlay();
    this.doc.pushUndo();
    this.doc.capture();
    this.doc.frames = [];
    this.doc.currentFrame = 0;
    this.doc.touch();
    this.changed();
  },

  animMenu() {
    const s = openSheet({ title: 'Animation', body: h('div', { class: 'menugrid' },
      menuItem('Duplicate frame + layers', 'copy', () => { s.close(); this.duplicateFrameLayers(); }),
      menuItem('Frames from layers', 'layers', () => { s.close(); this.framesFromLayers(); }),
      menuItem('Reverse frames', 'repeat', () => { s.close(); this.reverseFrames(); }),
      menuItem('Same delay for all…', 'list', () => { s.close(); this.allDelays(); }),
      menuItem('Select all frames', 'check', () => { s.close(); this.doc.frames.forEach((_, i) => this.selFrames.add(i)); this.renderFrames(); }),
      menuItem('Add video…', 'video', () => { s.close(); this.addVideoPick(); }),
      menuItem('Video options', 'film', () => { s.close(); this.videoClipMenu(); }),
      menuItem('Add sound…', 'music', () => { s.close(); this.addAudioPick(); }),
      menuItem('Sound options', 'audio-lines', () => { s.close(); this.audioClipMenu(); }),
      menuItem('Move frame(s) to start', 'skip-back', () => { s.close(); this.moveFrames(this.selectedFrames(), 0); }),
      menuItem('Move frame(s) to end', 'step-forward', () => { s.close(); this.moveFrames(this.selectedFrames(), this.doc.frames.length); }),
      menuItem('Open a video as frames', 'video', () => { s.close(); this.openVideoPick(); }),
      menuItem('Export animation / video', 'clapperboard', () => { s.close(); this.showExportAnim(); }),
      menuItem('Delete whole animation', 'trash-2', () => { s.close(); this.deleteAnimation(); }),
    ), buttons: [] });
    s.body.append(h('div', { class: 'note' }, 'Tips: drag a frame up, along the strip and back down to move it. Hold a frame to select several (then drag them together, or Delete, Reverse, set the delay, or Tween between two). Double-tap a frame to set its delay. With a keyboard: Space plays / pauses, arrows step, Ctrl+arrows move, Delete removes.'));
  },

  showExportAnim(presetKey = null) {
    this.stopPlay();
    const d = this.doc;
    const big = Math.max(d.width, d.height);
    const st = {
      key: presetKey || store.get('animFormat', 'gif'), size: big > 1920 ? Math.floor((1920 / big) * 100) : 100,
      fps: store.get('animFps', 30), repeat: Math.max(1, d.loop || 1), loop: d.loop, quality: store.get('animQuality', 85), bg: '#FFFFFF',
      sound: AU.hasAudio(d), loopToSound: AU.hasAudio(d) && d.loop === 0,
    };
    const body = h('div');
    const draw = () => {
      body.innerHTML = '';
      const [, , ext, kind, alpha] = A.FORMAT[st.key];
      const n = d.animated ? d.frames.length : 1;
      body.append(h('div', { class: 'fmtgrid' }, ...A.ANIM_FORMATS.map(([k, label]) => h('button', {
        class: k === st.key ? 'on' : '', onclick: () => { st.key = k; draw(); },
        html: escapeHtml(label.split(' (')[0]) + `<small>${escapeHtml((label.match(/\((.*)\)/) || [, A.FORMAT[k][2].toUpperCase()])[1])}</small>`,
      }))));
      body.append(h('div', { class: 'note' + (d.animated ? '' : ' warn') }, d.animated
        ? `${n} frames · ${d.totalDuration().toFixed(1)} seconds · ${d.width}×${d.height}`
        : 'No animation frames yet - this exports a 3-second still. Add frames in the Animation bar.'));
      const get = {};
      body.append(field({ key: 'size', label: 'Size', type: 'range', min: 5, max: 100, value: st.size, suffix: '%', onInput: (v) => { st.size = v; sz.textContent = `${Math.round(d.width * v / 100)} × ${Math.round(d.height * v / 100)} px`; } }, get));
      const sz = h('div', { class: 'dim' }, `${Math.round(d.width * st.size / 100)} × ${Math.round(d.height * st.size / 100)} px`);
      body.append(sz);
      if (kind === 'video') {
        body.append(field({ key: 'fps', label: 'Frame rate', type: 'select', value: st.fps, options: [[12, '12 fps'], [15, '15 fps'], [24, '24 fps'], [25, '25 fps'], [30, '30 fps'], [60, '60 fps']], onInput: (v) => { st.fps = +v; } }, get));
        body.append(field({ key: 'repeat', label: 'Play the animation through', type: 'range', min: 1, max: 50, value: st.repeat, suffix: 'times', onInput: (v) => { st.repeat = v; } }, get));
        body.append(field({ key: 'q', label: 'Quality', type: 'range', min: 10, max: 100, value: st.quality, onInput: (v) => { st.quality = v; } }, get));
        if (AU.hasAudio(d)) {
          body.append(field({ key: 'snd', label: "Include the audio strip's sound", type: 'checkbox', value: st.sound, onInput: (v) => { st.sound = v; } }, get));
          body.append(field({ key: 'lts', label: 'Loop forever: keep looping the frames until the sound ends', type: 'checkbox', value: st.loopToSound, onInput: (v) => { st.loopToSound = v; } }, get));
        }
        else body.append(h('div', { class: 'dim' }, 'No sound - add some on the audio strip under the frames.'));
      } else if (AU.hasAudio(d)) {
        body.append(h('div', { class: 'dim' }, `${ext.toUpperCase()} files can't hold sound - pick MP4, MOV, M4V, WEBM or MKV to keep it.`));
      }
      if (kind === 'image') body.append(field({ key: 'loop', label: 'Plays', type: 'select', value: st.loop, options: LOOPS, onInput: (v) => { st.loop = +v; } }, get));
      if (!alpha) {
        body.append(field({ key: 'bg', label: 'Background (fills see-through areas)', type: 'color', value: st.bg, onInput: (v) => { st.bg = v; } }, get));
      }
      body.append(field({ key: 'keep', label: 'Also keep an editable project in My projects', type: 'checkbox', value: this.keepProjects(), onInput: (v) => store.set('keepProjects', v) }, get));
      const gallery = ['gif', 'apng', 'mp4', 'mov', 'm4v', 'webm', 'mkv'].includes(st.key);
      body.append(h('div', { class: 'dests' },
        h('button', { class: 'primary', disabled: !gallery, html: icon('image') + 'Gallery', onclick: () => go('gallery') }),
        h('button', { html: icon('folder-open') + 'Files…', onclick: () => go('files') }),
        h('button', { html: icon('share-2') + 'Share', onclick: () => go('share') })));
    };
    const sheet = openSheet({ title: 'Export animation / video', body });
    const go = async (dest) => {
      sheet.close();
      store.set('animFormat', st.key); store.set('animFps', st.fps); store.set('animQuality', st.quality);
      await this.exportAnimation(st, dest);
    };
    draw();
  },

  async exportAnimation(st, dest) {
    const d = this.doc;
    const [key, , ext, kind] = A.FORMAT[st.key];
    const prog = progressSheet('Exporting ' + ext.toUpperCase());
    try {
      prog.set(0.02, 'Drawing frames…');
      await nextFrame();
      const hasVideo = d.animated && d.videoClips.some((c) => !c.hide);
      let frames, repeat = st.repeat;
      if (hasVideo) {  // video clips: one picture every 1/fps of the whole timeline, made one at a time
        d.capture();
        frames = V.timelineFrames(d, kind === 'video' ? st.fps : Math.min(st.fps, 12), st.size / 100, d.timelineEnd(), kind === 'video' ? st.bg : null);
        repeat = 1;
      } else frames = A.collectFrames(d, st.size / 100);
      if (!hasVideo && st.sound && st.loopToSound && kind === 'video' && d.animated && AU.hasAudio(d)) {
        frames = A.loopFramesTo(frames, Math.max(d.audioEnd(), frames.reduce((a, f) => a + Math.max(0, f.delay), 0)));
        repeat = 1;
      }
      prog.set(0.08, 'Encoding…');
      if (st.sound && kind === 'video' && AU.hasAudio(d)) prog.set(0.06, 'Mixing sound…');
      const blob = await A.exportAnimation(frames, key, { fps: st.fps, repeat, loop: st.loop, quality: st.quality, background: st.bg, doc: d, sound: st.sound && kind === 'video' },
        (done, total) => { prog.set(0.08 + 0.85 * (done / total), `Frame ${done} of ${total}`); return !prog.cancelled; });
      if (prog.cancelled) throw new A.Cancelled();
      prog.set(0.95, 'Saving…');
      const name = `${baseName(d.name)}${kind === 'sequence' ? '_frames' : ''}.${ext}`;
      const r = await F.deliver(blob, name, dest, (f) => prog.set(0.95 + 0.05 * f));
      prog.close();
      const kept = r.ok && (await this.keepProjectCopy(name));
      const extra = [`${(blob.size / 1048576).toFixed(1)} MB`, blob.soundCodec === 'none' ? "no sound - this phone can't encode it" : blob.soundCodec ? 'with sound' : '',
        kept ? 'editable copy in My projects' : ''].filter(Boolean).join(' · ');
      this.saveToast(r, extra);
    } catch (e) {
      prog.close();
      if (!(e instanceof A.Cancelled)) toast('Export failed: ' + (e.message || e), 6000); else toast('Export cancelled');
    }
  },

  // ================================================================== opening
  pickFile(sel, accept, onFiles, onCancel) {
    const inp = $(sel);
    inp.value = '';
    if (accept != null) inp.accept = accept;
    const done = () => {
      window.removeEventListener('focus', focusBack);
      const files = [...inp.files];
      if (files.length) onFiles(files).catch?.((e) => toast(e.message || String(e), 5000));
      else if (onCancel) onCancel();
    };
    const focusBack = () => setTimeout(() => { if (!inp.files.length && onCancel) { inp.onchange = null; onCancel(); } }, 1200);
    inp.onchange = done;
    window.addEventListener('focus', focusBack, { once: true });
    inp.click();
  },

  async confirmReplace() {
    if (!this.doc.dirty) return true;
    return confirmSheet('Replace this picture?', 'Your current picture has changes. Save it first if you want to keep it.', 'Replace', 'danger');
  },

  async openFlow() {
    const s = openSheet({ title: 'Open', body: h('div', { class: 'menugrid' },
      menuItem('Photo or file', 'folder-open', () => { s.close(); this.openPick(); }),
      menuItem('Take a photo', 'camera', () => { s.close(); this.takePhoto(); }),
      menuItem('Video as frames', 'video', () => { s.close(); this.openVideoPick(); }),
      menuItem('Add picture as a layer', 'image-plus', () => { s.close(); this.importLayer(); }),
      menuItem('New blank picture', 'square-plus', () => { s.close(); this.newImage(); }),
    ) });
    s.body.append(h('div', { class: 'note' }, 'Opens photos (JPG, PNG, WEBP, GIF, TIFF, BMP, HEIC*), animated GIFs, videos, and .pie projects from CORE E EDITOR on your phone or computer. *if your phone can show them.'));
  },

  async openPick() {
    if (!(await this.confirmReplace())) return;
    this.pickFile('#fOpen', null, async ([f]) => this.openBlob(f, f.name));
  },

  async takePhoto() {
    this.pickFile('#fCamera', null, async ([f]) => {
      const { canvas } = await F.readImage(f);
      if (!this.doc.dirty && this.doc.layers.length === 1 && this.isPlainBackground(this.doc.layers[0])) {
        const doc = new Doc(canvas.width, canvas.height, null);
        doc.layers = [new Layer('Photo', canvas)];
        doc.name = 'Photo';
        this.setDocument(doc);
      } else this.addImageLayer(canvas, 'Photo');
    });
  },

  importLayer() {
    this.pickFile('#fLayer', 'image/*', async (files) => {
      for (const f of files) {
        const { canvas } = await F.readImage(f);
        this.addImageLayer(canvas, baseName(f.name));
      }
    });
  },

  addImageLayer(canvas, name) {
    this.doc.pushUndo();
    if (canvas.width > this.doc.width || canvas.height > this.doc.height) {
      const s = Math.min(this.doc.width / canvas.width, this.doc.height / canvas.height);
      canvas = scaleCanvas(canvas, Math.max(1, Math.round(canvas.width * s)), Math.max(1, Math.round(canvas.height * s)));
    }
    this.doc.addLayer(new Layer(name, canvas, Math.round((this.doc.width - canvas.width) / 2), Math.round((this.doc.height - canvas.height) / 2)), this.doc.layers.length);
    this.commit(`Added "${name}" - drag it with Move`);
  },

  async openBlob(blob, name = 'image') {
    const kind = await F.sniff(blob);
    const ext = fileExt(name);
    try {
      const kept = kind !== 'zip' && ext !== 'pie' ? await this.projectFor(name) : null;
      if (kept) {
        const pick = await choose('Editable project found', `There's an editable project kept for <b>${escapeHtml(name)}</b> (layers, frames and sound you can still change). Open it instead?`,
          [{ label: 'Open the file', value: 'file' }, { label: 'Open the project', value: 'proj', kind: 'primary' }]);
        if (pick === 'proj') {
          const doc = await busy('Opening project…', () => F.readProject(kept.bytes));
          doc.name = baseName(name);
          doc.savedAs = null;
          this.setDocument(doc);
          toast(`Opened the project for ${name}`);
          return;
        }
      }
      if (kind === 'zip' || ext === 'pie') {
        const doc = await busy('Opening project…', async () => F.readProject(new Uint8Array(await blob.arrayBuffer())));
        doc.name = baseName(name);
        doc.savedAs = { ext: 'pie' };
        this.setDocument(doc);
        toast(`Opened project "${doc.name}"`);
        return;
      }
      if (['mp4', 'webm', 'avi'].includes(kind) || (blob.type || '').startsWith('video/') || ['mov', 'mp4', 'm4v', 'mkv', 'webm', '3gp'].includes(ext)) {
        await this.openVideo(blob, name);
        return;
      }
      if (['gif', 'webp', 'png'].includes(kind)) {
        const anim = await busy('Reading…', () => F.readAnimatedImage(blob, kind));
        if (anim) {
          const doc = this.docFromFrames(anim.frames, baseName(name));
          doc.loop = anim.loop;
          doc.savedAs = kind === 'png' ? null : { ext: kind };
          this.setDocument(doc);
          toast(`Opened animation: ${anim.frames.length} frames`);
          return;
        }
      }
      const { canvas, scaled } = await busy('Opening…', () => F.readImage(blob));
      const doc = new Doc(canvas.width, canvas.height, null);
      doc.layers = [new Layer(baseName(name), canvas)];
      doc.name = baseName(name);
      const e = kind || ext;
      doc.savedAs = F.IMAGE_FORMATS[e === 'jpeg' ? 'jpg' : e] ? { ext: e === 'jpeg' ? 'jpg' : e } : null;
      this.setDocument(doc);
      toast(scaled ? `Opened (scaled down to ${canvas.width}×${canvas.height} to fit phone memory)` : `Opened ${name}`);
    } catch (e) {
      toast(e.message || "Couldn't open that file", 5000);
    }
  },

  docFromFrames(frames, name) {
    const w = Math.max(...frames.map((f) => f.canvas.width)), hh = Math.max(...frames.map((f) => f.canvas.height));
    const doc = new Doc(w, hh, null);
    doc.layers = frames.map((f, i) => new Layer(`${name.slice(0, 20)} ${i + 1}`, f.canvas));
    doc.framesFromLayers(false);
    doc.frames.forEach((fr, i) => { fr.delay = Math.round(frames[i].delay * 1000) / 1000; });
    doc.applyFrame(0);
    doc.active = 0;
    doc._counter = frames.length + 1;
    doc.name = name;
    doc.dirty = false;
    return doc;
  },

  async openVideoPick() {
    if (!(await this.confirmReplace())) return;
    this.pickFile('#fVideo', 'video/*', async ([f]) => this.openVideo(f, f.name));
  },

  async openVideo(blob, name) {
    const url = URL.createObjectURL(blob);
    let info;
    try { info = await F.probeVideo(url); } catch (e) { URL.revokeObjectURL(url); toast(e.message, 5000); return; }
    const v = await ask('Open video as frames', [
      { key: 'start', label: 'Start at', type: 'number', min: 0, max: Math.max(0, Math.floor(info.secs)), step: 0.1, value: 0, suffix: 'seconds' },
      { key: 'fps', label: 'Frames per second to take', type: 'range', min: 1, max: 30, value: 10 },
      { key: 'max', label: 'Up to', type: 'range', min: 1, max: 300, value: Math.min(150, Math.max(1, Math.ceil(info.secs * 10))), suffix: 'frames' },
      { key: 'w', label: 'Width', type: 'range', min: 64, max: Math.min(1920, info.w), value: Math.min(720, info.w), suffix: 'px' },
    ], { note: `${info.w}×${info.h} · ${info.secs.toFixed(1)} seconds. Each video frame becomes a layer + an animation frame. Keep clips short - phones have limited memory.`, ok: 'Open' });
    if (!v) { URL.revokeObjectURL(url); return; }
    const prog = progressSheet('Reading video');
    try {
      const frames = await F.readVideoFrames(info.video, { fps: v.fps, maxFrames: v.max, maxWidth: v.w, start: v.start },
        (n, tot) => { prog.set(n / tot, `Frame ${n} of ${tot}`); return !prog.cancelled; });
      prog.close();
      if (!frames.length) throw new Error('No frames could be read from that video');
      const doc = this.docFromFrames(frames, baseName(name));
      let sound = false;
      if (blob.size < 150 * 1048576) {
        try {
          const buf = await AU.decodeBytes(new Uint8Array(await blob.arrayBuffer()));
          const secs = Math.min(doc.totalDuration(), Math.max(0, buf.duration - v.start));
          if (secs > 0.05) {
            const sid = doc.addAudioSource(`${baseName(name)} (sound).wav`, '.wav', AU.wavBytes(buf, v.start, secs));
            doc.addAudioClip(sid, secs);
            sound = true;
          }
        } catch (e) { /* the video has no sound this phone can read */ }
      }
      doc.dirty = false;
      this.setDocument(doc);
      toast(`Opened ${frames.length} frames${sound ? ' and the sound' : ''} - edit them, then Export`);
    } catch (e) {
      prog.close();
      toast(e.message, 5000);
    } finally {
      URL.revokeObjectURL(url);
    }
  },

  async checkIncoming() {
    if (!this.booted) return;  // startup calls this again once your last session is restored
    const q = window.__incoming || [];
    if (!q.length) return;
    const item = q.shift();
    try {
      const r = await fetch(item.url);
      const blob = await r.blob();
      if (this.doc.dirty) await this.doAutosave();
      await this.openBlob(blob, item.name || 'image');
    } catch (e) { toast("Couldn't open the shared file"); }
  },

  async newImage() {
    if (!(await this.confirmReplace())) return;
    let preset = '1080x1080';
    const v = await ask('New picture', [
      { key: 'p', label: 'Size', type: 'select', value: preset, options: [...NEW_PRESETS.map(([k, label, w, hh]) => [k, `${label} - ${w}×${hh}`]), ['custom', 'Custom size']] },
      { key: 'w', label: 'Custom width', type: 'number', min: 1, max: 8000, value: 1080, suffix: 'px' },
      { key: 'h', label: 'Custom height', type: 'number', min: 1, max: 8000, value: 1080, suffix: 'px' },
      { key: 'bg', label: 'Background', type: 'segmented', value: 'white', options: [['white', 'White'], ['transparent', 'See-through'], ['black', 'Black'], ['primary', 'Main color']] },
    ], { ok: 'Create' });
    if (!v) return;
    let w = v.w, hh = v.h;
    const pr = NEW_PRESETS.find((p) => p[0] === v.p);
    if (pr) { w = pr[2]; hh = pr[3]; }
    if (fitLimits(w, hh) < 1) { toast('That is too big for a phone - try a smaller size'); return; }
    const bg = { white: '#FFFFFF', transparent: null, black: '#000000', primary: this.primary }[v.bg];
    const doc = new Doc(w, hh, bg);
    this.setDocument(doc);
    F.kvDel('autosave');
  },

  // ================================================================== saving
  saveToast(r, extra = '') {
    if (!r) return;
    if (r.ok) { if (r.msg) toast(r.msg + (extra ? ` (${extra})` : '')); this.doc.dirty = false; this.updateTitle(); }
    else if (r.msg) toast(r.msg, 4500);
  },

  showSave(layerOnly = false) {
    this.stopPlay();
    const d = this.doc;
    const st = {
      ext: (d.savedAs && d.savedAs.ext) || (d.animated ? 'gif' : 'png'), name: baseName(layerOnly ? d.activeLayer.name : d.name),
      quality: store.get('quality', 92), animated: d.animated,
    };
    const body = h('div');
    const formats = [...Object.entries(F.IMAGE_FORMATS).map(([e, [label, , alpha]]) => [e, label, alpha ? 'see-through ok' : 'no see-through']),
      ...(layerOnly ? [] : [['pie', 'Project', 'keeps layers']])];
    const draw = () => {
      body.innerHTML = '';
      const get = {};
      body.append(field({ key: 'name', label: 'Name', value: st.name, onInput: (v) => { st.name = v; } }, get));
      body.append(h('div', { class: 'fmtgrid' }, ...formats.map(([e, label, sub]) => h('button', {
        class: e === st.ext ? 'on' : '', onclick: () => { st.ext = e; draw(); }, html: `${escapeHtml(label)}<small>${escapeHtml(sub)}</small>`,
      })), h('button', { onclick: () => { s.close(); this.showExportAnim(); }, html: 'Video…<small>MP4, MOV, WEBM…</small>' })));
      if (['jpg', 'webp', 'pdf'].includes(st.ext)) body.append(field({ key: 'q', label: 'Quality', type: 'range', min: 10, max: 100, value: st.quality, onInput: (v) => { st.quality = v; } }, get));
      if (st.ext === 'pie') body.append(h('div', { class: 'note' }, 'Keeps every layer, editable text, animation frames and the audio strip. Opens in CORE E EDITOR on Android, Windows and Mac.'));
      else if (d.animated && !layerOnly && ['gif', 'webp'].includes(st.ext)) {
        body.append(field({ key: 'anim', label: `Save all ${d.frames.length} frames as an animated ${st.ext.toUpperCase()}`, type: 'checkbox', value: st.animated, onInput: (v) => { st.animated = v; } }, get));
      } else if (!layerOnly && (d.layers.length > 1 || d.animated)) body.append(h('div', { class: 'note' }, 'Picture files save one flat image. ' + (this.keepProjects() ? 'An editable copy (layers, frames, sound) is kept in Menu → My projects.' : 'To keep layers editable later, also save a Project.')));
      const gallery = st.ext !== 'pie' && F.IMAGE_FORMATS[st.ext][3];
      body.append(h('div', { class: 'dests' },
        h('button', { class: gallery ? 'primary' : '', disabled: !gallery, html: icon('image') + 'Gallery', onclick: () => go('gallery') }),
        h('button', { class: gallery ? '' : 'primary', html: icon('folder-open') + 'Files…', onclick: () => go('files') }),
        h('button', { html: icon('share-2') + 'Share', onclick: () => go('share') })));
      if (!F.isAndroid()) body.append(h('div', { class: 'dim', style: { marginTop: '8px' } }, 'In a web browser, Gallery and Files download the file.'));
    };
    const s = openSheet({ title: layerOnly ? 'Save layer' : 'Save', body });
    const go = async (dest) => {
      s.close();
      store.set('quality', st.quality);
      const name = `${(st.name || 'image').replace(/[\\/:*?"<>|]+/g, '_')}.${st.ext}`;
      try {
        let blob;
        if (st.ext === 'pie') blob = new Blob([await busy('Packing project…', () => F.writeProject(d))], { type: 'application/octet-stream' });
        else if (st.animated && !layerOnly && d.animated && st.ext === 'gif') blob = await busy('Making animated GIF…', () => A.exportAnimation(A.collectFrames(d), 'gif', { loop: d.loop }));
        else if (st.animated && !layerOnly && d.animated && st.ext === 'webp') { toast('Animated WEBP is desktop-only - saving an animated GIF instead'); blob = await busy('Making animated GIF…', () => A.exportAnimation(A.collectFrames(d), 'gif', { loop: d.loop })); }
        else blob = await busy('Saving…', () => F.encodeImage(layerOnly ? d.activeLayer.canvas : d.composite(), st.ext, st.quality / 100));
        const outName = blob.type === 'image/gif' && st.ext === 'webp' ? name.replace(/\.webp$/, '.gif') : name;
        const r = await F.deliver(blob, outName, dest);
        if (r.ok && !layerOnly) { d.name = st.name || d.name; d.savedAs = { ext: st.ext }; }
        const kept = r.ok && !layerOnly && st.ext !== 'pie' && (await this.keepProjectCopy(outName));
        this.saveToast(r, kept ? 'editable copy in My projects' : '');
        if (r.ok && !layerOnly && st.ext === 'pie') F.kvSet('autosave', null);
      } catch (e) {
        toast('Could not save: ' + (e.message || e), 5000);
      }
    };
    draw();
  },

  async doAutosave() {
    if (this.playing) return;
    try {
      // videos are kept once, on their own; the autosave just names them
      this.savedVideos = this.savedVideos || new Set();
      for (const [sid, src] of Object.entries(this.doc.usedVideoSources())) {
        if (!this.savedVideos.has(sid)) { await F.kvSet('video:' + sid, src.blob); this.savedVideos.add(sid); }
      }
      const bytes = await F.writeProject(this.doc, { videoRefs: true });
      await F.kvSet('autosave', { bytes, name: this.doc.name, savedAs: this.doc.savedAs, dirty: this.doc.dirty, time: Date.now(),
        videos: Object.keys(this.doc.usedVideoSources()) });
      // drop videos the autosave no longer uses
      for (const sid of [...this.savedVideos]) if (!this.doc.videoSources[sid]) { F.kvDel('video:' + sid); this.savedVideos.delete(sid); }
    } catch (e) { console.warn('autosave failed', e); }
  },

  // ================================================================== menu
  showMenu() {
    const groups = [
      ['File', [
        ['New picture…', 'square-plus', () => this.newImage()],
        ['Open…', 'folder-open', () => this.openPick()],
        ['My projects (editable copies)', 'folder-clock', () => this.showProjects()],
        ['Take a photo', 'camera', () => this.takePhoto()],
        ['Add picture as layer', 'image-plus', () => this.importLayer()],
        ['Open video as frames', 'video', () => this.openVideoPick()],
        ['Save / Share…', 'save', () => this.showSave()],
        ['Export animation / video', 'clapperboard', () => this.showExportAnim()],
        ['Add video to the strip…', 'video', () => this.addVideoPick()],
        ['Add sound to the animation…', 'music', () => this.addAudioPick()],
        ['Save the selected layer…', 'download', () => this.showSave(true)],
      ]],
      ['Edit', [
        ['Undo', 'undo-2', () => this.undo()], ['Redo', 'redo-2', () => this.redo()],
        ['Cut', 'scissors', () => this.cut()], ['Copy', 'copy', () => this.copy()], ['Paste (new layer)', 'clipboard-paste', () => this.paste()],
        ['Cut to new layer', 'layers', () => this.cutToLayer()], ['Copy to new layer', 'copy', () => this.copyToLayer()],
        ['Delete selected part', 'trash-2', () => this.deleteSelection()], ['Fill with main color', 'paint-bucket', () => this.fillPrimary()],
      ]],
      ['Select', [
        ['Select all', 'square-dashed', () => this.selectAll()], ['Deselect', 'x', () => this.setSelection(null)],
        ['Invert selection', 'replace', () => this.selectInverse()], ['Select layer content', 'layers', () => this.selectLayerContent()],
        ['Soften edge…', 'droplet', () => this.featherSelection()], ['Crop to selection', 'crop', () => this.cropToSelection()],
      ]],
      ['Image', [
        ['Resize picture…', 'scaling', () => this.resizeImage()], ['Canvas size…', 'frame', () => this.canvasSize()],
        ['Crop tool', 'crop', () => this.selectTool('crop')], ['Crop to layer', 'layers', () => this.cropToLayer()],
        ['Rotate right', 'rotate-cw', () => this.rotateImage(90)], ['Rotate left', 'rotate-ccw', () => this.rotateImage(-90)],
        ['Flip sideways', 'flip-horizontal-2', () => this.flipImage(true)], ['Flip upside down', 'flip-vertical-2', () => this.flipImage(false)],
        ['Flatten', 'merge', () => this.flatten()],
      ]],
      ['Layer', [
        ['New layer', 'plus', () => this.newLayer()], ['Duplicate', 'copy', () => this.duplicateLayer()], ['Delete', 'trash-2', () => this.deleteLayer()],
        ['Merge down', 'merge', () => this.mergeDown()], ['New text', 'type', () => this.textAt(Math.round(this.doc.width / 4), Math.round(this.doc.height / 3), -1)],
        ['Edit text', 'pencil', () => this.editText()], ['Center', 'maximize', () => this.centerLayer()], ['Fit to picture', 'scaling', () => this.fitLayer()],
        ['Resize…', 'scaling', () => this.scaleLayer()], ['Rotate…', 'rotate-cw', () => this.rotateLayer()],
        ['Flip sideways', 'flip-horizontal-2', () => this.flipLayer(true)], ['Flip upside down', 'flip-vertical-2', () => this.flipLayer(false)],
        ['Clear', 'eraser', () => this.clearLayer()], ['Layers panel', 'layers', () => this.showLayers()],
      ]],
      ['Background', [
        ['Remove background (smart)', 'wand-sparkles', () => this.removeBgSmart()],
        ['Remove plain background', 'sparkles', () => this.removeBgEdges()],
        ['Remove main color everywhere', 'droplet', () => this.removeColorEverywhere()],
        ['Magic eraser tool', 'sparkles', () => this.selectTool('magic')],
        ['One step: main color background', 'paint-bucket', () => this.addSolidBackground(this.primary)],
        ['Background color…', 'palette', () => this.addBackgroundColor()],
        ['Gradient ↓ (main → second)', 'blend', () => this.addGradientBackground('vertical')],
        ['Gradient →', 'blend', () => this.addGradientBackground('horizontal')],
        ['Gradient ↘', 'blend', () => this.addGradientBackground('diagonal')],
        ['Gradient ◎ (radial)', 'circle-dot', () => this.addGradientBackground('radial')],
        ['Texture background…', 'grid-2x2', () => this.addNoiseBackground()],
        ['Photo background…', 'image', () => this.addBackgroundImage()],
        ['Blurred photo background…', 'droplet', () => this.addBlurredBackground()],
        ['Empty layer to paint on', 'brush', () => this.addPaintBackground()],
        ['Make see-through (hide bottom)', 'eye-off', () => this.transparentBackground()],
      ]],
      ['Colors', [
        ['Create main color…', 'palette', () => this.chooseColor(false)], ['Create second color…', 'palette', () => this.chooseColor(true)],
        ['Save main color to palette', 'plus', () => { if (this.addPalette(this.primary)) toast('Saved ' + this.primary); }],
        ['Extract colors from picture', 'swatch-book', () => this.extractColors()],
        ['Extract colors from layer', 'layers', () => this.extractColors(true)],
        ['Pick color tool', 'pipette', () => this.selectTool('picker')], ['Colors panel', 'palette', () => this.showColors()],
      ]],
      ['Filters', [
        ['Brightness / contrast / color…', 'sliders-horizontal', () => this.adjustDialog()],
        ['Black & white', 'droplet', () => this.applyFilter(ops.fGrayscale)], ['Invert', 'replace', () => this.applyFilter(ops.fInvert)],
        ['Blur…', 'droplet', () => this.blurDialog()], ['Sharpen', 'sparkles', () => this.applyFilter(ops.fSharpen)],
      ]],
      ['Animation', [
        ['Show animation bar', 'film', () => this.toggleAnimBar(true)], ['New frame', 'square-plus', () => this.newFrame()],
        ['Duplicate frame + layers', 'copy', () => this.duplicateFrameLayers()],
        ['Play / pause', 'play', () => { this.toggleAnimBar(true); this.togglePlay(); }], ['Tween…', 'step-forward', () => { this.toggleAnimBar(true); this.tween(); }],
        ['Frames from layers', 'layers', () => this.framesFromLayers()], ['Reverse frames', 'repeat', () => this.reverseFrames()],
        ['Same delay for all…', 'list', () => this.allDelays()], ['Export animation / video', 'clapperboard', () => this.showExportAnim()],
        ['Delete animation', 'trash-2', () => this.deleteAnimation()],
      ]],
      ['View', [
        ['Fit on screen', 'maximize', () => this.view.fit()], ['Actual pixels (100%)', 'zoom-in', () => this.view.setZoom(1)],
        ['Zoom in', 'zoom-in', () => this.view.setZoom(this.view.scale * 1.5)], ['Zoom out', 'zoom-out', () => this.view.setZoom(this.view.scale / 1.5)],
      ]],
      ['Help', [['Quick guide', 'circle-help', () => this.showHelp()], ['About', 'info', () => this.showAbout()]]],
    ];
    const body = h('div');
    const tabs = h('div', { class: 'mtabs' });
    const sections = [];
    groups.forEach(([name, items]) => {
      const sec = h('div', { class: 'menugroup' }, h('h3', {}, name),
        h('div', { class: 'menugrid' }, ...items.map(([label, ic, fn]) => menuItem(label, ic, () => { s.close(); fn(); }))));
      sections.push(sec);
      tabs.append(h('button', { class: 'chip', onclick: () => sec.scrollIntoView({ behavior: 'smooth', block: 'start' }) }, name));
    });
    body.append(tabs, ...sections);
    const s = openSheet({ title: APP_NAME, body });
  },

  showHelp(first = false) {
    const g = (t) => `<p>${t}</p>`;
    const html = `<div class="guide">${[
      first ? '<b>Welcome!</b> Here is the short version - this guide is always in Menu → Help.' : '',
      '<b>Zoom and look around:</b> pinch with two fingers, drag with two fingers. Menu → View → Fit shows the whole picture.',
      '<b>Layers:</b> the stack button at the top. + adds, the trash deletes, arrows or dragging the grip (⋮⋮) on the left reorder, the eye shows/hides, ⋮ has rename, resize, rotate and more.',
      '<b>Move pictures:</b> Move tool, then drag. In its options, turn on "Resize/rotate layer" to pinch-resize and twist a layer with two fingers.',
      '<b>Text:</b> Text tool, tap the picture. Tap existing text to edit it. Import your own fonts (.ttf/.otf) from the Text tool.',
      '<b>Crop:</b> Crop tool, drag the corners, pick a ratio, tap Apply crop.',
      '<b>Cut out pieces:</b> Box, Oval, Lasso, Polygon or Magic wand. Then use the buttons on top of the picture: Cut, Copy, Paste, To new layer, Delete. With Move, drag inside the selection to move just that piece.',
      '<b>Backgrounds:</b> Menu → Background: remove it (smart cut-out or plain backgrounds), one-step color, gradients, texture, a photo, a blurred photo, or an empty layer to paint on. Save as PNG to keep it see-through.',
      '<b>Colors:</b> the two swatches at the top. Tap the big one to create a color or type a code. Pick color takes one from the picture. Extract colors builds a palette from the picture. Tap a saved color to reuse it; hold it for more. Holding still with the Brush picks up the color under your finger.',
      '<b>Animation:</b> the film button. + frame copies the current frame; then move, show/hide or fade layers. The copy button next to it duplicates the frame AND its layers, so you can paint the new frame separately. Tween fills in the in-between frames. Set delays, tap Play, then Export as GIF, MP4, MOV, WEBM and more.',
      '<b>Moving frames:</b> hold a frame for a moment (or drag it up first), then drag it along the strip and let go - it snaps into place. A quick sideways swipe just scrolls. Hold a frame to pick several and drag them together. Double-tap a frame to set its delay.',
      '<b>Video:</b> in the Animation bar tap <b>Add video</b>. It plays under your layers (text and drawings sit on top) and its sound goes on the audio strip, linked. Drag a clip to move it, drag its ends to trim, split at the red playhead, pick a transition in / out (Fade, Dissolve, Wipe, Slide, Zoom), or Dissolve into the next clip. Everything goes into exports.',
      '<b>Sound:</b> in the Animation bar tap <b>Add sound</b>. Drag a clip to move it (it snaps to frames), drag its ends to trim, tap the ruler to move the red playhead, then split, fade in / out, raise or lower the volume. The loop button repeats a clip until the end (drag its right end to set how long, the yellow marker to set the loop point). With the frames on Loop forever they keep repeating while the sound plays, and exports can keep looping them until the sound ends. Sound goes into MP4, MOV, WEBM and MKV exports.',
      '<b>Saving:</b> the save button. Gallery, Files, or Share. A Project (.pie) keeps your layers, frames and sound and opens on the Windows and Mac versions too. Every picture or movie you save also keeps an editable copy in Menu → My projects, and opening that file again offers the project. Your work is also kept automatically if you leave the app.',
    ].filter(Boolean).map(g).join('')}</div>`;
    openSheet({ title: 'Quick guide', body: html, buttons: [{ label: 'Got it', kind: 'primary' }] });
  },

  showAbout() {
    openSheet({ title: 'About', body: `<div class="about"><img src="img/icon.png" width="88" height="88" alt=""><h1>${APP_NAME}</h1>
      <div class="dim">Version ${APP_VERSION} for Android</div><p>A layer-based photo editor and animator.</p>
      <p><b>${COPYRIGHT}</b></p>
      <p class="dim" style="font-size:12px">Uses OpenCV (Apache 2.0), Lucide icons (ISC), fflate, gifenc, UPNG.js, UTIF.js, pako, mp4-muxer and webm-muxer (MIT).</p></div>`,
      buttons: [{ label: 'Close', kind: 'primary' }] });
  },

  // ================================================================== keys (Chromebooks, keyboards, DeX)
  bindKeys() {
    const tools = { v: 'move', b: 'brush', e: 'eraser', g: 'fill', i: 'picker', m: 'rect_sel', l: 'lasso', w: 'wand', y: 'magic', t: 'text', c: 'crop', h: 'hand' };
    document.addEventListener('pointerdown', (e) => { if (!e.target.closest('#animbar') && !e.target.closest('.sheet')) this.stripFocus = null; }, true);
    window.addEventListener('keydown', (e) => {
      if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
      if (!sheetOpen() && this.stripKey(e)) return;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
      if (k === ' ') { this.spaceDown = true; return; }
      if (mod) {
        const map = { z: () => (e.shiftKey ? this.redo() : this.undo()), y: () => this.redo(), x: () => this.cut(), c: () => this.copy(),
          v: () => this.paste(), a: () => this.selectAll(), d: () => this.setSelection(null), s: () => this.showSave(), o: () => this.openPick(),
          j: () => (e.shiftKey ? this.cutToLayer() : this.copyToLayer()), e: () => this.mergeDown(), '0': () => this.view.fit(), '1': () => this.view.setZoom(1),
          '=': () => this.view.setZoom(this.view.scale * 1.25), '-': () => this.view.setZoom(this.view.scale / 1.25) };
        if (e.shiftKey && k === 'i') { e.preventDefault(); this.selectInverse(); return; }
        if (map[k]) { e.preventDefault(); map[k](); }
        return;
      }
      if (k === 'escape') { this.onBack(); return; }
      if (k === 'delete' || k === 'backspace') { e.preventDefault(); this.clearLayer(); return; }
      if (k === 'enter' && this.tool === 'crop') { this.applyCrop(); return; }
      if (k === 'enter' && this.view.poly) { this.view.finishPoly(); return; }
      if (k === 'x') { this.swapColors(); return; }
      if (k === '[') { this.opts.brushSize = Math.max(1, this.opts.brushSize - Math.max(1, Math.round(this.opts.brushSize / 5))); this.refreshOptions(); return; }
      if (k === ']') { this.opts.brushSize = Math.min(500, this.opts.brushSize + Math.max(1, Math.round(this.opts.brushSize / 5))); this.refreshOptions(); return; }
      if (k === ',') { this.goFrame(this.doc.currentFrame - 1); return; }
      if (k === '.') { this.goFrame(this.doc.currentFrame + 1); return; }
      if (tools[k]) this.selectTool(e.shiftKey && k === 'm' ? 'ellipse_sel' : e.shiftKey && k === 'l' ? 'poly' : tools[k]);
    });
    window.addEventListener('keyup', (e) => { if (e.key === ' ') this.spaceDown = false; });
  },

  // ================================================================== Android hooks
  /** Back button: close pop-ups first, then cancel what's in progress. Returns true if it was handled. */
  onBack() {
    if (closeTopSheet()) return true;
    if (this.playing) { this.stopPlay(); return true; }
    if (this.view.poly) { this.view.cancelPoly(); return true; }
    if (this.selection) { this.setSelection(null); return true; }
    if (this.tool === 'crop') { this.selectTool('move'); return true; }
    if (!$('#animbar').hidden) { this.toggleAnimBar(false); return true; }
    this.doAutosave();
    return false;
  },

  onPause() {
    this.autosave.cancel();
    this.doAutosave();
  },

  onSaveResult(id, ok, msg) { F.onSaveResult(id, ok, msg); },
});

window.app = new App();
