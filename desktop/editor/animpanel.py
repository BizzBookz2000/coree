"""Animation panel (ImageReady-style frame strip) and the animation dialogs."""
import bisect
import os

from PySide6.QtCore import Qt, QSize, QTimer, Signal, QItemSelectionModel, QElapsedTimer, QRect, QPoint, QEvent
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter, QPen, QPolygon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog, QScrollBar, QApplication,
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QToolButton, QComboBox, QLabel,
    QDialog, QFormLayout, QSpinBox, QCheckBox, QDialogButtonBox, QInputDialog, QMenu, QAbstractItemView,
    QDoubleSpinBox, QSlider, QPushButton, QStackedWidget, QMessageBox, QSizePolicy, QProgressDialog,
)

from . import animation, audio

THUMB = QSize(96, 72)
DELAYS = [("No delay", 0.0), ("0.05 sec", 0.05), ("0.1 sec", 0.1), ("0.2 sec", 0.2), ("0.5 sec", 0.5),
          ("1 sec", 1.0), ("2 sec", 2.0), ("5 sec", 5.0)]
LOOPS = [("Loop forever", 0), ("Play once", 1), ("Play 2 times", 2), ("Play 3 times", 3), ("Play 5 times", 5)]


def delay_text(d):
    return ("%.2f" % d).rstrip("0").rstrip(".") + "s"


def frame_icon(img):
    pm = QPixmap(THUMB)
    pm.fill(QColor(70, 70, 74))
    p = QPainter(pm)
    for y in range(0, THUMB.height(), 6):
        for x in range(0, THUMB.width(), 6):
            if (x // 6 + y // 6) % 2:
                p.fillRect(x, y, 6, 6, QColor(92, 92, 96))
    s = min(THUMB.width() / max(1, img.width()), THUMB.height() / max(1, img.height()))
    w, h = max(1, int(img.width() * s)), max(1, int(img.height() * s))
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage((THUMB.width() - w) // 2, (THUMB.height() - h) // 2,
                img.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.end()
    return QIcon(pm)


def time_text(t):
    t = max(0.0, t)
    return "%d:%04.1f" % (int(t // 60), t % 60)


# =============================================================================== frame strip
class FrameStrip(QListWidget):
    """The film strip. Press a frame and drag it left / right: a yellow bar shows where it will snap in, release to
    drop it there. Several selected frames move together. Plus keyboard control."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._slot = None
        self._press = None      # (pos, row) of a press on a frame
        self._dragging = None   # rows being dragged
        self._ghost = None
        self._mouse_x = 0
        self.setDragEnabled(False)  # our own mouse drag below is simpler and works the same everywhere
        self.setMouseTracking(True)
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(30)
        self._scroll_timer.timeout.connect(self._auto_scroll)

    def _slot_at(self, pos):
        """Where a drop at `pos` lands: the index of the gap between frames (0 .. count)."""
        slot = 0
        for r in range(self.count()):
            if pos.x() > self.visualItemRect(self.item(r)).center().x():
                slot = r + 1
        return slot

    def mousePressEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        if e.button() == Qt.LeftButton and it is not None:
            self._press = (e.position().toPoint(), self.row(it))
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._dragging is None and self._press and e.buttons() & Qt.LeftButton:
            if (pos - self._press[0]).manhattanLength() >= QApplication.startDragDistance():
                self._start_drag(pos)
        if self._dragging is not None:
            self._mouse_x = pos.x()
            self._move_ghost(pos)
            s = self._slot_at(pos)
            if s != self._slot:
                self._slot = s
                self.viewport().update()
            return  # no rubber-band selection while dragging
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._dragging is not None:
            rows, slot = self._dragging, self._slot_at(e.position().toPoint())
            self._end_drag()
            self.panel.move_frames(rows, slot)
            return
        self._press = None
        super().mouseReleaseEvent(e)

    def _start_drag(self, pos):
        row = self._press[1]
        sel = sorted(self.row(i) for i in self.selectedItems())
        rows = sel if row in sel and len(sel) > 1 else [row]
        self.panel.stop()
        self._dragging = rows
        self._slot = self._slot_at(pos)
        g = QLabel(self.viewport())
        pm = self.item(row).icon().pixmap(THUMB)
        g.setPixmap(pm)
        g.setStyleSheet("border:2px solid #ffcc33; background:#222;")
        g.setToolTip("")
        g.adjustSize()
        g.setWindowOpacity(0.85)
        g.setAttribute(Qt.WA_TransparentForMouseEvents)
        if len(rows) > 1:
            n = QLabel(str(len(rows)), g)
            n.setStyleSheet("background:#ffcc33;color:#000;border-radius:8px;padding:0 5px;font-weight:bold;")
            n.move(2, 2)
        g.show()
        self._ghost = g
        self.viewport().setCursor(Qt.ClosedHandCursor)
        self._scroll_timer.start()

    def _move_ghost(self, pos):
        if self._ghost:
            self._ghost.move(pos.x() - self._ghost.width() // 2, max(0, pos.y() - self._ghost.height() // 2 - 6))

    def _auto_scroll(self):
        sb = self.horizontalScrollBar()
        w = self.viewport().width()
        if self._mouse_x < 40:
            sb.setValue(sb.value() - 14)
        elif self._mouse_x > w - 40:
            sb.setValue(sb.value() + 14)
        else:
            return
        s = self._slot_at(QPoint(self._mouse_x, 10))
        if s != self._slot:
            self._slot = s
            self.viewport().update()

    def _end_drag(self):
        self._scroll_timer.stop()
        if self._ghost:
            self._ghost.deleteLater()
            self._ghost = None
        self._dragging = None
        self._press = None
        self._slot = None
        self.viewport().unsetCursor()
        self.viewport().update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._slot is None or self.count() == 0:
            return
        if self._slot < self.count():
            x = self.visualItemRect(self.item(self._slot)).left() - 3
        else:
            x = self.visualItemRect(self.item(self.count() - 1)).right() + 3
        p = QPainter(self.viewport())
        p.fillRect(x - 2, 2, 4, self.viewport().height() - 4, QColor("#ffcc33"))
        p.fillRect(x - 6, 2, 12, 3, QColor("#ffcc33"))
        p.fillRect(x - 6, self.viewport().height() - 5, 12, 3, QColor("#ffcc33"))
        p.end()

    def wheelEvent(self, e):
        d = e.angleDelta()
        step = d.x() if abs(d.x()) > abs(d.y()) else d.y()
        sb = self.horizontalScrollBar()
        sb.setValue(sb.value() - step)
        e.accept()

    KEYS = {Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End, Qt.Key_Return,
            Qt.Key_Enter, Qt.Key_Insert, Qt.Key_Plus, Qt.Key_Equal}

    def event(self, e):
        # keys used here win over the window's menu shortcuts (e.g. Delete = Clear Layer) while the strip has focus
        if e.type() == QEvent.ShortcutOverride and e.key() in self.KEYS and \
                not (e.modifiers() & ~(Qt.ControlModifier | Qt.ShiftModifier | Qt.KeypadModifier)):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        p, main = self.panel, self.panel.main
        n = len(p.doc.frames)
        if k == Qt.Key_Escape and self._dragging is not None:
            self._end_drag()
        elif k in (Qt.Key_Delete, Qt.Key_Backspace):
            main.anim_delete_frames()
        elif k in (Qt.Key_Left, Qt.Key_Right) and ctrl:
            main.anim_move_frame(-1 if k == Qt.Key_Left else 1)
        elif k in (Qt.Key_Left, Qt.Key_Right) and not shift:
            p.go(p.doc.current_frame + (-1 if k == Qt.Key_Left else 1))
        elif k == Qt.Key_Home and not shift:
            p.go(0)
        elif k == Qt.Key_End and not shift:
            p.go(n - 1)
        elif k in (Qt.Key_Return, Qt.Key_Enter) and not ctrl:
            p._delay_chosen(len(DELAYS))
        elif k in (Qt.Key_Insert, Qt.Key_Plus, Qt.Key_Equal) and not ctrl:
            main.anim_new_frame()
        else:
            super().keyPressEvent(e)


# =============================================================================== audio strip
CLIP_COLOR = QColor(40, 150, 140)
CLIP_MUTED = QColor(90, 90, 96)


class AudioStrip(QWidget):
    """Timeline under the film strip: drag clips to move them, drag their ends to trim, drag the little squares
    on the top corners to fade in / out, click the ruler to move the playhead."""
    RULER = 18
    EDGE = 7

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.pps = 60.0        # pixels per second
        self.offset = 0        # horizontal scroll in pixels
        self.selected = None   # clip id
        self._drag = None
        self.setMinimumHeight(self.RULER + 52)
        self.setFixedHeight(self.RULER + 52)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context)

    @property
    def doc(self):
        return self.panel.doc

    # ---- geometry
    def x_of(self, t):
        return int(round(t * self.pps)) - self.offset + 4

    def t_of(self, x):
        return max(0.0, (x + self.offset - 4) / self.pps)

    def content_width(self):
        end = max(self.doc.timeline_end() if self.doc.animated else 0.0, self.doc.audio_end()) + 2.0
        return int(end * self.pps) + 8

    def clip(self, cid=None):
        cid = cid or self.selected
        return next((c for c in self.doc.audio_clips if c["id"] == cid), None)

    def clip_rect(self, c):
        x0 = self.x_of(c["start"])
        x1 = self.x_of(c["start"] + self.doc.clip_length(c))
        return x0, x1, self.RULER + 3, self.height() - 3

    def loop_x(self, c):
        """x of a looping clip's loop point (in its first pass)."""
        lf = c["in"] if c.get("loop_from") is None else c["loop_from"]
        return self.x_of(c["start"] + max(0.0, lf - c["in"]))

    def clip_at(self, x, y):
        if y < self.RULER:
            return None
        for c in reversed(self.doc.audio_clips):
            x0, x1, _, _ = self.clip_rect(c)
            if x0 - 2 <= x <= x1 + 2:
                return c
        return None

    def fit(self):
        total = max(self.doc.timeline_end() if self.doc.animated else 0.0, self.doc.audio_end(), 1.0)
        self.pps = max(8.0, min(400.0, (self.width() - 40) / total))
        self.offset = 0
        self.panel._sync_scroll()
        self.update()

    def zoom(self, factor, anchor_x=None):
        if anchor_x is None:
            anchor_x = self.x_of(self.panel.playhead)
        t = self.t_of(anchor_x)
        self.pps = max(4.0, min(800.0, self.pps * factor))
        self.offset = max(0, int(round(t * self.pps)) + 4 - anchor_x)
        self.panel._sync_scroll()
        self.update()

    def ensure_visible(self, t):
        x = self.x_of(t)
        if x < 0 or x > self.width() - 10:
            self.offset = max(0, int(t * self.pps) - self.width() // 3)
            self.panel._sync_scroll()

    # ---- painting
    def paintEvent(self, e):
        from . import audio
        doc = self.doc
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(38, 38, 42))
        p.fillRect(0, 0, w, self.RULER, QColor(52, 52, 58))
        total = doc.timeline_end() if doc.animated else 0.0
        # frames along the ruler: a tick at every frame start, repeated for every loop of the frames;
        # the frame showing is shaded
        if doc.animated:
            starts = doc.frame_starts()
            pas = starts[-1]
            cf = doc.current_frame
            k0 = int(self.panel.playhead // pas) if pas > 0 else 0
            if pas > 0 and k0 * pas + starts[cf] > self.panel.playhead + 1e-6:
                k0 = max(0, k0 - 1)
            sx0 = self.x_of(k0 * pas + starts[cf])
            p.fillRect(sx0, 0, max(2, int((starts[cf + 1] - starts[cf]) * self.pps)), self.RULER, QColor(70, 95, 140))
            k = 0
            while pas > 0 and k * pas < max(total, pas) and self.x_of(k * pas) < w:
                if self.x_of((k + 1) * pas) >= 0:
                    p.setPen(QColor(120, 140, 175) if k == 0 else QColor(95, 105, 130))
                    for s0 in starts[:-1]:
                        x = self.x_of(k * pas + s0)
                        if 0 <= x <= w:
                            p.drawLine(x, self.RULER - (6 if s0 else 12), x, self.RULER)
                    if k:
                        xk = self.x_of(k * pas)
                        p.setPen(QPen(QColor(150, 160, 190, 120), 1, Qt.DotLine))
                        p.drawLine(xk, self.RULER, xk, h)
                k += 1
                if k > 2000:
                    break
            # past the end is greyed: it isn't played or exported
            xe = self.x_of(total)
            if xe < w:
                p.fillRect(max(0, xe), self.RULER, w - max(0, xe), h - self.RULER, QColor(0, 0, 0, 70))
                p.setPen(QPen(QColor(230, 90, 90), 1, Qt.DashLine))
                p.drawLine(xe, 0, xe, h)
        # seconds
        step = next(s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300) if s * self.pps >= 55)
        p.setPen(QColor(170, 170, 178))
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.5))
        p.setFont(f)
        t = (self.offset // max(1, int(step * self.pps))) * step
        while self.x_of(t) < w:
            x = self.x_of(t)
            p.drawLine(x, 0, x, 5)
            p.drawText(x + 3, 11, ("%g" % round(t, 2)) + "s")
            t += step
        # clips
        if not doc.audio_clips:
            p.setPen(QColor(150, 150, 158))
            p.drawText(QRect(8, self.RULER, w - 16, h - self.RULER), Qt.AlignVCenter | Qt.AlignLeft,
                       "♪  No sound yet - click  Add Audio…  or drop a sound file (MP3, WAV, M4A…) here. "
                       "It plays along with the frames and goes into MP4 / MOV / WEBM / MKV / AVI exports.")
        for c in doc.audio_clips:
            x0, x1, y0, y1 = self.clip_rect(c)
            if x1 < 0 or x0 > w:
                continue
            sel = c["id"] == self.selected
            base = CLIP_MUTED if c.get("mute") else CLIP_COLOR
            p.setPen(Qt.NoPen)
            p.setBrush(base.darker(130) if not sel else base)
            p.drawRoundedRect(x0, y0, max(3, x1 - x0), y1 - y0, 4, 4)
            # waveform, scaled by the volume and fades
            try:
                peaks = audio.peaks_for(doc, c["src"]) if c["src"] in doc.audio_sources else None
            except Exception:
                peaks = None
            mid = (y0 + y1) // 2
            half = (y1 - y0) // 2 - 3
            length = doc.clip_length(c)
            if peaks is not None and len(peaks):
                norm = 1.0 / max(0.125, float(peaks.max()))  # quiet recordings are drawn bigger
                p.setPen(QColor(200, 240, 230) if not c.get("mute") else QColor(150, 150, 150))
                for x in range(max(x0, 0), min(x1, w)):
                    ct = (x - x0) / self.pps
                    st = doc.clip_src_time(c, ct)
                    i0 = int(st * audio.PEAK_RATE)
                    i1 = max(i0 + 1, int((st + 1.0 / self.pps) * audio.PEAK_RATE))
                    if i0 >= len(peaks):
                        break
                    v = float(peaks[i0:i1].max())
                    env = c.get("gain", 1.0)
                    if c["fade_in"] > 0 and ct < c["fade_in"]:
                        env *= ct / c["fade_in"]
                    if c["fade_out"] > 0 and ct > length - c["fade_out"]:
                        env *= max(0.0, (length - ct) / c["fade_out"])
                    a = max(1, int(min(1.0, v * env * norm) * half))
                    p.drawLine(x, mid - a, x, mid + a)
            # fades as shaded triangles + handles
            p.setPen(QPen(QColor(255, 255, 255, 200), 1))
            fi = self.x_of(c["start"] + c["fade_in"])
            fo = self.x_of(c["start"] + length - c["fade_out"])
            p.setBrush(QColor(0, 0, 0, 90))
            if c["fade_in"] > 0:
                p.drawPolygon(QPolygon([QPoint(x0, y0), QPoint(fi, y0), QPoint(x0, y1)]))
            if c["fade_out"] > 0:
                p.drawPolygon(QPolygon([QPoint(fo, y0), QPoint(x1, y0), QPoint(x1, y1)]))
            if sel:
                p.setBrush(QColor(255, 255, 255))
                p.drawRect(fi - 4, y0, 8, 8)
                p.drawRect(fo - 4, y0, 8, 8)
            # looping: a dotted line where every repeat starts, and the loop point (yellow) when selected
            if c.get("loop"):
                base_len = c["out"] - c["in"]
                lf = c["in"] if c.get("loop_from") is None else c["loop_from"]
                seg = max(0.02, c["out"] - lf)
                p.setPen(QPen(QColor(255, 204, 51, 170), 1, Qt.DotLine))
                tt = base_len
                n = 0
                while tt < length - 1e-3 and n < 500:
                    xr = self.x_of(c["start"] + tt)
                    if xr > w:
                        break
                    if xr >= 0:
                        p.drawLine(xr, y0, xr, y1)
                        p.drawText(xr + 2, y0 + 11, "↻")
                    tt += seg
                    n += 1
                if sel:
                    lx = self.loop_x(c)
                    p.setPen(QPen(QColor("#ffcc33"), 2))
                    p.drawLine(lx, y0 + 2, lx, y1 - 2)
                    p.setBrush(QColor("#ffcc33"))
                    p.setPen(Qt.NoPen)
                    p.drawPolygon(QPolygon([QPoint(lx - 6, y1), QPoint(lx + 6, y1), QPoint(lx, y1 - 9)]))
            # label
            p.setPen(QColor(255, 255, 255))
            name = doc.audio_sources.get(c["src"], {}).get("name", "?")
            vol = int(round(c.get("gain", 1.0) * 100))
            label = "%s%s%s%s" % ("🔇 " if c.get("mute") else "", "🔁 " if c.get("loop") else "", name,
                                  "  %d%%" % vol if vol != 100 else "")
            p.drawText(QRect(x0 + 6, y1 - 16, max(0, x1 - x0 - 10), 14), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(label, Qt.ElideRight, max(0, x1 - x0 - 10)))
            if sel:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#ffcc33"), 2))
                p.drawRoundedRect(x0, y0, max(3, x1 - x0), y1 - y0, 4, 4)
        # playhead
        x = self.x_of(self.panel.playhead)
        p.setPen(QPen(QColor(255, 80, 80), 2))
        p.drawLine(x, 0, x, h)
        p.setBrush(QColor(255, 80, 80))
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygon([QPoint(x - 5, 0), QPoint(x + 5, 0), QPoint(x, 7)]))
        if self.hasFocus():
            p.setPen(QPen(QColor(90, 140, 220), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(0, 0, w - 1, h - 1)
        p.end()

    # ---- snapping: frame starts, the playhead and other clips' edges
    def _snap(self, t, exclude=None, alt=False):
        if alt:
            return t
        cands = [0.0, self.panel.playhead]
        if self.doc.animated:
            st = self.doc.frame_starts()
            pas, end = st[-1], max(self.doc.timeline_end(), st[-1]) + 30
            k = 0
            while pas > 0 and k * pas <= end and k < 400:
                cands += [k * pas + s0 for s0 in st]
                k += 1
        for c in self.doc.audio_clips:
            if c["id"] != exclude:
                cands += [c["start"], c["start"] + self.doc.clip_length(c)]
        best = min(cands, key=lambda s: abs(s - t))
        return best if abs(best - t) * self.pps <= 8 else t

    # ---- mouse
    def mousePressEvent(self, e):
        self.setFocus()
        x, y = e.position().x(), e.position().y()
        if e.button() != Qt.LeftButton:
            c = self.clip_at(x, y)
            if c:
                self.selected = c["id"]
                self.panel._audio_selection_changed()
            return
        c = self.clip_at(x, y)
        if c is None:
            self.selected = None
            self.panel._audio_selection_changed()
            self._drag = {"mode": "scrub"}
            self.panel.seek(self.t_of(x))
            return
        was_sel = self.selected == c["id"]
        self.selected = c["id"]
        self.panel._audio_selection_changed()
        x0, x1, y0, y1 = self.clip_rect(c)
        length = self.doc.clip_length(c)
        fi = self.x_of(c["start"] + c["fade_in"])
        fo = self.x_of(c["start"] + length - c["fade_out"])
        if c.get("loop") and was_sel and y >= y1 - 12 and abs(x - self.loop_x(c)) <= 7:
            mode = "loop_pt"
        elif y <= y0 + 10 and abs(x - fi) <= 6:
            mode = "fade_in"
        elif y <= y0 + 10 and abs(x - fo) <= 6:
            mode = "fade_out"
        elif abs(x - x0) <= self.EDGE:
            mode = "trim_l"
        elif abs(x - x1) <= self.EDGE:
            mode = "trim_r"
        else:
            mode = "move"
        self._drag = {"mode": mode, "x": x, "orig": dict(c), "undo": False, "clip": c}
        self.update()

    def mouseMoveEvent(self, e):
        x, y = e.position().x(), e.position().y()
        d = self._drag
        if not d:
            c = self.clip_at(x, y)
            cur = Qt.ArrowCursor
            if c:
                x0, x1, y0, y1 = self.clip_rect(c)
                length = self.doc.clip_length(c)
                fi = self.x_of(c["start"] + c["fade_in"])
                fo = self.x_of(c["start"] + length - c["fade_out"])
                if c["id"] == self.selected and y <= y0 + 10 and (abs(x - fi) <= 6 or abs(x - fo) <= 6):
                    cur = Qt.PointingHandCursor
                elif c["id"] == self.selected and c.get("loop") and y >= y1 - 12 and abs(x - self.loop_x(c)) <= 7:
                    cur = Qt.SizeHorCursor
                elif abs(x - x0) <= self.EDGE or abs(x - x1) <= self.EDGE:
                    cur = Qt.SizeHorCursor
                else:
                    cur = Qt.OpenHandCursor
            self.setCursor(cur)
            return
        if d["mode"] == "scrub":
            self.panel.seek(self.t_of(x))
            return
        if not (e.buttons() & Qt.LeftButton):
            return
        c, o = d["clip"], d["orig"]
        dt = (x - d["x"]) / self.pps
        if not d["undo"]:
            if abs(x - d["x"]) < 3:
                return
            # snapshot the state from before the drag
            cur = dict(c)
            c.update(o)
            self.doc.push_undo()
            c.update(cur)
            d["undo"] = True
        alt = bool(e.modifiers() & Qt.AltModifier)
        length = self.doc.clip_length(o)
        try:
            from . import audio
            src_len = audio.duration_of(self.doc, c["src"])
        except Exception:
            src_len = o["out"]
        if d["mode"] == "move":
            s = max(0.0, o["start"] + dt)
            s2 = self._snap(s, c["id"], alt)
            if s2 == s:  # try snapping the clip's end instead
                e2 = self._snap(s + length, c["id"], alt)
                s2 = e2 - length if e2 - length >= 0 else s
            c["start"] = max(0.0, s2)
        elif d["mode"] == "trim_l":
            new_start = self._snap(max(0.0, o["start"] + dt), c["id"], alt)
            new_in = o["in"] + (new_start - o["start"])
            new_in = max(0.0, min(new_in, o["out"] - 0.05))
            c["in"] = new_in
            c["start"] = max(0.0, o["start"] + (new_in - o["in"]))
            if c.get("loop"):
                if o.get("len"):
                    c["len"] = max(0.05, o["len"] - (new_in - o["in"]))
                if c.get("loop_from") is not None and c["loop_from"] < new_in:
                    c["loop_from"] = new_in
            c["fade_in"] = min(c["fade_in"], self.doc.clip_length(c))
        elif d["mode"] == "trim_r":
            new_end = self._snap(o["start"] + length + dt, c["id"], alt)
            if c.get("loop"):  # a looping clip can be stretched as long as you like
                c["len"] = max(0.05, new_end - o["start"])
            else:
                c["out"] = max(o["in"] + 0.05, min(src_len, o["in"] + new_end - o["start"]))
            c["fade_out"] = min(c["fade_out"], self.doc.clip_length(c))
        elif d["mode"] == "loop_pt":
            lf0 = o["in"] if o.get("loop_from") is None else o["loop_from"]
            t_new = self._snap(o["start"] + (lf0 - o["in"]) + dt, c["id"], alt)
            c["loop_from"] = round(max(o["in"], min(o["out"] - 0.05, o["in"] + t_new - o["start"])), 4)
            self.panel.main.statusBar().showMessage("Loop point: repeats start %s into the sound" %
                                                    time_text(c["loop_from"]), 2000)
        elif d["mode"] == "fade_in":
            c["fade_in"] = round(max(0.0, min(length - c["fade_out"], o["fade_in"] + dt)), 3)
        elif d["mode"] == "fade_out":
            c["fade_out"] = round(max(0.0, min(length - c["fade_in"], o["fade_out"] - dt)), 3)
        self.doc.audio_changed()
        self.panel._audio_selection_changed()
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag.get("undo"):
            self.panel.main.update_title()
            self.panel._sync_scroll()
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        c = self.clip_at(e.position().x(), e.position().y())
        if c:
            self.selected = c["id"]
            self.panel.audio_volume_dialog()

    def wheelEvent(self, e):
        d = e.angleDelta()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.15 if d.y() > 0 else 1 / 1.15, int(e.position().x()))
        else:
            step = d.x() if abs(d.x()) > abs(d.y()) else d.y()
            self.offset = max(0, min(self.offset - step, max(0, self.content_width() - self.width())))
            self.panel._sync_scroll()
            self.update()
        e.accept()

    KEYS = {Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_S, Qt.Key_M, Qt.Key_L, Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right,
            Qt.Key_Plus, Qt.Key_Equal, Qt.Key_Minus}

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in self.KEYS and \
                not (e.modifiers() & ~(Qt.ShiftModifier | Qt.KeypadModifier)):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        p = self.panel
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            p.audio_delete()
        elif k == Qt.Key_S and not ctrl:
            p.audio_split()
        elif k == Qt.Key_M and not ctrl:
            p.audio_mute()
        elif k == Qt.Key_L and not ctrl:
            p.audio_loop()
        elif k == Qt.Key_Up:
            p.audio_nudge_volume(0.1)
        elif k == Qt.Key_Down:
            p.audio_nudge_volume(-0.1)
        elif k in (Qt.Key_Left, Qt.Key_Right):
            p.go(p.doc.current_frame + (-1 if k == Qt.Key_Left else 1))
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom(1.25)
        elif k == Qt.Key_Minus:
            self.zoom(0.8)
        else:
            super().keyPressEvent(e)

    # ---- drop sound files here
    def dragEnterEvent(self, e):
        from . import audio
        if e.mimeData().hasUrls() and any(os.path.splitext(u.toLocalFile())[1].lower() in audio.AUDIO_EXTS
                                          for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        t = self.t_of(e.position().x())
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.panel.add_audio_files(files, t))

    def _context(self, pos):
        c = self.clip_at(pos.x(), pos.y())
        m = QMenu(self)
        m.addAction("Add Audio…", self.panel.add_audio)
        if c:
            self.selected = c["id"]
            self.update()
            m.addSeparator()
            m.addAction("Split at Playhead  (S)", self.panel.audio_split)
            m.addAction("Fade In", lambda: self.panel.audio_fade("in"))
            m.addAction("Fade Out", lambda: self.panel.audio_fade("out"))
            m.addAction("Volume…", self.panel.audio_volume_dialog)
            m.addAction("Unmute  (M)" if c.get("mute") else "Mute  (M)", self.panel.audio_mute)
            m.addSeparator()
            m.addAction("Loop Off  (L)" if c.get("loop") else "Loop  (L)", self.panel.audio_loop)
            m.addAction("Set Loop Point at Playhead", self.panel.audio_loop_point_here)
            if c.get("loop") and c.get("len"):
                m.addAction("Loop Until the End", self.panel.audio_loop_to_end)
            m.addSeparator()
            m.addAction("Move Start to Playhead", self.panel.audio_to_playhead)
            m.addAction("Duplicate Clip", self.panel.audio_duplicate)
            m.addAction("Delete Clip  (Del)", self.panel.audio_delete)
        m.addSeparator()
        m.addAction("Zoom to Fit", self.fit)
        m.exec(self.mapToGlobal(pos))


VCLIP_COLOR = QColor(70, 90, 160)


class VideoStrip(QWidget):
    """Video clips on the same timeline as the frames and the sound (shares the audio strip's zoom and scroll).
    Drag a clip to move it (snaps to frames, the playhead and other clips), drag its ends to trim, drag the white
    squares on its top corners to set how long the transitions in / out last. Click empty space to move the
    playhead."""
    EDGE = 7

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.selected = None
        self._drag = None
        self.setFixedHeight(58)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._context)

    @property
    def doc(self):
        return self.panel.doc

    # shared timeline geometry (the audio strip owns zoom + scroll)
    def x_of(self, t):
        return self.panel.audio_strip.x_of(t)

    def t_of(self, x):
        return self.panel.audio_strip.t_of(x)

    @property
    def pps(self):
        return self.panel.audio_strip.pps

    def clip(self, cid=None):
        cid = cid or self.selected
        return next((c for c in self.doc.video_clips if c["id"] == cid), None)

    def clip_rect(self, c):
        return self.x_of(c["start"]), self.x_of(c["start"] + c["out"] - c["in"]), 3, self.height() - 3

    def clip_at(self, x, y):
        for c in sorted(self.doc.video_clips, key=lambda c: c["start"], reverse=True):  # top-most first
            x0, x1, _, _ = self.clip_rect(c)
            if x0 - 2 <= x <= x1 + 2:
                return c
        return None

    # ---- painting
    def paintEvent(self, e):
        from . import video
        doc = self.doc
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(34, 34, 40))
        if doc.animated:
            st = doc.frame_starts()
            pas, total = st[-1], doc.timeline_end()
            k = 0
            p.setPen(QColor(60, 66, 84))
            while pas > 0 and k * pas < max(total, pas) and self.x_of(k * pas) < w and k < 2000:
                for s0 in st[:-1]:
                    x = self.x_of(k * pas + s0)
                    if 0 <= x <= w:
                        p.drawLine(x, 0, x, 4)
                k += 1
            xe = self.x_of(total)
            if xe < w:
                p.fillRect(max(0, xe), 0, w - max(0, xe), h, QColor(0, 0, 0, 70))
                p.setPen(QPen(QColor(230, 90, 90), 1, Qt.DashLine))
                p.drawLine(xe, 0, xe, h)
        if not doc.video_clips:
            p.setPen(QColor(150, 150, 158))
            p.drawText(QRect(8, 0, w - 16, h), Qt.AlignVCenter | Qt.AlignLeft,
                       "🎬  No video yet - click  Add Video…  or drop a video file (MP4, MOV…) here. "
                       "It plays under your layers, so text and drawings sit on top.")
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() - 1.0))
        p.setFont(f)
        for c in sorted(doc.video_clips, key=lambda c: c["start"]):
            x0, x1, y0, y1 = self.clip_rect(c)
            if x1 < 0 or x0 > w:
                continue
            sel = c["id"] == self.selected
            base = CLIP_MUTED if c.get("hide") else VCLIP_COLOR
            p.setPen(Qt.NoPen)
            p.setBrush(base if sel else base.darker(125))
            p.drawRoundedRect(x0, y0, max(3, x1 - x0), y1 - y0, 4, 4)
            # filmstrip thumbnails
            th = y1 - y0 - 6
            src = doc.video_sources.get(c["src"])
            if src and video.has_proxy(c["src"]) and th > 8:
                tw = max(8, int(th * src["w"] / max(1, src["h"])))
                p.save()
                p.setClipRect(QRect(x0 + 2, y0 + 3, max(0, x1 - x0 - 4), th))
                x = x0 + 2
                if x < -tw:
                    x += ((-tw - x) // tw) * tw
                while x < min(x1, w):
                    img = video.thumb(c["src"], c["in"] + (x - x0) / self.pps)
                    if img is not None:
                        p.setOpacity(0.45 if c.get("hide") else 0.9)
                        p.drawImage(QRect(x, y0 + 3, tw, th), img)
                    x += tw + 1
                p.restore()
            # transitions as shaded corners, with handles when selected
            L = c["out"] - c["in"]
            ti, to = c.get("t_in") or {}, c.get("t_out") or {}
            xi = self.x_of(c["start"] + (ti.get("dur", 0) if ti.get("type", "none") != "none" else 0))
            xo = self.x_of(c["start"] + L - (to.get("dur", 0) if to.get("type", "none") != "none" else 0))
            p.setPen(QPen(QColor(255, 255, 255, 200), 1))
            p.setBrush(QColor(0, 0, 0, 110))
            if xi > x0:
                p.drawPolygon(QPolygon([QPoint(x0, y0), QPoint(xi, y0), QPoint(x0, y1)]))
            if xo < x1:
                p.drawPolygon(QPolygon([QPoint(xo, y0), QPoint(x1, y0), QPoint(x1, y1)]))
            if sel:
                p.setBrush(QColor(255, 255, 255))
                p.drawRect(xi - 4, y0, 8, 8)
                p.drawRect(xo - 4, y0, 8, 8)
            # label
            p.setPen(QColor(255, 255, 255))
            name = src["name"] if src else "?"
            bits = []
            if ti.get("type", "none") != "none":
                bits.append("in: " + video.TRANSITION_NAMES.get(ti["type"], ti["type"]))
            if to.get("type", "none") != "none":
                bits.append("out: " + video.TRANSITION_NAMES.get(to["type"], to["type"]))
            label = ("🙈 " if c.get("hide") else "") + ("🔗 " if c.get("link") else "") + name + \
                ("   " + " · ".join(bits) if bits else "")
            p.fillRect(QRect(x0 + 3, y1 - 15, min(p.fontMetrics().horizontalAdvance(label) + 8, max(0, x1 - x0 - 6)), 13),
                       QColor(0, 0, 0, 120))
            p.drawText(QRect(x0 + 6, y1 - 15, max(0, x1 - x0 - 10), 13), Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(label, Qt.ElideRight, max(0, x1 - x0 - 10)))
            if sel:
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#ffcc33"), 2))
                p.drawRoundedRect(x0, y0, max(3, x1 - x0), y1 - y0, 4, 4)
        x = self.x_of(self.panel.playhead)
        p.setPen(QPen(QColor(255, 80, 80), 2))
        p.drawLine(x, 0, x, h)
        if self.hasFocus():
            p.setPen(QPen(QColor(90, 140, 220), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(0, 0, w - 1, h - 1)
        p.end()

    # ---- snapping: frames (every loop), the playhead, other video and sound clips
    def _snap(self, t, exclude=None, alt=False):
        if alt:
            return t
        cands = [0.0, self.panel.playhead]
        if self.doc.animated:
            st = self.doc.frame_starts()
            pas, end = st[-1], max(self.doc.timeline_end(), st[-1]) + 30
            k = 0
            while pas > 0 and k * pas <= end and k < 400:
                cands += [k * pas + s0 for s0 in st]
                k += 1
        for c in self.doc.video_clips:
            if c["id"] != exclude:
                cands += [c["start"], c["start"] + c["out"] - c["in"]]
        for c in self.doc.audio_clips:
            if c.get("link") != exclude:
                cands += [c["start"], c["start"] + self.doc.clip_length(c)]
        best = min(cands, key=lambda s: abs(s - t))
        return best if abs(best - t) * self.pps <= 8 else t

    def _handles(self, c):
        L = c["out"] - c["in"]
        ti, to = c.get("t_in") or {}, c.get("t_out") or {}
        xi = self.x_of(c["start"] + (ti.get("dur", 0) if ti.get("type", "none") != "none" else 0))
        xo = self.x_of(c["start"] + L - (to.get("dur", 0) if to.get("type", "none") != "none" else 0))
        return xi, xo

    # ---- mouse
    def mousePressEvent(self, e):
        self.setFocus()
        x, y = e.position().x(), e.position().y()
        c = self.clip_at(x, y)
        if e.button() != Qt.LeftButton:
            if c:
                self.selected = c["id"]
                self.panel._video_selection_changed()
            return
        if c is None:
            self.selected = None
            self.panel._video_selection_changed()
            self._drag = {"mode": "scrub"}
            self.panel.seek(self.t_of(x))
            return
        was_sel = self.selected == c["id"]
        self.selected = c["id"]
        self.panel._video_selection_changed()
        x0, x1, y0, y1 = self.clip_rect(c)
        xi, xo = self._handles(c)
        if was_sel and y <= y0 + 10 and abs(x - xi) <= 6:
            mode = "t_in"
        elif was_sel and y <= y0 + 10 and abs(x - xo) <= 6:
            mode = "t_out"
        elif abs(x - x0) <= self.EDGE:
            mode = "trim_l"
        elif abs(x - x1) <= self.EDGE:
            mode = "trim_r"
        else:
            mode = "move"
        import copy as _copy
        self._drag = {"mode": mode, "x": x, "orig": _copy.deepcopy(c), "undo": False, "clip": c,
                      "aorig": _copy.deepcopy(self.panel.linked_audio(c))}
        self.update()

    def mouseMoveEvent(self, e):
        x, y = e.position().x(), e.position().y()
        d = self._drag
        if not d:
            c = self.clip_at(x, y)
            cur = Qt.ArrowCursor
            if c:
                x0, x1, y0, _ = self.clip_rect(c)
                xi, xo = self._handles(c)
                if c["id"] == self.selected and y <= y0 + 10 and (abs(x - xi) <= 6 or abs(x - xo) <= 6):
                    cur = Qt.PointingHandCursor
                elif abs(x - x0) <= self.EDGE or abs(x - x1) <= self.EDGE:
                    cur = Qt.SizeHorCursor
                else:
                    cur = Qt.OpenHandCursor
            self.setCursor(cur)
            return
        if d["mode"] == "scrub":
            self.panel.seek(self.t_of(x))
            return
        if not (e.buttons() & Qt.LeftButton):
            return
        c, o = d["clip"], d["orig"]
        a, ao = self.panel.linked_audio(c), d["aorig"]
        dt = (x - d["x"]) / self.pps
        if not d["undo"]:
            if abs(x - d["x"]) < 3:
                return
            import copy as _copy
            cur, acur = _copy.deepcopy(c), _copy.deepcopy(a)
            c.clear()
            c.update(_copy.deepcopy(o))
            if a is not None:
                a.clear()
                a.update(_copy.deepcopy(ao))
            self.doc.push_undo()
            c.clear()
            c.update(cur)
            if a is not None:
                a.clear()
                a.update(acur)
            d["undo"] = True
        alt = bool(e.modifiers() & Qt.AltModifier)
        L = o["out"] - o["in"]
        src = self.doc.video_sources.get(c["src"], {})
        src_len = src.get("dur") or o["out"]
        if d["mode"] == "move":
            s = max(0.0, o["start"] + dt)
            s2 = self._snap(s, c["id"], alt)
            if s2 == s:
                e2 = self._snap(s + L, c["id"], alt)
                s2 = e2 - L if e2 - L >= 0 else s
            c["start"] = max(0.0, s2)
        elif d["mode"] == "trim_l":
            ns = self._snap(max(0.0, o["start"] + dt), c["id"], alt)
            ni = max(0.0, min(o["in"] + (ns - o["start"]), o["out"] - 0.1))
            c["in"] = ni
            c["start"] = max(0.0, o["start"] + (ni - o["in"]))
        elif d["mode"] == "trim_r":
            ne = self._snap(o["start"] + L + dt, c["id"], alt)
            c["out"] = max(o["in"] + 0.1, min(src_len, o["in"] + ne - o["start"]))
        elif d["mode"] in ("t_in", "t_out"):
            tr = c[d["mode"]]
            if tr.get("type", "none") == "none":
                tr["type"] = "dissolve"
            other = c["t_out" if d["mode"] == "t_in" else "t_in"]
            room = L - (other.get("dur", 0) if other.get("type", "none") != "none" else 0)
            od = o[d["mode"]].get("dur", 0) if o[d["mode"]].get("type", "none") != "none" else 0
            tr["dur"] = round(max(0.0, min(room, od + (dt if d["mode"] == "t_in" else -dt))), 3)
        for k in ("t_in", "t_out"):
            c[k]["dur"] = min(c[k].get("dur", 0), c["out"] - c["in"])
        self.panel.sync_linked_audio(c, o, a, ao)
        self.doc.touch()
        self.panel._video_edited()

    def mouseReleaseEvent(self, e):
        if self._drag and self._drag.get("undo"):
            self.panel.main.update_title()
            self.panel._sync_scroll()
        self._drag = None

    def mouseDoubleClickEvent(self, e):
        c = self.clip_at(e.position().x(), e.position().y())
        if c:
            self.selected = c["id"]
            self.panel.video_transition_dialog()

    def wheelEvent(self, e):
        self.panel.audio_strip.wheelEvent(e)

    KEYS = {Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_S, Qt.Key_H, Qt.Key_Left, Qt.Key_Right, Qt.Key_Plus,
            Qt.Key_Equal, Qt.Key_Minus, Qt.Key_T}

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in self.KEYS and \
                not (e.modifiers() & ~(Qt.ShiftModifier | Qt.KeypadModifier)):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        p = self.panel
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            p.video_delete()
        elif k == Qt.Key_S:
            p.video_split()
        elif k == Qt.Key_H:
            p.video_hide()
        elif k == Qt.Key_T:
            p.video_transition_dialog()
        elif k in (Qt.Key_Left, Qt.Key_Right):
            p.go(p.doc.current_frame + (-1 if k == Qt.Key_Left else 1))
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            p.audio_strip.zoom(1.25)
        elif k == Qt.Key_Minus:
            p.audio_strip.zoom(0.8)
        else:
            super().keyPressEvent(e)

    # ---- drop video files here
    def dragEnterEvent(self, e):
        from . import video
        if e.mimeData().hasUrls() and any(os.path.splitext(u.toLocalFile())[1].lower() in video.VIDEO_EXTS
                                          for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        t = self.t_of(e.position().x())
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
        e.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.panel.add_video_files(files, t))

    def _context(self, pos):
        c = self.clip_at(pos.x(), pos.y())
        m = QMenu(self)
        m.addAction("Add Video…", self.panel.add_video)
        if c:
            self.selected = c["id"]
            self.update()
            m.addSeparator()
            m.addAction("Split at Playhead  (S)", self.panel.video_split)
            m.addAction("Transitions…  (T)", self.panel.video_transition_dialog)
            m.addAction("Dissolve Into the Next Clip", self.panel.video_dissolve_next)
            m.addAction("Fill the Canvas (crop)" if c.get("fit") != "fill" else "Fit Inside the Canvas",
                        self.panel.video_fit_toggle)
            m.addAction("Show  (H)" if c.get("hide") else "Hide  (H)", self.panel.video_hide)
            m.addAction("Move Start to Playhead", self.panel.video_to_playhead)
            m.addAction("Duplicate Clip", self.panel.video_duplicate)
            if c.get("link"):
                m.addAction("Unlink Its Sound", self.panel.video_unlink)
            m.addAction("Delete Clip  (Del)", self.panel.video_delete)
        m.addSeparator()
        m.addAction("Zoom to Fit", self.panel.audio_strip.fit)
        m.exec(self.mapToGlobal(pos))


class AudioPreview:
    """Plays the audio mix along with the frames (Qt Multimedia). Quietly does nothing if it isn't available."""

    def __init__(self, parent):
        self.ok = False
        self._key = None
        self._path = None
        self._pending = None
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            self.QMediaPlayer = QMediaPlayer
            self.out = QAudioOutput(parent)
            self.player = QMediaPlayer(parent)
            self.player.setAudioOutput(self.out)
            self.player.mediaStatusChanged.connect(self._status)
            self.ok = True
        except Exception:
            self.player = None

    def _status(self, st):
        if self._pending is not None and st in (self.QMediaPlayer.LoadedMedia, self.QMediaPlayer.BufferedMedia):
            pos, play = self._pending
            self._pending = None
            self.player.setPosition(pos)
            if play:
                self.player.play()

    def prepare(self, doc):
        from . import audio
        if not self.ok or not audio.has_audio(doc):
            return False
        key = (id(doc), doc.audio_version, round(doc.timeline_end(), 4), doc.loop)
        if key != self._key:
            self.stop()
            path = audio.mix_to_wav(doc, doc.timeline_end() + 0.25)
            from PySide6.QtCore import QUrl
            self.player.setSource(QUrl())
            self._remove_file()
            self._path = path
            self._key = key
            self.player.setSource(QUrl.fromLocalFile(path))
        return True

    def start(self, t):
        if not self.ok:
            return
        ms = int(t * 1000)
        if self.player.mediaStatus() in (self.QMediaPlayer.LoadedMedia, self.QMediaPlayer.BufferedMedia,
                                         self.QMediaPlayer.EndOfMedia):
            self.player.setPosition(ms)
            self.player.play()
        else:
            self._pending = (ms, True)

    def position(self):
        """Seconds, or None while not actually playing."""
        if not self.ok or self.player.playbackState() != self.QMediaPlayer.PlayingState:
            return None
        return self.player.position() / 1000.0

    def stop(self):
        self._pending = None
        if self.ok:
            self.player.pause()

    def _remove_file(self):
        if self._path:
            try:
                os.remove(self._path)
            except OSError:
                pass
            self._path = None

    def close(self):
        if self.ok:
            from PySide6.QtCore import QUrl
            self.player.stop()
            self.player.setSource(QUrl())
        self._remove_file()


class AnimationPanel(QWidget):
    """Bottom panel: frames, play/pause, delays, loop, tween, the audio strip and export."""

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.playing = False
        self.playhead = 0.0
        self._play_from = 0
        self._plays_left = 0
        self._t0 = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(15)
        self._timer.timeout.connect(self._next_tick)
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(150)
        self._thumb_timer.timeout.connect(self._rebuild)
        self._updating = False
        self._keep_selection = None  # frame rows to keep highlighted across the next rebuild
        self.preview = AudioPreview(self)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(3)

        def btn(text, tip, fn, w=None, row=bar):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            if w:
                b.setMinimumWidth(w)
            row.addWidget(b)
            return b

        btn("⏮", "First frame (Home)", lambda: self.go(0))
        btn("◀", "Previous frame (← or ,)", lambda: self.go(self.doc.current_frame - 1))
        self.play_btn = btn("▶  Play", "Play / pause the animation and its sound (Space when the frame strip "
                            "or audio strip is selected, or Ctrl+Return)", self.toggle_play, 70)
        btn("▶|", "Next frame (→ or .)", lambda: self.go(self.doc.current_frame + 1))
        bar.addSpacing(8)
        btn("+ Frame", "New frame: a copy of the current frame. Then move / show / hide / fade layers. (Insert)",
            self.main.anim_new_frame)
        btn("Dup + Layers", "Duplicate this frame AND its layers: the new frame gets its own copies to paint on "
            "or change, without touching this frame (flip-book style)", self.main.anim_duplicate_frame_layers)
        btn("🗑", "Delete selected frame(s) (Delete)", self.main.anim_delete_frames)
        btn("⇠", "Move frame left (Ctrl+←) - or just drag it along the strip", lambda: self.main.anim_move_frame(-1))
        btn("⇢", "Move frame right (Ctrl+→) - or just drag it along the strip", lambda: self.main.anim_move_frame(1))
        btn("Tween…", "Make in-between frames (smooth moves and fades)", self.main.anim_tween)
        btn("Reverse", "Reverse the order of the selected frames (or all)", self.main.anim_reverse)
        btn("Frames from Layers", "Make one frame per layer - flip-book style", self.main.anim_frames_from_layers)
        bar.addSpacing(8)
        bar.addWidget(QLabel("Delay"))
        self.delay = QComboBox()
        self.delay.addItems([d[0] for d in DELAYS] + ["Other…"])
        self.delay.setToolTip("Delay for the selected frame(s) - or double-click a frame / press Enter")
        self.delay.activated.connect(self._delay_chosen)
        bar.addWidget(self.delay)
        self.loop = QComboBox()
        self.loop.addItems([l[0] for l in LOOPS] + ["Other…"])
        self.loop.setToolTip("How many times the animation plays")
        self.loop.activated.connect(self._loop_chosen)
        bar.addWidget(self.loop)
        self.audio_toggle = QToolButton()
        self.audio_toggle.setText("♪ Audio")
        self.audio_toggle.setCheckable(True)
        self.audio_toggle.setChecked(True)
        self.audio_toggle.setToolTip("Show / hide the audio strip")
        self.audio_toggle.toggled.connect(self._show_audio)
        bar.addWidget(self.audio_toggle)
        self.video_toggle = QToolButton()
        self.video_toggle.setText("🎬 Video")
        self.video_toggle.setCheckable(True)
        self.video_toggle.setChecked(True)
        self.video_toggle.setToolTip("Show / hide the video strip")
        self.video_toggle.toggled.connect(lambda on: self.video_box.setVisible(on))
        bar.addWidget(self.video_toggle)
        bar.addStretch(1)
        self.info = QLabel("")
        self.info.setStyleSheet("color:#aaa;")
        bar.addWidget(self.info)
        b = QPushButton("Export Animation / Video…")
        b.setToolTip("GIF, WEBP, APNG, MP4, MOV, M4V, MKV, AVI, WEBM or a frame sequence")
        b.clicked.connect(self.main.export_animation)
        bar.addWidget(b)
        lay.addLayout(bar)

        self.stack = QStackedWidget()
        empty = QWidget()
        el = QHBoxLayout(empty)
        hint = QLabel("<b>No animation yet.</b>  Click <b>+ Frame</b> to start: every frame remembers which layers "
                      "are visible, where they sit and how see-through they are. Or use <b>Frames from Layers</b> "
                      "to turn each layer into a frame, or <b>File → Open</b> an animated GIF or a video.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#bbb;padding:8px;")
        el.addWidget(hint, 1)
        self.stack.addWidget(empty)

        anim = QWidget()
        al = QVBoxLayout(anim)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(3)
        self.list = FrameStrip(self)
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setFlow(QListWidget.LeftToRight)
        self.list.setWrapping(False)
        self.list.setMovement(QListWidget.Static)
        self.list.setIconSize(THUMB)
        self.list.setGridSize(QSize(THUMB.width() + 14, THUMB.height() + 30))
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFixedHeight(THUMB.height() + 50)
        self.list.setToolTip("Drag frames left / right to reorder them.  Space play / pause · ← → step · "
                             "Ctrl+← → move · Delete · Enter or double-click sets the delay")
        self.list.currentRowChanged.connect(self._row_changed)
        self.list.itemDoubleClicked.connect(lambda it: self._delay_chosen(len(DELAYS)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context)
        al.addWidget(self.list)

        # ---- video strip
        from . import video as _video
        self.video_box = QWidget()
        vb = QVBoxLayout(self.video_box)
        vb.setContentsMargins(0, 0, 0, 0)
        vb.setSpacing(2)
        vrow = QHBoxLayout()
        vrow.setSpacing(3)
        btn("🎬 Add Video…", "Add a video at the red playhead (MP4, MOV, M4V, MKV, WEBM, AVI…). Its sound goes on the "
            "audio strip, linked so they move, trim and split together", self.add_video, row=vrow)
        btn("✂ Split", "Split the video clip at the red playhead (S). Splits its linked sound too", self.video_split,
            row=vrow)
        vrow.addSpacing(6)
        vrow.addWidget(QLabel("In"))
        self.t_in_combo = QComboBox()
        self.t_out_combo = QComboBox()
        for cb in (self.t_in_combo, self.t_out_combo):
            for key, name in _video.TRANSITIONS:
                cb.addItem(name, key)
        self.t_in_combo.setToolTip("Transition at the start of the selected clip")
        self.t_out_combo.setToolTip("Transition at the end of the selected clip")
        self.t_in_combo.activated.connect(lambda i: self._set_transition("t_in", self.t_in_combo.itemData(i)))
        self.t_out_combo.activated.connect(lambda i: self._set_transition("t_out", self.t_out_combo.itemData(i)))
        vrow.addWidget(self.t_in_combo)
        vrow.addWidget(QLabel("Out"))
        vrow.addWidget(self.t_out_combo)
        self.t_dur = QDoubleSpinBox()
        self.t_dur.setRange(0.05, 10.0)
        self.t_dur.setSingleStep(0.25)
        self.t_dur.setDecimals(2)
        self.t_dur.setSuffix(" s")
        self.t_dur.setValue(0.75)
        self.t_dur.setToolTip("How long new transitions last (drag the white squares on a clip to fine-tune)")
        self.t_dur.valueChanged.connect(self._t_dur_changed)
        vrow.addWidget(self.t_dur)
        btn("⇄ Dissolve", "Dissolve the selected clip into the next one: they overlap and cross-fade",
            self.video_dissolve_next, row=vrow)
        self.fit_btn = btn("Fit", "Fit inside the canvas / Fill the canvas (crops the edges)", self.video_fit_toggle,
                           row=vrow)
        self.hide_btn = btn("Hide", "Hide / show the selected clip (H)", self.video_hide, row=vrow)
        btn("🗑", "Delete the selected clip and its linked sound (Delete)", self.video_delete, row=vrow)
        vrow.addStretch(1)
        self.video_info = QLabel("")
        self.video_info.setStyleSheet("color:#aaa;")
        vrow.addWidget(self.video_info)
        vb.addLayout(vrow)
        self.video_strip = VideoStrip(self)
        self.video_strip.setToolTip("Drag a clip to move it (snaps to frames, the playhead and other clips; Alt = "
                                    "free), drag its ends to trim, drag the white squares to set transition lengths. "
                                    "Double-click or T for transitions · S split · H hide · Delete · Space play")
        vb.addWidget(self.video_strip)
        al.addWidget(self.video_box)

        # ---- audio strip
        self.audio_box = QWidget()
        ab = QVBoxLayout(self.audio_box)
        ab.setContentsMargins(0, 0, 0, 0)
        ab.setSpacing(2)
        arow = QHBoxLayout()
        arow.setSpacing(3)
        btn("♪ Add Audio…", "Add a sound file (MP3, WAV, M4A, AAC, OGG, FLAC, or the sound of a video) at the playhead",
            self.add_audio, row=arow)
        btn("✂ Split", "Split the clip at the red playhead (S)", self.audio_split, row=arow)
        btn("◢ Fade In", "Fade the selected clip in (click again to remove). Drag the white square on the clip "
            "to change how long", lambda: self.audio_fade("in"), row=arow)
        btn("◣ Fade Out", "Fade the selected clip out (click again to remove). Drag the white square on the clip "
            "to change how long", lambda: self.audio_fade("out"), row=arow)
        arow.addSpacing(6)
        arow.addWidget(QLabel("Volume"))
        btn("−", "Lower the volume (↓)", lambda: self.audio_nudge_volume(-0.1), row=arow)
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 200)
        self.vol.setValue(100)
        self.vol.setFixedWidth(110)
        self.vol.setToolTip("Volume of the selected clip (0 - 200%)")
        self.vol.sliderPressed.connect(self._vol_pressed)
        self.vol.valueChanged.connect(self._vol_changed)
        arow.addWidget(self.vol)
        btn("+", "Raise the volume (↑)", lambda: self.audio_nudge_volume(0.1), row=arow)
        self.vol_label = QLabel("100%")
        self.vol_label.setMinimumWidth(38)
        arow.addWidget(self.vol_label)
        self.mute_btn = btn("Mute", "Mute / unmute the selected clip (M)", self.audio_mute, row=arow)
        self.loop_btn = btn("🔁 Loop", "Loop the selected clip (L): it repeats until the end. Drag its right end to "
                            "choose how long; drag the yellow marker at its bottom to set where each repeat "
                            "starts (the loop point). Click again to turn looping off.", self.audio_loop, row=arow)
        self.loop_btn.setCheckable(True)
        btn("🗑", "Delete the selected clip (Delete)", self.audio_delete, row=arow)
        arow.addStretch(1)
        self.audio_info = QLabel("")
        self.audio_info.setStyleSheet("color:#aaa;")
        arow.addWidget(self.audio_info)
        btn("−", "Zoom out the timeline (Ctrl+wheel)", lambda: self.audio_strip.zoom(0.8), row=arow)
        btn("Fit", "Fit the whole timeline", lambda: self.audio_strip.fit(), row=arow)
        btn("+", "Zoom in the timeline (Ctrl+wheel)", lambda: self.audio_strip.zoom(1.25), row=arow)
        ab.addLayout(arow)
        self.audio_strip = AudioStrip(self)
        self.audio_strip.setToolTip("Drag a clip to move it (it snaps to frames and the playhead; hold Alt for free), "
                                    "drag its ends to trim, drag the white squares to fade. Click the ruler to "
                                    "move the playhead. S split · M mute · ↑↓ volume · Delete · Space play / pause")
        ab.addWidget(self.audio_strip)
        self.audio_scroll = QScrollBar(Qt.Horizontal)
        self.audio_scroll.valueChanged.connect(self._scrolled)
        ab.addWidget(self.audio_scroll)
        al.addWidget(self.audio_box)
        self.stack.addWidget(anim)
        lay.addWidget(self.stack)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        # Space plays / pauses whenever the focus is anywhere in this panel
        sc = QShortcut(QKeySequence(Qt.Key_Space), self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.toggle_play)
        self._audio_selection_changed()

    @property
    def doc(self):
        return self.main.doc

    # ------------------------------------------------------------ list
    def selected(self):
        rows = sorted(self.list.row(i) for i in self.list.selectedItems())
        if not rows and self.doc.animated:
            rows = [self.doc.current_frame]
        return rows

    def refresh(self, immediate=False):
        """Rebuild thumbnails (debounced, because it re-renders every frame)."""
        if immediate:
            self._rebuild()
        else:
            self._thumb_timer.start()
        self._update_labels()

    def _rebuild(self):
        doc = self.doc
        self._updating = True
        self.list.blockSignals(True)
        if not doc.animated:
            self.list.clear()
            self.stack.setCurrentIndex(0)
        else:
            self.stack.setCurrentIndex(1)
            doc.capture_frame()
            scale = min(1.0, THUMB.width() * 2 / max(1, doc.width), THUMB.height() * 2 / max(1, doc.height))
            while self.list.count() > len(doc.frames):
                self.list.takeItem(self.list.count() - 1)
            for i, f in enumerate(doc.frames):
                icon = frame_icon(doc.render_frame(i, scale=scale))
                text = "%d   %s" % (i + 1, delay_text(f["delay"]))
                if i < self.list.count():
                    it = self.list.item(i)
                    it.setIcon(icon)
                    it.setText(text)
                else:
                    it = QListWidgetItem(icon, text)
                    it.setTextAlignment(Qt.AlignHCenter)
                    self.list.addItem(it)
            keep = [r for r in self._keep_selection if r < self.list.count()] if self._keep_selection else []
            self.list.setCurrentRow(doc.current_frame, QItemSelectionModel.ClearAndSelect)
            for r in keep:
                self.list.item(r).setSelected(True)
            self._keep_selection = None
            self.list.scrollToItem(self.list.item(doc.current_frame))
        self.list.blockSignals(False)
        self._updating = False
        self._update_labels()

    def _update_labels(self):
        doc = self.doc
        if not doc.animated:
            self.info.setText("")
        else:
            if not self.playing:
                if self.playhead > doc.timeline_end() + 1e-6 or doc.frame_at_time(self.playhead) != doc.current_frame:
                    self.playhead = self._frame_time(doc.current_frame)
            self.info.setText("Frame %d of %d  ·  %s / %s" % (doc.current_frame + 1, len(doc.frames),
                                                              time_text(self.playhead), time_text(doc.timeline_end())))
            d = doc.frames[doc.current_frame]["delay"]
            idx = next((i for i, (_, v) in enumerate(DELAYS) if abs(v - d) < 1e-6), None)
            self.delay.blockSignals(True)
            if idx is None:
                self.delay.setItemText(len(DELAYS), "%s (Other…)" % delay_text(d))
                self.delay.setCurrentIndex(len(DELAYS))
            else:
                self.delay.setItemText(len(DELAYS), "Other…")
                self.delay.setCurrentIndex(idx)
            self.delay.blockSignals(False)
        li = next((i for i, (_, v) in enumerate(LOOPS) if v == doc.loop), None)
        self.loop.blockSignals(True)
        if li is None:
            self.loop.setItemText(len(LOOPS), "Play %d times (Other…)" % doc.loop)
            self.loop.setCurrentIndex(len(LOOPS))
        else:
            self.loop.setItemText(len(LOOPS), "Other…")
            self.loop.setCurrentIndex(li)
        self.loop.blockSignals(False)
        if self.audio_strip.selected and not self.audio_strip.clip():
            self.audio_strip.selected = None
            self._audio_selection_changed()
        if self.video_strip.selected and not self.video_strip.clip():
            self.video_strip.selected = None
            self._video_selection_changed()
        self._sync_scroll()
        self.audio_strip.update()
        self._show_video_time()

    def _show_video_time(self):
        """The canvas shows the video at the playhead."""
        doc = self.doc
        if abs(doc.video_time - self.playhead) > 1e-6:
            doc.video_time = self.playhead
            if doc.video_clips:
                self.main.canvas.update()
        self.video_strip.update()

    def _row_changed(self, row):
        if self._updating or row < 0 or self.playing:
            return
        if row != self.doc.current_frame:
            self.doc.go_to_frame(row)
            self.main.on_frame_changed()

    def go(self, i):
        if not self.doc.animated:
            return
        self.stop()
        i = max(0, min(i, len(self.doc.frames) - 1))
        self.doc.go_to_frame(i)
        self.playhead = self._frame_time(i)
        self.audio_strip.ensure_visible(self.playhead)
        self.main.on_frame_changed()

    def _frame_time(self, i):
        """Start of frame i in the loop of the frames the playhead is in (so stepping doesn't jump back to 0)."""
        doc = self.doc
        st = doc.frame_starts()
        pas = st[-1]
        k = int(self.playhead // pas) if pas > 0 else 0
        t = k * pas + st[i]
        return t if t < doc.timeline_end() - 1e-6 else st[i]

    def seek(self, t):
        """Move the playhead to time t (seconds) and show the frame at that time."""
        doc = self.doc
        if not doc.animated:
            return
        t = max(0.0, t)
        t = min(t, max(0.0, doc.timeline_end() - 0.001))
        if self.playing:
            total = doc.timeline_end()
            self._t0 = min(t, max(0.0, total - 0.001))
            self._clock.restart()
            self.preview.start(self._t0)
            return
        self.playhead = t
        i = doc.frame_at_time(t)
        if i != doc.current_frame:
            doc.go_to_frame(i)
            self.main.on_frame_changed()
        else:
            self._update_labels()

    def move_frames(self, rows, slot):
        """Frames dropped into a new place on the strip."""
        doc = self.doc
        if not doc.animated:
            return
        self.stop()
        idx = sorted(rows)
        if slot in (idx[0], idx[-1] + 1) and idx == list(range(idx[0], idx[-1] + 1)):
            return  # dropped back where they were
        doc.push_undo()
        new = doc.move_frames(idx, slot)
        self._keep_selection = new
        self.main.on_frame_changed()
        self.main.update_title()
        self.main.statusBar().showMessage("Moved %s to position %d" % (
            "frame" if len(new) == 1 else "%d frames" % len(new), new[0] + 1), 3000)

    def _delay_chosen(self, idx):
        rows = self.selected()
        if not rows:
            return
        if idx >= len(DELAYS):
            cur = self.doc.frames[rows[0]]["delay"]
            v, ok = QInputDialog.getDouble(self, "Frame delay", "Seconds to show the frame:", cur, 0, 600, 2)
            if not ok:
                self._update_labels()
                return
        else:
            v = DELAYS[idx][1]
        self.doc.push_undo()
        self.doc.set_delays(rows, v)
        self._keep_selection = rows
        self.refresh(True)

    def _loop_chosen(self, idx):
        if idx >= len(LOOPS):
            v, ok = QInputDialog.getInt(self, "Loop", "Play how many times?", max(1, self.doc.loop), 1, 1000)
            if not ok:
                self._update_labels()
                return
        else:
            v = LOOPS[idx][1]
        self.doc.loop = v
        self.doc.dirty = True
        self._update_labels()
        self.main.update_title()

    def _context(self, pos):
        m = QMenu(self)
        m.addAction("New Frame (copy of this one)", self.main.anim_new_frame)
        m.addAction("Duplicate Frame + Layers (own copies to paint on)", self.main.anim_duplicate_frame_layers)
        m.addAction("Delete Frame(s)", self.main.anim_delete_frames)
        m.addAction("Set Delay…", lambda: self._delay_chosen(len(DELAYS)))
        m.addAction("Move to Start", lambda: self.move_frames(self.selected(), 0))
        m.addAction("Move to End", lambda: self.move_frames(self.selected(), len(self.doc.frames)))
        m.addAction("Tween…", self.main.anim_tween)
        m.addAction("Reverse Frames", self.main.anim_reverse)
        m.addAction("Select All Frames", self.list.selectAll)
        m.addSeparator()
        m.addAction("Delete Whole Animation", self.main.anim_clear)
        m.exec(self.list.mapToGlobal(pos))

    # ------------------------------------------------------------ audio
    def _show_audio(self, on):
        self.audio_box.setVisible(on)

    def _scrolled(self, v):
        if self.audio_strip.offset != v:
            self.audio_strip.offset = v
            self.audio_strip.update()
            self.video_strip.update()

    def _sync_scroll(self):
        s = self.audio_strip
        mx = max(0, s.content_width() - s.width())
        self.audio_scroll.blockSignals(True)
        self.audio_scroll.setRange(0, mx)
        self.audio_scroll.setPageStep(max(1, s.width()))
        self.audio_scroll.setSingleStep(20)
        s.offset = min(s.offset, mx)
        self.audio_scroll.setValue(s.offset)
        self.audio_scroll.blockSignals(False)
        self.video_strip.update()

    def _audio_selection_changed(self):
        c = self.audio_strip.clip()
        self.vol.blockSignals(True)
        self.vol.setEnabled(c is not None)
        self.vol.setValue(int(round((c or {}).get("gain", 1.0) * 100)))
        self.vol.blockSignals(False)
        self.vol_label.setText("%d%%" % self.vol.value())
        self.mute_btn.setText("Unmute" if c and c.get("mute") else "Mute")
        self.loop_btn.blockSignals(True)
        self.loop_btn.setChecked(bool(c and c.get("loop")))
        self.loop_btn.blockSignals(False)
        if c:
            name = self.doc.audio_sources.get(c["src"], {}).get("name", "")
            self.audio_info.setText("%s  ·  %s – %s" % (name[:28], time_text(c["start"]),
                                                       time_text(c["start"] + self.doc.clip_length(c))))
        else:
            n = len(self.doc.audio_clips)
            self.audio_info.setText("%d clip%s" % (n, "" if n == 1 else "s") if n else "")
        self.audio_strip.update()

    def _target_clip(self):
        c = self.audio_strip.clip()
        if c is None:
            under = [c for c in self.doc.audio_clips if c["start"] <= self.playhead < c["start"] + self.doc.clip_length(c)]
            c = under[-1] if under else (self.doc.audio_clips[-1] if len(self.doc.audio_clips) == 1 else None)
            if c:
                self.audio_strip.selected = c["id"]
        if c is None:
            self.main.statusBar().showMessage("Click a sound clip on the audio strip first.", 4000)
        return c

    def _audio_edited(self, msg=None):
        self.doc.audio_changed()
        self._audio_selection_changed()
        self._sync_scroll()
        self.main.update_title()
        if msg:
            self.main.statusBar().showMessage(msg, 4000)

    def add_audio(self):
        from . import audio
        files, _ = QFileDialog.getOpenFileNames(self, "Add audio", self.main.settings.value("last_dir", ""),
                                                audio.AUDIO_FILTER)
        if files:
            self.add_audio_files(files, self.playhead if self.doc.audio_clips else 0.0)

    def add_audio_files(self, files, start=0.0):
        from . import audio
        self.stop()
        doc = self.doc
        added = 0
        for f in files:
            try:
                name, ext, data, secs = self.main.busy(audio.read_file, f)
            except Exception as e:
                QMessageBox.warning(self, "Add audio", "Could not read %s\n\n%s" % (os.path.basename(f), e))
                continue
            if not added:
                doc.push_undo()
                if not doc.animated:
                    doc.start_animation()
                    self.main.anim_dock.show()
            sid = doc.add_audio_source(name, ext, data)
            c = doc.add_audio_clip(sid, secs, start=start)
            start += secs
            self.audio_strip.selected = c["id"]
            added += 1
            self.main.settings.setValue("last_dir", os.path.dirname(f))
        if not added:
            return
        self.audio_toggle.setChecked(True)
        self.main.on_frame_changed()
        total = doc.total_duration()
        if doc.audio_end() > total + 0.05:
            msg = ("Sound added. It's %s long but the frames last %s - only the part under the frames plays and "
                   "exports. Add frames or longer delays, or trim the clip." % (time_text(doc.audio_end()),
                                                                               time_text(total)))
        else:
            msg = "Sound added - press Space or Play to hear it with the frames."
        self._audio_edited(msg)
        if self.audio_strip.content_width() > self.audio_strip.width():
            self.audio_strip.fit()

    def audio_split(self):
        doc = self.doc
        c = self.audio_strip.clip()
        targets = [c] if c and c["start"] < self.playhead < c["start"] + doc.clip_length(c) else \
            [c for c in doc.audio_clips if c["start"] < self.playhead < c["start"] + doc.clip_length(c)]
        if not targets:
            self.main.statusBar().showMessage("Move the red playhead over a clip (click the ruler), then Split.", 5000)
            return
        self.stop()
        doc.push_undo()
        right = None
        for c in targets:
            right = doc.split_audio_clip(c, self.playhead) or right
        if right:
            self.audio_strip.selected = right["id"]
        self._audio_edited("Split at %s" % time_text(self.playhead))

    def audio_fade(self, which):
        c = self._target_clip()
        if not c:
            return
        self.stop()
        self.doc.push_undo()
        length = self.doc.clip_length(c)
        key = "fade_in" if which == "in" else "fade_out"
        other = "fade_out" if which == "in" else "fade_in"
        if c[key] > 0:
            c[key] = 0.0
            msg = "Fade %s removed" % which
        else:
            c[key] = round(max(0.05, min(1.0, length / 3, length - c[other])), 3)
            msg = "Fade %s: %.1f s - drag the white square on the clip to change it" % (which, c[key])
        self._audio_edited(msg)

    def _vol_pressed(self):
        if self.audio_strip.clip():
            self.doc.push_undo()

    def _vol_changed(self, v):
        c = self.audio_strip.clip()
        self.vol_label.setText("%d%%" % v)
        if c:
            if not self.vol.isSliderDown():
                self.doc.push_undo()
            c["gain"] = v / 100.0
            self._audio_edited()

    def audio_nudge_volume(self, delta):
        c = self._target_clip()
        if c:
            self.doc.push_undo()
            c["gain"] = round(max(0.0, min(2.0, c.get("gain", 1.0) + delta)), 2)
            self._audio_edited("Volume %d%%" % round(c["gain"] * 100))

    def audio_volume_dialog(self):
        c = self._target_clip()
        if not c:
            return
        v, ok = QInputDialog.getInt(self, "Clip volume", "Volume (100% = as recorded):",
                                    int(round(c.get("gain", 1.0) * 100)), 0, 200, 5)
        if ok:
            self.doc.push_undo()
            c["gain"] = v / 100.0
            self._audio_edited("Volume %d%%" % v)

    def audio_mute(self):
        c = self._target_clip()
        if c:
            self.doc.push_undo()
            c["mute"] = not c.get("mute")
            self._audio_edited("Clip muted" if c["mute"] else "Clip unmuted")

    def audio_delete(self):
        c = self.audio_strip.clip()
        if not c:
            self.main.statusBar().showMessage("Click a sound clip on the audio strip first.", 4000)
            return
        self.stop()
        self.doc.push_undo()
        self.doc.audio_clips.remove(c)
        self.audio_strip.selected = None
        self._audio_edited("Clip deleted (Ctrl+Z to undo)")

    def audio_loop(self):
        """Loop on / off for the selected clip."""
        c = self._target_clip()
        if not c:
            self._audio_selection_changed()
            return
        self.stop()
        self.doc.push_undo()
        if c.get("loop"):
            length = self.doc.clip_length(c)
            c["loop"] = False
            c["len"] = None
            c["fade_out"] = min(c["fade_out"], c["out"] - c["in"])
            c["fade_in"] = min(c["fade_in"], c["out"] - c["in"])
            self._audio_edited("Loop off: the clip plays once (it was %s)" % time_text(length))
        else:
            c["loop"] = True
            c["len"] = None
            if c.get("loop_from") is None:
                c["loop_from"] = c["in"]
            self._audio_edited("Looping until the end. Drag the right end to choose how long, and the yellow marker "
                               "to set the loop point.")

    def audio_loop_point_here(self):
        c = self._target_clip()
        if not c:
            return
        ct = self.playhead - c["start"]
        if not (0 <= ct < c["out"] - c["in"]):
            self.main.statusBar().showMessage("Put the red playhead inside the clip's first play-through, then try again.",
                                              5000)
            return
        self.doc.push_undo()
        c["loop"] = True
        c["loop_from"] = round(c["in"] + ct, 4)
        self._audio_edited("Loop point set: repeats start %s into the sound" % time_text(c["loop_from"]))

    def audio_loop_to_end(self):
        c = self._target_clip()
        if c:
            self.doc.push_undo()
            c["loop"] = True
            c["len"] = None
            if c.get("loop_from") is None:
                c["loop_from"] = c["in"]
            self._audio_edited("Looping until the end")

    def audio_duplicate(self):
        import uuid
        c = self._target_clip()
        if c:
            self.doc.push_undo()
            n = dict(c, id=uuid.uuid4().hex[:10], start=c["start"] + self.doc.clip_length(c))
            self.doc.audio_clips.append(n)
            self.audio_strip.selected = n["id"]
            self._audio_edited("Clip duplicated")

    def audio_to_playhead(self):
        c = self._target_clip()
        if c:
            self.doc.push_undo()
            c["start"] = self.playhead
            self._audio_edited()

    # ------------------------------------------------------------ video strip
    def linked_audio(self, c):
        lid = c.get("link") if c else None
        return next((a for a in self.doc.audio_clips if a["id"] == lid), None) if lid else None

    def sync_linked_audio(self, c, o, a, ao):
        """Keep a video clip's sound lined up after it was moved or trimmed (o / ao = before)."""
        if a is None or ao is None:
            return
        a["start"] = max(0.0, ao["start"] + (c["start"] - o["start"]))
        a["in"] = max(0.0, ao["in"] + (c["in"] - o["in"]))
        a["out"] = max(a["in"] + 0.05, ao["out"] + (c["out"] - o["out"]))
        self.doc.audio_changed()

    def _video_selection_changed(self):
        c = self.video_strip.clip()
        for cb, key in ((self.t_in_combo, "t_in"), (self.t_out_combo, "t_out")):
            cb.setEnabled(c is not None)
            typ = (c.get(key) or {}).get("type", "none") if c else "none"
            cb.setCurrentIndex(max(0, cb.findData(typ)))
        self.fit_btn.setText("Fill" if c and c.get("fit") == "fill" else "Fit")
        self.hide_btn.setText("Show" if c and c.get("hide") else "Hide")
        if c:
            src = self.doc.video_sources.get(c["src"], {})
            self.video_info.setText("%s  ·  %s – %s" % (src.get("name", "")[:28], time_text(c["start"]),
                                                       time_text(c["start"] + c["out"] - c["in"])))
        else:
            n = len(self.doc.video_clips)
            self.video_info.setText("%d clip%s" % (n, "" if n == 1 else "s") if n else "")
        self.video_strip.update()

    def _video_edited(self, msg=None):
        self.doc.dirty = True
        self._video_selection_changed()
        self._sync_scroll()
        self.audio_strip.update()
        self.doc.video_time = self.playhead
        self.main.canvas.update()
        self.main.update_title()
        if msg:
            self.main.statusBar().showMessage(msg, 5000)

    def _video_target(self):
        c = self.video_strip.clip()
        if c is None:
            under = [c for c in self.doc.video_clips if c["start"] <= self.playhead < c["start"] + c["out"] - c["in"]]
            c = under[-1] if under else (self.doc.video_clips[0] if len(self.doc.video_clips) == 1 else None)
            if c:
                self.video_strip.selected = c["id"]
        if c is None:
            self.main.statusBar().showMessage("Click a video clip on the video strip first.", 4000)
        return c

    def add_video(self):
        from . import video
        files, _ = QFileDialog.getOpenFileNames(self, "Add video", self.main.settings.value("last_dir", ""),
                                                video.VIDEO_FILTER)
        if files:
            self.add_video_files(files, self.playhead if self.doc.video_clips else 0.0)

    def add_video_files(self, files, start=0.0):
        from . import video
        self.stop()
        doc = self.doc
        added = 0
        for f in files:
            try:
                info = self.main.busy(video.read_info, f)
                with open(f, "rb") as fh:
                    data = fh.read()
            except Exception as e:
                QMessageBox.warning(self, "Add video", "Could not read %s\n\n%s" % (os.path.basename(f), e))
                continue
            w, h, fps, dur = info
            if dur <= 0:
                QMessageBox.warning(self, "Add video", "%s has no length FFmpeg can read." % os.path.basename(f))
                continue
            if not added:
                doc.push_undo()
                if len(doc.layers) == 1 and not doc.animated and not doc.video_clips and                         (doc.width, doc.height) != (w, h):
                    nw, nh = w, h
                    if max(nw, nh) > 3840:
                        k = 3840.0 / max(nw, nh)
                        nw, nh = int(nw * k) // 2 * 2, int(nh * k) // 2 * 2
                    r = QMessageBox.question(self, "Canvas size", "Make the canvas the video's size (%d × %d)?" % (nw, nh))
                    if r == QMessageBox.Yes:
                        self.main.match_canvas_to(nw, nh)
                if not doc.animated:
                    doc.start_animation()
                    self.main.anim_dock.show()
            sid = doc.add_video_source(os.path.basename(f), os.path.splitext(f)[1] or ".mp4", data, info)
            prog = QProgressDialog("Preparing %s for editing…" % os.path.basename(f), "Cancel", 0, 100, self)
            prog.setWindowModality(Qt.WindowModal)
            prog.setMinimumDuration(300)

            def progress(done, total):
                prog.setValue(int(100 * done / max(1, total)))
                QApplication.processEvents()
                return not prog.wasCanceled()
            try:
                video.build_proxy(doc, sid, progress)
            except Exception as e:
                prog.close()
                doc.video_sources.pop(sid, None)
                video.forget(sid)
                if not isinstance(e, InterruptedError):
                    QMessageBox.warning(self, "Add video", "Could not read %s\n\n%s" % (os.path.basename(f), e))
                continue
            prog.close()
            c = doc.add_video_clip(sid, dur, start=start)
            # its sound goes on the audio strip, linked
            snd = self.main.busy(audio.extract_from_video, f, 0.0, dur)
            if snd:
                try:
                    asid = doc.add_audio_source(os.path.splitext(os.path.basename(f))[0] + " (sound).m4a", ".m4a", snd)
                    ac = doc.add_audio_clip(asid, min(audio.duration_of(doc, asid), dur), start=start)
                    ac["link"] = c["id"]
                    c["link"] = ac["id"]
                except Exception:
                    pass
            start += dur
            self.video_strip.selected = c["id"]
            added += 1
            self.main.settings.setValue("last_dir", os.path.dirname(f))
        if not added:
            return
        self.video_toggle.setChecked(True)
        self.main.on_frame_changed()
        self.audio_strip.fit()
        self._video_edited("Video added - press Space or Play to watch it with your layers on top.")

    def _linked_pairs(self, clips):
        return [(c, self.linked_audio(c)) for c in clips]

    def video_split(self):
        doc = self.doc
        t = self.playhead
        c = self.video_strip.clip()
        inside = lambda k: k["start"] < t < k["start"] + k["out"] - k["in"]  # noqa: E731
        targets = [c] if c and inside(c) else [k for k in doc.video_clips if inside(k)]
        if not targets:
            self.main.statusBar().showMessage("Move the red playhead over a video clip (click the strip), then Split.",
                                              5000)
            return
        self.stop()
        doc.push_undo()
        right = None
        for k in targets:
            a = self.linked_audio(k)
            r = doc.split_video_clip(k, t)
            if r is None:
                continue
            right = r
            if a is not None:
                ar = doc.split_audio_clip(a, t)
                if ar is not None:
                    ar["link"] = r["id"]
                    r["link"] = ar["id"]
        if right:
            self.video_strip.selected = right["id"]
        self._video_edited("Split at %s" % time_text(t))

    def _set_transition(self, key, typ):
        c = self._video_target()
        if not c:
            self._video_selection_changed()
            return
        self.stop()
        self.doc.push_undo()
        other = c["t_out" if key == "t_in" else "t_in"]
        room = (c["out"] - c["in"]) - (other.get("dur", 0) if other.get("type", "none") != "none" else 0)
        cur = c.get(key) or {}
        dur = cur.get("dur", 0) if cur.get("type", "none") != "none" and cur.get("dur", 0) > 0 else self.t_dur.value()
        c[key] = {"type": typ, "dur": round(max(0.0, min(room, dur)), 3) if typ != "none" else 0.0}
        self.doc.touch()
        self._video_edited("Transition %s: %s" % ("in" if key == "t_in" else "out", self.t_in_combo.itemText(
            self.t_in_combo.findData(typ))))

    def _t_dur_changed(self, v):
        c = self.video_strip.clip()
        if not c:
            return
        changed = False
        for key in ("t_in", "t_out"):
            if c[key].get("type", "none") != "none":
                if not changed:
                    self.doc.push_undo()
                changed = True
                c[key]["dur"] = min(v, c["out"] - c["in"])
        if changed:
            self.doc.touch()
            self._video_edited()

    def video_transition_dialog(self):
        from . import video
        c = self._video_target()
        if not c:
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Transitions")
        f = QFormLayout(dlg)
        combos = {}
        for key, label in (("t_in", "At the start"), ("t_out", "At the end")):
            row = QHBoxLayout()
            cb = QComboBox()
            for k, n in video.TRANSITIONS:
                cb.addItem(n, k)
            cb.setCurrentIndex(max(0, cb.findData((c.get(key) or {}).get("type", "none"))))
            sp = QDoubleSpinBox()
            sp.setRange(0.0, max(0.05, c["out"] - c["in"]))
            sp.setDecimals(2)
            sp.setSingleStep(0.25)
            sp.setSuffix(" s")
            cur = (c.get(key) or {}).get("dur", 0)
            sp.setValue(cur if cur > 0 else self.t_dur.value())
            row.addWidget(cb, 1)
            row.addWidget(sp)
            f.addRow(label, row)
            combos[key] = (cb, sp)
        info_lbl = QLabel("Fade = to / from black · Dissolve = see-through (cross-fades with what's underneath or an "
                        "overlapping clip) · Wipe = reveal left to right · Slide = slides in from the right / out to "
                        "the left · Zoom = grows in / shrinks out")
        info_lbl.setWordWrap(True)
        info_lbl.setStyleSheet("color:#aaa;")
        f.addRow(info_lbl)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        f.addRow(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        self.doc.push_undo()
        L = c["out"] - c["in"]
        for key, (cb, sp) in combos.items():
            typ = cb.currentData()
            c[key] = {"type": typ, "dur": round(min(sp.value(), L), 3) if typ != "none" else 0.0}
        if c["t_in"]["dur"] + c["t_out"]["dur"] > L:
            c["t_out"]["dur"] = max(0.0, L - c["t_in"]["dur"])
        self.doc.touch()
        self._video_edited("Transitions set")

    def video_dissolve_next(self):
        """Overlap the selected clip with the next one and cross-fade between them."""
        c = self._video_target()
        if not c:
            return
        end = c["start"] + c["out"] - c["in"]
        later = sorted([k for k in self.doc.video_clips if k is not c and k["start"] >= c["start"] + 0.01],
                       key=lambda k: k["start"])
        if not later:
            self.main.statusBar().showMessage("There's no clip after this one to dissolve into.", 5000)
            return
        n = later[0]
        d = min(self.t_dur.value(), (c["out"] - c["in"]) * 0.5, (n["out"] - n["in"]) * 0.5)
        self.stop()
        self.doc.push_undo()
        shift = (end - d) - n["start"]
        # move the next clip (and everything after it, with linked sound) so they overlap by d
        for k in later:
            a = self.linked_audio(k)
            k["start"] = max(0.0, k["start"] + shift)
            if a is not None:
                a["start"] = max(0.0, a["start"] + shift)
        n["t_in"] = {"type": "dissolve", "dur": round(d, 3)}
        self.doc.audio_changed()
        self.doc.touch()
        self.video_strip.selected = n["id"]
        self._video_edited("Dissolve: %.2f s cross-fade into %s" % (d, self.doc.video_sources.get(n["src"], {}).get(
            "name", "the next clip")))

    def video_fit_toggle(self):
        c = self._video_target()
        if c:
            self.doc.push_undo()
            c["fit"] = "fit" if c.get("fit") == "fill" else "fill"
            self.doc.touch()
            self._video_edited("Video fills the canvas (edges cropped)" if c["fit"] == "fill"
                               else "Whole video fits inside the canvas")

    def video_hide(self):
        c = self._video_target()
        if c:
            self.doc.push_undo()
            c["hide"] = not c.get("hide")
            self.doc.touch()
            self._video_edited("Clip hidden" if c["hide"] else "Clip shown")

    def video_delete(self):
        c = self.video_strip.clip()
        if not c:
            self.main.statusBar().showMessage("Click a video clip on the video strip first.", 4000)
            return
        self.stop()
        self.doc.push_undo()
        a = self.linked_audio(c)
        if a is not None:
            self.doc.audio_clips.remove(a)
            self.doc.audio_changed()
        self.doc.video_clips.remove(c)
        self.video_strip.selected = None
        self.doc.touch()
        self._video_edited("Clip deleted (Ctrl+Z to undo)")
        self._audio_selection_changed()

    def video_duplicate(self):
        import copy as _copy
        import uuid
        c = self._video_target()
        if not c:
            return
        self.doc.push_undo()
        n = _copy.deepcopy(c)
        n.update(id=uuid.uuid4().hex[:10], start=c["start"] + c["out"] - c["in"], link=None)
        a = self.linked_audio(c)
        if a is not None:
            na = dict(a, id=uuid.uuid4().hex[:10], start=a["start"] + (n["start"] - c["start"]), link=n["id"])
            self.doc.audio_clips.append(na)
            n["link"] = na["id"]
            self.doc.audio_changed()
        self.doc.video_clips.append(n)
        self.video_strip.selected = n["id"]
        self.doc.touch()
        self._video_edited("Clip duplicated")

    def video_to_playhead(self):
        c = self._video_target()
        if c:
            self.doc.push_undo()
            a = self.linked_audio(c)
            shift = self.playhead - c["start"]
            c["start"] = self.playhead
            if a is not None:
                a["start"] = max(0.0, a["start"] + shift)
                self.doc.audio_changed()
            self.doc.touch()
            self._video_edited()

    def video_unlink(self):
        c = self._video_target()
        if c:
            self.doc.push_undo()
            a = self.linked_audio(c)
            if a is not None:
                a["link"] = None
            c["link"] = None
            self.doc.touch()
            self._video_edited("Sound unlinked - it now moves on its own")

    # ------------------------------------------------------------ playback
    def toggle_play(self):
        if self.playing:
            self.stop()
        else:
            self.play()

    def play(self):
        from . import audio
        doc = self.doc
        total = doc.timeline_end() if doc.animated else 0.0
        if not doc.animated or (len(doc.frames) < 2 and not audio.has_audio(doc) and not doc.video_clips) \
                or total <= 0:
            self.main.statusBar().showMessage("Add at least 2 frames (with a delay) to play the animation.", 4000)
            return
        doc.capture_frame()
        starts = doc.frame_starts()
        t = self.playhead if doc.frame_at_time(self.playhead) == doc.current_frame else self._frame_time(doc.current_frame)
        last = max(doc.frames[-1]["delay"], 1e-3)
        if doc.current_frame == len(doc.frames) - 1 and t >= total - last - 1e-6:
            t = 0.0  # on the very last frame: start over
        try:
            self.main.busy(self.preview.prepare, doc)
        except Exception as e:
            self.main.statusBar().showMessage("Sound can't play: %s" % e, 6000)
        self.playing = True
        self._play_from = doc.current_frame
        self._plays_left = doc.loop  # 0 = forever
        self._starts = starts
        self._t0 = t
        self.play_btn.setText("❚❚  Pause")
        self.main.canvas.setEnabled(False)
        self._clock.start()
        self.preview.start(t)
        self._timer.start()

    def _next_tick(self):
        if not self.playing:
            return
        doc = self.doc
        total = doc.timeline_end()
        t = self._t0 + self._clock.elapsed() / 1000.0
        ap = self.preview.position()
        if ap is not None and ap < total and abs(ap - t) > 0.08:  # keep the pictures in step with the sound
            self._t0 += ap - t
            t = ap
        if t >= total:
            # loop forever: start again from the top (frames AND sound); play N times: that was the last loop
            if doc.loop != 0:
                self.stop()
                return
            t = (t - total) % total if total > 0 else 0.0
            self._t0 = t
            self._clock.restart()
            self.preview.start(t)
        self.playhead = t
        i = doc.frame_at_time(t)
        if i != doc.current_frame:
            doc.go_to_frame(i, capture=False)
            self.main.canvas.update()
            self.list.blockSignals(True)
            self.list.setCurrentRow(i, QItemSelectionModel.ClearAndSelect)
            self.list.blockSignals(False)
        self.info.setText("Frame %d of %d  ·  %s / %s" % (i + 1, len(doc.frames), time_text(t), time_text(total)))
        self.audio_strip.ensure_visible(t)
        self.audio_strip.update()
        doc.video_time = t
        if doc.video_clips:
            self.main.canvas.update()
        self.video_strip.update()

    def stop(self):
        """Pause: stays on the frame that's showing."""
        if not self.playing:
            return
        self.playing = False
        self._timer.stop()
        self.preview.stop()
        self.play_btn.setText("▶  Play")
        self.main.canvas.setEnabled(True)
        cur = self.doc.current_frame
        self.doc.go_to_frame(cur, capture=False)
        self.main.on_frame_changed()


# =============================================================================== dialogs
class TweenDialog(QDialog):
    def __init__(self, parent, can_prev, can_next, can_first, two_selected):
        super().__init__(parent)
        self.setWindowTitle("Tween")
        f = QFormLayout(self)
        self.target = QComboBox()
        self.choices = []
        if two_selected:
            self.choices.append(("sel", "Between the 2 selected frames"))
        if can_next:
            self.choices.append(("next", "Next frame"))
        if can_prev:
            self.choices.append(("prev", "Previous frame"))
        if can_first:
            self.choices.append(("first", "First frame (smooth loop back)"))
        self.target.addItems([c[1] for c in self.choices])
        f.addRow("Tween with", self.target)
        self.steps = QSpinBox()
        self.steps.setRange(1, 200)
        self.steps.setValue(5)
        f.addRow("Frames to add", self.steps)
        self.pos = QCheckBox("Position (movement)")
        self.pos.setChecked(True)
        self.op = QCheckBox("Opacity (fade in / out)")
        self.op.setChecked(True)
        f.addRow("Change", self.pos)
        f.addRow("", self.op)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return self.choices[self.target.currentIndex()][0], self.steps.value(), self.pos.isChecked(), self.op.isChecked()


class ExportAnimationDialog(QDialog):
    def __init__(self, parent, doc, preset_key=None, settings=None):
        super().__init__(parent)
        self.setWindowTitle("Export Animation / Video")
        self.settings = settings
        f = QFormLayout(self)
        self.fmt = QComboBox()
        for key, label, _, _, _ in animation.ANIM_FORMATS:
            self.fmt.addItem(label, key)
        key = preset_key or (settings.value("anim_format", "gif") if settings else "gif")
        i = self.fmt.findData(key)
        self.fmt.setCurrentIndex(max(0, i))
        self.fmt.currentIndexChanged.connect(self._update)
        f.addRow("Format", self.fmt)

        n = len(doc.frames) if doc.animated else 1
        info = QLabel("%d frame%s · %.1f seconds · %d x %d px" % (
            n, "" if n == 1 else "s", doc.total_duration() if doc.animated else 3.0, doc.width, doc.height))
        info.setStyleSheet("color:#aaa;")
        f.addRow("", info)
        if not doc.animated:
            note = QLabel("This image has no animation frames - it will be exported as a 3-second still.")
            note.setWordWrap(True)
            note.setStyleSheet("color:#e0a040;")
            f.addRow("", note)

        self.size = QSpinBox()
        self.size.setRange(5, 400)
        self.size.setSuffix(" %")
        self.size.setValue(100)
        self.size.valueChanged.connect(lambda v: self.size_label.setText(
            "%d x %d px" % (max(1, round(doc.width * v / 100)), max(1, round(doc.height * v / 100)))))
        self.size_label = QLabel("%d x %d px" % (doc.width, doc.height))
        row = QHBoxLayout()
        row.addWidget(self.size)
        row.addWidget(self.size_label)
        row.addStretch(1)
        f.addRow("Size", row)

        self.fps = QSpinBox()
        self.fps.setRange(1, 120)
        self.fps.setValue(int(settings.value("anim_fps", 30)) if settings else 30)
        self.fps.setSuffix(" fps")
        self.fps_row = ("Frame rate", self.fps)
        f.addRow("Frame rate", self.fps)

        self.repeat = QSpinBox()
        self.repeat.setRange(1, 1000)
        self.repeat.setValue(max(1, doc.loop) if doc.loop else 1)
        self.repeat.setToolTip("Videos can't loop by themselves, so the animation is repeated this many times")
        f.addRow("Play through", self.repeat)

        self.loop = QComboBox()
        self.loop.addItems([l[0] for l in LOOPS])
        li = next((i for i, (_, v) in enumerate(LOOPS) if v == doc.loop), 0)
        self.loop.setCurrentIndex(li)
        f.addRow("Loop", self.loop)

        self.quality = QSlider(Qt.Horizontal)
        self.quality.setRange(10, 100)
        self.quality.setValue(int(settings.value("anim_quality", 85)) if settings else 85)
        self.q_label = QLabel(str(self.quality.value()))
        self.quality.valueChanged.connect(lambda v: self.q_label.setText(str(v)))
        row = QHBoxLayout()
        row.addWidget(self.quality, 1)
        row.addWidget(self.q_label)
        f.addRow("Quality", row)

        from . import audio
        self.sound = QCheckBox("Include the audio strip's sound")
        self.has_sound = audio.has_audio(doc)
        self.sound.setChecked(self.has_sound)
        self.sound.setEnabled(self.has_sound)
        if not self.has_sound:
            self.sound.setText("No sound (add some on the audio strip)")
        f.addRow("Sound", self.sound)
        self.loop_sound = QCheckBox("Loop forever: keep looping the frames until the sound ends")
        self.loop_sound.setToolTip("The frames repeat over and over for the whole length of the sound. "
                                   "Untick to use 'Play through' instead (the sound is cut where the frames stop).")
        self.loop_sound.setChecked(self.has_sound and doc.loop == 0)
        self.loop_sound.setEnabled(self.has_sound)
        self.sound.toggled.connect(lambda on: self.loop_sound.setEnabled(on))
        self.loop_sound.toggled.connect(lambda on: self.repeat.setEnabled(not on))
        self.repeat.setEnabled(not self.loop_sound.isChecked())
        f.addRow("", self.loop_sound)

        self.bg = QComboBox()
        self.bg.addItems(["White", "Black", "Primary color"])
        f.addRow("Background", self.bg)
        self.bg_note = QLabel("Used where the image is transparent (this format can't store transparency).")
        self.bg_note.setWordWrap(True)
        self.bg_note.setStyleSheet("color:#888;font-size:11px;")
        f.addRow("", self.bg_note)

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Export…")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.form = f
        self._update()
        self.resize(460, 10)

    def _set_row(self, widget, visible):
        label = self.form.labelForField(widget)
        widget.setVisible(visible)
        if label:
            label.setVisible(visible)

    def _update(self):
        key = self.fmt.currentData()
        _, _, ext, kind, alpha = animation.FORMAT_BY_KEY[key]
        video = kind == "video"
        self._set_row(self.fps, video)
        self._set_row(self.repeat, video)
        self._set_row(self.loop, kind == "image")
        self._set_row(self.sound, video)
        self._set_row(self.loop_sound, video)
        self._set_row(self.quality, key in ("webp", "mp4", "mov", "m4v", "mkv", "avi", "webm", "seq_jpg"))
        self.q_label.setVisible(self.quality.isVisible())
        self._set_row(self.bg, not alpha)
        self.bg_note.setVisible(not alpha)

    def values(self, primary):
        key = self.fmt.currentData()
        bg = {"White": "#ffffff", "Black": "#000000", "Primary color": QColor(primary).name()}[self.bg.currentText()]
        if self.settings:
            self.settings.setValue("anim_format", key)
            self.settings.setValue("anim_fps", self.fps.value())
            self.settings.setValue("anim_quality", self.quality.value())
        return dict(key=key, scale=self.size.value() / 100.0, fps=self.fps.value(), repeat=self.repeat.value(),
                    loop=LOOPS[self.loop.currentIndex()][1], quality=self.quality.value(), background=bg,
                    sound=self.has_sound and self.sound.isChecked(),
                    loop_to_sound=self.has_sound and self.sound.isChecked() and self.loop_sound.isChecked())


class OpenVideoDialog(QDialog):
    def __init__(self, parent, info):
        super().__init__(parent)
        w, h, fps, secs = info
        self.setWindowTitle("Open Video as Frames")
        f = QFormLayout(self)
        lbl = QLabel("%d x %d px · %.1f fps · %.1f seconds" % (w, h, fps, secs))
        lbl.setStyleSheet("color:#aaa;")
        f.addRow("Video", lbl)
        self.start = QDoubleSpinBox()
        self.start.setRange(0, max(0.0, secs))
        self.start.setDecimals(1)
        self.start.setSuffix(" s")
        f.addRow("Start at", self.start)
        self.fps = QSpinBox()
        self.fps.setRange(1, 60)
        self.fps.setValue(min(10, max(1, int(round(fps)))))
        self.fps.setSuffix(" frames per second")
        f.addRow("Take", self.fps)
        self.maxf = QSpinBox()
        self.maxf.setRange(1, 1000)
        self.maxf.setValue(min(150, max(1, int(secs * self.fps.value()) or 150)))
        f.addRow("Up to", self.maxf)
        self.width = QSpinBox()
        self.width.setRange(32, 4096)
        self.width.setValue(min(960, w))
        self.width.setSuffix(" px wide")
        f.addRow("Size", self.width)
        note = QLabel("Each video frame becomes a layer and an animation frame. Big or long videos use a lot of "
                      "memory - keep it to a short clip.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#888;font-size:11px;")
        f.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def values(self):
        return dict(fps=self.fps.value(), max_frames=self.maxf.value(), max_width=self.width.value(),
                    start=self.start.value())
