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
    video_render = None  # set by the main window: fn(painter, doc, t) draws the video strip at time t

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
        # ---- audio strip: sources hold the original sound files (never change), clips place pieces of them in time
        self.audio_sources = {}   # sid -> {"name": str, "ext": ".mp3", "data": bytes}
        self.audio_clips = []     # [{"id","src","start","in","out","gain","fade_in","fade_out","mute"}] (seconds)
        self.audio_version = 0
        # ---- video strip: clips of imported videos play under the layers (above the bottom layer)
        self.video_sources = {}   # sid -> {"name", "ext", "data": bytes, "w", "h", "fps", "dur"}
        self.video_clips = []     # [{"id","src","start","in","out","fit","t_in":{type,dur},"t_out":{...},"hide","link"}]
        self.video_time = 0.0     # timeline time the canvas shows video at (the playhead)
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
                copy.deepcopy(self.frames), self.current_frame, self.loop, copy.deepcopy(self.audio_clips),
                copy.deepcopy(self.video_clips))

    def _restore(self, snap):
        self.width, self.height, layers, self.active, frames, self.current_frame, self.loop, clips, vclips = snap
        self.layers = [l.clone() for l in layers]
        self.frames = copy.deepcopy(frames)
        self.video_clips = copy.deepcopy(vclips)
        if clips != self.audio_clips:
            self.audio_clips = copy.deepcopy(clips)
            self.audio_version += 1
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

    def move_layer_to(self, index, target):
        """Move layer `index` so it ends up at position `target` (0 = bottom)."""
        target = max(0, min(target, len(self.layers) - 1))
        if 0 <= index < len(self.layers) and index != target:
            l = self.layers.pop(index)
            self.layers.insert(target, l)
            self.active = target
            self.touch()
            return True
        return False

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

    def composite(self, layers=None, states=None, scale=1.0, video_t=-1.0):
        """Merge visible layers. `states` = {uid: state} overrides (used to render other animation frames).
        The video strip is drawn just above the bottom layer at time video_t (-1 = the playhead, None = no video)."""
        if video_t is not None and video_t < 0:
            video_t = self.video_time
        draw_video = video_t is not None and self.video_clips and self.video_render is not None and \
            (layers is None or layers is self.layers)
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
            if draw_video and l is self.layers[0]:
                self._draw_video(p, video_t)
                draw_video = False
        if draw_video:  # bottom layer hidden
            self._draw_video(p, video_t)
        p.end()
        return img

    def _draw_video(self, p, t):
        p.save()
        p.setOpacity(1.0)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        try:
            self.video_render(p, self, t)
        finally:
            p.restore()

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

    def move_frames(self, indices, dest):
        """Drag-and-drop: move the frames at `indices` so they sit before the frame that was at `dest`
        (dest == len(frames) puts them at the end). Returns the new positions of the moved frames."""
        idx = sorted(set(i for i in indices if 0 <= i < len(self.frames)))
        if not idx:
            return []
        self.capture_frame()
        cur = self.frames[self.current_frame]
        moving = [self.frames[i] for i in idx]
        rest = [f for i, f in enumerate(self.frames) if i not in set(idx)]
        at = max(0, min(dest - sum(1 for i in idx if i < dest), len(rest)))
        new = rest[:at] + moving + rest[at:]
        if all(a is b for a, b in zip(new, self.frames)):
            return idx
        self.frames = new
        self.current_frame = next(i for i, f in enumerate(new) if f is cur)
        self.apply_frame(self.current_frame)
        self.touch()
        return list(range(at, at + len(moving)))

    def frame_starts(self):
        """Start time (seconds) of every frame, plus the end time as the last entry."""
        out, t = [], 0.0
        for f in self.frames:
            out.append(t)
            t += max(f["delay"], 0.0)
        out.append(t)
        return out

    def frame_at_time(self, t):
        """Frame showing at timeline time t. Past the end of one pass the frames repeat (loops)."""
        starts = self.frame_starts()
        p = starts[-1]
        if p > 0 and t >= p:
            passes = self.loop if self.loop > 0 else None
            if passes is not None and t >= p * passes:
                return max(0, len(self.frames) - 1)
            t = t % p
        for i in range(len(self.frames)):
            if t < starts[i + 1]:
                return i
        return max(0, len(self.frames) - 1)

    def timeline_end(self):
        """How long everything plays: loop forever = the frames keep repeating until the sound ends;
        play N times = N passes of the frames (sound past that is cut)."""
        p = self.total_duration() if self.animated else 0.0
        if self.loop and self.loop > 0:
            return p * self.loop
        return max(p, self.audio_end(), self.video_end())

    # ---- video strip
    def video_end(self):
        return max([c["start"] + c["out"] - c["in"] for c in self.video_clips if not c.get("hide")] or [0.0])

    def add_video_source(self, name, ext, data, info):
        import uuid
        sid = uuid.uuid4().hex[:12]
        w, h, fps, dur = info
        self.video_sources[sid] = {"name": name, "ext": ext.lower(), "data": data, "w": w, "h": h, "fps": fps,
                                   "dur": dur}
        return sid

    def add_video_clip(self, sid, length, start=0.0, src_in=0.0):
        import uuid
        c = {"id": uuid.uuid4().hex[:10], "src": sid, "start": max(0.0, start), "in": max(0.0, src_in),
             "out": max(0.0, src_in) + max(0.05, length), "fit": "fit",
             "t_in": {"type": "none", "dur": 0.0}, "t_out": {"type": "none", "dur": 0.0}, "hide": False, "link": None}
        self.video_clips.append(c)
        self.touch()
        return c

    def split_video_clip(self, clip, t):
        import uuid
        length = clip["out"] - clip["in"]
        cut = t - clip["start"]
        if cut <= 0.02 or cut >= length - 0.02:
            return None
        right = copy.deepcopy(clip)
        right.update(id=uuid.uuid4().hex[:10], start=t, link=None)
        right["in"] = clip["in"] + cut
        right["t_in"] = {"type": "none", "dur": 0.0}
        right["t_out"]["dur"] = min(right["t_out"]["dur"], length - cut)
        clip["out"] = clip["in"] + cut
        clip["t_out"] = {"type": "none", "dur": 0.0}
        clip["t_in"]["dur"] = min(clip["t_in"]["dur"], cut)
        self.video_clips.insert(self.video_clips.index(clip) + 1, right)
        self.touch()
        return right

    def used_video_sources(self):
        used = {c["src"] for c in self.video_clips}
        return {k: v for k, v in self.video_sources.items() if k in used}

    def clip_length(self, c, end=None):
        """Length of a clip on the timeline. A looping clip repeats until the end of the timeline,
        or for its own set length."""
        base = c["out"] - c["in"]
        if not c.get("loop"):
            return base
        if c.get("len"):
            return max(0.05, c["len"])
        if end is None:
            end = self.timeline_end()
        return max(base, end - c["start"])

    @staticmethod
    def clip_src_time(c, ct):
        """Where in the sound file a looping clip is, ct seconds after the clip starts."""
        base = c["out"] - c["in"]
        if not c.get("loop") or ct < base:
            return c["in"] + ct
        lf = c.get("loop_from")
        lf = c["in"] if lf is None else min(max(0.0, lf), c["out"] - 0.02)
        seg = max(0.02, c["out"] - lf)
        return lf + ((ct - base) % seg)

    # ---- audio
    def audio_changed(self):
        self.audio_version += 1
        self.dirty = True

    def add_audio_source(self, name, ext, data):
        import uuid
        sid = uuid.uuid4().hex[:12]
        self.audio_sources[sid] = {"name": name, "ext": ext.lower(), "data": data}
        return sid

    def add_audio_clip(self, sid, length, start=0.0, src_in=0.0):
        import uuid
        c = {"id": uuid.uuid4().hex[:10], "src": sid, "start": max(0.0, start), "in": max(0.0, src_in),
             "out": max(0.0, src_in) + max(0.01, length), "gain": 1.0, "fade_in": 0.0, "fade_out": 0.0,
             "mute": False, "loop": False, "loop_from": None, "len": None, "link": None}
        self.audio_clips.append(c)
        self.audio_changed()
        return c

    def split_audio_clip(self, clip, t):
        """Split `clip` at timeline time t. Returns the new right-hand clip, or None if t isn't inside it."""
        import uuid
        length = self.clip_length(clip)
        cut = t - clip["start"]
        if cut <= 0.02 or cut >= length - 0.02:
            return None
        if clip.get("loop"):
            # the right part starts where the sound is at that moment and keeps looping from the same loop point
            sp = self.clip_src_time(clip, cut)
            lf = clip["in"] if clip.get("loop_from") is None else clip["loop_from"]
            right = dict(clip, id=uuid.uuid4().hex[:10], start=t, loop_from=lf, link=None,
                         len=(length - cut) if clip.get("len") else None, fade_in=0.0,
                         fade_out=min(clip["fade_out"], length - cut), **{"in": sp})
            if right["out"] - sp < 0.02:  # landed right at a loop seam
                right["in"] = lf
            clip["loop_from"] = lf
            clip["len"] = cut
            clip["fade_out"] = 0.0
            clip["fade_in"] = min(clip["fade_in"], cut)
            self.audio_clips.insert(self.audio_clips.index(clip) + 1, right)
            self.audio_changed()
            return right
        right = dict(clip, id=uuid.uuid4().hex[:10], start=t, link=None, **{"in": clip["in"] + cut})
        right["fade_in"] = 0.0
        right["fade_out"] = min(clip["fade_out"], length - cut)
        clip["out"] = clip["in"] + cut
        clip["fade_out"] = 0.0
        clip["fade_in"] = min(clip["fade_in"], cut)
        self.audio_clips.insert(self.audio_clips.index(clip) + 1, right)
        self.audio_changed()
        return right

    def audio_end(self):
        """End of the sound (clips that loop until the end count once)."""
        return max([c["start"] + self.clip_length(c, 0.0) for c in self.audio_clips if not c.get("mute")] or [0.0])

    def used_audio_sources(self):
        used = {c["src"] for c in self.audio_clips}
        return {k: v for k, v in self.audio_sources.items() if k in used}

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

    def render_frame(self, i, scale=1.0, video_t=None):
        if not self.frames:
            return self.composite(scale=scale, video_t=video_t)
        return self.composite(states=self.frame_states(i), scale=scale, video_t=video_t)

    def total_duration(self):
        return sum(max(f["delay"], 0.0) for f in self.frames)
