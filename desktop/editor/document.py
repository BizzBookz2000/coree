"""Document model: layers, compositing, undo/redo, animation frames."""
import copy
import uuid

from PySide6.QtCore import Qt, QRect
from PySide6.QtGui import QImage, QPainter, QColor

FMT = QImage.Format_ARGB32_Premultiplied
UNDO_LIMIT = 40

BLEND_MODES = {
    "Normal": QPainter.CompositionMode_SourceOver,
    "Multiply": QPainter.CompositionMode_Multiply,
    "Screen": QPainter.CompositionMode_Screen,
    "Overlay": QPainter.CompositionMode_Overlay,
    "Darken": QPainter.CompositionMode_Darken,
    "Lighten": QPainter.CompositionMode_Lighten,
    "Color Dodge": QPainter.CompositionMode_ColorDodge,
    "Color Burn": QPainter.CompositionMode_ColorBurn,
    "Hard Light": QPainter.CompositionMode_HardLight,
    "Soft Light": QPainter.CompositionMode_SoftLight,
    "Difference": QPainter.CompositionMode_Difference,
    "Exclusion": QPainter.CompositionMode_Exclusion,
}


def blank_image(w, h, color=None):
    img = QImage(max(1, int(w)), max(1, int(h)), FMT)
    img.fill(QColor(color) if color is not None else Qt.transparent)
    return img


class Layer:
    def __init__(self, name, image, x=0, y=0):
        self.name = name
        self.image = image if image.format() == FMT else image.convertToFormat(FMT)
        self.x = int(x)
        self.y = int(y)
        self.visible = True
        self.opacity = 1.0
        self.blend = "Normal"
        self.locked = False
        self.text = None  # dict of text properties for editable text layers
        self.uid = uuid.uuid4().hex[:12]  # stable id so animation frames can refer to this layer

    def clone(self, new_uid=False):
        c = Layer(self.name, self.image.copy(), self.x, self.y)
        c.visible, c.opacity, c.blend, c.locked = self.visible, self.opacity, self.blend, self.locked
        c.text = dict(self.text) if self.text else None
        if not new_uid:
            c.uid = self.uid
        return c

    def state(self):
        return {"v": self.visible, "x": self.x, "y": self.y, "o": round(self.opacity, 4)}

    def set_state(self, st):
        self.visible = bool(st.get("v", self.visible))
        self.x = int(st.get("x", self.x))
        self.y = int(st.get("y", self.y))
        self.opacity = float(st.get("o", self.opacity))

    def rect(self):
        return QRect(self.x, self.y, self.image.width(), self.image.height())

    def alpha_at(self, dx, dy):
        lx, ly = int(dx) - self.x, int(dy) - self.y
        if 0 <= lx < self.image.width() and 0 <= ly < self.image.height():
            return self.image.pixelColor(lx, ly).alpha()
        return 0


class Document:
    def __init__(self, width=1280, height=800, background=QColor("white")):
        self.width = int(width)
        self.height = int(height)
        self.layers = []
        self.active = 0
        self.undo_stack = []
        self.redo_stack = []
        self.version = 0
        self.dirty = False
        self.path = None
        self._counter = 1
        # ---- animation (ImageReady-style): each frame stores every layer's visibility, position and opacity
        self.frames = []          # [{"delay": seconds, "states": {layer_uid: {"v","x","y","o"}}}]
        self.current_frame = 0
        self.loop = 0             # 0 = loop forever, N = play N times
        self.content_version = 0  # changes when pixels or frames change (not when just switching frames)
        if background is None:
            self.layers.append(Layer("Layer 1", blank_image(width, height)))
            self._counter = 2
        else:
            self.layers.append(Layer("Background", blank_image(width, height, background)))

    # ---- state ----
    def touch(self):
        self.version += 1
        self.content_version += 1
        self.dirty = True

    @property
    def active_layer(self):
        if not self.layers:
            return None
        self.active = max(0, min(self.active, len(self.layers) - 1))
        return self.layers[self.active]

    def next_name(self):
        name = "Layer %d" % self._counter
        self._counter += 1
        return name

    # ---- undo / redo ----
    def _snapshot(self):
        return (self.width, self.height, [l.clone() for l in self.layers], self.active,
                copy.deepcopy(self.frames), self.current_frame, self.loop)

    def _restore(self, snap):
        self.width, self.height, layers, self.active, frames, self.current_frame, self.loop = snap
        self.layers = [l.clone() for l in layers]
        self.frames = copy.deepcopy(frames)
        self.touch()

    def push_undo(self):
        self.undo_stack.append(self._snapshot())
        if len(self.undo_stack) > UNDO_LIMIT:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append(self._snapshot())
        self._restore(self.undo_stack.pop())
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        self.undo_stack.append(self._snapshot())
        self._restore(self.redo_stack.pop())
        return True

    # ---- layer operations (caller pushes undo first) ----
    def add_layer(self, layer, index=None):
        if index is None:
            index = self.active + 1 if self.layers else 0
        index = max(0, min(index, len(self.layers)))
        self.layers.insert(index, layer)
        self.active = index
        self.touch()
        return layer

    def add_blank_layer(self, name=None, index=None):
        return self.add_layer(Layer(name or self.next_name(), blank_image(self.width, self.height)), index)

    def delete_layer(self, index):
        if len(self.layers) <= 1:
            self.layers[0] = Layer(self.next_name(), blank_image(self.width, self.height))
        else:
            del self.layers[index]
        self.active = max(0, min(index - 1, len(self.layers) - 1)) if index > 0 else 0
        self.touch()

    def duplicate_layer(self, index):
        src = self.layers[index]
        c = src.clone(new_uid=True)
        c.name = src.name + " copy"
        c.locked = False
        for f in self.frames:  # the copy starts out animated exactly like the original
            if src.uid in f["states"]:
                f["states"][c.uid] = dict(f["states"][src.uid])
        self.layers.insert(index + 1, c)
        self.active = index + 1
        self.touch()

    def move_layer(self, index, delta):
        j = index + delta
        if 0 <= j < len(self.layers):
            self.layers[index], self.layers[j] = self.layers[j], self.layers[index]
            self.active = j
            self.touch()

    def merge_down(self, index):
        if index <= 0:
            return
        upper, lower = self.layers[index], self.layers[index - 1]
        r = upper.rect().united(lower.rect()) if upper.visible else lower.rect()
        img = blank_image(r.width(), r.height())
        p = QPainter(img)
        p.drawImage(lower.x - r.x(), lower.y - r.y(), lower.image)
        if upper.visible:
            p.setOpacity(upper.opacity)
            p.setCompositionMode(BLEND_MODES.get(upper.blend, QPainter.CompositionMode_SourceOver))
            p.drawImage(upper.x - r.x(), upper.y - r.y(), upper.image)
        p.end()
        lower.image, lower.x, lower.y, lower.text = img, r.x(), r.y(), None
        del self.layers[index]
        self.active = index - 1
        self.touch()

    def flatten(self):
        img = self.composite()
        self.layers = [Layer("Background", img)]
        self.active = 0
        self.frames = []
        self.current_frame = 0
        self.touch()

    def composite(self, layers=None, states=None, scale=1.0):
        """Merge visible layers. `states` = {uid: state} overrides (used to render other animation frames)."""
        w, h = max(1, round(self.width * scale)), max(1, round(self.height * scale))
        img = blank_image(w, h)
        p = QPainter(img)
        if scale != 1.0:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.scale(w / self.width, h / self.height)
        for l in (layers if layers is not None else self.layers):
            st = states.get(l.uid) if states else None
            vis, x, y, op = (st.get("v", l.visible), st.get("x", l.x), st.get("y", l.y), st.get("o", l.opacity)) \
                if st else (l.visible, l.x, l.y, l.opacity)
            if not vis or op <= 0:
                continue
            p.setOpacity(op)
            p.setCompositionMode(BLEND_MODES.get(l.blend, QPainter.CompositionMode_SourceOver))
            p.drawImage(int(x), int(y), l.image)
        p.end()
        return img

    def crop(self, rect):
        rect = rect.normalized()
        if rect.width() < 1 or rect.height() < 1:
            return
        self.map_positions(lambda l, x, y: (x - rect.x(), y - rect.y()))
        self.width, self.height = rect.width(), rect.height()
        self.touch()

    def topmost_layer_at(self, x, y):
        for i in range(len(self.layers) - 1, -1, -1):
            l = self.layers[i]
            if l.visible and l.alpha_at(x, y) > 10:
                return i
        return None

    # ================================================================ positions in every frame
    def map_positions(self, fn):
        """Apply fn(layer, x, y) -> (x, y) to every layer, in the live view and in every animation frame.
        Call BEFORE changing layer image sizes (fn may use the layer's current size)."""
        self.capture_frame()
        by_uid = {l.uid: l for l in self.layers}
        for f in self.frames:
            for uid, st in f["states"].items():
                l = by_uid.get(uid)
                if l is not None:
                    st["x"], st["y"] = (int(round(v)) for v in fn(l, st["x"], st["y"]))
        for l in self.layers:
            l.x, l.y = (int(round(v)) for v in fn(l, l.x, l.y))

    def shift_layer_everywhere(self, layer, dx, dy):
        """Move one layer by (dx, dy) in the live view and in every frame (e.g. after it is resized)."""
        self.capture_frame()
        for f in self.frames:
            st = f["states"].get(layer.uid)
            if st:
                st["x"] = int(round(st["x"] + dx))
                st["y"] = int(round(st["y"] + dy))
        layer.x, layer.y = int(round(layer.x + dx)), int(round(layer.y + dy))

    # ================================================================ animation
    @property
    def animated(self):
        return len(self.frames) > 0

    def _live_states(self):
        return {l.uid: l.state() for l in self.layers}

    def capture_frame(self):
        """Store the layers' current visibility/position/opacity into the current frame."""
        if not self.frames:
            return
        self.current_frame = max(0, min(self.current_frame, len(self.frames) - 1))
        live = self._live_states()
        if live != self.frames[self.current_frame]["states"]:
            self.frames[self.current_frame]["states"] = live
            self.content_version += 1
            self.dirty = True

    def apply_frame(self, i):
        f = self.frames[i]
        for l in self.layers:
            st = f["states"].get(l.uid)
            if st:
                l.set_state(st)
        self.version += 1

    def go_to_frame(self, i, capture=True):
        if not self.frames:
            return
        if capture:
            self.capture_frame()
        self.current_frame = max(0, min(i, len(self.frames) - 1))
        self.apply_frame(self.current_frame)

    def start_animation(self, delay=0.2):
        if not self.frames:
            self.frames = [{"delay": delay, "states": self._live_states()}]
            self.current_frame = 0
            self.touch()

    def add_frame(self):
        """Duplicate the current frame right after it and go to the copy."""
        if not self.frames:
            self.start_animation()
        self.capture_frame()
        f = copy.deepcopy(self.frames[self.current_frame])
        self.frames.insert(self.current_frame + 1, f)
        self.current_frame += 1
        self.apply_frame(self.current_frame)
        self.touch()

    def duplicate_frame_with_layers(self):
        """New frame after the current one that shows its OWN copies of the layers in this frame, so it can be
        painted / edited without changing the original frame (flip-book style). A bottom layer that shows in
        every frame is treated as a shared background and isn't copied. Returns how many layers were copied."""
        if not self.frames:
            self.start_animation()
        self.capture_frame()
        cur = self.frames[self.current_frame]
        bottom = self.layers[0] if self.layers else None
        shared = bottom is not None and len(self.layers) > 1 and all(
            f["states"].get(bottom.uid, {}).get("v", bottom.visible) for f in self.frames)
        showing = [l for l in self.layers
                   if cur["states"].get(l.uid, l.state()).get("v") and cur["states"].get(l.uid, l.state()).get("o", 1) > 0
                   and not (shared and l is bottom)]
        new = copy.deepcopy(cur)
        n = len(self.frames) + 1
        top = None
        for l in showing:
            c = l.clone(new_uid=True)
            c.name = "%s (frame %d)" % (l.name.split(" (frame ")[0], self.current_frame + 2)
            c.locked = False
            self.layers.insert(self.layers.index(l) + 1, c)
            st = dict(cur["states"].get(l.uid, l.state()))
            for f in self.frames:  # the copy is hidden in every existing frame
                f["states"][c.uid] = dict(f["states"].get(l.uid, st), v=False)
            new["states"][c.uid] = dict(st, v=True)
            new["states"][l.uid] = dict(st, v=False)  # ...and the original is hidden in the new frame
            top = c
        self.frames.insert(self.current_frame + 1, new)
        self.current_frame += 1
        self.apply_frame(self.current_frame)
        if top is not None:
            self.active = self.layers.index(top)
        self.touch()
        return len(showing)

    def delete_frames(self, indices):
        self.capture_frame()
        keep = [f for i, f in enumerate(self.frames) if i not in set(indices)]
        self.frames = keep
        if not keep:
            self.current_frame = 0
        else:
            self.current_frame = max(0, min(min(indices), len(keep) - 1))
            self.apply_frame(self.current_frame)
        self.touch()

    def move_frame(self, i, delta):
        j = i + delta
        if 0 <= i < len(self.frames) and 0 <= j < len(self.frames):
            self.capture_frame()
            self.frames[i], self.frames[j] = self.frames[j], self.frames[i]
            self.current_frame = j
            self.apply_frame(j)
            self.touch()

    def reverse_frames(self, indices=None):
        self.capture_frame()
        idx = sorted(indices) if indices and len(indices) > 1 else list(range(len(self.frames)))
        sub = [self.frames[i] for i in idx][::-1]
        for k, i in enumerate(idx):
            self.frames[i] = sub[k]
        self.apply_frame(self.current_frame)
        self.touch()

    def set_delays(self, indices, delay):
        for i in indices:
            if 0 <= i < len(self.frames):
                self.frames[i]["delay"] = max(0.0, float(delay))
        self.touch()

    def tween(self, a, b, steps, position=True, opacity=True):
        """Insert `steps` in-between frames from frame a to frame b (b may be before a, or wrap to frame 0)."""
        self.capture_frame()
        fa, fb = self.frames[a], self.frames[b]
        uids = set(fa["states"]) | set(fb["states"])
        new = []
        for k in range(1, steps + 1):
            t = k / (steps + 1)
            states = {}
            for uid in uids:
                sa = fa["states"].get(uid) or fb["states"].get(uid)
                sb = fb["states"].get(uid) or sa
                va, vb = sa["v"], sb["v"]
                oa = sa["o"] if va else 0.0
                ob = sb["o"] if vb else 0.0
                st = {"v": va or vb,
                      "x": round(sa["x"] + (sb["x"] - sa["x"]) * t) if position else sa["x"],
                      "y": round(sa["y"] + (sb["y"] - sa["y"]) * t) if position else sa["y"],
                      "o": round(oa + (ob - oa) * t, 4) if opacity else (sa["o"] if va else sb["o"])}
                if not opacity and va != vb:
                    st["v"] = va if t < 0.5 else vb
                states[uid] = st
            new.append({"delay": fa["delay"], "states": states})
        insert_at = a + 1
        self.frames[insert_at:insert_at] = new
        self.current_frame = insert_at
        self.apply_frame(self.current_frame)
        self.touch()
        return len(new)

    def frames_from_layers(self, keep_bottom=True, delay=0.2):
        """One frame per layer (classic flip-book). Optionally keep the bottom layer visible in every frame."""
        layers = self.layers[1:] if keep_bottom and len(self.layers) > 1 else self.layers
        self.frames = []
        for l in layers:
            states = {}
            for o in self.layers:
                st = o.state()
                st["v"] = (o is l) or (keep_bottom and o is self.layers[0])
                states[o.uid] = st
            self.frames.append({"delay": delay, "states": states})
        self.current_frame = 0
        self.apply_frame(0)
        self.touch()

    def frame_states(self, i):
        if i == self.current_frame:
            return self._live_states()
        return self.frames[i]["states"]

    def render_frame(self, i, scale=1.0):
        if not self.frames:
            return self.composite(scale=scale)
        return self.composite(states=self.frame_states(i), scale=scale)

    def total_duration(self):
        return sum(max(f["delay"], 0.0) for f in self.frames)
