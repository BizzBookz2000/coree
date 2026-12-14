"""Audio strip helpers: decode sound files with the bundled FFmpeg, draw waveforms, mix clips with
volume and fades, and write the mix as a WAV for preview playback and for video export."""
import os
import subprocess
import tempfile
import wave

import numpy as np

from . import animation

RATE = 44100
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".aif", ".aiff", ".wma",
              ".caf", ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
AUDIO_FILTER = ("Audio (*.mp3 *.wav *.m4a *.aac *.ogg *.opus *.flac *.aif *.aiff *.wma *.caf);;"
                "Sound from a video (*.mp4 *.mov *.m4v *.webm *.mkv *.avi);;All files (*)")

_PCM = {}    # sid -> float32 array [n, 2]
_PEAKS = {}  # sid -> float32 array of peak levels, PEAK_RATE per second
PEAK_RATE = 200


def decode(data, ext):
    """Sound file bytes -> float32 stereo samples [n, 2] at RATE."""
    exe = animation.find_ffmpeg()
    if not exe:
        raise RuntimeError("Audio needs FFmpeg, which was not found.")
    fd, tmp = tempfile.mkstemp(suffix=ext or ".bin")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        r = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", tmp, "-vn", "-ac", "2", "-ar", str(RATE),
                            "-f", "f32le", "-"], capture_output=True, timeout=600, **animation._popen_kwargs())
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    pcm = np.frombuffer(r.stdout, np.float32)
    if pcm.size < 2:
        msg = r.stderr.decode("utf-8", "replace").strip()[-400:]
        raise RuntimeError("No sound could be read from this file." + ("\n\n" + msg if msg else ""))
    return pcm[: pcm.size // 2 * 2].reshape(-1, 2)


def pcm_for(doc, sid):
    if sid not in _PCM:
        src = doc.audio_sources[sid]
        _PCM[sid] = decode(src["data"], src["ext"])
    return _PCM[sid]


def duration_of(doc, sid):
    return len(pcm_for(doc, sid)) / RATE


def peaks_for(doc, sid):
    if sid not in _PEAKS:
        pcm = pcm_for(doc, sid)
        step = RATE // PEAK_RATE
        n = len(pcm) // step
        mono = np.abs(pcm[: n * step]).max(axis=1)
        _PEAKS[sid] = mono.reshape(n, step).max(axis=1) if n else np.zeros(1, np.float32)
    return _PEAKS[sid]


def read_file(path):
    """(name, ext, bytes, seconds) for a sound file, checking that it decodes."""
    with open(path, "rb") as f:
        data = f.read()
    ext = os.path.splitext(path)[1].lower()
    pcm = decode(data, ext)
    return os.path.basename(path), ext, data, len(pcm) / RATE


def extract_from_video(path, start, seconds):
    """Sound track of a video between start and start+seconds as M4A bytes, or None if it has no sound."""
    exe = animation.find_ffmpeg()
    if not exe:
        return None
    fd, tmp = tempfile.mkstemp(suffix=".m4a")
    os.close(fd)
    try:
        cmd = [exe, "-y", "-hide_banner", "-loglevel", "error"]
        if start > 0:
            cmd += ["-ss", "%.3f" % start]
        cmd += ["-i", path, "-t", "%.3f" % seconds, "-vn", "-ac", "2", "-ar", str(RATE), "-c:a", "aac",
                "-b:a", "192k", tmp]
        r = subprocess.run(cmd, capture_output=True, timeout=600, **animation._popen_kwargs())
        if r.returncode != 0 or os.path.getsize(tmp) < 1000:
            return None
        with open(tmp, "rb") as f:
            return f.read()
    except Exception:
        return None
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def clip_samples(doc, c, end=None):
    """One clip with looping, volume and fades applied -> float32 [n, 2]. `end` = timeline end for clips that
    loop until the end."""
    pcm = pcm_for(doc, c["src"])
    a = int(round(c["in"] * RATE))
    b = int(round(c["out"] * RATE))
    seg = pcm[max(0, a): max(0, min(b, len(pcm)))]
    if c.get("loop") and len(seg):
        total = int(round(doc.clip_length(c, end) * RATE))
        lf = c.get("loop_from")
        la = int(round((c["in"] if lf is None else lf) * RATE))
        rep = pcm[max(0, min(la, b - 1)): max(0, min(b, len(pcm)))]
        if total > len(seg) and len(rep):
            need = total - len(seg)
            seg = np.concatenate([seg, np.tile(rep, (need // len(rep) + 1, 1))[:need]])
        else:
            seg = seg[:total]
    seg = seg.copy()
    n = len(seg)
    if n == 0:
        return seg
    seg *= float(c.get("gain", 1.0))
    fi = int(c.get("fade_in", 0) * RATE)
    fo = int(c.get("fade_out", 0) * RATE)
    if fi > 0:
        k = min(fi, n)
        seg[:k] *= (np.arange(k, dtype=np.float32) / fi)[:, None]
    if fo > 0:
        k = min(fo, n)
        seg[n - k:] *= (np.arange(k, 0, -1, dtype=np.float32) / fo)[:, None]
    return seg


def mix(doc, seconds):
    """Mix every clip into one stereo track `seconds` long; the sound runs straight through while the frames loop.
    Clips past the end are cut; clips that loop until the end fill up to it."""
    n = max(1, int(round(seconds * RATE)))
    out = np.zeros((n, 2), np.float32)
    for c in doc.audio_clips:
        if c.get("mute") or c["src"] not in doc.audio_sources:
            continue
        try:
            seg = clip_samples(doc, c, seconds)
        except Exception:
            continue
        s = int(round(c["start"] * RATE))
        if s >= n or len(seg) == 0:
            continue
        seg = seg[: n - s]
        out[s: s + len(seg)] += seg
    np.clip(out, -1.0, 1.0, out=out)
    return out


def has_audio(doc):
    return any(not c.get("mute") and c["src"] in doc.audio_sources for c in doc.audio_clips)


def write_wav(path, samples):
    data = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    return path


def mix_to_wav(doc, seconds, path=None):
    if path is None:
        fd, path = tempfile.mkstemp(suffix=".wav", prefix="coree_mix_")
        os.close(fd)
    return write_wav(path, mix(doc, seconds))


def forget(sid=None):
    """Drop cached samples (all, or one source)."""
    if sid is None:
        _PCM.clear()
        _PEAKS.clear()
    else:
        _PCM.pop(sid, None)
        _PEAKS.pop(sid, None)
