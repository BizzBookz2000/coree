// CORE E EDITOR - bottom sheets, dialogs, color picker, toasts. (c) 2026 Corey T. Lawson for ILLAHTAINMENT.
import { icon } from './icons.js';
import { $, escapeHtml, hexToRgb, rgbToHex, rgbToHsv, hsvToRgb, clamp, normHex } from './util.js';

export const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(c));
  return el;
};

// ------------------------------------------------------------------ toast + hint
let toastT = 0;
export function toast(msg, ms = 2600) {
  const t = $('#toast');
  if (!msg) return;
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastT);
  toastT = setTimeout(() => t.classList.remove('show'), ms);
}

let hintT = 0;
export function hint(msg, ms = 1500) {
  const t = $('#hint');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(hintT);
  hintT = setTimeout(() => t.classList.remove('show'), ms);
}

// ------------------------------------------------------------------ sheets
const stack = [];

export function openSheet({ title, body, buttons = [], onClose, dismiss = true, className = '' }) {
  const host = $('#sheets');
  const scrim = h('div', { class: 'scrim' });
  const content = typeof body === 'string' ? h('div', { html: body }) : body;
  const foot = buttons.length ? h('div', { class: 'sf' }) : null;
  const sheet = h('div', { class: 'sheet ' + className, role: 'dialog', 'aria-label': title || '' },
    h('div', { class: 'grip' }),
    h('div', { class: 'sh' }, h('h2', {}, title || ''), h('button', { class: 'tb', 'aria-label': 'Close', html: icon('x'), onclick: () => api.close() })),
    h('div', { class: 'sb' }, content), foot);
  const api = {
    el: sheet, body: content, closed: false,
    close(result) {
      if (api.closed) return;
      api.closed = true;
      const i = stack.indexOf(api);
      if (i >= 0) stack.splice(i, 1);
      scrim.remove();
      sheet.remove();
      if (onClose) onClose(result);
    },
  };
  for (const b of buttons) {
    foot.append(h('button', {
      class: b.kind || '', onclick: async () => {
        const r = b.onClick ? await b.onClick(api) : undefined;
        if (b.close !== false && r !== false) api.close(b.value);
      },
    }, b.label));
  }
  if (dismiss) scrim.addEventListener('click', () => api.close());
  host.append(scrim, sheet);
  stack.push(api);
  return api;
}

export const topSheet = () => stack[stack.length - 1];
export const sheetOpen = () => stack.length > 0;
export function closeTopSheet() { const s = topSheet(); if (s) { s.close(); return true; } return false; }
export function closeAllSheets() { while (stack.length) stack[stack.length - 1].close(); }

// ------------------------------------------------------------------ forms
/** fields: [{key,label,type,value,min,max,step,options,suffix,help}] -> values object or null */
export function ask(title, fields, { ok = 'OK', note } = {}) {
  return new Promise((resolve) => {
    const body = h('div');
    if (note) body.append(h('div', { class: 'note', html: note }));
    const get = {};
    for (const f of fields) body.append(field(f, get));
    let result = null;
    openSheet({
      title, body,
      buttons: [{ label: 'Cancel' }, { label: ok, kind: 'primary', onClick: () => { result = Object.fromEntries(Object.entries(get).map(([k, fn]) => [k, fn()])); } }],
      onClose: () => resolve(result),
    });
    const first = body.querySelector('input[type=text],input[type=number],textarea');
    if (first && fields.find((f) => f.autofocus)) setTimeout(() => first.focus(), 250);
  });
}

export function field(f, get) {
  const wrap = h('div', { class: 'field' });
  if (f.label && f.type !== 'checkbox') wrap.append(h('label', {}, f.label));
  let el;
  switch (f.type) {
    case 'range': {
      const r = h('input', { type: 'range', min: f.min ?? 0, max: f.max ?? 100, step: f.step ?? 1, value: f.value });
      const n = h('input', { type: 'number', class: 'num', min: f.min ?? 0, max: f.max ?? 100, step: f.step ?? 1, value: f.value });
      r.oninput = () => { n.value = r.value; f.onInput && f.onInput(+r.value); };
      n.oninput = () => { r.value = n.value; f.onInput && f.onInput(+n.value); };
      wrap.append(h('div', { class: 'inline' }, r, n, f.suffix ? h('span', { class: 'dim' }, f.suffix) : null));
      get[f.key] = () => clamp(+n.value, +(f.min ?? -Infinity), +(f.max ?? Infinity));
      break;
    }
    case 'number':
      el = h('input', { type: 'number', min: f.min, max: f.max, step: f.step ?? 1, value: f.value, inputmode: 'decimal' });
      wrap.append(f.suffix ? h('div', { class: 'inline' }, el, h('span', { class: 'dim' }, f.suffix)) : el);
      get[f.key] = () => clamp(+el.value || 0, +(f.min ?? -Infinity), +(f.max ?? Infinity));
      if (f.onInput) el.oninput = () => f.onInput(+el.value);
      break;
    case 'select':
      el = h('select', {}, ...f.options.map(([v, t]) => h('option', { value: v, selected: String(v) === String(f.value) }, t)));
      wrap.append(el);
      get[f.key] = () => el.value;
      if (f.onInput) el.onchange = () => f.onInput(el.value);
      break;
    case 'segmented': {
      let val = f.value;
      const seg = h('div', { class: 'seg' });
      f.options.forEach(([v, t]) => seg.append(h('button', {
        class: String(v) === String(val) ? 'on' : '', onclick: (e) => {
          val = v;
          [...seg.children].forEach((b) => b.classList.toggle('on', b === e.currentTarget));
          f.onInput && f.onInput(v);
        },
      }, t)));
      wrap.append(seg);
      get[f.key] = () => val;
      break;
    }
    case 'checkbox':
      el = h('input', { type: 'checkbox', checked: !!f.value });
      wrap.append(h('label', { class: 'check' }, el, f.label));
      get[f.key] = () => el.checked;
      if (f.onInput) el.onchange = () => f.onInput(el.checked);
      break;
    case 'textarea':
      el = h('textarea', { rows: f.rows || 3 });
      el.value = f.value ?? '';
      wrap.append(el);
      get[f.key] = () => el.value;
      if (f.onInput) el.oninput = () => f.onInput(el.value);
      break;
    case 'color': {
      let val = f.value;
      const sw = h('button', { class: 'smsw', style: { background: val }, onclick: async () => {
        const c = await pickColor(val, f.label);
        if (c) { val = c; sw.style.background = c; f.onInput && f.onInput(c); }
      } });
      wrap.append(h('div', { class: 'inline' }, sw, f.help ? h('span', { class: 'dim' }, f.help) : null));
      get[f.key] = () => val;
      break;
    }
    case 'html':
      wrap.append(h('div', { html: f.html }));
      break;
    default:
      el = h('input', { type: 'text', value: f.value ?? '', placeholder: f.placeholder || '' });
      wrap.append(el);
      get[f.key] = () => el.value;
      if (f.onInput) el.oninput = () => f.onInput(el.value);
  }
  if (f.help && f.type !== 'color') wrap.append(h('div', { class: 'dim', style: { marginTop: '4px' } }, f.help));
  return wrap;
}

/** buttons: [{label, value, kind}] -> value of the button pressed, or null */
export function choose(title, message, buttons) {
  return new Promise((resolve) => {
    let v = null;
    openSheet({
      title, body: h('div', { class: 'note', html: message }),
      buttons: buttons.map((b) => ({ label: b.label, kind: b.kind, onClick: () => { v = b.value; } })),
      onClose: () => resolve(v),
    });
  });
}

export const confirmSheet = (title, message, ok = 'OK', kind = 'primary') =>
  choose(title, message, [{ label: 'Cancel', value: false }, { label: ok, value: true, kind }]).then((v) => !!v);

export function progressSheet(title, cancellable = true) {
  const bar = h('div');
  const label = h('div', { class: 'dim' }, 'Starting…');
  const state = { cancelled: false };
  const s = openSheet({
    title, dismiss: false, body: h('div', {}, h('div', { class: 'progress' }, bar), label),
    buttons: cancellable ? [{ label: 'Cancel', onClick: () => { state.cancelled = true; } }] : [],
  });
  state.set = (frac, text) => { bar.style.width = Math.round(clamp(frac, 0, 1) * 100) + '%'; if (text) label.textContent = text; };
  state.close = () => s.close();
  return state;
}

// ------------------------------------------------------------------ color picker
export function pickColor(initial = '#1E88E5', title = 'Create a color', extraButtons = []) {
  return new Promise((resolve) => {
    let { r, g, b } = hexToRgb(initial) || { r: 30, g: 136, b: 229 };
    let { h: hue, s, v } = rgbToHsv(r, g, b);
    const sv = h('canvas', { class: 'sv', width: 600, height: 375 });
    const hb = h('canvas', { class: 'hue', width: 600, height: 34 });
    const oldSw = h('div', { style: { background: initial } });
    const newSw = h('div');
    const hex = h('input', { type: 'text', maxlength: 7, style: { width: '110px' } });
    const ins = ['R', 'G', 'B'].map(() => h('input', { type: 'number', min: 0, max: 255, inputmode: 'numeric' }));
    const draw = () => {
      const g1 = sv.getContext('2d');
      const base = hsvToRgb(hue, 1, 1);
      g1.fillStyle = rgbToHex(base.r, base.g, base.b);
      g1.fillRect(0, 0, sv.width, sv.height);
      let gr = g1.createLinearGradient(0, 0, sv.width, 0);
      gr.addColorStop(0, '#fff'); gr.addColorStop(1, 'rgba(255,255,255,0)');
      g1.fillStyle = gr; g1.fillRect(0, 0, sv.width, sv.height);
      gr = g1.createLinearGradient(0, 0, 0, sv.height);
      gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(1, '#000');
      g1.fillStyle = gr; g1.fillRect(0, 0, sv.width, sv.height);
      const x = s * sv.width, y = (1 - v) * sv.height;
      g1.lineWidth = 4; g1.strokeStyle = '#000'; g1.beginPath(); g1.arc(x, y, 14, 0, 7); g1.stroke();
      g1.lineWidth = 3; g1.strokeStyle = '#fff'; g1.beginPath(); g1.arc(x, y, 14, 0, 7); g1.stroke();
      const g2 = hb.getContext('2d');
      const hg = g2.createLinearGradient(0, 0, hb.width, 0);
      for (let i = 0; i <= 6; i++) { const c = hsvToRgb((i * 60) % 360, 1, 1); hg.addColorStop(i / 6, rgbToHex(c.r, c.g, c.b)); }
      g2.fillStyle = hg; g2.fillRect(0, 0, hb.width, hb.height);
      const hx = (hue / 360) * hb.width;
      g2.fillStyle = '#fff'; g2.fillRect(hx - 4, 0, 8, hb.height);
      g2.strokeStyle = '#000'; g2.lineWidth = 2; g2.strokeRect(hx - 4, 1, 8, hb.height - 2);
      const hx2 = rgbToHex(r, g, b);
      newSw.style.background = hx2;
      if (document.activeElement !== hex) hex.value = hx2;
      ins.forEach((el, i) => { if (document.activeElement !== el) el.value = [r, g, b][i]; });
    };
    const fromHsv = () => { ({ r, g, b } = hsvToRgb(hue, s, v)); draw(); };
    const drag = (el, fn) => {
      const go = (e) => { const rc = el.getBoundingClientRect(); fn(clamp((e.clientX - rc.left) / rc.width, 0, 1), clamp((e.clientY - rc.top) / rc.height, 0, 1)); };
      el.addEventListener('pointerdown', (e) => { el.setPointerCapture(e.pointerId); go(e); });
      el.addEventListener('pointermove', (e) => { if (e.buttons || e.pointerType === 'touch') { if (el.hasPointerCapture(e.pointerId)) go(e); } });
    };
    drag(sv, (x, y) => { s = x; v = 1 - y; fromHsv(); });
    drag(hb, (x) => { hue = Math.min(359.9, x * 360); fromHsv(); });
    hex.oninput = () => {
      const c = normHex(hex.value.startsWith('#') ? hex.value : '#' + hex.value);
      if (c && hex.value.replace('#', '').length >= 6) { ({ r, g, b } = hexToRgb(c)); ({ h: hue, s, v } = rgbToHsv(r, g, b)); draw(); }
    };
    ins.forEach((el, i) => { el.oninput = () => { const val = clamp(+el.value || 0, 0, 255); if (i === 0) r = val; else if (i === 1) g = val; else b = val; ({ h: hue, s, v } = rgbToHsv(r, g, b)); draw(); }; });
    const body = h('div', { class: 'cp' }, sv, hb,
      h('div', { class: 'prev' }, h('span', { class: 'dim' }, 'Old'), oldSw, h('span', { class: 'dim' }, 'New'), newSw),
      h('div', { class: 'rgb' }, hex, ...ins));
    let result = null;
    openSheet({
      title, body,
      buttons: [{ label: 'Cancel' }, ...extraButtons.map((x) => ({ ...x, onClick: () => x.onClick(rgbToHex(r, g, b)) })),
        { label: 'Use color', kind: 'primary', onClick: () => { result = rgbToHex(r, g, b); } }],
      onClose: () => resolve(result),
    });
    draw();
  });
}

export function menuItem(label, ic, run) {
  return h('button', { class: 'mi', onclick: run }, ic ? h('span', { html: icon(ic) }) : null, h('span', {}, label));
}

export { icon, escapeHtml };
