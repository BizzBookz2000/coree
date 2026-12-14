"""Side panels (Layers, Colors) and dialogs (Text, New Image, Adjustments)."""
import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSize, QTimer, QEvent
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPixmap, QPainter, QImage
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QListWidget, QListWidgetItem, QPushButton,
    QToolButton, QSlider, QLabel, QComboBox, QLineEdit, QColorDialog, QDialog, QPlainTextEdit,
    QFontComboBox, QSpinBox, QCheckBox, QDialogButtonBox, QFormLayout, QMenu, QFileDialog,
    QMessageBox, QDoubleSpinBox, QSizePolicy, QAbstractItemView, QApplication,
)

from .document import BLEND_MODES, FMT, blank_image

CONFIG_DIR = Path.home() / ".coreeeditor"


def swatch_icon(color, size=18):
    pm = QPixmap(size, size)
    pm.fill(QColor(color))
    p = QPainter(pm)
    p.setPen(QColor(0, 0, 0, 120))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QIcon(pm)


def thumbnail(img, size=40):
    pm = QPixmap(size, size)
    pm.fill(QColor(70, 70, 74))
    p = QPainter(pm)
    s = min(size / max(1, img.width()), size / max(1, img.height()))
    w, h = img.width() * s, img.height() * s
    x, y = (size - w) / 2, (size - h) / 2
    for yy in range(0, size, 5):
        for xx in range(0, size, 5):
            if (xx // 5 + yy // 5) % 2:
                p.fillRect(xx, yy, 5, 5, QColor(90, 90, 94))
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(int(x), int(y), img.scaled(max(1, int(w)), max(1, int(h)), Qt.KeepAspectRatio, Qt.SmoothTransformation))
    p.end()
    return QIcon(pm)


# =================================================================== Layers
class LayerList(QListWidget):
    """Layer list: press a layer and drag it up or down to restack it (a yellow line shows where it goes);
    Delete / Ctrl+arrows from the keyboard."""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self._press = None
        self._drag = None
        self._slot = None

    def _slot_at(self, y):
        slot = 0
        for r in range(self.count()):
            if y > self.visualItemRect(self.item(r)).center().y():
                slot = r + 1
        return slot

    def mousePressEvent(self, e):
        it = self.itemAt(e.position().toPoint())
        self._press = (e.position().toPoint(), self.row(it)) if (it is not None and e.button() == Qt.LeftButton) else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._drag is None and self._press and e.buttons() & Qt.LeftButton and \
                abs(pos.y() - self._press[0].y()) >= QApplication.startDragDistance() + 2:
            self._drag = self._press[1]
            self.viewport().setCursor(Qt.ClosedHandCursor)
        if self._drag is not None:
            s = self._slot_at(pos.y())
            if pos.y() < 10:
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() - 8)
            elif pos.y() > self.viewport().height() - 10:
                self.verticalScrollBar().setValue(self.verticalScrollBar().value() + 8)
            if s != self._slot:
                self._slot = s
                self.viewport().update()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            src, ins = self._drag, self._slot_at(e.position().toPoint().y())
            self._drag = self._slot = self._press = None
            self.viewport().unsetCursor()
            self.viewport().update()
            new_row = ins - (1 if src < ins else 0)
            n = self.count()
            if new_row != src:
                QTimer.singleShot(0, lambda: self.panel.main.move_layer_to(n - 1 - src, n - 1 - new_row))
            return
        self._press = None
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._drag is None or self._slot is None or not self.count():
            return
        if self._slot < self.count():
            y = self.visualItemRect(self.item(self._slot)).top() - 1
        else:
            y = self.visualItemRect(self.item(self.count() - 1)).bottom() + 1
        p = QPainter(self.viewport())
        p.fillRect(0, y - 2, self.viewport().width(), 4, QColor("#ffcc33"))
        p.end()

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and self.state() != QAbstractItemView.EditingState and (
                e.key() in (Qt.Key_Delete, Qt.Key_Backspace, Qt.Key_F2) or
                (e.key() in (Qt.Key_Up, Qt.Key_Down) and e.modifiers() & Qt.ControlModifier)):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        ctrl = bool(e.modifiers() & Qt.ControlModifier)
        if self.state() == QAbstractItemView.EditingState:
            return super().keyPressEvent(e)
        if k in (Qt.Key_Delete, Qt.Key_Backspace) and not ctrl:
            self.panel.main.delete_layer()
        elif ctrl and k in (Qt.Key_Up, Qt.Key_Down):
            self.panel.main.move_layer(1 if k == Qt.Key_Up else -1)
        elif k == Qt.Key_F2:
            if self.currentItem():
                self.editItem(self.currentItem())
        else:
            super().keyPressEvent(e)


class LayersPanel(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)

        row = QHBoxLayout()
        row.addWidget(QLabel("Blend"))
        self.blend = QComboBox()
        self.blend.addItems(list(BLEND_MODES.keys()))
        self.blend.currentTextChanged.connect(self._blend_changed)
        row.addWidget(self.blend, 1)
        lay.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Opacity"))
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.sliderPressed.connect(lambda: self.main.doc.push_undo())
        self.opacity.valueChanged.connect(self._opacity_changed)
        self.op_label = QLabel("100%")
        self.op_label.setMinimumWidth(36)
        row.addWidget(self.opacity, 1)
        row.addWidget(self.op_label)
        self.lock = QCheckBox("Lock")
        self.lock.toggled.connect(self._lock_changed)
        row.addWidget(self.lock)
        lay.addLayout(row)

        self.list = LayerList(self)
        self.list.setToolTip("Drag a layer up or down to restack it.  Delete removes · Ctrl+↑/↓ moves · "
                             "double-click or F2 renames · tick box shows / hides")
        self.list.setIconSize(QSize(40, 40))
        self.list.setEditTriggers(QListWidget.DoubleClicked | QListWidget.EditKeyPressed)
        self.list.currentRowChanged.connect(self._row_changed)
        self.list.itemChanged.connect(self._item_changed)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context)
        lay.addWidget(self.list, 1)

        btns = QHBoxLayout()
        for text, tip, fn in [
            ("+", "New layer (Ctrl+Shift+N)", main.new_layer),
            ("Dup", "Duplicate layer (Ctrl+J)", main.duplicate_layer),
            ("▲", "Move layer up", lambda: main.move_layer(1)),
            ("▼", "Move layer down", lambda: main.move_layer(-1)),
            ("Merge", "Merge down (Ctrl+E)", main.merge_down),
            ("🗑", "Delete layer", main.delete_layer),
        ]:
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btns.addWidget(b)
        lay.addLayout(btns)
        self._updating = False

    def _rows(self):
        return len(self.main.doc.layers)

    def _row_to_index(self, row):
        return self._rows() - 1 - row

    def refresh(self):
        doc = self.main.doc
        self._updating = True
        self.list.blockSignals(True)
        self.list.clear()
        for i in range(len(doc.layers) - 1, -1, -1):
            l = doc.layers[i]
            label = l.name + ("  [T]" if l.text else "") + ("  🔒" if l.locked else "")
            it = QListWidgetItem(thumbnail(l.image), l.name)
            it.setToolTip(label)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsEditable)
            it.setCheckState(Qt.Checked if l.visible else Qt.Unchecked)
            if l.text:
                it.setText(l.name + "  [T]")
            self.list.addItem(it)
        self.list.setCurrentRow(len(doc.layers) - 1 - doc.active)
        self.list.blockSignals(False)
        l = doc.active_layer
        if l:
            self.blend.blockSignals(True)
            self.blend.setCurrentText(l.blend)
            self.blend.blockSignals(False)
            self.opacity.blockSignals(True)
            self.opacity.setValue(int(round(l.opacity * 100)))
            self.op_label.setText("%d%%" % int(round(l.opacity * 100)))
            self.opacity.blockSignals(False)
            self.lock.blockSignals(True)
            self.lock.setChecked(l.locked)
            self.lock.blockSignals(False)
        self._updating = False

    def _row_changed(self, row):
        if self._updating or row < 0:
            return
        self.main.doc.active = self._row_to_index(row)
        self.refresh()
        self.main.canvas.update()

    def _item_changed(self, item):
        if self._updating:
            return
        row = self.list.row(item)
        l = self.main.doc.layers[self._row_to_index(row)]
        vis = item.checkState() == Qt.Checked
        name = item.text().replace("  [T]", "").strip() or l.name
        if vis != l.visible or name != l.name:
            self.main.doc.push_undo()
            l.visible, l.name = vis, name
            self.main.canvas.refresh()

    def _blend_changed(self, text):
        l = self.main.doc.active_layer
        if l and not self._updating and l.blend != text:
            self.main.doc.push_undo()
            l.blend = text
            self.main.canvas.refresh()

    def _opacity_changed(self, v):
        l = self.main.doc.active_layer
        if l and not self._updating:
            l.opacity = v / 100.0
            self.op_label.setText("%d%%" % v)
            self.main.doc.touch()
            self.main.canvas.update()

    def _lock_changed(self, on):
        l = self.main.doc.active_layer
        if l and not self._updating:
            l.locked = on
            self.refresh()

    def _context(self, pos):
        m = QMenu(self)
        m.addAction("Rename", lambda: self.list.editItem(self.list.currentItem()))
        m.addAction("Duplicate", self.main.duplicate_layer)
        m.addAction("Merge Down", self.main.merge_down)
        m.addAction("Delete", self.main.delete_layer)
        m.addSeparator()
        m.addAction("Edit Text…", self.main.edit_active_text)
        m.addAction("Fill with Primary Color", self.main.fill_layer_primary)
        m.addAction("Extract Colors From This Layer", lambda: self.main.extract_colors(layer_only=True))
        m.exec(self.list.mapToGlobal(pos))


# =================================================================== Colors
class ColorButton(QToolButton):
    def __init__(self, size=34):
        super().__init__()
        self.setFixedSize(size, size)
        self.color = QColor("black")

    def set_color(self, c):
        self.color = QColor(c)
        self.setStyleSheet("QToolButton{background:%s;border:2px solid #999;border-radius:4px;}" % self.color.name())


class ColorPanel(QWidget):
    PALETTE_FILE = CONFIG_DIR / "palette.json"
    COLS = 8

    def __init__(self, main):
        super().__init__()
        self.main = main
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)

        top = QHBoxLayout()
        self.primary = ColorButton()
        self.primary.setToolTip("Primary color - click to create/edit a color")
        self.primary.clicked.connect(lambda: self.main.choose_color(False))
        self.secondary = ColorButton(26)
        self.secondary.setToolTip("Secondary color (right-click paints with it) - click to edit")
        self.secondary.clicked.connect(lambda: self.main.choose_color(True))
        swap = QToolButton()
        swap.setText("⇄")
        swap.setToolTip("Swap colors (X)")
        swap.clicked.connect(self.main.swap_colors)
        top.addWidget(self.primary)
        top.addWidget(self.secondary)
        top.addWidget(swap)
        col = QVBoxLayout()
        self.hex = QLineEdit()
        self.hex.setPlaceholderText("#RRGGBB")
        self.hex.setMaxLength(9)
        self.hex.returnPressed.connect(self._hex_entered)
        self.hex.setToolTip("Type a HEX color and press Enter")
        self.rgb = QLabel("")
        self.rgb.setStyleSheet("color:#aaa;font-size:11px;")
        col.addWidget(self.hex)
        col.addWidget(self.rgb)
        top.addLayout(col, 1)
        lay.addLayout(top)

        row = QHBoxLayout()
        add = QPushButton("+ Save color")
        add.setToolTip("Add the primary color to your palette")
        add.clicked.connect(lambda: self.add_color(self.main.primary))
        ext = QPushButton("Extract from image")
        ext.setToolTip("Find the main colors in the image and add them to the palette")
        ext.clicked.connect(lambda: self.main.extract_colors())
        row.addWidget(add)
        row.addWidget(ext)
        lay.addLayout(row)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(3)
        self.grid.setContentsMargins(0, 4, 0, 4)
        lay.addWidget(self.grid_host)

        row = QHBoxLayout()
        for text, fn in [("Load…", self.load_dialog), ("Save…", self.save_dialog), ("Clear", self.clear)]:
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        hint = QLabel("Click a swatch to use it. Right-click for more.")
        hint.setStyleSheet("color:#888;font-size:11px;")
        lay.addWidget(hint)
        lay.addStretch(1)

        self.colors = []
        self.load(self.PALETTE_FILE, silent=True)
        if not self.colors:
            self.colors = [QColor(c) for c in ("#000000", "#ffffff", "#e53935", "#fb8c00", "#fdd835",
                                                "#43a047", "#1e88e5", "#8e24aa")]
        self.rebuild()

    def show_colors(self, primary, secondary):
        self.primary.set_color(primary)
        self.secondary.set_color(secondary)
        self.hex.setText(primary.name().upper())
        self.rgb.setText("RGB %d, %d, %d" % (primary.red(), primary.green(), primary.blue()))

    def _hex_entered(self):
        c = QColor(self.hex.text().strip() if self.hex.text().startswith("#") else "#" + self.hex.text().strip())
        if c.isValid():
            self.main.set_primary(c)
        else:
            self.main.statusBar().showMessage("Not a valid HEX color", 3000)

    def rebuild(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, c in enumerate(self.colors):
            b = QToolButton()
            b.setFixedSize(24, 24)
            b.setStyleSheet("QToolButton{background:%s;border:1px solid #555;border-radius:3px;}"
                            "QToolButton:hover{border:2px solid white;}" % c.name())
            b.setToolTip("%s  RGB(%d,%d,%d)" % (c.name().upper(), c.red(), c.green(), c.blue()))
            b.clicked.connect(lambda _=False, col=QColor(c): self.main.set_primary(col))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, idx=i, btn=b: self._swatch_menu(idx, btn, pos))
            self.grid.addWidget(b, i // self.COLS, i % self.COLS)
        self.save(self.PALETTE_FILE, silent=True)

    def _swatch_menu(self, idx, btn, pos):
        c = self.colors[idx]
        m = QMenu(self)
        m.addAction("Use as primary", lambda: self.main.set_primary(QColor(c)))
        m.addAction("Use as secondary", lambda: self.main.set_secondary(QColor(c)))
        m.addAction("One-step: add as background", lambda: self.main.add_solid_background(QColor(c)))
        m.addAction("Copy HEX", lambda: self.main.copy_text(c.name().upper()))
        m.addSeparator()
        m.addAction("Remove from palette", lambda: self.remove(idx))
        m.exec(btn.mapToGlobal(pos))

    def add_color(self, c, rebuild=True):
        c = QColor(c)
        c.setAlpha(255)
        if any(x.rgb() == c.rgb() for x in self.colors):
            return False
        self.colors.append(c)
        if rebuild:
            self.rebuild()
        return True

    def remove(self, idx):
        del self.colors[idx]
        self.rebuild()

    def clear(self):
        if QMessageBox.question(self, "Clear palette", "Remove all saved colors?") == QMessageBox.Yes:
            self.colors = []
            self.rebuild()

    def save(self, path, silent=False):
        try:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(json.dumps({"colors": [c.name() for c in self.colors]}, indent=1))
        except Exception as e:
            if not silent:
                QMessageBox.warning(self, "Save palette", str(e))

    def load(self, path, silent=False):
        try:
            data = json.loads(Path(path).read_text())
            self.colors = [QColor(c) for c in data.get("colors", []) if QColor(c).isValid()]
        except Exception as e:
            if not silent:
                QMessageBox.warning(self, "Load palette", str(e))

    def save_dialog(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save palette", "palette.json", "Palette (*.json)")
        if f:
            self.save(f)

    def load_dialog(self):
        f, _ = QFileDialog.getOpenFileName(self, "Load palette", "", "Palette (*.json)")
        if f:
            self.load(f)
            self.rebuild()


# =================================================================== Text
def render_text(props):
    font = QFont(props.get("family", "Arial"))
    font.setPixelSize(max(4, int(props.get("size", 48))))
    font.setBold(props.get("bold", False))
    font.setItalic(props.get("italic", False))
    font.setUnderline(props.get("underline", False))
    fm = QFontMetrics(font)
    lines = props.get("text", "").split("\n") or [""]
    pad = max(2, int(props.get("size", 48)) // 5)
    outline = int(props.get("outline", 0))
    shadow = props.get("shadow", False)
    extra = outline + (max(2, props.get("size", 48) // 12) if shadow else 0)
    widths = [fm.horizontalAdvance(l) for l in lines]
    w = max(widths + [1]) + 2 * (pad + extra)
    h = fm.lineSpacing() * len(lines) + 2 * (pad + extra)
    img = blank_image(w, h)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(font)
    align = props.get("align", "left")
    from PySide6.QtGui import QPainterPath, QPen
    for i, (line, lw) in enumerate(zip(lines, widths)):
        if align == "center":
            x = (w - lw) / 2
        elif align == "right":
            x = w - lw - pad - extra
        else:
            x = pad + extra
        y = pad + extra + fm.ascent() + i * fm.lineSpacing()
        path = QPainterPath()
        path.addText(x, y, font, line)
        if shadow:
            d = max(2, props.get("size", 48) // 16)
            p.fillPath(path.translated(d, d), QColor(0, 0, 0, 140))
        if outline > 0:
            p.strokePath(path, QPen(QColor(props.get("outline_color", "#000000")), outline * 2,
                                    Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.fillPath(path, QColor(props.get("color", "#000000")))
    p.end()
    return img


class TextDialog(QDialog):
    def __init__(self, parent, props):
        super().__init__(parent)
        self.setWindowTitle("Text")
        self.props = dict(props)
        f = QFormLayout(self)
        self.edit = QPlainTextEdit(self.props.get("text", ""))
        self.edit.setMinimumHeight(90)
        f.addRow("Text", self.edit)
        self.family = QFontComboBox()
        self.family.setCurrentFont(QFont(self.props.get("family", "Arial")))
        f.addRow("Font", self.family)
        self.size = QSpinBox()
        self.size.setRange(4, 1000)
        self.size.setValue(int(self.props.get("size", 48)))
        f.addRow("Size (px)", self.size)
        row = QHBoxLayout()
        self.bold = QCheckBox("Bold")
        self.bold.setChecked(self.props.get("bold", False))
        self.italic = QCheckBox("Italic")
        self.italic.setChecked(self.props.get("italic", False))
        self.underline = QCheckBox("Underline")
        self.underline.setChecked(self.props.get("underline", False))
        self.shadow = QCheckBox("Shadow")
        self.shadow.setChecked(self.props.get("shadow", False))
        for w in (self.bold, self.italic, self.underline, self.shadow):
            row.addWidget(w)
        f.addRow("Style", row)
        self.align = QComboBox()
        self.align.addItems(["left", "center", "right"])
        self.align.setCurrentText(self.props.get("align", "left"))
        f.addRow("Align", self.align)
        self.color = ColorButton(26)
        self.color.set_color(self.props.get("color", "#000000"))
        self.color.clicked.connect(lambda: self._pick(self.color))
        row = QHBoxLayout()
        row.addWidget(self.color)
        row.addWidget(QLabel("  Outline"))
        self.outline = QSpinBox()
        self.outline.setRange(0, 50)
        self.outline.setValue(int(self.props.get("outline", 0)))
        row.addWidget(self.outline)
        self.ocolor = ColorButton(26)
        self.ocolor.set_color(self.props.get("outline_color", "#000000"))
        self.ocolor.clicked.connect(lambda: self._pick(self.ocolor))
        row.addWidget(self.ocolor)
        row.addStretch(1)
        f.addRow("Color", row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.edit.setFocus()
        self.edit.selectAll()

    def _pick(self, btn):
        c = QColorDialog.getColor(btn.color, self, "Text color")
        if c.isValid():
            btn.set_color(c)

    def result_props(self):
        self.props.update(text=self.edit.toPlainText(), family=self.family.currentFont().family(),
                          size=self.size.value(), bold=self.bold.isChecked(), italic=self.italic.isChecked(),
                          underline=self.underline.isChecked(), shadow=self.shadow.isChecked(),
                          align=self.align.currentText(), color=self.color.color.name(),
                          outline=self.outline.value(), outline_color=self.ocolor.color.name())
        return self.props


# =================================================================== New image
class NewImageDialog(QDialog):
    PRESETS = [("Custom", None), ("1920 x 1080 (HD)", (1920, 1080)), ("1280 x 720", (1280, 720)),
               ("1080 x 1080 (Square post)", (1080, 1080)), ("1080 x 1920 (Story)", (1080, 1920)),
               ("2480 x 3508 (A4 @300dpi)", (2480, 3508)), ("2550 x 3300 (Letter @300dpi)", (2550, 3300)),
               ("800 x 600", (800, 600))]

    def __init__(self, parent, primary):
        super().__init__(parent)
        self.setWindowTitle("New Image")
        self.primary = QColor(primary)
        f = QFormLayout(self)
        self.preset = QComboBox()
        self.preset.addItems([p[0] for p in self.PRESETS])
        self.preset.currentIndexChanged.connect(self._preset)
        f.addRow("Preset", self.preset)
        self.w = QSpinBox()
        self.w.setRange(1, 20000)
        self.w.setValue(1280)
        self.h = QSpinBox()
        self.h.setRange(1, 20000)
        self.h.setValue(800)
        f.addRow("Width", self.w)
        f.addRow("Height", self.h)
        self.bg = QComboBox()
        self.bg.addItems(["White", "Transparent", "Black", "Primary color"])
        f.addRow("Background", self.bg)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _preset(self, i):
        size = self.PRESETS[i][1]
        if size:
            self.w.setValue(size[0])
            self.h.setValue(size[1])

    def values(self):
        bg = {"White": QColor("white"), "Transparent": None, "Black": QColor("black"),
              "Primary color": self.primary}[self.bg.currentText()]
        return self.w.value(), self.h.value(), bg


# =================================================================== Adjust
class AdjustDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Brightness / Contrast / Saturation / Hue")
        f = QFormLayout(self)
        self.sliders = {}
        for key, lo, hi, val in [("Brightness", 0, 200, 100), ("Contrast", 0, 200, 100),
                                 ("Saturation", 0, 300, 100), ("Hue shift", -180, 180, 0)]:
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(val)
            lbl = QLabel(str(val))
            s.valueChanged.connect(lambda v, l=lbl: l.setText(str(v)))
            row = QHBoxLayout()
            row.addWidget(s, 1)
            row.addWidget(lbl)
            f.addRow(key, row)
            self.sliders[key] = s
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.resize(420, 10)

    def values(self):
        s = self.sliders
        return (s["Brightness"].value() / 100, s["Contrast"].value() / 100,
                s["Saturation"].value() / 100, s["Hue shift"].value())
