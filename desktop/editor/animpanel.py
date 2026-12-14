"""Animation panel (ImageReady-style frame strip) and the animation dialogs."""
import os

from PySide6.QtCore import Qt, QSize, QTimer, Signal, QItemSelectionModel
from PySide6.QtGui import QColor, QIcon, QPixmap, QPainter
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QToolButton, QComboBox, QLabel,
    QDialog, QFormLayout, QSpinBox, QCheckBox, QDialogButtonBox, QInputDialog, QMenu, QAbstractItemView,
    QDoubleSpinBox, QSlider, QPushButton, QStackedWidget, QMessageBox, QSizePolicy,
)

from . import animation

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


class AnimationPanel(QWidget):
    """Bottom panel: frames, play/stop, delays, loop, tween, and export."""

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.playing = False
        self._play_from = 0
        self._plays_left = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next_tick)
        self._thumb_timer = QTimer(self)
        self._thumb_timer.setSingleShot(True)
        self._thumb_timer.setInterval(150)
        self._thumb_timer.timeout.connect(self._rebuild)
        self._updating = False
        self._keep_selection = None  # frame rows to keep highlighted across the next rebuild

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)

        bar = QHBoxLayout()
        bar.setSpacing(3)

        def btn(text, tip, fn, w=None):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            if w:
                b.setMinimumWidth(w)
            bar.addWidget(b)
            return b

        btn("⏮", "First frame", lambda: self.go(0))
        btn("◀", "Previous frame", lambda: self.go(self.doc.current_frame - 1))
        self.play_btn = btn("▶  Play", "Play / stop the animation (Ctrl+Return)",
                            self.toggle_play, 70)
        btn("▶|", "Next frame", lambda: self.go(self.doc.current_frame + 1))
        bar.addSpacing(8)
        btn("+ Frame", "New frame: a copy of the current frame. Then move / show / hide / fade layers.",
            self.main.anim_new_frame)
        btn("Dup + Layers", "Duplicate this frame AND its layers: the new frame gets its own copies to paint on "
            "or change, without touching this frame (flip-book style)", self.main.anim_duplicate_frame_layers)
        btn("🗑", "Delete selected frame(s)", self.main.anim_delete_frames)
        btn("⇠", "Move frame left", lambda: self.main.anim_move_frame(-1))
        btn("⇢", "Move frame right", lambda: self.main.anim_move_frame(1))
        btn("Tween…", "Make in-between frames (smooth moves and fades)", self.main.anim_tween)
        btn("Reverse", "Reverse the order of the selected frames (or all)", self.main.anim_reverse)
        btn("Frames from Layers", "Make one frame per layer - flip-book style", self.main.anim_frames_from_layers)
        bar.addSpacing(8)
        bar.addWidget(QLabel("Delay"))
        self.delay = QComboBox()
        self.delay.addItems([d[0] for d in DELAYS] + ["Other…"])
        self.delay.setToolTip("Delay for the selected frame(s)")
        self.delay.activated.connect(self._delay_chosen)
        bar.addWidget(self.delay)
        self.loop = QComboBox()
        self.loop.addItems([l[0] for l in LOOPS] + ["Other…"])
        self.loop.setToolTip("How many times the animation plays")
        self.loop.activated.connect(self._loop_chosen)
        bar.addWidget(self.loop)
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

        self.list = QListWidget()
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
        self.list.currentRowChanged.connect(self._row_changed)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context)
        self.stack.addWidget(self.list)
        lay.addWidget(self.stack)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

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
            self.info.setText("Frame %d of %d  ·  %.1f s" % (doc.current_frame + 1, len(doc.frames), doc.total_duration()))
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
        self.main.on_frame_changed()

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
        m.addAction("Tween…", self.main.anim_tween)
        m.addAction("Reverse Frames", self.main.anim_reverse)
        m.addAction("Select All Frames", self.list.selectAll)
        m.addSeparator()
        m.addAction("Delete Whole Animation", self.main.anim_clear)
        m.exec(self.list.mapToGlobal(pos))

    # ------------------------------------------------------------ playback
    def toggle_play(self):
        if self.playing:
            self.stop()
        else:
            self.play()

    def play(self):
        doc = self.doc
        if not doc.animated or len(doc.frames) < 2:
            self.main.statusBar().showMessage("Add at least 2 frames to play the animation.", 4000)
            return
        doc.capture_frame()
        self.playing = True
        self._play_from = doc.current_frame
        self._plays_left = doc.loop  # 0 = forever
        self.play_btn.setText("■  Stop")
        self.main.canvas.setEnabled(False)
        self._schedule()

    def _schedule(self):
        d = self.doc.frames[self.doc.current_frame]["delay"]
        self._timer.start(max(20, int(d * 1000)))

    def _next_tick(self):
        if not self.playing:
            return
        doc = self.doc
        nxt = doc.current_frame + 1
        if nxt >= len(doc.frames):
            if self._plays_left == 1:
                self.stop()
                return
            if self._plays_left > 1:
                self._plays_left -= 1
            nxt = 0
        doc.go_to_frame(nxt, capture=False)
        self.main.canvas.update()
        self.list.blockSignals(True)
        self.list.setCurrentRow(nxt, QItemSelectionModel.ClearAndSelect)
        self.list.blockSignals(False)
        self._update_labels()
        self._schedule()

    def stop(self):
        if not self.playing:
            return
        self.playing = False
        self._timer.stop()
        self.play_btn.setText("▶  Play")
        self.main.canvas.setEnabled(True)
        self.doc.go_to_frame(self._play_from, capture=False)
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
                    loop=LOOPS[self.loop.currentIndex()][1], quality=self.quality.value(), background=bg)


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
