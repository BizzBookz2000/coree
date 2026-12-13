// CORE E EDITOR - text layers. Same properties as the desktop app's text layers.
// (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
import { newCanvas } from './util.js';

export const DEFAULT_TEXT = {
  text: 'Your text', family: 'sans-serif', size: 96, bold: true, italic: false, underline: false,
  shadow: false, align: 'left', color: '#000000', outline: 0, outline_color: '#000000',
};

// Fonts every Android phone has, plus a few common names (used if installed).
export const BUILTIN_FONTS = [
  ['sans-serif', 'Sans (Roboto)'], ['serif', 'Serif'], ['monospace', 'Monospace'],
  ['sans-serif-condensed', 'Condensed'], ['sans-serif-light', 'Light'], ['sans-serif-medium', 'Medium'],
  ['sans-serif-black', 'Black'], ['cursive', 'Cursive (script)'], ['casual', 'Casual'],
  ['sans-serif-smallcaps', 'Small caps'], ['serif-monospace', 'Typewriter'],
];

function fontString(p) {
  const fam = /[\s,]/.test(p.family) && !/^["']/.test(p.family) ? `"${p.family}"` : p.family;
  return `${p.italic ? 'italic ' : ''}${p.bold ? 'bold ' : ''}${Math.max(4, Math.round(p.size))}px ${fam}, sans-serif`;
}

export function renderText(props) {
  const p = { ...DEFAULT_TEXT, ...props };
  const size = Math.max(4, Math.round(p.size));
  const lines = String(p.text).split('\n');
  const meas = newCanvas(1, 1).getContext('2d');
  meas.font = fontString(p);
  const widths = lines.map((l) => meas.measureText(l).width);
  const m = meas.measureText('Hgjy|ÁÉ');
  const ascent = Math.ceil(m.fontBoundingBoxAscent || m.actualBoundingBoxAscent || size * 0.8);
  const descent = Math.ceil(m.fontBoundingBoxDescent || m.actualBoundingBoxDescent || size * 0.25);
  const lineH = Math.round((ascent + descent) * 1.08);
  const pad = Math.max(2, Math.floor(size / 5));
  const outline = Math.max(0, Math.round(p.outline || 0));
  const shadowD = p.shadow ? Math.max(2, Math.floor(size / 16)) : 0;
  const extra = outline + (p.shadow ? Math.max(2, Math.floor(size / 12)) : 0);
  const w = Math.ceil(Math.max(1, ...widths) + 2 * (pad + extra));
  const h = Math.ceil(lineH * lines.length + 2 * (pad + extra));
  const c = newCanvas(w, h);
  const g = c.getContext('2d');
  g.font = fontString(p);
  g.textBaseline = 'alphabetic';
  g.lineJoin = 'round';
  g.lineCap = 'round';
  lines.forEach((line, i) => {
    const lw = widths[i];
    const x = p.align === 'center' ? (w - lw) / 2 : p.align === 'right' ? w - lw - pad - extra : pad + extra;
    const y = pad + extra + ascent + i * lineH;
    const underline = (col, dx = 0, dy = 0, stroke = 0) => {
      if (!p.underline || !line) return;
      const t = Math.max(1, size / 14);
      const uy = y + Math.max(2, size / 10);
      g.fillStyle = col;
      g.fillRect(x + dx - stroke, uy + dy - stroke, lw + stroke * 2, t + stroke * 2);
    };
    if (shadowD) {
      g.fillStyle = 'rgba(0,0,0,0.55)';
      if (outline) { g.strokeStyle = 'rgba(0,0,0,0.55)'; g.lineWidth = outline * 2; g.strokeText(line, x + shadowD, y + shadowD); }
      g.fillText(line, x + shadowD, y + shadowD);
      underline('rgba(0,0,0,0.55)', shadowD, shadowD);
    }
    if (outline) {
      g.strokeStyle = p.outline_color;
      g.lineWidth = outline * 2;
      g.strokeText(line, x, y);
      underline(p.outline_color, 0, 0, outline);
    }
    g.fillStyle = p.color;
    g.fillText(line, x, y);
    underline(p.color);
  });
  return c;
}
