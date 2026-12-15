"""Video strip: imported videos as clips on the timeline, drawn under the layers with transitions.

Preview uses a small JPEG "proxy" of each video (fast to scrub and play); export reads the original at full
quality with FFmpeg, one frame after another."""
import io
import os
import subprocess
import tempfile
from collections import OrderedDict

import numpy as np
from PIL import Image
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QColor

from . import animation, imageops

PROXY_FPS = 24
PROXY_MAX = 640
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".wmv", ".mpg", ".mpeg", ".3gp", ".mts", ".m2ts",
              ".flv", ".ogv"}
VIDEO_FILTER = "Videos (*.mp4 *.mov *.m4v *.mkv *.webm *.avi *.wmv *.mpg *.mpeg *.3gp *.mts *.m2ts *.flv *.ogv);;" \
               "All files (*)"
TRANSITIONS = [("none", "None"), ("fade", "Fade (black)"), ("dissolve", "Dissolve"), ("wipe", "Wipe"),
               ("slide", "Slide"), ("zoom", "Zoom")]
TRANSITION_NAMES = dict(TRANSITIONS)

_paths = {}     # sid -> temp file holding the original video
_proxy = {}     # sid -> {"fps", "w", "h", "frames": [jpeg bytes]}
_decoded = OrderedDict()   # (sid, index) -> QImage, small LRU


def source_path(doc, sid):
    """The original video as a file FFmpeg can read (written once to a temp file)."""
    p = _paths.get(sid)
    if p and os.path.exists(p):
        return p
    src = doc.video_sources[sid]
    fd, p = tempfile.mkstemp(suffix=src.get("ext") or ".mp4", prefix="coree_video_")
    with os.fdopen(fd, "wb") as f:
        f.write(src["data"])
    _paths[sid] = p
    return p


def read_info(path):
    """(width, height, fps, seconds)."""
    return animation.probe_video(path)


def has_proxy(sid):
    return sid in _proxy


def build_proxy(doc, sid, progress=None):
    """Decode the whole video to small JPEG frames for the preview. progress(done, total) -> False cancels."""
    if sid in _proxy:
        return _proxy[sid]
    src = doc.video_sources[sid]
    path = source_path(doc, sid)
    w, h = src["w"], src["h"]
    s = min(1.0, PROXY_MAX / float(max(w, h)))
    pw, ph = max(2, int(round(w * s)) // 2 * 2), max(2, int(round(h * s)) // 2 * 2)
    exe = animation.find_ffmpeg()
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-i", path, "-an", "-vf",
           "fps=%d,%s" % (PROXY_FPS, animation._to_srgb_filter(path, pw, ph)), "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **animation._popen_kwargs())
    size = pw * ph * 3
    total = max(1, int(src["dur"] * PROXY_FPS))
    frames = []
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            b = io.BytesIO()
            Image.frombuffer("RGB", (pw, ph), buf, "raw", "RGB", 0, 1).save(b, "JPEG", quality=82)
            frames.append(b.getvalue())
            if progress is not None and progress(len(frames), total) is False:
                raise InterruptedError("Cancelled")
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    if not frames:
        raise RuntimeError("No pictures could be read from this video.")
    _proxy[sid] = {"fps": PROXY_FPS, "w": pw, "h": ph, "frames": frames}
    return _proxy[sid]


def proxy_frame(sid, src_t):
    px = _proxy.get(sid)
    if not px:
        return None
    i = max(0, min(len(px["frames"]) - 1, int(src_t * px["fps"] + 1e-6)))
    key = (sid, i)
    img = _decoded.get(key)
    if img is None:
        img = QImage.fromData(px["frames"][i], "JPG")
        _decoded[key] = img
        if len(_decoded) > 96:
            _decoded.popitem(last=False)
    else:
        _decoded.move_to_end(key)
    return img


def thumb(sid, src_t):
    return proxy_frame(sid, src_t)


def forget(sid=None):
    for k in ([sid] if sid else list(_paths)):
        p = _paths.pop(k, None)
        if p:
            try:
                os.remove(p)
            except OSError:
                pass
        _proxy.pop(k, None)
    _decoded.clear()


# ----------------------------------------------------------------------------- drawing
def clip_len(c):
    return c["out"] - c["in"]


def active_clips(doc, t):
    act = [c for c in doc.video_clips if not c.get("hide") and c["start"] <= t < c["start"] + clip_len(c)
           and c["src"] in doc.video_sources]
    return sorted(act, key=lambda c: c["start"])  # a later clip is drawn on top (overlap = dissolve)


def target_rect(doc, c):
    """Where the video sits on the canvas (document pixels): fit = whole picture visible, fill = cover the canvas."""
    src = doc.video_sources[c["src"]]
    W, H = doc.width, doc.height
    iw, ih = max(1, src["w"]), max(1, src["h"])
    s = (max if c.get("fit") == "fill" else min)(W / iw, H / ih)
    w, h = iw * s, ih * s
    return QRectF((W - w) / 2, (H - h) / 2, w, h)


def _transition(c, ct):
    """(opacity, x offset fraction, scale, wipe (from, to) in 0..1 or None, black overlay 0..1)."""
    L = clip_len(c)
    op, dx, sc, wipe, black = 1.0, 0.0, 1.0, None, 0.0
    for key, entering in (("t_in", True), ("t_out", False)):
        tr = c.get(key) or {}
        typ, dur = tr.get("type", "none"), float(tr.get("dur", 0))
        if typ == "none" or dur <= 0:
            continue
        k = (ct / dur) if entering else ((L - ct) / dur)
        if k >= 1:
            continue
        k = max(0.0, k)
        if typ == "dissolve":
            op *= k
        elif typ == "fade":
            black = max(black, 1 - k)
        elif typ == "slide":
            dx += (1 - k) * (1 if entering else -1)
        elif typ == "zoom":
            sc *= 0.6 + 0.4 * k
            op *= k
        elif typ == "wipe":
            wipe = (0.0, k) if entering else (1 - k, 1.0)
    return op, dx, sc, wipe, black


def draw_clip(p, doc, c, t, img):
    if img is None or img.isNull():
        return
    ct = t - c["start"]
    r = target_rect(doc, c)
    op, dx, sc, wipe, black = _transition(c, ct)
    if op <= 0:
        return
    W, H = doc.width, doc.height
    p.save()
    p.setClipRect(QRectF(0, 0, W, H))
    if wipe is not None:
        p.setClipRect(QRectF(W * wipe[0], 0, W * (wipe[1] - wipe[0]), H), Qt.IntersectClip)
    if sc != 1.0:
        cx, cy = r.center().x(), r.center().y()
        r = QRectF(cx - r.width() * sc / 2, cy - r.height() * sc / 2, r.width() * sc, r.height() * sc)
    r.translate(dx * W, 0)
    p.setOpacity(op)
    p.setRenderHint(p.RenderHint.SmoothPixmapTransform)
    p.drawImage(r, img)
    if black > 0:
        p.setOpacity(black)
        p.fillRect(r, QColor(0, 0, 0))
    p.restore()


def preview_render(p, doc, t):
    """Canvas / thumbnail drawing from the proxies."""
    for c in active_clips(doc, t):
        draw_clip(p, doc, c, t, proxy_frame(c["src"], c["in"] + (t - c["start"])))


# ----------------------------------------------------------------------------- export at full quality
class _Reader:
    """Reads one clip's frames in order at `fps`, at the size it is drawn on the exported picture."""

    def __init__(self, doc, c, fps, scale):
        self.c = c
        self.fps = fps
        r = target_rect(doc, c)
        self.w = max(2, int(round(r.width() * scale)))
        self.h = max(2, int(round(r.height() * scale)))
        path = source_path(doc, c["src"])
        exe = animation.find_ffmpeg()
        cmd = [exe, "-hide_banner", "-loglevel", "error"]
        if c["in"] > 0:
            cmd += ["-ss", "%.4f" % c["in"]]
        cmd += ["-i", path, "-an", "-vf", "fps=%s,%s" % (fps, animation._to_srgb_filter(path, self.w, self.h)),
                "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     **animation._popen_kwargs())
        self.idx = -1
        self.img = None

    def get(self, ct):
        want = int(ct * self.fps + 1e-6)
        size = self.w * self.h * 4
        while self.idx < want:
            buf = self.proc.stdout.read(size)
            if len(buf) < size:
                break  # video ended: keep the last picture
            self.idx += 1
            if self.idx >= want:
                arr = np.frombuffer(buf, np.uint8).reshape(self.h, self.w, 4)
                self.img = imageops.rgba_to_qimage(arr.copy())
        return self.img

    def close(self):
        try:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
        except Exception:
            pass


class ExportRenderer:
    """Swap in for doc.video_render while exporting; reads the originals at full quality."""

    def __init__(self, doc, fps, scale):
        self.doc, self.fps, self.scale = doc, fps, scale
        self.readers = {}

    def __call__(self, p, doc, t):
        live = set()
        for c in active_clips(doc, t):
            rd = self.readers.get(c["id"])
            if rd is None:
                rd = self.readers[c["id"]] = _Reader(doc, c, self.fps, self.scale)
            live.add(c["id"])
            draw_clip(p, doc, c, t, rd.get(t - c["start"]))
        for cid in [k for k in self.readers if k not in live and self._done(k, t)]:
            self.readers.pop(cid).close()

    def _done(self, cid, t):
        c = next((c for c in self.doc.video_clips if c["id"] == cid), None)
        return c is None or t >= c["start"] + clip_len(c)

    def close(self):
        for rd in self.readers.values():
            rd.close()
        self.readers.clear()


class TimelineFrames:
    """The exported picture sequence when there are video clips: one picture every 1/fps seconds, made when
    it's needed (so long videos never sit in memory all at once)."""
    streaming = True

    def __init__(self, doc, fps, scale, seconds):
        self.doc, self.fps, self.scale = doc, fps, scale
        self.seconds = seconds
        self.n = max(1, int(round(seconds * fps)))
        self._last = (None, None)

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        if i < 0:
            i += self.n
        if not 0 <= i < self.n:
            raise IndexError(i)
        if self._last[0] == i:
            return self._last[1]
        t = i / float(self.fps)
        doc = self.doc
        img = doc.render_frame(doc.frame_at_time(t), scale=self.scale, video_t=t) if doc.animated \
            else doc.composite(scale=self.scale, video_t=t)
        out = (img, 1.0 / self.fps)
        self._last = (i, out)
        return out
