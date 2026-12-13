"""Build helper: prints the path of the FFmpeg program that comes with imageio-ffmpeg (bundled into the app)."""
import glob
import os
import sys

try:
    import imageio_ffmpeg
except ImportError:
    sys.exit(1)
found = glob.glob(os.path.join(os.path.dirname(imageio_ffmpeg.__file__), "binaries", "ffmpeg*"))
found = [f for f in found if not f.endswith((".md", ".py", ".txt"))]
if not found:
    sys.exit(1)
print(found[0])
