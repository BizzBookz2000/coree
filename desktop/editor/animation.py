"""Animation export / import: animated GIF, WEBP, APNG, videos (via FFmpeg) and frame sequences."""
import os
import re
import shutil
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageSequence

from PySide6.QtGui import QColor

from . import imageops

# ----------------------------------------------------------------------------- formats
# key: (menu label, extension, kind, keeps transparency)
ANIM_FORMATS = [
    ("gif",     "Animated GIF (.gif)",                         ".gif",  "image", True),
    ("webp",    "Animated WEBP (.webp)",                       ".webp", "image", True),
    ("apng",    "Animated PNG / APNG (.png)",                  ".png",  "image", True),
    ("mp4",     "MP4 video - H.264 (.mp4)",                    ".mp4",  "video", False),
    ("mov",     "MOV video - H.264 (.mov)",                    ".mov",  "video", False),
    ("prores",  "MOV video - ProRes 4444, keeps transparency", ".mov",  "video", True),
    ("webm",    "WEBM video - VP9, keeps transparency",        ".webm", "video", True),
    ("m4v",     "M4V video - H.264 (.m4v)",                    ".m4v",  "video", False),
    ("mkv",     "MKV video - H.264 (.mkv)",                    ".mkv",  "video", False),
    ("avi",     "AVI video - Motion JPEG (.avi)",              ".avi",  "video", False),
    ("seq_png", "PNG frame sequence (folder)",                 ".png",  "sequence", True),
    ("seq_jpg", "JPG frame sequence (folder)",                 ".jpg",  "sequence", False),
]
FORMAT_BY_KEY = {f[0]: f for f in ANIM_FORMATS}
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}
VIDEO_OPEN_FILTER = "Videos (*.mp4 *.mov *.m4v *.mkv *.avi *.webm *.wmv *.flv *.mpg *.mpeg *.3gp);;All files (*)"


def key_for_extension(ext):
    """Default animation format for a file extension typed in a Save dialog."""
    return {".gif": "gif", ".webp": "webp", ".mp4": "mp4", ".mov": "mov", ".m4v": "m4v",
            ".mkv": "mkv", ".avi": "avi", ".webm": "webm"}.get(ext.lower())


# ----------------------------------------------------------------------------- ffmpeg
_FFMPEG = None
_ENCODERS = None
_AENCODERS = None


def find_ffmpeg():
    """The FFmpeg bundled with the app (imageio-ffmpeg), else one installed on the computer."""
    global _FFMPEG
    if _FFMPEG and os.path.exists(_FFMPEG):
        return _FFMPEG
    exe = None
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = None
    if not exe or not os.path.exists(exe):
        exe = shutil.which("ffmpeg")
        for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg"):
            if not exe and os.path.exists(cand):
                exe = cand
    if exe and sys.platform != "win32":
        try:  # bundled binaries can lose their 'executable' flag when packaged
            if not os.access(exe, os.X_OK):
                os.chmod(exe, 0o755)
        except Exception:
            pass
    _FFMPEG = exe
    return exe


def _popen_kwargs():
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}  # CREATE_NO_WINDOW: no black console flashing up
    return {}


def encoders():
    global _ENCODERS, _AENCODERS
    if _ENCODERS is None:
        exe = find_ffmpeg()
        _ENCODERS = set()
        _AENCODERS = set()
        if exe:
            try:
                out = subprocess.run([exe, "-hide_banner", "-encoders"], capture_output=True, text=True,
                                     timeout=20, **_popen_kwargs()).stdout
                for line in out.splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[0].startswith("V"):
                        _ENCODERS.add(parts[1])
                    elif len(parts) >= 2 and parts[0].startswith("A"):
                        _AENCODERS.add(parts[1])
            except Exception:
                pass
    return _ENCODERS


def _codec_args(key, quality):
    """ffmpeg output arguments for a video format, using the best encoder this FFmpeg has."""
    enc = encoders()
    crf = int(round(35 - quality * 0.17))  # quality 0..100 -> CRF ~35..18
    # Standard HD colors (BT.709), labelled in the file so every player shows them right (unlabelled video
    # converted with the old SD formula looked washed out / off in many players).
    tags = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
    even = ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709:out_range=tv"] + tags
    h264 = (["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p"] if "libx264" in enc
            else ["-c:v", "mpeg4", "-q:v", str(max(2, int(round(12 - quality / 10)))), "-pix_fmt", "yuv420p"])
    if key in ("mp4", "m4v"):
        return even + h264 + ["-movflags", "+faststart"]
    if key == "mov":
        return even + h264 + ["-movflags", "+faststart"]
    if key == "mkv":
        return even + h264
    if key == "avi":
        return ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"] + \
            ["-c:v", "mjpeg", "-q:v", str(max(2, int(round(12 - quality / 10)))), "-pix_fmt", "yuvj420p"]
    if key == "prores":
        codec = "prores_ks" if "prores_ks" in enc else "prores_aw"
        return ["-vf", "scale=out_color_matrix=bt709:out_range=tv"] + tags + \
            ["-c:v", codec, "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-vendor", "apl0"]
    if key == "webm":
        codec = "libvpx-vp9" if "libvpx-vp9" in enc else "libvpx"
        return even + ["-c:v", codec, "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", str(crf + 8),
                       "-auto-alt-ref", "0", "-row-mt", "1"]
    raise ValueError("Unknown video format " + key)


def audio_encoders():
    encoders()
    return _AENCODERS or set()


def _audio_args(key):
    """ffmpeg arguments for the sound track of a video format."""
    aenc = audio_encoders()
    if key == "webm":
        return ["-c:a", "libopus", "-b:a", "160k"] if "libopus" in aenc else ["-c:a", "libvorbis", "-q:a", "5"]
    if key in ("avi", "prores"):
        return ["-c:a", "pcm_s16le"]
    return ["-c:a", "aac", "-b:a", "192k"]


def loop_frames_to(frames, seconds):
    """Repeat the frames (image, delay) until they last `seconds`; the last one is shortened to end exactly there."""
    if not frames or sum(max(d, 0.0) for _, d in frames) <= 0:
        return frames
    out, t = [], 0.0
    while t < seconds - 1e-6:
        for img, d in frames:
            d = max(d, 0.0)
            if d <= 0:
                continue
            if t + d >= seconds - 1e-6:
                out.append((img, seconds - t))
                return out
            out.append((img, d))
            t += d
    return out


def video_seconds(frames, fps, repeat=1):
    """Exact length of the exported video (frames are rounded to whole video frames)."""
    if getattr(frames, "streaming", False):
        return len(frames) / float(fps)
    t, prev, n = 0.0, 0, 0
    for _, d in frames:
        t += max(d, 0.0)
        end = max(prev + 1, int(round(t * fps)))
        n += end - prev
        prev = end
    return n * max(1, repeat) / float(fps)


# ----------------------------------------------------------------------------- frame helpers
def collect_frames(doc, scale=1.0, still_seconds=3.0):
    """[(QImage, delay_seconds)] for the whole animation (or the single image if not animated)."""
    if not doc.animated:
        return [(doc.composite(scale=scale), still_seconds)]
    doc.capture_frame()
    return [(doc.render_frame(i, scale=scale), f["delay"]) for i, f in enumerate(doc.frames)]


def _rgba(img):
    return imageops.qimage_to_rgba(img)


def _flatten_rgba(arr, bg):
    c = QColor(bg)
    a = arr[:, :, 3:4].astype(np.float32) / 255.0
    rgb = arr[:, :, :3].astype(np.float32) * a + np.array([c.red(), c.green(), c.blue()], np.float32) * (1 - a)
    return np.dstack([rgb.astype(np.uint8), np.full(arr.shape[:2], 255, np.uint8)])


def _ms(delay, minimum):
    return max(minimum, int(round(delay * 1000)))


def _gif_frame(arr):
    """RGBA array -> palette image; transparent pixels use index 255 (never used by real colors)."""
    pil = Image.fromarray(arr, "RGBA")
    alpha = arr[:, :, 3]
    flat = Image.new("RGB", pil.size, (255, 255, 255))
    flat.paste(pil, mask=pil.getchannel("A"))
    pal = flat.quantize(colors=255, method=Image.Quantize.MAXCOVERAGE, dither=Image.Dither.FLOYDSTEINBERG)
    idx = np.asarray(pal).copy()
    idx[alpha < 128] = 255
    out = Image.fromarray(idx, "P")
    p = pal.getpalette()[:765]
    out.putpalette(p + [0] * (768 - len(p)))
    return out


# ----------------------------------------------------------------------------- exporters
def export_animation(frames, path, key, loop=0, fps=30, repeat=1, background="#ffffff", quality=85,
                     progress=None, audio_wav=None):
    """Write frames [(QImage, delay)] to `path` in format `key`. progress(done, total) -> False cancels.
    loop: 0 = forever, N = play N times (GIF/WEBP/APNG). repeat: how many times a video plays the sequence."""
    kind = FORMAT_BY_KEY[key][3]
    alpha_ok = FORMAT_BY_KEY[key][4]
    total = len(frames)

    def tick(i):
        if progress is not None and progress(i, total) is False:
            raise InterruptedError("Cancelled")

    if kind == "sequence":
        os.makedirs(path, exist_ok=True)
        ext = FORMAT_BY_KEY[key][2]
        digits = max(4, len(str(total)))
        for i, (img, _) in enumerate(frames):
            tick(i)
            arr = _rgba(img)
            name = os.path.join(path, "frame_%0*d%s" % (digits, i + 1, ext))
            if alpha_ok:
                Image.fromarray(arr, "RGBA").save(name, "PNG")
            else:
                Image.fromarray(_flatten_rgba(arr, background)[:, :, :3], "RGB").save(name, "JPEG", quality=quality)
        tick(total)
        return path

    if kind == "image":
        pils = []
        for i, (img, _) in enumerate(frames):
            tick(i)
            arr = _rgba(img)
            pils.append(_gif_frame(arr) if key == "gif" else Image.fromarray(arr, "RGBA"))
        durations = [_ms(d, 20 if key == "gif" else 10) for _, d in frames]
        first, rest = pils[0], pils[1:]
        if key == "gif":
            kw = dict(save_all=True, append_images=rest, duration=durations, disposal=2, transparency=255,
                      optimize=False)
            if loop == 0:
                kw["loop"] = 0
            elif loop > 1:
                kw["loop"] = loop - 1  # GIF counts *extra* plays
            first.save(path, "GIF", **kw)
        elif key == "webp":
            first.save(path, "WEBP", save_all=True, append_images=rest, duration=durations, loop=loop,
                       quality=quality, method=4)
        else:  # apng
            first.save(path, "PNG", save_all=True, append_images=rest, duration=durations, loop=loop,
                       disposal=1, blend=0)
        tick(total)
        return path

    # ---- video
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("Video export needs FFmpeg, which was not found.\n"
                           "Rebuild the app with build.bat / build.command (it bundles FFmpeg), "
                           "or install FFmpeg on this computer.")
    w, h = frames[0][0].width(), frames[0][0].height()
    pix_in = "rgba"
    cmd = [exe, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", pix_in,
           "-s", "%dx%d" % (w, h), "-r", str(fps), "-i", "-"]
    if audio_wav:
        cmd += ["-i", audio_wav, "-map", "0:v", "-map", "1:a"]
    cmd += _codec_args(key, quality)
    if audio_wav:
        cmd += _audio_args(key) + ["-shortest"]
    cmd += [path]
    # frames per image from the running total, so rounding never drifts the overall timing
    streaming = getattr(frames, "streaming", False)
    counts, t, prev = [], 0.0, 0
    if streaming:  # one picture per video frame, made on demand
        counts = [1] * len(frames)
        repeat = 1
    else:
        for _, d in frames:
            t += max(d, 0.0)
            end = max(prev + 1, int(round(t * fps)))
            counts.append(end - prev)
            prev = end
    total_frames = sum(counts) * max(1, repeat)
    errlog = tempfile.TemporaryFile()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errlog, **_popen_kwargs())
    done = 0
    try:
        cache = {}
        for r in range(max(1, repeat)):
            for i, n in enumerate(counts):
                if progress is not None and progress(done, total_frames) is False:
                    raise InterruptedError("Cancelled")
                if streaming:
                    arr = _rgba(frames[i][0])
                    if not alpha_ok:
                        arr = _flatten_rgba(arr, background)
                    proc.stdin.write(arr.tobytes())
                    done += 1
                    continue
                img = frames[i][0]
                if i not in cache:
                    arr = _rgba(img)
                    if not alpha_ok:
                        arr = _flatten_rgba(arr, background)
                    cache[i] = arr.tobytes()
                data = cache[i]
                for _ in range(n):
                    proc.stdin.write(data)
                    done += 1
        proc.stdin.close()
        code = proc.wait()
    except (BrokenPipeError, OSError):
        proc.kill()
        proc.wait()
        code = -1
    except InterruptedError:
        proc.kill()
        proc.wait()
        try:
            os.remove(path)
        except OSError:
            pass
        raise
    if code != 0:
        errlog.seek(0)
        msg = errlog.read().decode("utf-8", "replace").strip()[-1500:]
        raise RuntimeError("FFmpeg could not write the video.\n\n" + (msg or "Unknown error (code %s)" % code))
    if progress is not None:
        progress(total_frames, total_frames)
    return path


# ----------------------------------------------------------------------------- importers
def read_animated_image(path):
    """Frames of an animated GIF / WEBP / APNG as [(QImage, delay)], plus loop count. None if not animated."""
    try:
        im = Image.open(path)
    except Exception:
        return None
    n = getattr(im, "n_frames", 1)
    if n <= 1:
        return None
    frames = []
    for fr in ImageSequence.Iterator(im):
        delay = fr.info.get("duration", im.info.get("duration", 100)) or 100
        frames.append((imageops.pil_to_qimage(fr.convert("RGBA")), delay / 1000.0))
    loop = im.info.get("loop", 0)
    if path.lower().endswith(".gif") and loop:
        loop += 1  # GIF stores extra plays
    elif path.lower().endswith(".gif") and "loop" not in im.info:
        loop = 1
    return frames, int(loop or 0)


def probe_video(path):
    """(width, height, fps, seconds) of a video, read from FFmpeg's info output."""
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("Opening videos needs FFmpeg, which was not found.")
    out = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True, timeout=60,
                         **_popen_kwargs()).stderr
    m = re.search(r"Stream #.*Video:.*?(\d{2,5})x(\d{2,5})", out)
    if not m:
        raise RuntimeError("This file doesn't contain a video FFmpeg can read.")
    w, h = int(m.group(1)), int(m.group(2))
    rot = re.search(r"rotat(?:e|ion of)\s*:?\s*(-?\d+)", out)
    if rot and abs(int(rot.group(1))) % 180 == 90:
        w, h = h, w
    fm = re.search(r"([\d.]+) fps", out)
    fps = float(fm.group(1)) if fm else 30.0
    dm = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
    secs = int(dm.group(1)) * 3600 + int(dm.group(2)) * 60 + float(dm.group(3)) if dm else 0.0
    return w, h, fps, secs


def _has_filter(name):
    exe = find_ffmpeg()
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True, timeout=20,
                             **_popen_kwargs()).stdout
        return (" %s " % name) in out
    except Exception:
        return False


def _to_srgb_filter(path, w, h):
    """FFmpeg filter that turns any video into normal screen colors at w x h.
    Phones record HDR (HLG / HDR10) by default; converting it without this looks grey and washed out ("ashy")."""
    exe = find_ffmpeg()
    info = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True, timeout=60,
                          **_popen_kwargs()).stderr
    m = re.search(r"Stream #.*Video:(.*)", info)
    line = m.group(1) if m else ""
    hlg, pq = "arib-std-b67" in line, "smpte2084" in line
    if (hlg or pq) and _has_filter("zscale"):
        if hlg:   # HLG is built to map straight onto normal screens
            conv = "zscale=t=iec61966-2-1:p=bt709:m=gbr:r=pc"
        else:     # HDR10 needs its brightness range squeezed down
            conv = ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=mobius:desat=0,"
                    "zscale=t=iec61966-2-1:m=gbr:r=pc")
        return "%s,format=gbrp,scale=%d:%d" % (conv, w, h)
    # normal video: use the colour formula the file says it was made with (HD = BT.709)
    size = re.search(r"(\d{2,5})x(\d{2,5})", line)
    src_h = int(size.group(2)) if size else h
    matrix = "bt709" if ("bt709" in line or "bt2020" in line or src_h >= 600) else "bt601"
    if "bt470bg" in line or "smpte170m" in line:
        matrix = "bt601"
    rng = "pc" if ("yuvj" in line or "(pc" in line) else "tv"
    return "scale=%d:%d:in_color_matrix=%s:in_range=%s" % (w, h, matrix, rng)


def read_video_frames(path, fps=10, max_frames=150, max_width=960, start=0.0, progress=None):
    """Decode a video into [(QImage, delay)] at `fps`, scaled to at most max_width."""
    exe = find_ffmpeg()
    w, h, _, _ = probe_video(path)
    if w > max_width:
        h = int(round(h * max_width / w))
        w = max_width
    w -= w % 2
    h -= h % 2
    cmd = [exe, "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", "%.3f" % start]
    cmd += ["-i", path, "-an", "-vf", "fps=%s,%s" % (fps, _to_srgb_filter(path, w, h)), "-frames:v", str(max_frames),
            "-f", "rawvideo", "-pix_fmt", "rgba", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_popen_kwargs())
    size = w * h * 4
    frames = []
    try:
        while len(frames) < max_frames:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            arr = np.frombuffer(buf, np.uint8).reshape(h, w, 4)
            frames.append((imageops.rgba_to_qimage(arr), 1.0 / fps))
            if progress is not None and progress(len(frames), max_frames) is False:
                break
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    if not frames:
        raise RuntimeError("No frames could be read from this video.")
    return frames
