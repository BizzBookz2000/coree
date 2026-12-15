"""Main window: menus, tool bar, options bar, docks, file I/O and all commands."""
import io
import json
import os
import sys
import zipfile

from PySide6.QtCore import Qt, QByteArray, QBuffer, QIODevice, QRect, QSettings, QTimer, QMimeData
from PySide6.QtGui import QAction, QActionGroup, QColor, QImage, QKeySequence, QPainter, QImageReader, QTransform
from PySide6.QtWidgets import (
    QMainWindow, QDockWidget, QToolBar, QLabel, QSpinBox, QSlider, QComboBox, QCheckBox, QFileDialog,
    QMessageBox, QColorDialog, QInputDialog, QApplication, QWidget, QSizePolicy, QPushButton, QProgressDialog,
)

from . import APP_NAME, APP_VERSION, COPYRIGHT, imageops, animation, audio, video
from . import selection as sel
from .animpanel import AnimationPanel, TweenDialog, ExportAnimationDialog, OpenVideoDialog
from .canvas import Canvas
from .document import Document, Layer, FMT, blank_image
from .panels import LayersPanel, ColorPanel, TextDialog, NewImageDialog, AdjustDialog, render_text

Document.video_render = staticmethod(video.preview_render)  # the video strip draws from its preview copies

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.jfif *.gif *.tif *.tiff *.bmp *.webp *.ico *.tga);;All files (*)"
OPEN_FILTER = ("Images, projects & videos (*.pie *.png *.jpg *.jpeg *.jfif *.gif *.tif *.tiff *.bmp *.webp *.ico *.tga "
               "*.apng *.mp4 *.mov *.m4v *.mkv *.avi *.webm *.wmv *.mpg *.mpeg *.3gp);;All files (*)")
CLIP_MIME = "application/x-core-e-editor-piece"
# Save As also offers movies; these are written with the animation exporter
MOVIE_FILTERS = [
    ("MP4 movie (*.mp4)", ".mp4", "mp4"),
    ("MOV movie - H.264 (*.mov)", ".mov", "mov"),
    ("MOV movie - ProRes 4444, keeps transparency (*.mov)", ".mov", "prores"),
    ("M4V movie (*.m4v)", ".m4v", "m4v"),
    ("MKV movie (*.mkv)", ".mkv", "mkv"),
    ("AVI movie (*.avi)", ".avi", "avi"),
    ("WEBM movie - keeps transparency (*.webm)", ".webm", "webm"),
]
SAVE_FILTERS = [
    ("PNG - keeps transparency (*.png)", ".png"),
    ("JPEG (*.jpg *.jpeg)", ".jpg"),
    ("GIF - keeps transparency (*.gif)", ".gif"),
    ("TIFF - keeps transparency (*.tif *.tiff)", ".tif"),
    ("BMP (*.bmp)", ".bmp"),
    ("WEBP - keeps transparency (*.webp)", ".webp"),
    ("ICO - Windows icon, max 256px (*.ico)", ".ico"),
    ("PDF (*.pdf)", ".pdf"),
]
PROJECT_FILTER = "CORE E EDITOR project - keeps layers (*.pie)"
PROJECT_EXT = ".pie"

_MOD = "Cmd" if sys.platform == "darwin" else "Ctrl"
TOOL_DEFS = [
    ("move", "✥  Move", "V", "Move the active layer (%s+click picks the layer under the mouse, arrows nudge). "
                             "Drag inside a selection to move just that piece (%s+drag = move a copy)."
     % (_MOD, "Option" if sys.platform == "darwin" else "Alt")),
    ("rect_sel", "⬚  Rectangle Select", "M", "Drag to select a box. Shift = add to selection, %s = subtract. "
                                            "Hold Shift while dragging for a square." % ("Option" if sys.platform == "darwin" else "Alt")),
    ("ellipse_sel", "◯  Ellipse Select", "Shift+M", "Drag to select an oval / circle (Shift while dragging = circle)"),
    ("lasso", "➰  Lasso", "L", "Draw freehand around what you want to select"),
    ("poly", "⬠  Polygon Lasso", "Shift+L", "Click point by point; click the first point, double-click or Enter to close. Esc cancels"),
    ("wand", "🪄  Magic Wand", "W", "Click a color to select it (uses Tolerance and Contiguous). Shift = add, %s = subtract"
     % ("Option" if sys.platform == "darwin" else "Alt")),
    ("brush", "🖌  Brush", "B", "Paint (left = primary color, right = secondary, %s+click picks a color)" % ("Option" if sys.platform == "darwin" else "Alt")),
    ("eraser", "◌  Eraser", "E", "Erase to transparency"),
    ("fill", "🪣  Fill", "G", "Fill an area with the primary color"),
    ("picker", "💧  Eyedropper", "I", "Pick a color from the image (right-click = secondary)"),
    ("magic", "✨  Magic Eraser", "Y", "Click a color to make it transparent (removes plain backgrounds)"),
    ("text", "T  Text", "T", "Click to add text, click existing text to edit it"),
    ("crop", "⛶  Crop", "C", "Drag a box, then press Enter or double-click"),
    ("hand", "✋  Hand", "H", "Pan the view (or hold Space / middle mouse)"),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("ILLAHTAINMENT", "CORE E EDITOR")
        self.primary = QColor(self.settings.value("primary", "#1e88e5"))
        self.secondary = QColor(self.settings.value("secondary", "#ffffff"))
        self.brush_size = int(self.settings.value("brush_size", 20))
        self.brush_opacity = 1.0
        self.tolerance = int(self.settings.value("tolerance", 32))
        self.contiguous = True
        self.crop_ratio = None
        self.crop_clamp = True
        self.last_text = {"family": "Arial", "size": 64, "bold": True, "color": "#000000", "text": "Your text"}

        self.doc = Document(1280, 800, QColor("white"))
        self.canvas = Canvas(self)
        self.canvas.doc = self.doc
        self.setCentralWidget(self.canvas)
        self.canvas.changed.connect(self.on_changed)
        self.canvas.colorPicked.connect(lambda c, sec: self.set_secondary(c) if sec else self.set_primary(c))
        self.canvas.status.connect(lambda s: self.statusBar().showMessage(s, 4000))
        self.canvas.viewChanged.connect(self.update_status)
        self.canvas.textRequested.connect(self.text_at)

        self.layers_panel = LayersPanel(self)
        self.color_panel = ColorPanel(self)
        self._dock("Colors and Palette", self.color_panel)
        self._dock("Layers", self.layers_panel)
        self.anim_panel = AnimationPanel(self)
        self.anim_dock = self._dock("Animation", self.anim_panel, Qt.BottomDockWidgetArea)
        self._clip = None  # last cut/copied piece: (QImage, x, y)

        self._build_tools()
        self._build_options()
        self._build_menus()

        self.zoom_label = QLabel()
        self.statusBar().addPermanentWidget(self.zoom_label)
        self.setAcceptDrops(True)
        self.resize(1400, 900)
        self.set_primary(self.primary)
        self.set_secondary(self.secondary)
        self.select_tool("brush")
        self.on_changed()
        self.doc.dirty = False
        self.update_title()
        QTimer.singleShot(0, self.canvas.fit)

    # ================================================================ UI building
    def _dock(self, title, widget, area=Qt.RightDockWidgetArea):
        d = QDockWidget(title, self)
        d.setWidget(widget)
        d.setObjectName(title)
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable |
                      (QDockWidget.DockWidgetClosable if area == Qt.BottomDockWidgetArea else QDockWidget.NoDockWidgetFeatures))
        self.addDockWidget(area, d)
        return d

    def _build_tools(self):
        tb = QToolBar("Tools", self)
        tb.setObjectName("tools")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(Qt.LeftToolBarArea, tb)
        self.tool_actions = {}
        grp = QActionGroup(self)
        for key, label, sc, tip in TOOL_DEFS:
            a = QAction(label, self, checkable=True)
            a.setShortcut(QKeySequence(sc))
            a.setToolTip("%s  (%s)\n%s" % (label.split("  ")[-1], sc, tip))
            a.triggered.connect(lambda _=False, k=key: self.select_tool(k))
            grp.addAction(a)
            tb.addAction(a)
            self.tool_actions[key] = a
        tb.addSeparator()
        for text, tip, fn in [("Remove BG", "Extract the subject / remove the background of the active layer", self.remove_bg_smart),
                              ("Add BG Color", "One-step: put the primary color behind everything", lambda: self.add_solid_background(self.primary)),
                              ("Gradient BG", "New gradient background from primary -> secondary", lambda: self.add_gradient_background("vertical"))]:
            a = QAction(text, self)
            a.setToolTip(tip)
            a.triggered.connect(fn)
            tb.addAction(a)

    def _build_options(self):
        tb = QToolBar("Options", self)
        tb.setObjectName("options")
        tb.setMovable(False)
        self.addToolBar(Qt.TopToolBarArea, tb)
        self.tool_name = QLabel()
        self.tool_name.setStyleSheet("font-weight:bold;padding:0 10px;")
        tb.addWidget(self.tool_name)

        tb.addWidget(QLabel(" Size "))
        self.size_spin = QSpinBox()
        self.size_spin.setRange(1, 1000)
        self.size_spin.setValue(self.brush_size)
        self.size_spin.valueChanged.connect(self._set_size)
        tb.addWidget(self.size_spin)

        tb.addWidget(QLabel("  Opacity "))
        self.op_slider = QSlider(Qt.Horizontal)
        self.op_slider.setRange(1, 100)
        self.op_slider.setValue(100)
        self.op_slider.setFixedWidth(110)
        self.op_slider.valueChanged.connect(lambda v: setattr(self, "brush_opacity", v / 100))
        tb.addWidget(self.op_slider)

        tb.addWidget(QLabel("  Tolerance "))
        self.tol_spin = QSpinBox()
        self.tol_spin.setRange(0, 255)
        self.tol_spin.setValue(self.tolerance)
        self.tol_spin.valueChanged.connect(lambda v: setattr(self, "tolerance", v))
        tb.addWidget(self.tol_spin)
        self.contig = QCheckBox("Contiguous")
        self.contig.setChecked(True)
        self.contig.toggled.connect(lambda v: setattr(self, "contiguous", v))
        tb.addWidget(self.contig)

        tb.addSeparator()
        tb.addWidget(QLabel(" Crop ratio "))
        self.ratio = QComboBox()
        self.ratio.addItems(["Free", "1:1 Square", "4:3", "3:2", "16:9", "9:16", "4:5", "Original"])
        self.ratio.currentTextChanged.connect(self._set_ratio)
        tb.addWidget(self.ratio)
        b = QPushButton("Apply Crop")
        b.clicked.connect(self.canvas.apply_crop)
        tb.addWidget(b)
        b = QPushButton("Crop to Layer")
        b.setToolTip("Crop the canvas to the active layer's visible pixels")
        b.clicked.connect(self.crop_to_layer)
        tb.addWidget(b)

    def _build_menus(self):
        mb = self.menuBar()

        def add(menu, text, fn, sc=None, tip=None):
            a = QAction(text, self)
            if sc:
                a.setShortcut(QKeySequence(sc))
            if tip:
                a.setStatusTip(tip)
            a.triggered.connect(fn)
            menu.addAction(a)
            return a

        m = mb.addMenu("&File")
        add(m, "New…", self.new_image, "Ctrl+N")
        add(m, "Open…", self.open_file, "Ctrl+O")
        add(m, "Open Video as Animation Frames…", self.open_video)
        add(m, "Import Image as Layer…", self.import_layer, "Ctrl+Shift+O")
        m.addSeparator()
        add(m, "Save", self.save, "Ctrl+S")
        add(m, "Save As… (images, animated GIF, movies or project)", self.save_as, "Ctrl+Shift+S")
        add(m, "Export Animation / Video (GIF, MP4, MOV…)…", self.export_animation, "Ctrl+Shift+E")
        add(m, "Export a Copy As…", self.export_image, "Ctrl+Alt+E")
        add(m, "Export Active Layer As…", self.export_layer)
        add(m, "Save Project (.pie, keeps layers, frames and sound)", lambda: self.save_project(True))
        self.sidecar_action = QAction("Also Save Editable Project (.pie) With Every Export", self)
        self.sidecar_action.setCheckable(True)
        self.sidecar_action.setChecked(self.settings.value("sidecar_projects", "true") == "true")
        self.sidecar_action.setStatusTip("When you save a JPG / PNG / GIF / MP4 / MOV…, a .pie project with the same "
                                         "name is saved next to it so you can come back and change things")
        self.sidecar_action.toggled.connect(lambda on: self.settings.setValue("sidecar_projects", "true" if on else "false"))
        m.addAction(self.sidecar_action)
        m.addSeparator()
        self.recent_menu = m.addMenu("Open Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent)
        m.addSeparator()
        quit_action = add(m, "Exit", self.close, "Ctrl+Q")
        quit_action.setMenuRole(QAction.QuitRole)  # on Mac this becomes "Quit CORE E EDITOR" in the app menu

        m = mb.addMenu("&Edit")
        add(m, "Undo", self.undo, "Ctrl+Z")
        add(m, "Redo", self.redo, "Ctrl+Y")
        add(m, "Redo ", self.redo, "Ctrl+Shift+Z")
        m.addSeparator()
        add(m, "Cut", self.cut, "Ctrl+X", "Cut the selected piece out of the active layer")
        add(m, "Copy", self.copy, "Ctrl+C", "Copy the selected piece of the active layer")
        add(m, "Copy Merged (all visible layers)", self.copy_merged, "Ctrl+Shift+C")
        add(m, "Paste (as a new layer)", self.paste, "Ctrl+V")
        m.addSeparator()
        add(m, "Cut to New Layer", self.cut_to_layer, "Ctrl+Shift+J", "Lift the selected piece onto its own layer")
        add(m, "Copy to New Layer (or Duplicate Layer)", self.copy_to_layer, "Ctrl+J")
        add(m, "Delete Selected Pixels", self.delete_selection)
        add(m, "Fill Selection with Primary Color", self.fill_layer_primary)
        m.addSeparator()
        add(m, "Swap Colors", self.swap_colors, "X")
        add(m, "Brush Smaller", lambda: self.size_spin.setValue(max(1, self.brush_size - max(1, self.brush_size // 5))), "[")
        add(m, "Brush Bigger", lambda: self.size_spin.setValue(self.brush_size + max(1, self.brush_size // 5)), "]")

        m = mb.addMenu("&Select")
        add(m, "Select All", self.select_all, "Ctrl+A")
        add(m, "Deselect", self.deselect, "Ctrl+D")
        add(m, "Inverse", self.select_inverse, "Ctrl+Shift+I")
        add(m, "Select Layer Content", self.select_layer_content, None,
            "Select every non-transparent pixel of the active layer")
        add(m, "Feather (soften edges)…", self.feather_selection)
        add(m, "Crop to Selection", self.crop_to_selection)
        m.addSeparator()
        for key, label, _, _ in TOOL_DEFS:
            if key in ("rect_sel", "ellipse_sel", "lasso", "poly", "wand"):
                add(m, label.split("  ")[-1] + " Tool", lambda _=False, k=key: self.select_tool(k))

        m = mb.addMenu("&Image")
        add(m, "Resize Image…", self.resize_image)
        add(m, "Canvas Size…", self.canvas_size)
        add(m, "Crop to Active Layer", self.crop_to_layer)
        add(m, "Crop to Selection", self.crop_to_selection)
        m.addSeparator()
        add(m, "Rotate Image 90° Right", lambda: self.rotate_image(90))
        add(m, "Rotate Image 90° Left", lambda: self.rotate_image(-90))
        add(m, "Flip Image Horizontal", lambda: self.flip_image(True))
        add(m, "Flip Image Vertical", lambda: self.flip_image(False))
        m.addSeparator()
        add(m, "Flatten Image", self.flatten)

        m = mb.addMenu("&Layer")
        add(m, "New Layer", self.new_layer, "Ctrl+Shift+N")
        add(m, "Duplicate Layer", self.duplicate_layer)
        add(m, "Delete Layer", self.delete_layer, "Ctrl+Shift+Delete")
        add(m, "Merge Down", self.merge_down, "Ctrl+E")
        add(m, "Move Layer Up", lambda: self.move_layer(1), "Ctrl+]")
        add(m, "Move Layer Down", lambda: self.move_layer(-1), "Ctrl+[")
        m.addSeparator()
        add(m, "New Text Layer…", lambda: self.text_at(self.doc.width // 4, self.doc.height // 3, -1))
        add(m, "Edit Text…", self.edit_active_text)
        m.addSeparator()
        add(m, "Center Layer", self.center_layer)
        add(m, "Scale Layer…", self.scale_layer)
        add(m, "Rotate Layer…", self.rotate_layer)
        add(m, "Flip Layer Horizontal", lambda: self.flip_layer(True))
        add(m, "Flip Layer Vertical", lambda: self.flip_layer(False))
        add(m, "Fit Layer to Canvas", self.fit_layer)
        m.addSeparator()
        add(m, "Fill Layer with Primary Color", self.fill_layer_primary, "Alt+Backspace")
        a = add(m, "Clear Layer (or Selected Pixels)", self.clear_layer)
        a.setShortcuts([QKeySequence("Delete"), QKeySequence("Backspace")])  # Backspace = Mac "delete" key

        m = mb.addMenu("&Background")
        add(m, "Remove Background (Smart / AI)", self.remove_bg_smart, "Ctrl+Shift+B",
            "Cut out the subject of the active layer")
        add(m, "Remove Plain Background (edge color)", self.remove_bg_edges,
            "Best for photos on white / solid backgrounds - uses Tolerance")
        add(m, "Remove One Color Everywhere (uses Primary)", self.remove_color_everywhere)
        add(m, "Magic Eraser Tool (click a color)", lambda: self.select_tool("magic"))
        m.addSeparator()
        add(m, "One-Step: Add Primary Color Background", lambda: self.add_solid_background(self.primary), "Ctrl+Shift+F")
        add(m, "Add Background Color…", self.add_background_color_dialog)
        sub = m.addMenu("New Gradient Background")
        for k in ("vertical", "horizontal", "diagonal", "radial"):
            add(sub, k.capitalize() + " (primary → secondary)", lambda _=False, kk=k: self.add_gradient_background(kk))
        add(m, "New Texture / Noise Background", self.add_noise_background)
        add(m, "Add Background Image…", self.add_background_image)
        add(m, "Blurred Copy of Photo as Background", self.add_blurred_background)
        add(m, "New Empty Background Layer (paint on it)", self.add_paint_background)
        m.addSeparator()
        add(m, "Make Background Transparent (hide bottom layer)", self.transparent_background)

        m = mb.addMenu("&Colors")
        add(m, "Create / Edit Primary Color…", lambda: self.choose_color(False))
        add(m, "Create / Edit Secondary Color…", lambda: self.choose_color(True))
        add(m, "Save Primary Color to Palette", lambda: self.color_panel.add_color(self.primary))
        add(m, "Extract Colors from Image", lambda: self.extract_colors())
        add(m, "Extract Colors from Active Layer", lambda: self.extract_colors(layer_only=True))
        add(m, "Extract Colors from Image File…", self.extract_colors_file)
        add(m, "Eyedropper Tool", lambda: self.select_tool("picker"))

        m = mb.addMenu("F&ilters")
        add(m, "Brightness / Contrast / Saturation / Hue…", self.adjust_dialog, "Ctrl+M")
        add(m, "Grayscale", lambda: self.apply_filter(imageops.f_grayscale))
        add(m, "Invert", lambda: self.apply_filter(imageops.f_invert), "Ctrl+I")
        add(m, "Blur…", self.blur_dialog)
        add(m, "Sharpen", lambda: self.apply_filter(imageops.f_sharpen))

        m = mb.addMenu("&Animation")
        add(m, "New Frame", self.anim_new_frame, "Ctrl+Alt+F")
        add(m, "Duplicate Frame + Layers", self.anim_duplicate_frame_layers, "Ctrl+Alt+D")
        add(m, "Delete Selected Frame(s)", self.anim_delete_frames)
        add(m, "Play / Pause", self.anim_panel.toggle_play, "Ctrl+Return")
        add(m, "Previous Frame", lambda: self.anim_panel.go(self.doc.current_frame - 1), ",")
        add(m, "Next Frame", lambda: self.anim_panel.go(self.doc.current_frame + 1), ".")
        m.addSeparator()
        add(m, "Tween (in-between frames)…", self.anim_tween)
        add(m, "Reverse Frames", self.anim_reverse)
        add(m, "Make Frames from Layers", self.anim_frames_from_layers)
        add(m, "Set Delay for All Frames…", self.anim_all_delays)
        m.addSeparator()
        add(m, "Add Video to the Strip…", self.anim_panel.add_video, "Ctrl+Shift+V",
            "Add a video to the video strip at the playhead (its sound goes on the audio strip)")
        add(m, "Split Video at Playhead", self.anim_panel.video_split)
        add(m, "Video Transitions…", self.anim_panel.video_transition_dialog)
        add(m, "Dissolve Into Next Video Clip", self.anim_panel.video_dissolve_next)
        m.addSeparator()
        add(m, "Add Audio…", self.anim_panel.add_audio, None, "Add a sound file to the audio strip at the playhead")
        add(m, "Split Audio at Playhead", self.anim_panel.audio_split)
        add(m, "Fade Audio In", lambda: self.anim_panel.audio_fade("in"))
        add(m, "Fade Audio Out", lambda: self.anim_panel.audio_fade("out"))
        add(m, "Audio Clip Volume…", self.anim_panel.audio_volume_dialog)
        m.addSeparator()
        add(m, "Export Animation / Video…", self.export_animation, "Ctrl+Shift+E")
        add(m, "Open Video as Frames…", self.open_video)
        add(m, "Show Animation Panel", lambda: (self.anim_dock.show(), self.anim_dock.raise_()))
        m.addSeparator()
        add(m, "Delete Whole Animation", self.anim_clear)

        m = mb.addMenu("&View")
        add(m, "Zoom In", lambda: self.canvas.set_zoom(self.canvas.scale * 1.25), "Ctrl+=")
        add(m, "Zoom Out", lambda: self.canvas.set_zoom(self.canvas.scale / 1.25), "Ctrl+-")
        add(m, "Fit on Screen", self.canvas.fit, "Ctrl+0")
        add(m, "Actual Pixels (100%)", lambda: self.canvas.set_zoom(1.0), "Ctrl+1")

        m = mb.addMenu("&Help")
        add(m, "Quick Guide", self.show_help, "F1")
        add(m, "About %s" % APP_NAME, self.show_about).setMenuRole(QAction.AboutRole)

    # ================================================================ state helpers
    def on_changed(self):
        if self.doc.animated:
            self.doc.capture_frame()  # moving / hiding / fading a layer edits the current frame
        self.layers_panel.refresh()
        self.canvas.update()
        self.anim_panel.refresh()
        self.update_title()
        self.update_status()

    def on_frame_changed(self):
        self.canvas.update()
        self.layers_panel.refresh()
        self.anim_panel.refresh(immediate=True)
        self.update_status()

    def update_title(self):
        name = os.path.basename(self.doc.path) if self.doc.path else "Untitled"
        self.setWindowTitle("%s%s - %s" % (name, " *" if self.doc.dirty else "", APP_NAME))

    def update_status(self):
        self.zoom_label.setText("%d x %d px   |   Zoom %d%%   |   %d layer(s)" %
                                (self.doc.width, self.doc.height, round(self.canvas.scale * 100), len(self.doc.layers)))

    def select_tool(self, key):
        self.canvas.set_tool(key)
        self.tool_actions[key].setChecked(True)
        label = dict((k, l) for k, l, _, _ in TOOL_DEFS)[key]
        self.tool_name.setText(label.split("  ")[-1])
        tip = dict((k, t) for k, _, _, t in TOOL_DEFS)[key]
        self.statusBar().showMessage(tip, 6000)

    def _set_size(self, v):
        self.brush_size = v
        self.canvas.update()

    def _set_ratio(self, t):
        self.crop_ratio = {"Free": None, "1:1 Square": 1.0, "4:3": 4 / 3, "3:2": 1.5, "16:9": 16 / 9,
                           "9:16": 9 / 16, "4:5": 0.8,
                           "Original": self.doc.width / self.doc.height}[t]
        self.select_tool("crop")

    def set_primary(self, c):
        self.primary = QColor(c)
        self.color_panel.show_colors(self.primary, self.secondary)
        self.settings.setValue("primary", self.primary.name())

    def set_secondary(self, c):
        self.secondary = QColor(c)
        self.color_panel.show_colors(self.primary, self.secondary)
        self.settings.setValue("secondary", self.secondary.name())

    def swap_colors(self):
        self.primary, self.secondary = self.secondary, self.primary
        self.set_primary(self.primary)

    def choose_color(self, secondary=False):
        dlg = QColorDialog(self.secondary if secondary else self.primary, self)
        dlg.setWindowTitle("Create a color")
        dlg.setOption(QColorDialog.ShowAlphaChannel, False)
        for i, c in enumerate(self.color_panel.colors[:16]):
            QColorDialog.setCustomColor(i, c)
        if dlg.exec():
            c = dlg.currentColor()
            self.set_secondary(c) if secondary else self.set_primary(c)

    def copy_text(self, t):
        QApplication.clipboard().setText(t)
        self.statusBar().showMessage("Copied " + t, 2000)

    def _active(self, allow_locked=False):
        l = self.doc.active_layer
        if l is None:
            return None
        if l.locked and not allow_locked:
            QMessageBox.information(self, "Locked", "The layer '%s' is locked. Untick Lock in the Layers panel." % l.name)
            return None
        return l

    def commit(self, msg=None):
        self.canvas.refresh()
        if msg:
            self.statusBar().showMessage(msg, 4000)

    def busy(self, fn, *a):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            return fn(*a)
        finally:
            QApplication.restoreOverrideCursor()

    # ================================================================ edit
    def undo(self):
        if self.doc.undo():
            self.canvas._cache = (None, None)
            self.on_changed()
        else:
            self.statusBar().showMessage("Nothing to undo", 2000)

    def redo(self):
        if self.doc.redo():
            self.on_changed()

    # ================================================================ layers
    def new_layer(self):
        self.doc.push_undo()
        self.doc.add_blank_layer()
        self.commit()

    def delete_layer(self):
        self.doc.push_undo()
        self.doc.delete_layer(self.doc.active)
        self.commit("Layer deleted (Ctrl+Z to undo)")

    def duplicate_layer(self):
        self.doc.push_undo()
        self.doc.duplicate_layer(self.doc.active)
        self.commit()

    def move_layer_to(self, index, target):
        self.doc.push_undo()
        if self.doc.move_layer_to(index, target):
            self.commit("Layer moved %s" % ("to the top" if target == len(self.doc.layers) - 1 else
                                            "to the bottom" if target == 0 else "to position %d" % (target + 1)))
        else:
            self.doc.undo_stack.pop()
            self.layers_panel.refresh()

    def move_layer(self, delta):
        self.doc.push_undo()
        self.doc.move_layer(self.doc.active, delta)
        self.commit()

    def merge_down(self):
        if self.doc.active == 0:
            self.statusBar().showMessage("Nothing below this layer to merge into.", 3000)
            return
        self.doc.push_undo()
        self.doc.merge_down(self.doc.active)
        self.commit()

    def flatten(self):
        self.doc.push_undo()
        self.doc.flatten()
        self.commit("Flattened")

    def center_layer(self):
        l = self._active()
        if l:
            self.doc.push_undo()
            l.x = (self.doc.width - l.image.width()) // 2
            l.y = (self.doc.height - l.image.height()) // 2
            self.commit()

    def fit_layer(self):
        l = self._active()
        if l:
            self.doc.push_undo()
            img = l.image.scaled(self.doc.width, self.doc.height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            l.image, l.text = img.convertToFormat(FMT), None
            l.x, l.y = (self.doc.width - img.width()) // 2, (self.doc.height - img.height()) // 2
            self.commit()

    def scale_layer(self):
        l = self._active()
        if not l:
            return
        pct, ok = QInputDialog.getDouble(self, "Scale Layer", "Scale (%):", 100, 1, 2000, 1)
        if ok and pct != 100:
            self.doc.push_undo()
            ow, oh = l.image.width(), l.image.height()
            w, h = max(1, round(ow * pct / 100)), max(1, round(oh * pct / 100))
            if l.text:
                l.text["size"] = max(4, round(l.text["size"] * pct / 100))
                l.image = render_text(l.text)
            else:
                l.image = l.image.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self.doc.shift_layer_everywhere(l, (ow - l.image.width()) / 2, (oh - l.image.height()) / 2)
            self.commit()

    def rotate_layer(self):
        l = self._active()
        if not l:
            return
        deg, ok = QInputDialog.getDouble(self, "Rotate Layer", "Angle (degrees, clockwise):", 15, -360, 360, 1)
        if ok and deg:
            self.doc.push_undo()
            ow, oh = l.image.width(), l.image.height()
            l.image = l.image.transformed(QTransform().rotate(deg), Qt.SmoothTransformation).convertToFormat(FMT)
            l.text = None
            self.doc.shift_layer_everywhere(l, (ow - l.image.width()) / 2, (oh - l.image.height()) / 2)
            self.commit()

    def flip_layer(self, horizontal):
        l = self._active()
        if l:
            self.doc.push_undo()
            l.image = l.image.mirrored(horizontal, not horizontal)
            l.text = None
            self.commit()

    def fill_layer_primary(self):
        l = self._active()
        if not l:
            return
        self.doc.push_undo()
        m = self.canvas.sel_mask()
        if m is not None:
            l.image = imageops.blend_color(imageops.qimage_to_rgba(l.image), sel.layer_window(m, l), self.primary)
        else:
            l.image.fill(self.primary)
        l.text = None
        self.commit()

    def clear_layer(self):
        if self.canvas.sel_mask() is not None:
            self.delete_selection()
            return
        l = self._active()
        if l:
            self.doc.push_undo()
            l.image.fill(Qt.transparent)
            l.text = None
            self.commit("Layer cleared")

    # ================================================================ selection, cut / copy / paste
    def _need_selection(self, what):
        m = self.canvas.sel_mask()
        if m is None:
            self.statusBar().showMessage("Select something first (Rectangle M, Ellipse, Lasso L, Polygon Lasso, "
                                         "Magic Wand W) - then %s." % what, 6000)
        return m

    def _piece(self, layer, mask):
        """The selected part of a layer: (QImage trimmed to the selection, canvas x, canvas y) or None."""
        amount = sel.layer_window(mask, layer)
        arr = imageops.qimage_to_rgba(layer.image)
        arr[:, :, 3] = (arr[:, :, 3] * amount).round().astype("uint8")
        ys, xs = (arr[:, :, 3] > 0).nonzero()
        if len(xs) == 0:
            return None
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        return imageops.rgba_to_qimage(arr[y0:y1, x0:x1]), layer.x + int(x0), layer.y + int(y0)

    def _to_clipboard(self, piece):
        self._clip = piece
        md = QMimeData()
        md.setImageData(piece[0])
        md.setData(CLIP_MIME, QByteArray(b"%d,%d" % (piece[1], piece[2])))
        QApplication.clipboard().setMimeData(md)

    def copy(self):
        m = self._need_selection("copy")
        l = self.doc.active_layer
        if m is None or l is None:
            return None
        piece = self._piece(l, m)
        if piece is None:
            self.statusBar().showMessage("The selected area of '%s' is empty (transparent)." % l.name, 5000)
            return None
        self._to_clipboard(piece)
        self.statusBar().showMessage("Copied %d x %d px - Ctrl+V pastes it as a new layer" %
                                     (piece[0].width(), piece[0].height()), 5000)
        return piece

    def cut(self):
        m = self._need_selection("cut")
        l = self._active()
        if m is None or l is None:
            return None
        piece = self._piece(l, m)
        if piece is None:
            self.statusBar().showMessage("The selected area of '%s' is empty (transparent)." % l.name, 5000)
            return None
        self._to_clipboard(piece)
        self.doc.push_undo()
        l.image = imageops.erase_mask(l.image, sel.layer_window(m, l))
        l.text = None
        self.commit("Cut %d x %d px - Ctrl+V pastes it back as a new layer" % (piece[0].width(), piece[0].height()))
        return piece

    def delete_selection(self):
        m = self._need_selection("delete")
        l = self._active()
        if m is None or l is None:
            return
        self.doc.push_undo()
        l.image = imageops.erase_mask(l.image, sel.layer_window(m, l))
        l.text = None
        self.commit("Deleted the selected pixels")

    def _add_piece_layer(self, piece, name):
        img, x, y = piece
        self.doc.add_layer(Layer(name, img, x, y), self.doc.active + 1)

    def paste(self):
        md = QApplication.clipboard().mimeData()
        if md is not None and md.hasFormat(CLIP_MIME) and self._clip is not None:
            self.doc.push_undo()
            self._add_piece_layer(self._clip, "Pasted piece")
            self.commit("Pasted in its original spot - use the Move tool (V) to place it")
            return
        img = QApplication.clipboard().image()
        if img.isNull():
            if self._clip is not None:
                self.doc.push_undo()
                self._add_piece_layer(self._clip, "Pasted piece")
                self.commit()
                return
            self.statusBar().showMessage("Nothing to paste - copy or cut something first", 3000)
            return
        self.add_image_layer(img.convertToFormat(FMT), "Pasted")

    def paste_layer(self):
        self.paste()

    def cut_to_layer(self, quiet=False):
        m = self._need_selection("use Cut to New Layer")
        l = self._active()
        if m is None or l is None:
            return False
        piece = self._piece(l, m)
        if piece is None:
            self.statusBar().showMessage("The selected area of '%s' is empty (transparent)." % l.name, 5000)
            return False
        self.doc.push_undo()
        l.image = imageops.erase_mask(l.image, sel.layer_window(m, l))
        l.text = None
        self._add_piece_layer(piece, "Cut piece")
        if not quiet:
            self.commit("Cut onto its own layer - move it with the Move tool (V)")
        return True

    def copy_to_layer(self, quiet=False):
        m = self.canvas.sel_mask()
        if m is None:
            self.duplicate_layer()
            return True
        l = self.doc.active_layer
        if l is None:
            return False
        piece = self._piece(l, m)
        if piece is None:
            self.statusBar().showMessage("The selected area of '%s' is empty (transparent)." % l.name, 5000)
            return False
        self.doc.push_undo()
        self._add_piece_layer(piece, "Copied piece")
        if not quiet:
            self.commit("Copied onto its own layer - move it with the Move tool (V)")
        return True

    def float_selection(self, copy=False):
        """Move tool dragged inside a selection: lift the piece onto a new layer so it can be moved."""
        ok = self.copy_to_layer(quiet=True) if copy else self.cut_to_layer(quiet=True)
        if ok:
            self.canvas.refresh()
        return ok

    def select_all(self):
        self.canvas.set_selection(sel.invert(None, self.doc.width, self.doc.height))

    def deselect(self):
        self.canvas.set_selection(None)

    def select_inverse(self):
        self.canvas.set_selection(sel.invert(self.canvas.sel_mask(), self.doc.width, self.doc.height))

    def select_layer_content(self):
        l = self.doc.active_layer
        if l:
            self.canvas.set_selection(sel.content_mask(self.doc.width, self.doc.height, l))

    def feather_selection(self):
        m = self._need_selection("feather it")
        if m is None:
            return
        r, ok = QInputDialog.getInt(self, "Feather", "Soften the selection edge by (pixels):", 5, 1, 250)
        if ok:
            self.canvas.set_selection(self.busy(sel.feather, m, r))

    def crop_to_selection(self):
        m = self._need_selection("crop to it")
        if m is None:
            return
        r = sel.bounds(m)
        self.doc.push_undo()
        self.doc.crop(r)
        self.canvas.set_selection(sel.crop(m, r))
        self.canvas._cache = (None, None)
        self.canvas.fit()
        self.commit("Cropped to the selection (%d x %d)" % (r.width(), r.height()))

    # ================================================================ text
    def text_at(self, x, y, idx):
        if idx >= 0:
            self.doc.active = idx
            self.edit_active_text()
            return
        props = dict(self.last_text)
        props["color"] = self.primary.name()
        dlg = TextDialog(self, props)
        if dlg.exec() and dlg.result_props()["text"].strip():
            props = dlg.result_props()
            self.last_text = dict(props)
            self.doc.push_undo()
            img = render_text(props)
            pad = max(2, props["size"] // 5)
            l = Layer(props["text"].split("\n")[0][:24] or "Text", img, x - pad, y - pad - props["size"] // 2)
            l.text = props
            self.doc.add_layer(l, len(self.doc.layers))
            self.commit("Text added - use the Move tool to position it, click it with the Text tool to edit")

    def edit_active_text(self):
        l = self.doc.active_layer
        if not l or not l.text:
            self.statusBar().showMessage("The active layer is not a text layer.", 3000)
            return
        dlg = TextDialog(self, l.text)
        if dlg.exec():
            props = dlg.result_props()
            self.doc.push_undo()
            l.text = props
            l.image = render_text(props)
            l.name = props["text"].split("\n")[0][:24] or "Text"
            self.last_text = dict(props)
            self.commit()

    # ================================================================ backgrounds
    def _is_plain_background(self, l):
        """True if a layer is a single solid color covering the whole canvas (e.g. the default white one)."""
        if l.text or l.x > 0 or l.y > 0 or l.x + l.image.width() < self.doc.width or l.y + l.image.height() < self.doc.height:
            return False
        arr = imageops.qimage_to_rgba(l.image)
        return arr[0, 0, 3] == 255 and bool((arr == arr[0, 0]).all())

    def _insert_bottom(self, name, img):
        """Put a new background behind everything. A plain solid background that's already there is replaced."""
        self.doc.push_undo()
        l = Layer(name, img)
        bottom = self.doc.layers[0]
        if len(self.doc.layers) > 1 and self._is_plain_background(bottom):
            self.doc.layers[0] = l
            self.doc.active = 0
            self.doc.touch()
            self.commit(name + " replaced the old plain background")
        else:
            self.doc.add_layer(l, 0)
            self.commit(name + " added at the bottom")
        return l

    def add_solid_background(self, color):
        self._insert_bottom("Background %s" % QColor(color).name().upper(),
                            blank_image(self.doc.width, self.doc.height, color))

    def add_background_color_dialog(self):
        c = QColorDialog.getColor(self.primary, self, "Background color")
        if c.isValid():
            self.add_solid_background(c)

    def add_gradient_background(self, kind):
        self._insert_bottom("Gradient", imageops.gradient_image(self.doc.width, self.doc.height,
                                                                self.primary, self.secondary, kind))

    def add_noise_background(self):
        amt, ok = QInputDialog.getInt(self, "Texture", "Grain amount (uses primary color):", 30, 1, 120)
        if ok:
            self._insert_bottom("Texture", self.busy(imageops.noise_texture, self.doc.width, self.doc.height, self.primary, amt))

    def add_background_image(self):
        f, _ = QFileDialog.getOpenFileName(self, "Background image", "", IMAGE_FILTER)
        if f:
            img = self._read(f)
            if img is not None:
                self._insert_bottom("BG " + os.path.basename(f), imageops.cover_image(img, self.doc.width, self.doc.height))

    def add_blurred_background(self):
        l = self.doc.active_layer
        src = l.image if l else self.doc.composite()
        r, ok = QInputDialog.getInt(self, "Blurred background", "Blur radius:", 25, 1, 200)
        if ok:
            self._insert_bottom("Blurred BG", self.busy(imageops.blurred_cover, src, self.doc.width, self.doc.height, r))

    def add_paint_background(self):
        self.doc.push_undo()
        self.doc.add_layer(Layer("Paint BG", blank_image(self.doc.width, self.doc.height)), 0)
        self.commit()
        self.select_tool("brush")

    def transparent_background(self):
        bottom = self.doc.layers[0]
        if len(self.doc.layers) == 1:
            QMessageBox.information(self, "Transparent background",
                                    "This image has a single layer. Use Background > Remove Background to cut out the subject, "
                                    "then export as PNG to keep transparency.")
            return
        self.doc.push_undo()
        bottom.visible = False
        self.commit("Bottom layer hidden - export as PNG to keep the transparency")

    def remove_bg_smart(self):
        l = self._active()
        if not l:
            return
        use_ai = imageops.ai_available()
        self.doc.push_undo()
        try:
            if use_ai:
                self.statusBar().showMessage("Removing background with AI (first time downloads a model)…")
                l.image = self.busy(imageops.remove_background_ai, l.image)
            else:
                l.image = self.busy(imageops.remove_background_grabcut, l.image)
        except Exception as e:
            self.doc.undo()
            QMessageBox.warning(self, "Remove background", "Could not remove background:\n%s" % e)
            return
        l.text = None
        self.commit("Background removed (%s). Ctrl+Z to undo. Touch up with Eraser / Magic Eraser." %
                    ("AI" if use_ai else "smart cut-out"))

    def remove_bg_edges(self):
        l = self._active()
        if l:
            self.doc.push_undo()
            l.image = self.busy(imageops.remove_background_edges, l.image, max(self.tolerance, 10))
            l.text = None
            self.commit("Plain background removed. Adjust Tolerance and retry if needed.")

    def remove_color_everywhere(self):
        l = self._active()
        if not l:
            return
        self.doc.push_undo()
        arr = imageops.qimage_to_rgba(l.image)
        import numpy as np
        c = self.primary
        diff = np.abs(arr[:, :, :3].astype(np.int16) - np.array([c.red(), c.green(), c.blue()])).max(axis=2)
        soft = imageops.feather(diff <= self.tolerance)
        arr[:, :, 3] = (arr[:, :, 3] * (1 - soft)).astype(np.uint8)
        l.image = imageops.rgba_to_qimage(arr)
        l.text = None
        self.commit("Removed %s from the layer" % c.name().upper())

    # ================================================================ colors
    def extract_colors(self, layer_only=False, img=None):
        if img is None:
            l = self.doc.active_layer
            img = l.image if layer_only and l else self.doc.composite()
        n, ok = QInputDialog.getInt(self, "Extract colors", "How many colors?", 8, 1, 32)
        if not ok:
            return
        cols = self.busy(imageops.extract_palette, img, n)
        added = sum(self.color_panel.add_color(c, rebuild=False) for c in cols)
        self.color_panel.rebuild()
        if cols:
            self.set_primary(cols[0])
        self.statusBar().showMessage("Extracted %d colors (%d new) - click a swatch to reuse it" % (len(cols), added), 5000)

    def extract_colors_file(self):
        f, _ = QFileDialog.getOpenFileName(self, "Extract colors from", "", IMAGE_FILTER)
        if f:
            img = self._read(f)
            if img is not None:
                self.extract_colors(img=img)

    # ================================================================ filters
    def _limit_to_selection(self, layer, original, edited):
        m = self.canvas.sel_mask()
        return imageops.merge_masked(original, edited, sel.layer_window(m, layer)) if m is not None else edited

    def apply_filter(self, fn, *args):
        l = self._active()
        if l:
            self.doc.push_undo()
            l.image = self._limit_to_selection(l, l.image, self.busy(fn, l.image, *args))
            l.text = None
            self.commit()

    def blur_dialog(self):
        r, ok = QInputDialog.getDouble(self, "Blur", "Radius:", 4, 0.5, 200, 1)
        if ok:
            self.apply_filter(imageops.f_blur, r)

    def adjust_dialog(self):
        if not self._active():
            return
        d = AdjustDialog(self)
        if d.exec():
            b, c, s, h = d.values()
            self.doc.push_undo()
            l = self.doc.active_layer
            img = self.busy(imageops.f_adjust, l.image, b, c, s)
            if h:
                img = imageops.f_hue_shift(img, h)
            l.image, l.text = self._limit_to_selection(l, l.image, img), None
            self.commit()

    # ================================================================ image
    def crop_to_layer(self):
        l = self.doc.active_layer
        if not l:
            return
        arr = imageops.qimage_to_rgba(l.image)
        import numpy as np
        ys, xs = np.nonzero(arr[:, :, 3] > 0)
        if len(xs) == 0:
            self.statusBar().showMessage("Active layer is empty", 3000)
            return
        r = QRect(l.x + int(xs.min()), l.y + int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))
        self.doc.push_undo()
        self.doc.crop(r)
        self.canvas.fit()
        self.commit("Cropped to layer")

    def resize_image(self):
        w, ok = QInputDialog.getInt(self, "Resize Image", "New width (height keeps proportion):", self.doc.width, 1, 20000)
        if not ok or w == self.doc.width:
            return
        s = w / self.doc.width
        self.doc.push_undo()
        self.doc.map_positions(lambda l, x, y: (x * s, y * s))
        for l in self.doc.layers:
            nw, nh = max(1, round(l.image.width() * s)), max(1, round(l.image.height() * s))
            l.image = l.image.scaled(nw, nh, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            if l.text:
                l.text["size"] = max(4, round(l.text["size"] * s))
        self.doc.width, self.doc.height = w, max(1, round(self.doc.height * s))
        self.canvas.fit()
        self.commit()

    def canvas_size(self):
        w, ok = QInputDialog.getInt(self, "Canvas Size", "Width:", self.doc.width, 1, 20000)
        if not ok:
            return
        h, ok = QInputDialog.getInt(self, "Canvas Size", "Height:", self.doc.height, 1, 20000)
        if not ok:
            return
        self.doc.push_undo()
        dx, dy = (w - self.doc.width) // 2, (h - self.doc.height) // 2
        self.doc.map_positions(lambda l, x, y: (x + dx, y + dy))
        self.doc.width, self.doc.height = w, h
        self.canvas.fit()
        self.commit()

    def rotate_image(self, deg):
        self.doc.push_undo()
        W, H = self.doc.width, self.doc.height
        if deg == 90:
            self.doc.map_positions(lambda l, x, y: (H - (y + l.image.height()), x))
        else:
            self.doc.map_positions(lambda l, x, y: (y, W - (x + l.image.width())))
        for l in self.doc.layers:
            l.image = l.image.transformed(QTransform().rotate(deg)).convertToFormat(FMT)
            l.text = None
        self.doc.width, self.doc.height = H, W
        self.canvas.fit()
        self.commit()

    def flip_image(self, horizontal):
        self.doc.push_undo()
        W, H = self.doc.width, self.doc.height
        if horizontal:
            self.doc.map_positions(lambda l, x, y: (W - (x + l.image.width()), y))
        else:
            self.doc.map_positions(lambda l, x, y: (x, H - (y + l.image.height())))
        for l in self.doc.layers:
            l.image = l.image.mirrored(horizontal, not horizontal)
            l.text = None
        self.commit()

    # ================================================================ files
    def _read(self, path):
        r = QImageReader(path)
        r.setAutoTransform(True)
        img = r.read()
        if img.isNull():
            try:  # Pillow fallback (e.g. WEBP/TIFF variants Qt can't read)
                from PIL import Image
                img = imageops.pil_to_qimage(Image.open(path))
            except Exception:
                QMessageBox.warning(self, "Open", "Could not read image:\n%s\n%s" % (path, r.errorString()))
                return None
        return img.convertToFormat(FMT)

    def maybe_save(self):
        if not self.doc.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save changes to this image first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def set_document(self, doc):
        self.anim_panel.stop()
        self._prepare_video(doc)
        self.doc = doc
        self.canvas.set_document(doc)
        self.doc.dirty = False
        self.on_changed()
        self.anim_panel.refresh(immediate=True)
        if doc.animated:
            self.anim_dock.show()

    def _prepare_video(self, doc):
        """Make the preview copies of a project's videos (once per video)."""
        for sid, src in list(doc.used_video_sources().items()):
            if video.has_proxy(sid):
                continue
            prog = QProgressDialog("Preparing %s…" % src.get("name", "video"), None, 0, 100, self)
            prog.setWindowModality(Qt.WindowModal)
            prog.setMinimumDuration(300)

            def progress(done, total):
                prog.setValue(int(100 * done / max(1, total)))
                QApplication.processEvents()
                return True
            try:
                video.build_proxy(doc, sid, progress)
            except Exception as e:
                QMessageBox.warning(self, "Video", "Couldn't read the video %s:\n%s" % (src.get("name", ""), e))
            prog.close()

    def match_canvas_to(self, w, h):
        """Resize a single-layer picture to w x h, keeping its background color (used when adding a video)."""
        doc = self.doc
        bg = doc.layers[0].image.pixelColor(0, 0) if doc.layers else QColor("white")
        img = blank_image(w, h)
        img.fill(bg)
        if doc.layers:
            doc.layers[0].image = img
            doc.layers[0].x = doc.layers[0].y = 0
        doc.width, doc.height = w, h
        doc.touch()
        self.canvas.fit()

    def new_image(self):
        if not self.maybe_save():
            return
        d = NewImageDialog(self, self.primary)
        if d.exec():
            w, h, bg = d.values()
            self.set_document(Document(w, h, bg))

    def open_file(self, path=None):
        if not self.maybe_save():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open", self.settings.value("last_dir", ""), OPEN_FILTER)
        if not path:
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        if not path.lower().endswith(PROJECT_EXT):
            side = self._sidecar_for(path)
            if side:
                r = QMessageBox.question(
                    self, "Editable project found",
                    "There's an editable project saved with this file:\n%s\n\nOpen the project instead (layers, "
                    "frames and sound you can still change)?" % os.path.basename(side),
                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
                if r == QMessageBox.Cancel:
                    return
                if r == QMessageBox.Yes:
                    path = side
        self._add_recent(path)
        if path.lower().endswith(PROJECT_EXT):
            try:
                doc = self.load_project(path)
            except Exception as e:
                QMessageBox.warning(self, "Open project", str(e))
                return
            self.set_document(doc)
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in animation.VIDEO_EXTS or ext in (".wmv", ".mpg", ".mpeg", ".3gp", ".flv"):
            self.open_video(path, checked=True)
            return
        if ext in (".gif", ".webp", ".png", ".apng"):
            anim = self.busy(animation.read_animated_image, path)
            if anim:
                frames, loop = anim
                doc = self._doc_from_frames(frames, os.path.splitext(os.path.basename(path))[0])
                doc.loop = loop
                doc.path = path if ext in (".gif", ".webp") else None
                self.set_document(doc)
                self.statusBar().showMessage("Opened animation: %d frames - see the Animation panel" % len(frames), 6000)
                return
        img = self._read(path)
        if img is None:
            return
        doc = Document(img.width(), img.height(), None)
        doc.layers = [Layer(os.path.basename(path), img)]
        doc.path = path  # Ctrl+S saves back to this file
        self.set_document(doc)
        self.statusBar().showMessage("Opened %s (%d x %d)" % (os.path.basename(path), img.width(), img.height()), 5000)

    def _doc_from_frames(self, frames, name):
        """[(QImage, delay)] -> document with one layer + one animation frame per picture."""
        w = max(f[0].width() for f in frames)
        h = max(f[0].height() for f in frames)
        doc = Document(w, h, None)
        doc.layers = [Layer("%s %d" % (name[:20], i + 1), img) for i, (img, _) in enumerate(frames)]
        doc.frames_from_layers(keep_bottom=False)
        for f, (_, d) in zip(doc.frames, frames):
            f["delay"] = round(d, 3)
        doc.apply_frame(0)
        doc.active = 0
        doc._counter = len(frames) + 1
        doc.dirty = False
        return doc

    def open_video(self, path=None, checked=False):
        if not checked and not self.maybe_save():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open video as frames", self.settings.value("last_dir", ""),
                                                  animation.VIDEO_OPEN_FILTER)
            if not path:
                return
        try:
            info = self.busy(animation.probe_video, path)
        except Exception as e:
            QMessageBox.warning(self, "Open video", str(e))
            return
        d = OpenVideoDialog(self, info)
        if not d.exec():
            return
        v = d.values()
        prog = QProgressDialog("Reading video frames…", "Stop", 0, v["max_frames"], self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(300)

        def progress(done, total):
            prog.setValue(done)
            QApplication.processEvents()
            return not prog.wasCanceled()
        try:
            frames = animation.read_video_frames(path, progress=progress, **v)
        except Exception as e:
            prog.close()
            QMessageBox.warning(self, "Open video", str(e))
            return
        prog.close()
        doc = self._doc_from_frames(frames, os.path.splitext(os.path.basename(path))[0])
        snd = self.busy(audio.extract_from_video, path, v.get("start", 0.0), doc.total_duration())
        if snd:
            try:
                sid = doc.add_audio_source(os.path.splitext(os.path.basename(path))[0] + " (sound).m4a", ".m4a", snd)
                doc.add_audio_clip(sid, min(audio.duration_of(doc, sid), doc.total_duration()))
            except Exception:
                doc.audio_sources.clear()
                doc.audio_clips.clear()
        doc.dirty = False
        self.set_document(doc)
        self._add_recent(path)
        self.settings.setValue("last_dir", os.path.dirname(path))
        self.statusBar().showMessage("Opened %d video frames%s - edit them, then Export Animation / Video" % (
            len(frames), " and its sound" if doc.audio_clips else ""), 8000)

    def add_image_layer(self, img, name):
        self.doc.push_undo()
        if img.width() > self.doc.width or img.height() > self.doc.height:
            img = img.scaled(self.doc.width, self.doc.height, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        l = Layer(name, img, (self.doc.width - img.width()) // 2, (self.doc.height - img.height()) // 2)
        self.doc.add_layer(l, len(self.doc.layers))
        self.commit("Added '%s' - use the Move tool (V) to position it" % name)

    def import_layer(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Import as layer", self.settings.value("last_dir", ""), IMAGE_FILTER)
        for f in files:
            img = self._read(f)
            if img is not None:
                self.add_image_layer(img, os.path.basename(f))

    def paste_layer(self):
        img = QApplication.clipboard().image()
        if img.isNull():
            self.statusBar().showMessage("No image on the clipboard", 3000)
            return
        self.add_image_layer(img.convertToFormat(FMT), "Pasted")

    def copy_merged(self):
        QApplication.clipboard().setImage(self.doc.composite())
        self.statusBar().showMessage("Copied to clipboard", 2000)

    # ---------------------------------------------------------------- saving
    def _ask_path(self, title, default_name, include_project=True, include_movies=False):
        """Save dialog listing every format. Returns a path with a valid extension, or None.
        With include_movies, returns (path, movie_key) where movie_key is None for normal images."""
        filters = [f for f, _ in SAVE_FILTERS] + ([PROJECT_FILTER] if include_project else [])
        if include_movies:
            filters += [f for f, _, _ in MOVIE_FILTERS]
        base, ext = os.path.splitext(default_name)
        ext = ext.lower()
        chosen = next((f for f, e in SAVE_FILTERS if e == ext or (e == ".jpg" and ext == ".jpeg")
                       or (e == ".tif" and ext == ".tiff")), None)
        if ext == PROJECT_EXT and include_project:
            chosen = PROJECT_FILTER
        f, chosen_filter = QFileDialog.getSaveFileName(self, title, os.path.join(self.settings.value("last_dir", ""), default_name),
                                                       ";;".join(filters), chosen or filters[0])
        if not f:
            return (None, None) if include_movies else None
        movie = {mf: (e, k) for mf, e, k in MOVIE_FILTERS}
        e = os.path.splitext(f)[1].lower()
        movie_key = None
        if include_movies and chosen_filter in movie and (e == movie[chosen_filter][0] or not e):
            movie_key = movie[chosen_filter][1]
            if not e:
                f += movie[chosen_filter][0]
        elif include_movies and e in animation.VIDEO_EXTS:
            movie_key = animation.key_for_extension(e)
        elif e not in imageops.SAVE_EXTS and e != PROJECT_EXT:
            f += PROJECT_EXT if chosen_filter == PROJECT_FILTER else dict(SAVE_FILTERS).get(chosen_filter, ".png")
        self.settings.setValue("last_dir", os.path.dirname(f))
        return (f, movie_key) if include_movies else f

    def _quality_for(self, path, ask):
        q = int(self.settings.value("jpeg_quality", 92))
        if ask and os.path.splitext(path)[1].lower() in imageops.LOSSY_EXTS:
            v, ok = QInputDialog.getInt(self, "Quality", "Image quality (1-100, higher = better / bigger file):", q, 1, 100)
            if not ok:
                return None
            q = v
            self.settings.setValue("jpeg_quality", q)
        return q

    def _warn_flatten(self, path):
        """One-time heads-up that normal image files don't keep layers."""
        if len(self.doc.layers) < 2 and not any(l.text for l in self.doc.layers):
            return
        if self.settings.value("hide_flatten_warning", "false") == "true":
            return
        from PySide6.QtWidgets import QCheckBox as _CB
        box = QMessageBox(QMessageBox.Information, "Saving as %s" % os.path.splitext(path)[1].upper().lstrip("."),
                          "Image files like PNG, JPG and GIF save one flat picture.\n\n"
                          "Your layers stay open here. To keep them editable after you close the app, "
                          "also use File > Save Project (.pie). (With 'Also Save Editable Project With Every Export' on in the "
                          "File menu, a .pie is saved next to every export automatically.)", QMessageBox.Ok, self)
        cb = _CB("Don't show this again")
        box.setCheckBox(cb)
        box.exec()
        if cb.isChecked():
            self.settings.setValue("hide_flatten_warning", "true")

    def _write_image(self, img, path, quality):
        ext = os.path.splitext(path)[1].lower()
        try:
            self.busy(imageops.save_image, img, path, quality)
        except Exception as e:
            QMessageBox.warning(self, "Save", "Could not save %s\n\n%s" % (path, e))
            return False
        notes = {".jpg": " (transparent areas saved as white)", ".jpeg": " (transparent areas saved as white)",
                 ".bmp": " (transparent areas saved as white)", ".pdf": " (transparent areas saved as white)",
                 ".gif": " (GIF uses up to 256 colors)", ".ico": " (icon sizes up to 256px)"}
        self.statusBar().showMessage("Saved %s%s" % (path, notes.get(ext, "")), 6000)
        return True

    def save(self):
        """Ctrl+S: save to the current file in its own format; ask for a name if there isn't one."""
        path = self.doc.path
        if not path:
            return self.save_as()
        if path.lower().endswith(PROJECT_EXT):
            return self.save_project()
        ext = os.path.splitext(path)[1].lower()
        if ext not in imageops.SAVE_EXTS:
            return self.save_as()
        if self.doc.animated and ext in (".gif", ".webp"):
            if self._export_animation_to(path, dict(key=ext.lstrip("."), loop=self.doc.loop,
                                                    quality=self._quality_for(path, ask=False))):
                self.doc.dirty = False
                self.update_title()
                return True
            return False
        self._warn_flatten(path)
        if self._write_image(self.doc.composite(), path, self._quality_for(path, ask=False)):
            self._sidecar_note(path)
            self.doc.dirty = False
            self.update_title()
            return True
        return False

    def save_as(self):
        default_ext = ".gif" if self.doc.animated else ".png"
        cur = os.path.basename(self.doc.path) if self.doc.path else "untitled" + default_ext
        path, movie_key = self._ask_path("Save As", cur, include_movies=True)
        if not path:
            return False
        if movie_key:  # a movie is an export: the open picture keeps its own file name
            self.export_animation(preset_key=movie_key, path=path)
            return False
        if path.lower().endswith(PROJECT_EXT):
            self.doc.path = path
            return self.save_project()
        ext = os.path.splitext(path)[1].lower()
        if self.doc.animated and ext in (".gif", ".webp"):
            choice = QMessageBox.question(
                self, "Save animation?",
                "This picture has %d animation frames.\n\nSave the whole animation as an animated %s?\n"
                "(No = save just the frame you're looking at)" % (len(self.doc.frames), ext.upper().lstrip(".")),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.Yes)
            if choice == QMessageBox.Cancel:
                return False
            if choice == QMessageBox.Yes:
                q = self._quality_for(path, ask=ext == ".webp")
                if q is None:
                    return False
                if self._export_animation_to(path, dict(key=ext.lstrip("."), loop=self.doc.loop, quality=q)):
                    self.doc.path = path
                    self.doc.dirty = False
                    self.update_title()
                    return True
                return False
        q = self._quality_for(path, ask=True)
        if q is None:
            return False
        self._warn_flatten(path)
        if self._write_image(self.doc.composite(), path, q):
            self._sidecar_note(path)
            self.doc.path = path
            self.doc.dirty = False
            self.update_title()
            return True
        return False

    def export_image(self):
        """Save a copy; the open document keeps its current file name."""
        base = os.path.splitext(os.path.basename(self.doc.path))[0] if self.doc.path else "image"
        path = self._ask_path("Export a copy", base + ".png", include_project=False)
        if path:
            q = self._quality_for(path, ask=True)
            if q is not None:
                if self._write_image(self.doc.composite(), path, q):
                    self._sidecar_note(path)

    def _sidecar_note(self, path):
        side = self._save_sidecar(path)
        if side:
            self.statusBar().showMessage("Saved %s  ·  editable project saved next to it: %s" % (
                os.path.basename(path), os.path.basename(side)), 8000)

    def export_layer(self):
        l = self.doc.active_layer
        if not l:
            return
        safe = "".join(ch for ch in l.name if ch not in '\\/:*?"<>|').strip() or "layer"
        path = self._ask_path("Export layer", safe + ".png", include_project=False)
        if path:
            q = self._quality_for(path, ask=True)
            if q is not None:
                self._write_image(l.image, path, q)

    @staticmethod
    def _png_bytes(img):
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.WriteOnly)
        img.save(buf, "PNG")
        buf.close()
        return bytes(ba)

    def save_project(self, save_as=False):
        path = self.doc.path if (self.doc.path or "").lower().endswith(PROJECT_EXT) else None
        if save_as or not path:
            base = os.path.splitext(os.path.basename(self.doc.path))[0] if self.doc.path else "untitled"
            path, _ = QFileDialog.getSaveFileName(self, "Save project", os.path.join(self.settings.value("last_dir", ""), base + PROJECT_EXT),
                                                  PROJECT_FILTER)
            if not path:
                return False
            if not path.lower().endswith(PROJECT_EXT):
                path += PROJECT_EXT
        self.anim_panel.stop()
        try:
            self.busy(self._write_project, path)
        except Exception as e:
            QMessageBox.warning(self, "Save", "Could not save project:\n%s" % e)
            return False
        self.doc.path = path
        self.doc.dirty = False
        self.settings.setValue("last_dir", os.path.dirname(path))
        self._add_recent(path)
        self.update_title()
        self.statusBar().showMessage("Saved " + path, 4000)
        return True

    def _write_project(self, path, sidecar_for=None):
        """Everything needed to keep editing: layers, text, frames, delays, loop and the audio strip."""
        doc = self.doc
        meta = {"app": APP_NAME, "version": 2, "app_version": APP_VERSION, "width": doc.width, "height": doc.height,
                "active": doc.active, "layers": []}
        if sidecar_for:
            meta["sidecar_for"] = sidecar_for
        tmp = path + ".saving"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for i, l in enumerate(doc.layers):
                name = "layer_%03d.png" % i
                z.writestr(name, self._png_bytes(l.image))
                meta["layers"].append({"file": name, "name": l.name, "x": l.x, "y": l.y, "visible": l.visible,
                                       "opacity": l.opacity, "blend": l.blend, "locked": l.locked, "text": l.text,
                                       "uid": l.uid})
            if doc.animated:
                doc.capture_frame()
                meta["animation"] = {"frames": doc.frames, "current": doc.current_frame, "loop": doc.loop}
            if doc.audio_clips:
                srcs = []
                for sid, src in doc.used_audio_sources().items():
                    fname = "audio/%s%s" % (sid, src["ext"] or ".bin")
                    z.writestr(fname, src["data"], compress_type=zipfile.ZIP_STORED)
                    srcs.append({"id": sid, "name": src["name"], "file": fname, "ext": src["ext"]})
                meta["audio"] = {"sources": srcs, "clips": doc.audio_clips}
            if doc.video_clips:
                vsrcs = []
                for sid, src in doc.used_video_sources().items():
                    fname = "video/%s%s" % (sid, src["ext"] or ".mp4")
                    z.writestr(fname, src["data"], compress_type=zipfile.ZIP_STORED)
                    vsrcs.append({"id": sid, "name": src["name"], "file": fname, "ext": src["ext"], "w": src["w"],
                                  "h": src["h"], "fps": src["fps"], "dur": src["dur"]})
                meta["video"] = {"sources": vsrcs, "clips": doc.video_clips}
            z.writestr("project.json", json.dumps(meta, indent=1))
            z.writestr("preview.png", self._png_bytes(doc.composite()))
        os.replace(tmp, path)

    @staticmethod
    def load_project(path):
        with zipfile.ZipFile(path) as z:
            meta = json.loads(z.read("project.json"))
            doc = Document(meta["width"], meta["height"], None)
            doc.layers = []
            for m in meta["layers"]:
                img = QImage.fromData(z.read(m["file"]), "PNG").convertToFormat(FMT)
                l = Layer(m["name"], img, m["x"], m["y"])
                l.visible, l.opacity, l.blend, l.locked = m["visible"], m["opacity"], m["blend"], m.get("locked", False)
                l.text = m.get("text")
                if m.get("uid"):
                    l.uid = m["uid"]
                doc.layers.append(l)
            doc.active = meta.get("active", len(doc.layers) - 1)
            doc._counter = len(doc.layers) + 1
            anim = meta.get("animation")
            if anim and anim.get("frames"):
                doc.frames = anim["frames"]
                doc.loop = int(anim.get("loop", 0))
                doc.current_frame = max(0, min(int(anim.get("current", 0)), len(doc.frames) - 1))
                doc.apply_frame(doc.current_frame)
            au = meta.get("audio")
            if au:
                names = set(z.namelist())
                for src in au.get("sources", []):
                    if src.get("file") in names:
                        doc.audio_sources[src["id"]] = {"name": src.get("name", "sound"),
                                                        "ext": src.get("ext") or os.path.splitext(src["file"])[1],
                                                        "data": z.read(src["file"])}
                for c in au.get("clips", []):
                    if c.get("src") in doc.audio_sources:
                        doc.audio_clips.append({"id": c.get("id") or os.urandom(5).hex(), "src": c["src"],
                                                "start": float(c.get("start", 0)), "in": float(c.get("in", 0)),
                                                "out": float(c.get("out", 0)), "gain": float(c.get("gain", 1)),
                                                "fade_in": float(c.get("fade_in", 0)),
                                                "fade_out": float(c.get("fade_out", 0)), "mute": bool(c.get("mute")),
                                                "loop": bool(c.get("loop")),
                                                "loop_from": None if c.get("loop_from") is None else float(c["loop_from"]),
                                                "len": float(c["len"]) if c.get("len") else None,
                                                "link": c.get("link")})
            vi = meta.get("video")
            if vi:
                names = set(z.namelist())
                for src in vi.get("sources", []):
                    if src.get("file") in names:
                        doc.video_sources[src["id"]] = {
                            "name": src.get("name", "video"), "ext": src.get("ext") or os.path.splitext(src["file"])[1],
                            "data": z.read(src["file"]), "w": int(src.get("w", 640)), "h": int(src.get("h", 360)),
                            "fps": float(src.get("fps", 30)), "dur": float(src.get("dur", 0))}
                for c in vi.get("clips", []):
                    if c.get("src") not in doc.video_sources:
                        continue
                    tr = lambda v: {"type": (v or {}).get("type", "none"), "dur": float((v or {}).get("dur", 0))}  # noqa
                    doc.video_clips.append({"id": c.get("id") or os.urandom(5).hex(), "src": c["src"],
                                            "start": float(c.get("start", 0)), "in": float(c.get("in", 0)),
                                            "out": float(c.get("out", 0)), "fit": c.get("fit", "fit"),
                                            "t_in": tr(c.get("t_in")), "t_out": tr(c.get("t_out")),
                                            "hide": bool(c.get("hide")), "link": c.get("link")})
        doc.path = path
        return doc

    # ---- editable project saved next to exports, and Open Recent
    @staticmethod
    def _sidecar_candidates(export_path):
        base = os.path.splitext(export_path)[0]
        return [base + PROJECT_EXT, base + " (project)" + PROJECT_EXT]

    @staticmethod
    def _sidecar_owner(pie):
        try:
            with zipfile.ZipFile(pie) as z:
                return json.loads(z.read("project.json")).get("sidecar_for")
        except Exception:
            return None

    def _sidecar_for(self, path):
        """The .pie saved alongside an exported file, if there is one."""
        name = os.path.basename(path)
        for c in self._sidecar_candidates(path):
            if os.path.isfile(c) and self._sidecar_owner(c) == name:
                return c
        return None

    def _save_sidecar(self, export_path):
        """After an export, keep an editable project next to it (File menu setting). Returns the .pie path."""
        if not self.sidecar_action.isChecked() or export_path.lower().endswith(PROJECT_EXT):
            return None
        name = os.path.basename(export_path)
        target = None
        for c in self._sidecar_candidates(export_path):
            if not os.path.exists(c) or os.path.abspath(c) == os.path.abspath(self.doc.path or "") \
                    or self._sidecar_owner(c) == name:
                target = c
                break
        if not target:
            return None
        try:
            self.busy(self._write_project, target, name)
        except Exception as e:
            self.statusBar().showMessage("Couldn't save the editable project next to it: %s" % e, 6000)
            return None
        self._add_recent(target)
        return target

    def _add_recent(self, path):
        lst = [p for p in (self.settings.value("recent_files", []) or []) if p and p != path]
        if isinstance(lst, str):
            lst = [lst]
        self.settings.setValue("recent_files", [path] + lst[:11])

    def _fill_recent(self):
        m = self.recent_menu
        m.clear()
        lst = self.settings.value("recent_files", []) or []
        if isinstance(lst, str):
            lst = [lst]
        lst = [p for p in lst if os.path.exists(p)]
        if not lst:
            a = m.addAction("(nothing yet)")
            a.setEnabled(False)
            return
        for p in lst:
            tag = "  [project]" if p.lower().endswith(PROJECT_EXT) else ""
            m.addAction(os.path.basename(p) + tag, lambda checked=False, p=p: self.open_file(p)).setStatusTip(p)
        m.addSeparator()
        m.addAction("Clear List", lambda: self.settings.setValue("recent_files", []))

    # ================================================================ animation
    def _anim_prep(self):
        self.anim_panel.stop()
        self.anim_dock.show()

    def anim_new_frame(self):
        self._anim_prep()
        self.doc.push_undo()
        first = not self.doc.animated
        if first:
            self.doc.start_animation()
        self.doc.add_frame()
        self.on_frame_changed()
        self.statusBar().showMessage(
            ("Animation started: frame 1 is how the picture looked; you're now on frame 2. " if first else
             "Frame %d added. " % (self.doc.current_frame + 1)) +
            "Move layers, show/hide them or change their opacity to make this frame different.", 8000)

    def anim_duplicate_frame_layers(self):
        self._anim_prep()
        self.doc.push_undo()
        n = self.doc.duplicate_frame_with_layers()
        self.on_frame_changed()
        self.statusBar().showMessage(
            "Frame %d added with its own copy of %d layer%s - paint or change them without affecting frame %d." %
            (self.doc.current_frame + 1, n, "" if n == 1 else "s", self.doc.current_frame), 8000)

    def anim_delete_frames(self):
        if not self.doc.animated:
            return
        self._anim_prep()
        rows = self.anim_panel.selected()
        self.doc.push_undo()
        self.doc.delete_frames(rows)
        self.on_frame_changed()
        self.update_title()

    def anim_move_frame(self, delta):
        if not self.doc.animated:
            return
        self._anim_prep()
        self.doc.push_undo()
        self.doc.move_frame(self.doc.current_frame, delta)
        self.on_frame_changed()

    def anim_reverse(self):
        if not self.doc.animated:
            return
        self._anim_prep()
        self.doc.push_undo()
        self.doc.reverse_frames(self.anim_panel.selected())
        self.on_frame_changed()

    def anim_all_delays(self):
        if not self.doc.animated:
            self.statusBar().showMessage("There are no frames yet.", 3000)
            return
        v, ok = QInputDialog.getDouble(self, "Delay", "Seconds per frame (all frames):",
                                       self.doc.frames[0]["delay"], 0, 600, 2)
        if ok:
            self.doc.push_undo()
            self.doc.set_delays(range(len(self.doc.frames)), v)
            self.on_frame_changed()

    def anim_tween(self):
        doc = self.doc
        if not doc.animated or len(doc.frames) < 2:
            self.statusBar().showMessage("Tween needs at least 2 frames: make a frame, move or fade a layer, "
                                         "then Tween fills in the steps between.", 7000)
            return
        self._anim_prep()
        rows = self.anim_panel.selected()
        two = len(rows) == 2
        cur, last = doc.current_frame, len(doc.frames) - 1
        d = TweenDialog(self, can_prev=cur > 0, can_next=cur < last, can_first=cur == last and last > 0,
                        two_selected=two)
        if not d.exec():
            return
        target, steps, pos, op = d.values()
        a, b = {"sel": (rows[0], rows[-1]) if two else (cur, cur), "next": (cur, cur + 1), "prev": (cur - 1, cur),
                "first": (last, 0)}[target]
        self.doc.push_undo()
        n = doc.tween(a, b, steps, position=pos, opacity=op)
        self.on_frame_changed()
        self.statusBar().showMessage("Added %d in-between frames" % n, 5000)

    def anim_frames_from_layers(self):
        if len(self.doc.layers) < 2:
            self.statusBar().showMessage("Make Frames from Layers needs at least 2 layers.", 4000)
            return
        self._anim_prep()
        keep = QMessageBox.question(self, "Frames from Layers",
                                    "Keep the bottom layer ('%s') visible in every frame as a background?" %
                                    self.doc.layers[0].name,
                                    QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel, QMessageBox.No)
        if keep == QMessageBox.Cancel:
            return
        self.doc.push_undo()
        self.doc.frames_from_layers(keep_bottom=keep == QMessageBox.Yes)
        self.on_frame_changed()
        self.statusBar().showMessage("Made %d frames - press Play to watch" % len(self.doc.frames), 5000)

    def anim_clear(self):
        if not self.doc.animated:
            return
        if QMessageBox.question(self, "Delete animation",
                                "Remove all %d frames? Your layers stay as they look now." % len(self.doc.frames)) \
                != QMessageBox.Yes:
            return
        self._anim_prep()
        self.doc.push_undo()
        self.doc.capture_frame()
        self.doc.frames = []
        self.doc.current_frame = 0
        self.doc.touch()
        self.on_frame_changed()

    def _export_animation_to(self, path, opts):
        """Write the animation (or still image) to path. opts: key, scale, fps, repeat, loop, quality, background."""
        self.anim_panel.stop()
        o = dict(scale=1.0, fps=30, repeat=1, loop=self.doc.loop, quality=85, background="#ffffff")
        o.update({k: v for k, v in opts.items() if v is not None})
        has_video = any(not c.get("hide") for c in self.doc.video_clips) and self.doc.animated
        renderer = None
        if has_video:
            # video clips: one picture every 1/fps of the whole timeline, read from the originals at full quality
            kind0 = animation.FORMAT_BY_KEY[o["key"]][3]
            if kind0 != "video":
                o["fps"] = min(o["fps"], 15)
            self.doc.capture_frame()
            renderer = video.ExportRenderer(self.doc, o["fps"], o["scale"])
            self.doc.video_render = renderer
            frames = video.TimelineFrames(self.doc, o["fps"], o["scale"], self.doc.timeline_end())
            o["repeat"] = 1
        else:
            frames = self.busy(animation.collect_frames, self.doc, o["scale"])
        prog = QProgressDialog("Exporting %s…" % os.path.basename(path), "Cancel", 0, 100, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(400)

        def progress(done, total):
            prog.setMaximum(max(1, total))
            prog.setValue(min(done, total))
            QApplication.processEvents()
            return not prog.wasCanceled()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        wav = None
        try:
            if o.get("sound") and animation.FORMAT_BY_KEY[o["key"]][3] == "video" and self.doc.animated \
                    and audio.has_audio(self.doc):
                if o.get("loop_to_sound") and not has_video:
                    # loop forever: the frames keep repeating until the sound ends (at least one full pass)
                    frames = animation.loop_frames_to(frames, max(self.doc.audio_end(), sum(d for _, d in frames)))
                    o["repeat"] = 1
                secs = animation.video_seconds(frames, o["fps"], max(1, o["repeat"]))
                wav = audio.mix_to_wav(self.doc, secs + 0.1)
            animation.export_animation(frames, path, o["key"], loop=o["loop"], fps=o["fps"], repeat=o["repeat"],
                                       background=o["background"], quality=o["quality"], progress=progress,
                                       audio_wav=wav)
        except InterruptedError:
            self.statusBar().showMessage("Export cancelled", 4000)
            return False
        except Exception as e:
            QMessageBox.warning(self, "Export", "Could not export %s\n\n%s" % (os.path.basename(path), e))
            return False
        finally:
            QApplication.restoreOverrideCursor()
            prog.close()
            if renderer is not None:
                renderer.close()
                del self.doc.video_render  # back to the preview renderer
            if wav:
                try:
                    os.remove(wav)
                except OSError:
                    pass
        kind = animation.FORMAT_BY_KEY[o["key"]][3]
        what = "%d frames" % len(frames) if self.doc.animated else "a still image"
        if wav:
            what += " + sound"
        side = self._save_sidecar(path)
        self.statusBar().showMessage("Exported %s (%s)%s%s" % (
            path, what, " - folder of images" if kind == "sequence" else "",
            "  ·  editable project: %s" % os.path.basename(side) if side else ""), 10000)
        return True

    def export_animation(self, preset_key=None, path=None):
        self.anim_panel.stop()
        d = ExportAnimationDialog(self, self.doc, preset_key or (animation.key_for_extension(os.path.splitext(path)[1])
                                                                 if path else None), self.settings)
        if not d.exec():
            return False
        o = d.values(self.primary)
        key = o["key"]
        _, label, ext, kind, _ = animation.FORMAT_BY_KEY[key]
        base = os.path.splitext(os.path.basename(self.doc.path))[0] if self.doc.path else "animation"
        if kind == "sequence":
            folder = QFileDialog.getExistingDirectory(self, "Choose a folder for the frames",
                                                      self.settings.value("last_dir", ""))
            if not folder:
                return False
            path = os.path.join(folder, base + "_frames")
        elif path is None or os.path.splitext(path)[1].lower() != ext:
            start = os.path.join(self.settings.value("last_dir", ""), base + ext)
            path, _ = QFileDialog.getSaveFileName(self, "Export animation", start, "%s (*%s)" % (label, ext))
            if not path:
                return False
            if not path.lower().endswith(ext):
                path += ext
        self.settings.setValue("last_dir", os.path.dirname(path))
        return self._export_animation_to(path, o)

    # ================================================================ misc
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e):
        snd = [u.toLocalFile() for u in e.mimeData().urls()
               if os.path.splitext(u.toLocalFile())[1].lower() in audio.AUDIO_EXTS - animation.VIDEO_EXTS]
        if snd:
            self.anim_panel.add_audio_files(snd, self.anim_panel.playhead if self.doc.audio_clips else 0.0)
        for url in e.mimeData().urls():
            f = url.toLocalFile()
            if f in snd:
                continue
            if f.lower().endswith(PROJECT_EXT) or os.path.splitext(f)[1].lower() in animation.VIDEO_EXTS:
                self.open_file(f)
            elif f:
                img = self._read(f)
                if img is not None:
                    self.add_image_layer(img, os.path.basename(f))

    def closeEvent(self, e):
        self.anim_panel.stop()
        if self.maybe_save():
            self.anim_panel.preview.close()
            video.forget()
            self.settings.setValue("brush_size", self.brush_size)
            self.settings.setValue("tolerance", self.tolerance)
            self.settings.setValue("geometry", self.saveGeometry())
            e.accept()
        else:
            e.ignore()

    def show_about(self):
        QMessageBox.about(self, "About " + APP_NAME,
                          "<h2 style='margin-bottom:2px'>%s</h2>"
                          "<p>Version %s<br>A layer-based image editor.</p>"
                          "<p><b>%s</b></p>" % (APP_NAME, APP_VERSION, COPYRIGHT.replace("\u00a9", "&copy;")))

    def show_help(self):
        text = self.HELP_TEXT
        if sys.platform == "darwin":
            text = (text.replace("Ctrl+", "Cmd+").replace("middle mouse", "two-finger scroll; pinch to zoom")
                    .replace("Alt subtracts", "Option subtracts").replace("Ctrl+Return", "Cmd+Return"))
        QMessageBox.information(self, "Quick Guide", text)

    HELP_TEXT = """<b>Layers</b>: + adds, 🗑 deletes, ▲▼ or drag to reorder, tick box shows/hides, double-click renames.
With the layer list selected: Delete removes, Ctrl+↑/↓ moves.<br>
<b>Move images</b>: Move tool (V) and drag. Ctrl+click selects the layer under the mouse. Arrow keys nudge.<br>
<b>Text</b>: Text tool (T), click on the image. Click existing text to edit it.<br>
<b>Crop</b>: Crop tool (C), drag a box, press Enter. Pick a ratio in the top bar.<br>
<b>Select &amp; cut pieces</b>: Rectangle (M), Ellipse, Lasso (L), Polygon Lasso or Magic Wand (W). Shift adds, Alt subtracts.
Ctrl+X cut, Ctrl+C copy, Ctrl+V paste as a new layer, Ctrl+Shift+J cut to new layer, Delete erases the selection,
drag inside a selection with Move (V) to move just that piece. Ctrl+D deselects.<br>
<b>Animation</b>: Animation panel at the bottom. + Frame copies the current frame - then move, show/hide or fade layers.
Tween adds in-between frames. Set each frame's delay, press Play. Frames from Layers makes a flip-book.
Drag frames along the strip to reorder them. With the strip selected: Space play / pause, arrows step, Ctrl+arrows move,
Delete removes, Enter or double-click sets the delay.<br>
<b>Sound</b>: Add Audio… (or drop a sound file) puts it on the audio strip under the frames. Drag clips to move them
(they snap to frames), drag the ends to trim, S splits at the red playhead, Fade In / Fade Out (drag the white squares),
Volume slider or arrow keys. 🔁 Loop repeats a clip until the end (drag its right end for a set length, drag the yellow
marker to set the loop point). With the frames set to Loop forever they keep repeating for as long as the sound plays,
and the export option keeps looping them until the sound ends. The sound goes into MP4 / MOV / MKV / WEBM / AVI exports.<br>
<b>Video</b>: Animation &gt; Add Video to the Strip (or 🎬 Add Video…, or drop a video on the video strip). It plays under your
layers, so text and drawings sit on top, and its sound goes on the audio strip, linked. Drag clips to move them, drag the ends to
trim, S splits at the red playhead, pick a transition In / Out (Fade, Dissolve, Wipe, Slide, Zoom) and drag the white squares to set
how long, ⇄ Dissolve cross-fades into the next clip, Fit / Fill sizes it to the canvas. It all goes into every export.<br>
<b>Keep it editable</b>: every export also saves a .pie project next to it (File menu option). Opening the exported file
offers to open the project instead. File &gt; Open Recent lists both.
Export as animated GIF / WEBP / PNG, or as MP4, MOV, M4V, MKV, AVI, WEBM movies. Open animated GIFs or videos to edit them.<br>
<b>Extract background</b>: Background &gt; Remove Background. For plain backgrounds use the Magic Eraser (Y).<br>
<b>Transparent background</b>: remove/hide the background, then File &gt; Save As PNG, GIF, TIFF or WEBP.<br>
<b>Add a background</b>: Background menu - solid color (one step: Ctrl+Shift+F), gradient, texture, image, blurred photo.<br>
<b>Paint backgrounds</b>: Background &gt; New Empty Background Layer, then Brush (B) and Fill (G).<br>
<b>Colors</b>: click the big swatch to create a color, type HEX, Eyedropper (I) picks from the image,
'Extract from image' builds a palette. Click any swatch to reuse it. The palette is remembered.<br>
<b>Zoom</b>: mouse wheel. <b>Pan</b>: hold Space or middle mouse.<br>
<b>Undo</b>: Ctrl+Z &nbsp; <b>Redo</b>: Ctrl+Y"""
