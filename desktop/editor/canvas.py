"""The drawing canvas: zoom/pan, and all mouse-driven tools."""
from PySide6.QtCore import Qt, QPointF, QRectF, QRect, QPoint, Signal, QEvent, QTimer
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QPixmap, QImage, QCursor, QPainterPath, QPolygonF
from PySide6.QtWidgets import QWidget

from . import imageops
from . import selection as sel
from .document import blank_image

TOOLS = ["move", "rect_sel", "ellipse_sel", "lasso", "poly", "wand", "brush", "eraser", "fill", "picker",
         "magic", "text", "crop", "hand"]
SELECT_TOOLS = ("rect_sel", "ellipse_sel", "lasso", "poly", "wand")


def checker_brush(size=10):
    pm = QPixmap(size * 2, size * 2)
    pm.fill(QColor(255, 255, 255))
    p = QPainter(pm)
    c = QColor(204, 204, 204)
    p.fillRect(0, 0, size, size, c)
    p.fillRect(size, size, size, size, c)
    p.end()
    return QBrush(pm)


class Canvas(QWidget):
    changed = Signal()          # document content changed (refresh panels)
    colorPicked = Signal(QColor, bool)  # color, is_secondary
    status = Signal(str)
    viewChanged = Signal()
    textRequested = Signal(int, int, int)  # x, y, layer index (-1 = new)
    selectionChanged = Signal()

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.doc = None
        self.tool = "brush"
        self.scale = 1.0
        self.pan = QPointF(20, 20)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(200, 200)
        self.checker = checker_brush()
        self._cache = (None, None)
        self._mode = None
        self._last = None
        self._mouse = None
        self._space = False
        self.crop_rect = None
        self.selection = None      # canvas-sized uint8 mask, or None
        self._outline = QPainterPath()
        self._ants = 0
        self._ants_timer = QTimer(self)
        self._ants_timer.setInterval(120)
        self._ants_timer.timeout.connect(self._march)
        self._poly = None          # polygon-lasso points in progress
        self._sel_preview = None   # ("rect"|"ellipse", QRectF) or ("lasso", [points]) while dragging
        self.setAttribute(Qt.WA_OpaquePaintEvent)

    # ------------------------------------------------------------ selection state
    def sel_mask(self):
        """The current selection, or None (also drops a selection left over from a different image size)."""
        m = self.selection
        if m is not None and self.doc is not None and m.shape != (self.doc.height, self.doc.width):
            self.set_selection(None)
            return None
        return m

    def set_selection(self, mask):
        if mask is not None and not mask.any():
            mask = None
        self.selection = mask
        self._outline = sel.outline(mask) if mask is not None else QPainterPath()
        if mask is not None:
            self._ants_timer.start()
        else:
            self._ants_timer.stop()
        self.update()
        self.selectionChanged.emit()

    def _march(self):
        self._ants = (self._ants + 1) % 8
        self.update()

    def _sel_mode(self, mods):
        add, sub = bool(mods & Qt.ShiftModifier), bool(mods & Qt.AltModifier)
        return "intersect" if add and sub else "add" if add else "subtract" if sub else "new"

    def _apply_sel(self, new_mask, mode):
        cur = self.sel_mask()
        self.set_selection(sel.combine(cur, new_mask, mode))
        b = sel.bounds(self.selection) if self.selection is not None else None
        self.status.emit(("Selected %d x %d.  Ctrl+X cut · Ctrl+C copy · Ctrl+Shift+J cut to new layer · "
                          "drag with Move to move the piece" % (b.width(), b.height())) if b else "Nothing selected")

    def _finish_poly(self):
        pts, mode = self._poly
        self._poly = None
        if len(pts) >= 3:
            self._apply_sel(sel.polygon_mask(self.doc.width, self.doc.height, pts), mode)
        self.update()

    # ------------------------------------------------------------ view
    def set_document(self, doc):
        self.doc = doc
        self.crop_rect = None
        self._poly = None
        self.set_selection(None)
        self._cache = (None, None)
        self.fit()

    def fit(self):
        if not self.doc:
            return
        m = 40
        s = min((self.width() - m) / self.doc.width, (self.height() - m) / self.doc.height)
        self.scale = max(0.02, min(s, 1.0)) if s > 0 else 1.0
        self.pan = QPointF((self.width() - self.doc.width * self.scale) / 2,
                           (self.height() - self.doc.height * self.scale) / 2)
        self.update()
        self.viewChanged.emit()

    def set_zoom(self, z, anchor=None):
        z = max(0.02, min(z, 32.0))
        if anchor is None:
            anchor = QPointF(self.width() / 2, self.height() / 2)
        doc_pt = self.to_doc(anchor)
        self.scale = z
        self.pan = anchor - doc_pt * z
        self.update()
        self.viewChanged.emit()

    def to_doc(self, p):
        return (QPointF(p) - self.pan) / self.scale

    def to_view(self, p):
        return QPointF(p) * self.scale + self.pan

    def set_tool(self, tool):
        self.tool = tool
        if tool != "poly":
            self._poly = None
        if tool != "crop":
            self.crop_rect = None
        cursors = {"move": Qt.SizeAllCursor, "hand": Qt.OpenHandCursor, "text": Qt.IBeamCursor,
                   "picker": Qt.CrossCursor, "fill": Qt.PointingHandCursor, "crop": Qt.CrossCursor,
                   "magic": Qt.PointingHandCursor}
        self.setCursor(cursors.get(tool, Qt.CrossCursor))
        self.update()

    def composite(self):
        v, img = self._cache
        key = (self.doc.version, round(self.doc.video_time, 4) if self.doc.video_clips else None)
        if v != key or img is None:
            img = self.doc.composite()
            self._cache = (key, img)
        return img

    def refresh(self):
        self.doc.touch()
        self.update()
        self.changed.emit()

    # ------------------------------------------------------------ painting
    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(40, 40, 43))
        if not self.doc:
            return
        target = QRectF(self.pan.x(), self.pan.y(), self.doc.width * self.scale, self.doc.height * self.scale)
        p.fillRect(target, self.checker)
        p.save()
        p.translate(self.pan)
        p.scale(self.scale, self.scale)
        if self.scale < 1.0:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(0, 0, self.composite())
        p.restore()

        p.setPen(QPen(QColor(0, 0, 0, 160), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(target.adjusted(-0.5, -0.5, 0.5, 0.5))

        layer = self.doc.active_layer
        if self.tool == "move" and layer is not None:
            r = layer.rect()
            vr = QRectF(self.to_view(r.topLeft()), self.to_view(QPointF(r.right() + 1, r.bottom() + 1)))
            pen = QPen(QColor(0, 160, 255), 1, Qt.DashLine)
            p.setPen(pen)
            p.drawRect(vr)

        if self.tool == "crop" and self.crop_rect is not None:
            cr = self.crop_rect.normalized()
            vr = QRectF(self.to_view(cr.topLeft()), self.to_view(QPointF(cr.right() + 1, cr.bottom() + 1)))
            shade = QColor(0, 0, 0, 140)
            full = QRectF(self.rect())
            p.fillRect(QRectF(full.left(), full.top(), full.width(), vr.top() - full.top()), shade)
            p.fillRect(QRectF(full.left(), vr.bottom(), full.width(), full.bottom() - vr.bottom()), shade)
            p.fillRect(QRectF(full.left(), vr.top(), vr.left() - full.left(), vr.height()), shade)
            p.fillRect(QRectF(vr.right(), vr.top(), full.right() - vr.right(), vr.height()), shade)
            p.setPen(QPen(QColor(255, 255, 255), 1))
            p.drawRect(vr)
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            for i in (1, 2):
                x = vr.left() + vr.width() * i / 3
                y = vr.top() + vr.height() * i / 3
                p.drawLine(QPointF(x, vr.top()), QPointF(x, vr.bottom()))
                p.drawLine(QPointF(vr.left(), y), QPointF(vr.right(), y))
            p.setPen(QColor(255, 255, 255))
            p.drawText(vr.topLeft() + QPointF(4, -6), "%d x %d   (Enter = apply, Esc = cancel)" % (cr.width(), cr.height()))

        self._paint_selection(p)

        if self.tool in ("brush", "eraser") and self._mouse is not None:
            r = self.main.brush_size * self.scale / 2
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(0, 0, 0, 180), 1))
            p.drawEllipse(self._mouse, r, r)
            p.setPen(QPen(QColor(255, 255, 255, 180), 1))
            p.drawEllipse(self._mouse, r + 1, r + 1)

    def _paint_selection(self, p):
        p.save()
        p.setRenderHint(QPainter.Antialiasing, False)
        p.translate(self.pan)
        p.scale(self.scale, self.scale)
        if self.sel_mask() is not None and not self._outline.isEmpty():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255), 0))
            p.drawPath(self._outline)
            pen = QPen(QColor(0, 0, 0), 0, Qt.CustomDashLine)
            pen.setDashPattern([4, 4])
            pen.setDashOffset(self._ants)
            p.setPen(pen)
            p.drawPath(self._outline)
        pen = QPen(QColor(0, 160, 255), 0, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(0, 160, 255, 40))
        if self._sel_preview is not None:
            kind, data = self._sel_preview
            if kind == "rect":
                p.drawRect(data)
            elif kind == "ellipse":
                p.drawEllipse(data)
            elif kind == "lasso" and len(data) > 1:
                p.drawPolygon(QPolygonF(data))
        if self._poly is not None:
            pts = list(self._poly[0])
            if self._mouse is not None:
                pts.append(self.to_doc(self._mouse))
            p.drawPolyline(QPolygonF(pts))
            p.setBrush(QColor(255, 255, 255))
            p.setPen(QPen(QColor(0, 0, 0), 0))
            r = 3.5 / self.scale
            p.drawEllipse(self._poly[0][0], r, r)
        p.restore()

    # ------------------------------------------------------------ helpers
    def _layer_ok(self, need_pixels=True):
        l = self.doc.active_layer
        if l is None:
            return None
        if l.locked:
            self.status.emit("Layer '%s' is locked." % l.name)
            return None
        if not l.visible:
            self.status.emit("Layer '%s' is hidden - show it to edit." % l.name)
            return None
        return l

    def _local(self, layer, dp):
        return int(dp.x()) - layer.x, int(dp.y()) - layer.y

    def _rasterize_text(self, layer):
        layer.text = None  # painting on a text layer turns it into normal pixels

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, ev):
        if not self.doc:
            return
        pos = ev.position()
        dp = self.to_doc(pos)
        self._last = dp
        if ev.button() == Qt.MiddleButton or self.tool == "hand" or self._space:
            self._mode = "pan"
            self._pan_start = (pos, QPointF(self.pan))
            self.setCursor(Qt.ClosedHandCursor)
            return
        left = ev.button() == Qt.LeftButton
        right = ev.button() == Qt.RightButton
        if not (left or right):
            return
        t = self.tool

        if t == "picker" or (t in ("brush", "fill") and ev.modifiers() & Qt.AltModifier):
            self._pick(dp, secondary=right)
            self._mode = "pick"
            return

        if t in SELECT_TOOLS and left:
            mode = self._sel_mode(ev.modifiers())
            if t == "poly":
                if self._poly is None:
                    self._poly = ([dp], mode)
                else:
                    first = self.to_view(self._poly[0][0])
                    if (first - pos).manhattanLength() < 10 and len(self._poly[0]) >= 3:
                        self._finish_poly()
                    else:
                        self._poly[0].append(dp)
                self.update()
                return
            if t == "wand":
                l = self.doc.active_layer
                if l is None:
                    return
                m = sel.wand_mask(self.doc.width, self.doc.height, l, dp.x(), dp.y(),
                                  self.main.tolerance, self.main.contiguous)
                self._apply_sel(m, mode)
                return
            self._mode = "select"
            self._sel_start = dp
            self._sel_kind_mode = mode
            self._sel_preview = ("lasso", [dp]) if t == "lasso" else None
            return

        if t == "move" and left:
            if ev.modifiers() & Qt.ControlModifier:
                idx = self.doc.topmost_layer_at(dp.x(), dp.y())
                if idx is not None:
                    self.doc.active = idx
                    self.changed.emit()
            m = self.sel_mask()
            x, y = int(dp.x()), int(dp.y())
            inside = m is not None and 0 <= x < self.doc.width and 0 <= y < self.doc.height and m[y, x] >= 128
            if inside:
                # drag a selected piece: lift it onto its own layer (Alt = leave a copy behind), then move it
                if not self.main.float_selection(copy=bool(ev.modifiers() & Qt.AltModifier)):
                    return
                l = self.doc.active_layer
                self._mode = "move"
                self._move_sel = True
                self._move_start = (dp, l.x, l.y)
                return
            l = self._layer_ok()
            if not l:
                return
            self.doc.push_undo()
            self._mode = "move"
            self._move_sel = False
            self._move_start = (dp, l.x, l.y)
            return

        if t in ("brush", "eraser"):
            l = self._layer_ok()
            if not l:
                return
            self.doc.push_undo()
            self._rasterize_text(l)
            self._mode = "stroke"
            self._stroke_layer = l
            self._stroke_base = l.image.copy()
            self._stroke_buf = blank_image(l.image.width(), l.image.height())
            self._stroke_color = QColor(self.main.secondary if right else self.main.primary)
            self._stroke_color.setAlpha(255)
            m = self.sel_mask()
            self._stroke_clip = imageops.mask_qimage(sel.layer_window(m, l)) if m is not None else None
            self._stroke_to(dp, dp)
            return

        if t == "fill":
            l = self._layer_ok()
            if not l:
                return
            x, y = self._local(l, dp)
            if not (0 <= x < l.image.width() and 0 <= y < l.image.height()):
                self.status.emit("Click inside the active layer to fill.")
                return
            self.doc.push_undo()
            self._rasterize_text(l)
            c = QColor(self.main.secondary if right else self.main.primary)
            m = self.sel_mask()
            limit = sel.layer_window(m, l) if m is not None else None
            l.image = imageops.flood_fill(l.image, x, y, c, self.main.tolerance, self.main.contiguous, limit)
            self.refresh()
            return

        if t == "magic":
            l = self._layer_ok()
            if not l:
                return
            x, y = self._local(l, dp)
            if not (0 <= x < l.image.width() and 0 <= y < l.image.height()):
                return
            self.doc.push_undo()
            self._rasterize_text(l)
            m = self.sel_mask()
            limit = sel.layer_window(m, l) if m is not None else None
            l.image = imageops.erase_region(l.image, x, y, self.main.tolerance, self.main.contiguous, limit)
            self.refresh()
            self.status.emit("Erased matching color. Raise Tolerance to remove more, lower it to remove less.")
            return

        if t == "text" and left:
            idx = -1
            a = self.doc.active_layer
            if a is not None and a.text and a.rect().contains(int(dp.x()), int(dp.y())):
                idx = self.doc.active
            else:
                for i in range(len(self.doc.layers) - 1, -1, -1):
                    l = self.doc.layers[i]
                    if l.text and l.visible and l.rect().contains(int(dp.x()), int(dp.y())):
                        idx = i
                        break
            self.textRequested.emit(int(dp.x()), int(dp.y()), idx)
            return

        if t == "crop" and left:
            self._mode = "crop"
            self._crop_start = QPoint(int(round(dp.x())), int(round(dp.y())))
            self.crop_rect = QRect(self._crop_start.x(), self._crop_start.y(), 0, 0)
            self.update()
            return

    def mouseMoveEvent(self, ev):
        if not self.doc:
            return
        pos = ev.position()
        self._mouse = pos
        dp = self.to_doc(pos)
        self.status.emit("x: %d   y: %d" % (int(dp.x()), int(dp.y())))
        m = self._mode
        if m == "pan":
            start, pan0 = self._pan_start
            self.pan = pan0 + (pos - start)
            self.update()
        elif m == "move":
            d0, x0, y0 = self._move_start
            l = self.doc.active_layer
            l.x = x0 + int(round(dp.x() - d0.x()))
            l.y = y0 + int(round(dp.y() - d0.y()))
            self.doc.touch()
            self.update()
        elif m == "stroke":
            self._stroke_to(self._last, dp)
            self._last = dp
        elif m == "select":
            if self.tool == "lasso":
                self._sel_preview[1].append(dp)
            else:
                r = QRectF(self._sel_start, dp).normalized()
                if ev.modifiers() & Qt.ShiftModifier and self._sel_kind_mode == "new":
                    side = max(r.width(), r.height())  # Shift while dragging = perfect square / circle
                    r = QRectF(self._sel_start.x() - (side if dp.x() < self._sel_start.x() else 0),
                               self._sel_start.y() - (side if dp.y() < self._sel_start.y() else 0), side, side)
                self._sel_preview = ("ellipse" if self.tool == "ellipse_sel" else "rect", r)
            self.update()
        elif m == "pick":
            self._pick(dp, secondary=bool(ev.buttons() & Qt.RightButton))
        elif m == "crop":
            p2 = QPoint(int(round(dp.x())), int(round(dp.y())))
            self.crop_rect = self._constrain(self._crop_start, p2)
            self.update()
        elif self.tool in ("brush", "eraser") or self._poly is not None:
            self.update()

    def mouseReleaseEvent(self, ev):
        m = self._mode
        self._mode = None
        if m == "pan":
            self.set_tool(self.tool)
        elif m == "select":
            prev, self._sel_preview = self._sel_preview, None
            W, H = self.doc.width, self.doc.height
            mode = self._sel_kind_mode
            if prev is None:  # a click without dragging = deselect (like Photoshop)
                if mode == "new":
                    self.set_selection(None)
                self.update()
                return
            kind, data = prev
            if kind == "lasso":
                mask = sel.polygon_mask(W, H, data) if len(data) >= 3 else None
            else:
                r = data.toRect()
                mask = (sel.rect_mask(W, H, r) if kind == "rect" else sel.ellipse_mask(W, H, r)) \
                    if r.width() >= 1 and r.height() >= 1 else None
            if mask is None:
                if mode == "new":
                    self.set_selection(None)
            else:
                self._apply_sel(mask, mode)
        elif m in ("move", "stroke"):
            if m == "move" and getattr(self, "_move_sel", False) and self.sel_mask() is not None:
                d0, x0, y0 = self._move_start
                l = self.doc.active_layer
                self.set_selection(sel.shift(self.selection, l.x - x0, l.y - y0))
                self._move_sel = False
            self._stroke_base = self._stroke_buf = self._stroke_clip = None
            self.changed.emit()
        elif m == "crop":
            cr = self.crop_rect.normalized() if self.crop_rect else None
            if cr is None or cr.width() < 2 or cr.height() < 2:
                self.crop_rect = None
            self.update()

    def mouseDoubleClickEvent(self, ev):
        if self.tool == "crop" and self.crop_rect is not None:
            self.apply_crop()
        elif self.tool == "poly" and self._poly is not None:
            self._finish_poly()

    def leaveEvent(self, ev):
        self._mouse = None
        self.update()

    def wheelEvent(self, ev):
        if not self.doc:
            return
        mods = ev.modifiers()
        pixel = ev.pixelDelta()
        zoom_mod = mods & (Qt.ControlModifier | Qt.MetaModifier)
        if not pixel.isNull() and not zoom_mod:
            # trackpad two-finger scroll (Mac / precision touchpads): move around the image
            self.pan += QPointF(pixel.x(), pixel.y())
            self.update()
            return
        dy = ev.angleDelta().y() or ev.angleDelta().x()
        if not dy:
            return
        if mods & Qt.ShiftModifier and not zoom_mod:
            self.pan += QPointF(dy / 2, 0)
            self.update()
        else:
            # mouse wheel (or Cmd/Ctrl + scroll): zoom around the pointer
            factor = 1.15 if dy > 0 else 1 / 1.15
            self.set_zoom(self.scale * factor, ev.position())

    def event(self, ev):
        # trackpad pinch-to-zoom (macOS, and Windows precision touchpads that send it)
        if ev.type() == QEvent.NativeGesture and self.doc:
            if ev.gestureType() == Qt.ZoomNativeGesture:
                self.set_zoom(self.scale * (1.0 + ev.value()), ev.position())
                return True
            if ev.gestureType() == Qt.SmartZoomNativeGesture:
                self.fit()
                return True
        return super().event(ev)

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
        elif self.tool == "crop" and k in (Qt.Key_Return, Qt.Key_Enter):
            self.apply_crop()
        elif self._poly is not None and k in (Qt.Key_Return, Qt.Key_Enter):
            self._finish_poly()
        elif k == Qt.Key_Escape:
            if self._poly is not None:
                self._poly = None
            elif self.crop_rect is None and self.sel_mask() is not None:
                self.set_selection(None)
            self.crop_rect = None
            self.update()
        elif self.tool == "move" and k in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            l = self._layer_ok()
            if l:
                step = 10 if ev.modifiers() & Qt.ShiftModifier else 1
                self.doc.push_undo()
                l.x += {Qt.Key_Left: -step, Qt.Key_Right: step}.get(k, 0)
                l.y += {Qt.Key_Up: -step, Qt.Key_Down: step}.get(k, 0)
                self.refresh()
        else:
            super().keyPressEvent(ev)

    def keyReleaseEvent(self, ev):
        if ev.key() == Qt.Key_Space and not ev.isAutoRepeat():
            self._space = False
            self.set_tool(self.tool)
        else:
            super().keyReleaseEvent(ev)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)

    # ------------------------------------------------------------ tool actions
    def _pick(self, dp, secondary=False):
        x, y = int(dp.x()), int(dp.y())
        if 0 <= x < self.doc.width and 0 <= y < self.doc.height:
            c = self.composite().pixelColor(x, y)
            if c.alpha() > 0:
                c.setAlpha(255)
                self.colorPicked.emit(c, secondary)

    def _stroke_to(self, a, b):
        l = self._stroke_layer
        off = QPointF(l.x, l.y)
        p = QPainter(self._stroke_buf)
        p.setRenderHint(QPainter.Antialiasing)
        pen = QPen(self._stroke_color, self.main.brush_size, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        if a == b:
            p.setPen(Qt.NoPen)
            p.setBrush(self._stroke_color)
            r = self.main.brush_size / 2
            p.drawEllipse(a - off, r, r)
        else:
            p.drawLine(a - off, b - off)
        p.end()
        buf = self._stroke_buf
        if getattr(self, "_stroke_clip", None) is not None:  # keep paint inside the selection
            buf = buf.copy()
            p = QPainter(buf)
            p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            p.drawImage(0, 0, self._stroke_clip)
            p.end()
        img = self._stroke_base.copy()
        p = QPainter(img)
        p.setOpacity(self.main.brush_opacity)
        if self.tool == "eraser":
            p.setCompositionMode(QPainter.CompositionMode_DestinationOut)
        p.drawImage(0, 0, buf)
        p.end()
        l.image = img
        self.doc.touch()
        self.update()

    def _constrain(self, a, b):
        ratio = self.main.crop_ratio
        dx, dy = b.x() - a.x(), b.y() - a.y()
        if ratio:
            w = abs(dx)
            h = abs(dy)
            if w / ratio > h:
                h = int(round(w / ratio))
            else:
                w = int(round(h * ratio))
            dx = w if dx >= 0 else -w
            dy = h if dy >= 0 else -h
        r = QRect(min(a.x(), a.x() + dx), min(a.y(), a.y() + dy), abs(dx), abs(dy))
        return r.intersected(QRect(0, 0, self.doc.width, self.doc.height)) if self.main.crop_clamp else r

    def apply_crop(self):
        if self.crop_rect is None:
            if self.sel_mask() is not None:
                self.main.crop_to_selection()
                return
            self.status.emit("Drag a rectangle with the Crop tool first.")
            return
        r = self.crop_rect.normalized()
        if r.width() < 2 or r.height() < 2:
            return
        self.doc.push_undo()
        m = self.sel_mask()
        self.doc.crop(r)
        self.set_selection(sel.crop(m, r) if m is not None else None)
        self.crop_rect = None
        self._cache = (None, None)
        self.fit()
        self.changed.emit()
        self.status.emit("Cropped to %d x %d" % (r.width(), r.height()))

    def select_all_crop(self):
        self.crop_rect = QRect(0, 0, self.doc.width, self.doc.height)
        self.update()
