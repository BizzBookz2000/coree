// CORE E EDITOR for Android - main app: tools, panels, menus and every command.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { Doc, Layer, BLENDS } from './doc.js';
import { View, transformLayerCanvas } from './view.js';
import * as ops from './ops.js';
import * as S from './selection.js';
import * as F from './files.js';
import * as A from './anim.js';
import { renderText, DEFAULT_TEXT, BUILTIN_FONTS } from './text.js';
import {
  h, toast, hint, openSheet, closeTopSheet, sheetOpen, closeAllSheets, ask, choose, confirmSheet,
  progressSheet, pickColor, menuItem, icon, field,
} from './ui.js';
import {
  $, $$, newCanvas, cloneCanvas, filledCanvas, getData, debounce, clamp, normHex, baseName, fileExt,
  trimCanvas, scaleCanvas, nextFrame, escapeHtml, fitLimits,
} from './util.js';

export const APP_NAME = 'CORE E EDITOR';
export const APP_VERSION = '1.2.0';
export const COPYRIGHT = '© 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.';

// key, label, icon, hint
const TOOLS = [
  ['move', 'Move', 'move', 'Drag to move the layer. Drag inside a selection to move just that piece. Two fingers zoom (or resize the layer - see options).'],
  ['brush', 'Brush', 'brush', 'Paint with the main color. Hold still on a color to pick it up.'],
  ['eraser', 'Eraser', 'eraser', 'Erase to see-through.'],
  ['fill', 'Fill', 'paint-bucket', 'Tap an area to fill it with the main color.'],
  ['picker', 'Pick color', 'pipette', 'Touch the picture to pick up a color.'],
  ['rect_sel', 'Box select', 'square-dashed', 'Drag a box to select. Then Cut, Copy, Delete or Move just that piece.'],
  ['ellipse_sel', 'Oval select', 'circle-dashed', 'Drag to select an oval or circle.'],
  ['lasso', 'Lasso', 'lasso', 'Draw around what you want to select.'],
  ['poly', 'Polygon', 'pentagon', 'Tap point by point. Tap the first point (or Close) to finish.'],
  ['wand', 'Magic wand', 'wand', 'Tap a color to select it. Tolerance sets how alike colors must be.'],
  ['magic', 'Magic eraser', 'sparkles', 'Tap a color to make it see-through (great for plain backgrounds).'],
  ['text', 'Text', 'type', 'Tap the picture to add text. Tap existing text to change it.'],
  ['crop', 'Crop', 'crop', 'Drag the corners, then tap Apply.'],
  ['hand', 'Hand', 'hand', 'Drag to look around. Two fingers zoom.'],
];
const TOOL = Object.fromEntries(TOOLS.map((t) => [t[0], t]));
const SELECT_TOOLS = ['rect_sel', 'ellipse_sel', 'lasso', 'poly', 'wand'];
const CROP_RATIOS = [['free', 'Free'], ['1:1', '1:1 Square'], ['4:5', '4:5 Portrait'], ['9:16', '9:16 Story'], ['16:9', '16:9 Wide'],
  ['4:3', '4:3'], ['3:2', '3:2'], ['2:3', '2:3'], ['orig', 'Original']];
const DELAYS = [[0, 'No delay'], [0.05, '0.05 s'], [0.1, '0.1 s'], [0.2, '0.2 s'], [0.5, '0.5 s'], [1, '1 s'], [2, '2 s'], [5, '5 s']];
const LOOPS = [[0, 'Loop forever'], [1, 'Play once'], [2, 'Play 2×'], [3, 'Play 3×'], [5, 'Play 5×']];
const NEW_PRESETS = [
  ['1080x1080', 'Square post', 1080, 1080], ['1080x1350', 'Portrait post', 1080, 1350], ['1080x1920', 'Story / Reel', 1080, 1920],
  ['1080x2400', 'Phone wallpaper', 1080, 2400], ['1920x1080', 'HD (16:9)', 1920, 1080], ['3840x2160', '4K', 3840, 2160],
  ['1280x720', 'YouTube thumbnail', 1280, 720], ['2480x3508', 'A4 print', 2480, 3508], ['2550x3300', 'Letter print', 2550, 3300],
  ['800x600', 'Small', 800, 600],
];

const store = {
  get(k, d) { try { const v = localStorage.getItem('cee.' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem('cee.' + k, JSON.stringify(v)); } catch (e) { /* storage blocked */ } },
};

class App {
  constructor() {
    this.doc = new Doc(1080, 1080, '#FFFFFF');
    this.tool = 'brush';
    this.primary = store.get('primary', '#1E88E5');
    this.secondary = store.get('secondary', '#FFFFFF');
    this.opts = Object.assign({
      brushSize: 24, brushOpacity: 1, tolerance: 32, contiguous: true, selMode: 'new', cropRatio: 'free',
      autoPick: false, pinch: 'view', moveCopy: false, square: false,
    }, store.get('opts', {}));
    this.opts.selMode = 'new';
    this.palette = store.get('palette', ['#000000', '#FFFFFF', '#E53935', '#FB8C00', '#FDD835', '#43A047', '#1E88E5', '#8E24AA']);
    this.lastText = store.get('lastText', { ...DEFAULT_TEXT });
    this.selection = null;
    this.selOutline = null;
    this.clip = null;           // last cut / copied piece {canvas, x, y}
    this.userFonts = [];
    this.selFrames = new Set();
    this.playing = false;
    this.playhead = 0;          // seconds, the red line on the audio strip
    this.stripFocus = null;     // 'frames' | 'audio' when the keyboard controls the animation strips
    this.spaceDown = false;
    this.view = new View(this, $('#view'));
    this.autosave = debounce(() => this.doAutosave(), 4000);
    this.animThumbs = debounce(() => this.renderFrames(), 180);
    this.buildChrome();
    this.selectTool(store.get('tool', 'brush'));
    this.setColor(this.primary, false, true);
    this.setColor(this.secondary, true, true);
    this.changed(false);
    this.doc.dirty = false;
    this.bindKeys();
    this.boot();
  }

  async boot() {
    await this.loadFonts();
    const saved = await F.kvGet('autosave');
    if (saved && saved.bytes && !(window.__incoming && window.__incoming.length)) {
      try {
        const doc = await F.readProject(saved.bytes, { getVideo: (sid) => F.kvGet('video:' + sid) });
        this.savedVideos = new Set(saved.videos || []);
        doc.name = saved.name || 'Untitled';
        doc.savedAs = saved.savedAs || null;
        this.setDocument(doc);
        doc.dirty = !!saved.dirty;
        this.updateTitle();
        toast('Picked up where you left off');
      } catch (e) { console.warn('restore failed', e); }
    }
    this.booted = true;
    this.checkIncoming();
    if (!store.get('welcomed', false)) {
      store.set('welcomed', true);
      setTimeout(() => this.showHelp(true), 400);
    }
  }

  // ================================================================== chrome
  buildChrome() {
    const ib = (id, ic, fn) => { const b = $(id); b.innerHTML = icon(ic); b.onclick = fn; return b; };
    ib('#bMenu', 'menu', () => this.showMenu());
    ib('#bUndo', 'undo-2', () => this.undo());
    ib('#bRedo', 'redo-2', () => this.redo());
    ib('#bAnim', 'film', () => this.toggleAnimBar());
    ib('#bLayers', 'layers', () => this.showLayers());
    ib('#bSave', 'save', () => this.showSave());
    $('#bColors').onclick = () => this.showColors();
    const tb = $('#toolbar');
    TOOLS.forEach(([key, label, ic], i) => {
      if (i === 5 || i === 11) tb.append(h('div', { class: 'tooldiv' }));
      tb.append(h('button', { class: 'tool', 'data-tool': key, html: icon(ic) + `<span>${label}</span>`, onclick: () => this.selectTool(key) }));
    });
    window.addEventListener('resize', () => this.refreshPanels());
    this.refreshPanels();
  }

  wide() { return window.matchMedia('(min-width: 900px) and (min-height: 500px)').matches && !document.body.classList.contains('side-hidden'); }

  refreshPanels() {
    if (this.wide()) {
      this.renderColors($('#dockColors'));
      this.renderLayers($('#dockLayers'));
    }
    if (this.layersSheet && !this.layersSheet.closed) this.renderLayers(this.layersSheet.body);
    if (this.colorsSheet && !this.colorsSheet.closed) this.renderColors(this.colorsSheet.body);
  }

  updateTitle() {
    const d = this.doc;
    $('#docName').textContent = (d.dirty ? '• ' : '') + d.name;
    $('#docInfo').textContent = `${d.width}×${d.height}  ·  ${d.layers.length} layer${d.layers.length === 1 ? '' : 's'}` +
      (d.animated ? `  ·  ${d.frames.length} frames` : '');
    $('#bUndo').disabled = !d.undoStack.length;
    $('#bRedo').disabled = !d.redoStack.length;
    $('#bAnim').classList.toggle('on', !$('#animbar').hidden);
  }

  onZoom() { $('#zoomchip').textContent = Math.round(this.view.scale * 100) + '%'; }
  status(msg) { hint(msg, 1200); }

  /** Call after any change. content=false for changes that don't alter the picture (e.g. picking a layer). */
  changed(content = true) {
    if (this.doc.animated) this.doc.capture();
    this.view.requestRender();
    this.updateTitle();
    this.refreshPanels();
    this.refreshSelBar();
    if (!$('#animbar').hidden) { this.renderAnimControls(); this.animThumbs(); }
    if (content) this.autosave();
  }

  // ================================================================== tools + options bar
  selectTool(key) {
    if (!TOOL[key]) key = 'brush';
    if (this.tool === 'crop' && key !== 'crop') this.view.crop = null;
    this.tool = key;
    store.set('tool', key);
    $$('.tool').forEach((b) => b.classList.toggle('on', b.dataset.tool === key));
    const btn = $(`.tool[data-tool="${key}"]`);
    if (btn) btn.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'smooth' });
    this.view.setTool(key);
    this.refreshOptions();
    hint(TOOL[key][3], 2600);
  }

  saveOpts() { store.set('opts', { ...this.opts, selMode: 'new' }); }

  refreshOptions() {
    const bar = $('#optbar');
    bar.innerHTML = '';
    const t = this.tool;
    bar.append(h('span', { class: 'optname' }, TOOL[t][1]));
    const slider = (label, key, min, max, step, fmt = (v) => v, onLive) => {
      const val = this.opts[key];
      const r = h('input', { type: 'range', min, max, step, value: val });
      const n = h('input', { type: 'number', class: 'num', min, max, step, value: fmt(val), inputmode: 'decimal' });
      const set = (v) => { this.opts[key] = clamp(+v, min, max); this.saveOpts(); onLive && onLive(); };
      r.oninput = () => { n.value = fmt(+r.value); set(r.value); };
      r.onchange = () => { this.showBrushSize = false; this.view.requestRender(); };
      n.onchange = () => { r.value = n.value; set(n.value); };
      bar.append(h('label', { class: 'opt' }, label, r, n));
    };
    const toggle = (label, key, after) => bar.append(h('button', {
      class: 'chip' + (this.opts[key] ? ' on' : ''),
      onclick: (e) => { this.opts[key] = !this.opts[key]; this.saveOpts(); e.currentTarget.classList.toggle('on', this.opts[key]); after && after(); },
    }, label));
    const btn = (label, ic, fn, cls = '') => bar.append(h('button', { class: 'chip ' + cls, onclick: fn, html: (ic ? icon(ic) : '') + escapeHtml(label) }));
    const seg = (key, options, after) => {
      const s = h('div', { class: 'seg' });
      options.forEach(([v, txt]) => s.append(h('button', {
        class: this.opts[key] === v ? 'on' : '',
        onclick: () => { this.opts[key] = v; this.saveOpts(); [...s.children].forEach((b, i) => b.classList.toggle('on', options[i][0] === v)); after && after(); },
      }, txt)));
      bar.append(s);
    };
    if (t === 'brush' || t === 'eraser') {
      slider('Size', 'brushSize', 1, 500, 1, (v) => v, () => { this.showBrushSize = true; this.view.requestRender(); });
      slider('Opacity', 'brushOpacity', 0.05, 1, 0.05, (v) => Math.round(v * 100) / 100);
    }
    if (['fill', 'magic', 'wand'].includes(t)) {
      slider('Tolerance', 'tolerance', 0, 255, 1);
      toggle('Connected areas only', 'contiguous');
    }
    if (SELECT_TOOLS.includes(t)) {
      bar.append(h('span', { class: 'opt' }, 'Mode'));
      seg('selMode', [['new', 'New'], ['add', 'Add'], ['subtract', 'Subtract'], ['intersect', 'Overlap']]);
      if (t === 'rect_sel' || t === 'ellipse_sel') toggle('Perfect square / circle', 'square');
      if (t === 'poly' && this.view.poly) {
        btn('Close shape', 'check', () => this.view.finishPoly(), 'primary');
        btn('Cancel', 'x', () => this.view.cancelPoly());
      }
    }
    if (t === 'move') {
      toggle('Tap picks the layer', 'autoPick');
      bar.append(h('span', { class: 'opt' }, 'Two fingers'));
      seg('pinch', [['view', 'Zoom view'], ['layer', 'Resize/rotate layer']]);
      toggle('Move a copy', 'moveCopy');
      btn('Center', 'maximize', () => this.centerLayer());
      btn('Fit', 'scaling', () => this.fitLayer());
      btn('Flip', 'flip-horizontal-2', () => this.flipLayer(true));
    }
    if (t === 'crop') {
      const sel = h('select', { onchange: (e) => { this.opts.cropRatio = e.target.value; this.saveOpts(); this.view.constrainCrop('se'); this.view.requestRender(); } },
        ...CROP_RATIOS.map(([v, txt]) => h('option', { value: v, selected: v === this.opts.cropRatio }, txt)));
      bar.append(h('label', { class: 'opt' }, 'Ratio', sel));
      btn('Apply crop', 'check', () => this.applyCrop(), 'primary');
      btn('Whole picture', 'maximize', () => { this.view.crop = { x: 0, y: 0, w: this.doc.width, h: this.doc.height }; this.view.constrainCrop('se'); this.view.requestRender(); });
      btn('Crop to layer', 'layers', () => this.cropToLayer());
    }
    if (t === 'text') {
      btn('New text', 'plus', () => this.textAt(Math.round(this.doc.width / 4), Math.round(this.doc.height / 3), -1));
      btn('Import font', 'file-down', () => this.importFont());
    }
    if (t === 'picker' || t === 'brush' || t === 'fill') {
      btn('Swap colors', 'arrow-left-right', () => this.swapColors());
    }
    if (t === 'hand') {
      btn('Fit', 'maximize', () => this.view.fit());
      btn('100%', 'zoom-in', () => this.view.setZoom(1));
    }
  }

  selMode(e) {
    if (e && e.shiftKey && e.altKey) return 'intersect';
    if (e && e.shiftKey) return 'add';
    if (e && e.altKey) return 'subtract';
    return this.opts.selMode;
  }

  cropRatio() {
    const r = this.opts.cropRatio;
    if (r === 'free') return null;
    if (r === 'orig') return this.doc.width / this.doc.height;
    const [a, b] = r.split(':').map(Number);
    return a / b;
  }

  // ================================================================== selection
  setSelection(mask, quiet = false) {
    this.selection = mask && mask.length === this.doc.width * this.doc.height ? mask : null;
    this.selOutline = this.selection ? S.outline(this.selection, this.doc.width, this.doc.height) : null;
    this.view.requestRender();
    this.refreshSelBar();
    if (!quiet && this.selection) {
      const b = S.bounds(this.selection, this.doc.width, this.doc.height);
      if (b) hint(`Selected ${b.w} × ${b.h}`);
    }
  }

  applySelection(mask, mode) { this.setSelection(S.combine(this.selection, mask, mode)); }

  refreshSelBar() {
    const bar = $('#selbar');
    if (!this.selection) { bar.hidden = true; bar.innerHTML = ''; return; }
    bar.hidden = false;
    bar.innerHTML = '';
    const b = (label, ic, fn) => bar.append(h('button', { class: 'chip', onclick: fn, html: icon(ic) + escapeHtml(label) }));
    b('Cut', 'scissors', () => this.cut());
    b('Copy', 'copy', () => this.copy());
    b('Paste', 'clipboard-paste', () => this.paste());
    b('To new layer', 'layers', () => this.cutToLayer());
    b('Delete', 'trash-2', () => this.deleteSelection());
    b('Invert', 'replace', () => this.selectInverse());
    b('Crop', 'crop', () => this.cropToSelection());
    b('Deselect', 'x', () => this.setSelection(null));
  }

  // ================================================================== colors
  setColor(c, secondary = false, quiet = false) {
    c = normHex(c) || '#000000';
    if (secondary) this.secondary = c; else this.primary = c;
    store.set(secondary ? 'secondary' : 'primary', c);
    $('#swP').style.background = this.primary;
    $('#swS').style.background = this.secondary;
    this.refreshPanels();
    if (!quiet) hint((secondary ? 'Second color ' : 'Color ') + c);
  }

  swapColors() {
    const p = this.primary;
    this.setColor(this.secondary, false, true);
    this.setColor(p, true, true);
  }

  async chooseColor(secondary = false) {
    const c = await pickColor(secondary ? this.secondary : this.primary, secondary ? 'Second color' : 'Main color',
      [{ label: '+ Palette', close: false, onClick: (hex) => { this.addPalette(hex); toast('Saved ' + hex + ' to your palette'); return false; } }]);
    if (c) this.setColor(c, secondary);
  }

  addPalette(c, quiet = false) {
    c = normHex(c);
    if (!c || this.palette.includes(c)) return false;
    this.palette.push(c);
    store.set('palette', this.palette);
    if (!quiet) this.refreshPanels();
    return true;
  }

  renderColors(host) {
    host.innerHTML = '';
    const hex = h('input', { type: 'text', value: this.primary, maxlength: 7, style: { width: '108px' },
      onchange: (e) => { const c = normHex(e.target.value.startsWith('#') ? e.target.value : '#' + e.target.value); if (c) this.setColor(c); else toast('Not a color code'); } });
    host.append(
      h('div', { class: 'ptitle' }, 'Colors', h('span', { class: 'sp' })),
      h('div', { class: 'cswatches' },
        h('button', { class: 'bigsw', style: { background: this.primary }, title: 'Main color', onclick: () => this.chooseColor(false) }),
        h('button', { class: 'smsw', style: { background: this.secondary }, title: 'Second color', onclick: () => this.chooseColor(true) }),
        h('button', { class: 'tb', html: icon('arrow-left-right'), title: 'Swap', onclick: () => this.swapColors() }),
        hex),
      h('div', { class: 'dim', style: { marginTop: '6px' } }, 'Tap a swatch to create a color. Tap a saved color to use it; hold it for more.'),
    );
    const pal = h('div', { class: 'palette' });
    this.palette.forEach((c, i) => {
      const b = h('button', { style: { background: c }, title: c });
      let t = 0, long = false;
      b.addEventListener('pointerdown', () => { long = false; t = setTimeout(() => { long = true; this.paletteMenu(i); }, 500); });
      b.addEventListener('pointerup', () => clearTimeout(t));
      b.addEventListener('pointerleave', () => clearTimeout(t));
      b.addEventListener('contextmenu', (e) => { e.preventDefault(); clearTimeout(t); long = true; this.paletteMenu(i); });
      b.addEventListener('click', () => { if (!long) this.setColor(c); });
      pal.append(b);
    });
    host.append(pal, h('div', { class: 'row' },
      h('button', { class: 'chip', html: icon('plus') + 'Save color', onclick: () => { if (this.addPalette(this.primary)) toast('Saved ' + this.primary); } }),
      h('button', { class: 'chip', html: icon('pipette') + 'Pick from picture', onclick: () => { closeAllSheets(); this.selectTool('picker'); } }),
      h('button', { class: 'chip', html: icon('swatch-book') + 'Extract colors', onclick: () => this.extractColors() }),
      h('button', { class: 'chip', html: icon('ellipsis-vertical') + 'More', onclick: () => this.paletteMore() })));
  }

  paletteMenu(i) {
    const c = this.palette[i];
    const s = openSheet({ title: c, body: h('div', { class: 'menugrid' },
      menuItem('Use as main color', 'brush', () => { this.setColor(c); s.close(); }),
      menuItem('Use as second color', 'arrow-left-right', () => { this.setColor(c, true); s.close(); }),
      menuItem('One-step background', 'image', () => { s.close(); this.addSolidBackground(c); }),
      menuItem('Edit this color', 'palette', async () => { s.close(); const n = await pickColor(c, 'Edit color'); if (n) { this.palette[i] = n; store.set('palette', this.palette); this.refreshPanels(); } }),
      menuItem('Remove from palette', 'trash-2', () => { this.palette.splice(i, 1); store.set('palette', this.palette); this.refreshPanels(); s.close(); }),
    ) });
  }

  paletteMore() {
    const s = openSheet({ title: 'Palette', body: h('div', { class: 'menugrid' },
      menuItem('Extract from layer', 'layers', () => { s.close(); this.extractColors(true); }),
      menuItem('Extract from a file', 'image', () => { s.close(); this.pickFile('#fAny', 'image/*', async ([f]) => { const { canvas } = await F.readImage(f); this.extractColors(false, canvas); }); }),
      menuItem('Save palette file', 'download', async () => { s.close(); const r = await F.deliver(new Blob([JSON.stringify({ colors: this.palette }, null, 1)], { type: 'application/json' }), 'palette.json', 'files'); this.saveToast(r); }),
      menuItem('Load palette file', 'folder-open', () => { s.close(); this.pickFile('#fAny', '', async ([f]) => {
        try { const j = JSON.parse(await f.text()); const cols = (j.colors || j).map(normHex).filter(Boolean); if (!cols.length) throw 0; this.palette = cols; store.set('palette', cols); this.refreshPanels(); toast(`Loaded ${cols.length} colors`); } catch (e) { toast("That isn't a palette file"); }
      }); }),
      menuItem('Clear palette', 'trash-2', async () => { s.close(); if (await confirmSheet('Clear palette', 'Remove all saved colors?', 'Clear', 'danger')) { this.palette = []; store.set('palette', []); this.refreshPanels(); } }),
    ) });
  }

  showColors() {
    if (this.wide()) { $('#dockColors').scrollIntoView({ behavior: 'smooth' }); return; }
    const body = h('div');
    this.colorsSheet = openSheet({ title: 'Colors and palette', body, onClose: () => { this.colorsSheet = null; } });
    this.renderColors(body);
    this.colorsSheet.el.querySelector('.ptitle').remove();
  }

  // ================================================================== layers panel
  showLayers() {
    if (this.wide()) { document.body.classList.toggle('side-hidden'); this.view.resize(); this.refreshPanels(); return; }
    const body = h('div');
    this.layersSheet = openSheet({ title: 'Layers', body, onClose: () => { this.layersSheet = null; } });
    this.renderLayers(body);
  }

  renderLayers(host) {
    const d = this.doc, l = d.activeLayer;
    host.innerHTML = '';
    if (host.id === 'dockLayers') host.append(h('div', { class: 'ptitle' }, 'Layers'));
    const blend = h('select', { onchange: (e) => { if (l) { d.pushUndo(); l.blend = e.target.value; d.touch(); this.changed(); } } },
      ...Object.keys(BLENDS).map((b) => h('option', { value: b, selected: l && l.blend === b }, b)));
    const op = h('input', { type: 'range', min: 0, max: 100, value: l ? Math.round(l.opacity * 100) : 100 });
    const opv = h('span', {}, (l ? Math.round(l.opacity * 100) : 100) + '%');
    op.addEventListener('pointerdown', () => { if (l) d.pushUndo(); });
    op.oninput = () => { if (!l) return; l.opacity = op.value / 100; opv.textContent = op.value + '%'; d.touch(); this.view.requestRender(); };
    op.onchange = () => this.changed();
    host.append(h('div', { class: 'lprops' },
      'Blend', blend, h('label', { class: 'check', style: { minHeight: '0' } },
        h('input', { type: 'checkbox', checked: l && l.locked, onchange: (e) => { if (l) { l.locked = e.target.checked; this.changed(false); } } }), 'Lock'),
      'Opacity', op, opv));
    const list = h('div', { class: 'layerlist' });
    for (let i = d.layers.length - 1; i >= 0; i--) {
      const L = d.layers[i];
      const th = h('canvas', { class: 'thumb', width: 92, height: 92 });
      const g = th.getContext('2d');
      g.fillStyle = '#777'; g.fillRect(0, 0, 92, 92);
      g.fillStyle = '#999';
      for (let y = 0; y < 92; y += 12) for (let x = (y / 12) % 2 ? 12 : 0; x < 92; x += 24) g.fillRect(x, y, 12, 12);
      const s = Math.min(92 / L.w, 92 / L.h);
      g.imageSmoothingQuality = 'high';
      g.drawImage(L.canvas, (92 - L.w * s) / 2, (92 - L.h * s) / 2, L.w * s, L.h * s);
      const grip = h('div', { class: 'lgrip', html: icon('grip-vertical'), title: 'Drag up or down to restack', 'aria-label': 'Drag to restack' });
      const row = h('div', { class: 'lrow' + (i === d.active ? ' on' : ''), onclick: () => { if (d.active !== i) { d.active = i; this.changed(false); } } },
        grip,
        h('button', { class: 'tb', html: icon(L.visible ? 'eye' : 'eye-off'), 'aria-label': 'Show or hide',
          onclick: (e) => { e.stopPropagation(); d.pushUndo(); L.visible = !L.visible; d.touch(); this.changed(); } }),
        th,
        h('div', { class: 'lname' + (L.visible ? '' : ' off') }, L.name,
          h('small', {}, [L.text ? 'Text' : '', L.locked ? 'Locked' : '', L.blend !== 'Normal' ? L.blend : '', L.opacity < 1 ? Math.round(L.opacity * 100) + '%' : ''].filter(Boolean).join(' · ') || `${L.w}×${L.h}`)),
        h('button', { class: 'tb', html: icon('ellipsis-vertical'), 'aria-label': 'Layer options', onclick: (e) => { e.stopPropagation(); d.active = i; this.changed(false); this.layerMenu(); } }));
      list.append(row);
      this.attachLayerDrag(grip, row, list, i);
    }
    host.append(list);
    const lb = (ic, label, fn) => h('button', { html: icon(ic), title: label, 'aria-label': label, onclick: fn });
    host.append(h('div', { class: 'lbtns' },
      lb('plus', 'New layer', () => this.newLayer()),
      lb('copy', 'Duplicate', () => this.duplicateLayer()),
      lb('arrow-up', 'Move up', () => this.moveLayer(1)),
      lb('arrow-down', 'Move down', () => this.moveLayer(-1)),
      lb('merge', 'Merge down', () => this.mergeDown()),
      lb('trash-2', 'Delete layer', () => this.deleteLayer())));
  }

  layerMenu() {
    const l = this.doc.activeLayer;
    const s = openSheet({ title: l.name, body: h('div', { class: 'menugrid' },
      menuItem('Rename', 'pencil', async () => { s.close(); const v = await ask('Rename layer', [{ key: 'n', label: 'Name', value: l.name, autofocus: true }]); if (v && v.n.trim()) { this.doc.pushUndo(); l.name = v.n.trim(); this.changed(); } }),
      l.text ? menuItem('Edit text', 'type', () => { s.close(); this.editText(); }) : null,
      menuItem('Duplicate', 'copy', () => { s.close(); this.duplicateLayer(); }),
      menuItem('Merge down', 'merge', () => { s.close(); this.mergeDown(); }),
      menuItem('Center', 'maximize', () => { s.close(); this.centerLayer(); }),
      menuItem('Fit to picture', 'scaling', () => { s.close(); this.fitLayer(); }),
      menuItem('Resize…', 'scaling', () => { s.close(); this.scaleLayer(); }),
      menuItem('Rotate…', 'rotate-cw', () => { s.close(); this.rotateLayer(); }),
      menuItem('Flip sideways', 'flip-horizontal-2', () => { s.close(); this.flipLayer(true); }),
      menuItem('Flip upside down', 'flip-vertical-2', () => { s.close(); this.flipLayer(false); }),
      menuItem('Fill with main color', 'paint-bucket', () => { s.close(); this.fillPrimary(); }),
      menuItem('Clear', 'eraser', () => { s.close(); this.clearLayer(); }),
      menuItem('Select its content', 'square-dashed', () => { s.close(); this.selectLayerContent(); }),
      menuItem('Extract its colors', 'swatch-book', () => { s.close(); this.extractColors(true); }),
      menuItem('Save this layer…', 'download', () => { s.close(); this.showSave(true); }),
      menuItem('Delete', 'trash-2', () => { s.close(); this.deleteLayer(); }),
    ) });
  }

  // ================================================================== animation bar
  toggleAnimBar(force) {
    const bar = $('#animbar');
    bar.hidden = force != null ? !force : !bar.hidden;
    if (!bar.hidden) { this.renderAnimControls(); this.renderFrames(); } else this.stopPlay();
    this.updateTitle();
    this.view.resize();
  }

  renderAnimControls() {
    const bar = $('#animbar');
    const d = this.doc;
    if (!bar._built) {
      bar._built = true;
      bar.innerHTML = '';
      const tb = (ic, label, fn) => h('button', { class: 'tb', html: icon(ic), title: label, 'aria-label': label, onclick: fn });
      this.playBtn = tb('play', 'Play', () => this.togglePlay());
      this.delaySel = h('select', { title: 'Delay for the selected frames', onchange: (e) => this.setDelayFromSelect(e.target.value) });
      this.loopSel = h('select', { title: 'How many times it plays', onchange: (e) => this.setLoopFromSelect(e.target.value) });
      this.animInfo = h('span', { class: 'animinfo' });
      bar.append(h('div', { class: 'animrow' },
        tb('skip-back', 'First frame', () => this.goFrame(0)),
        tb('step-back', 'Previous frame', () => this.goFrame(this.doc.currentFrame - 1)),
        this.playBtn,
        tb('step-forward', 'Next frame', () => this.goFrame(this.doc.currentFrame + 1)),
        tb('square-plus', 'New frame', () => this.newFrame()),
        tb('copy', 'Duplicate frame + layers', () => this.duplicateFrameLayers()),
        tb('trash-2', 'Delete frame', () => this.deleteFrames()),
        tb('chevron-left', 'Move frame left (or drag the frame up, along, and back down)', () => this.moveFrame(-1)),
        tb('chevron-right', 'Move frame right (or drag the frame up, along, and back down)', () => this.moveFrame(1)),
        h('button', { class: 'chip', onclick: () => this.tween() }, 'Tween'),
        this.delaySel, this.loopSel, this.animInfo,
        tb('film', 'Show / hide the video strip', () => this.toggleVideoStrip()),
        tb('audio-lines', 'Show / hide the audio strip', () => this.toggleAudioStrip()),
        tb('ellipsis-vertical', 'More', () => this.animMenu()),
        h('button', { class: 'chip primary', html: icon('clapperboard') + 'Export', onclick: () => this.showExportAnim() })),
        h('div', { id: 'frames' }),
        this.buildVideoStrip(),
        this.buildAudioStrip());
      bar.addEventListener('pointerdown', (e) => { this.stripFocus = e.target.closest('.audiobox') ? 'audio' : e.target.closest('.videobox') ? 'video' : 'frames'; }, true);
    }
    this.syncPlayhead();
    this.showVideoTime();
    const f = d.frames[d.currentFrame];
    const dval = f ? f.delay : null;
    const known = DELAYS.find(([v]) => Math.abs(v - dval) < 1e-6);
    this.delaySel.innerHTML = '';
    for (const [v, t] of DELAYS) this.delaySel.append(h('option', { value: v, selected: known && known[0] === v }, t));
    this.delaySel.append(h('option', { value: 'other', selected: f && !known }, f && !known ? `${dval}s (other…)` : 'Other…'));
    this.delaySel.disabled = !d.animated;
    this.loopSel.innerHTML = '';
    const lk = LOOPS.find(([v]) => v === d.loop);
    for (const [v, t] of LOOPS) this.loopSel.append(h('option', { value: v, selected: lk && lk[0] === v }, t));
    this.loopSel.append(h('option', { value: 'other', selected: !lk }, !lk ? `Play ${d.loop}× (other…)` : 'Other…'));
    const tt = (t) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`;
    this.animInfo.textContent = d.animated ? `${d.currentFrame + 1} / ${d.frames.length} · ${tt(this.playhead)} / ${tt(d.timelineEnd())}` : '';
    this.playBtn.innerHTML = icon(this.playing ? 'square' : 'play');
    this.audioBox.style.display = d.animated ? '' : 'none';
    this.videoBox.style.display = d.animated ? '' : 'none';
    this.audioSelChanged();
  }

  renderFrames() {
    const host = $('#frames');
    if (!host || $('#animbar').hidden) return;
    const d = this.doc;
    host.innerHTML = '';
    if (!d.animated) {
      host.append(h('div', { class: 'animempty', html: '<b>No animation yet.</b> Tap <b>+ frame</b> (the square with a plus) to start. ' +
        'Each frame remembers which layers show, where they sit and how see-through they are. Or use <b>⋮ → Frames from layers</b>, ' +
        'or open an animated GIF or a video.' }));
      return;
    }
    d.capture();
    const s = Math.min(152 / d.width, 112 / d.height, 1);
    d.frames.forEach((fr, i) => {
      const c = h('canvas', { width: Math.max(1, Math.round(d.width * s)), height: Math.max(1, Math.round(d.height * s)) });
      const g = c.getContext('2d');
      g.fillStyle = '#888'; g.fillRect(0, 0, c.width, c.height);
      g.drawImage(d.renderFrame(i, s), 0, 0);
      const el = h('div', { class: 'frame' + (i === d.currentFrame ? ' cur' : '') + (this.selFrames.has(i) ? ' sel' : ''), ondblclick: () => this.setDelayFromSelect('other'), onclick: (e) => {
        if (el._long) { el._long = false; return; }  // a long-press already (un)selected it
        if (e.shiftKey) { this.selFrames.has(i) ? this.selFrames.delete(i) : this.selFrames.add(i); this.renderFrames(); return; }
        this.selFrames.clear();
        this.goFrame(i);
      } }, c, `${i + 1} · ${fr.delay}s`);
      this.attachFrameDrag(el, i, host);
      host.append(el);
    });
    const cur = host.children[d.currentFrame];
    if (cur) cur.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  selectedFrames() {
    const s = [...this.selFrames].filter((i) => i < this.doc.frames.length).sort((a, b) => a - b);
    return s.length ? s : (this.doc.animated ? [this.doc.currentFrame] : []);
  }
}

export { App, store, TOOLS, TOOL, SELECT_TOOLS, CROP_RATIOS, DELAYS, LOOPS, NEW_PRESETS };
