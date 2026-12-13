#!/bin/bash
# Refreshes the third-party libraries in app/assets/www/vendor from npm (only needed when upgrading them).
set -euo pipefail
cd "$(dirname "$0")/.."
TMP="$(mktemp -d)"
( cd "$TMP" && npm init -y >/dev/null && npm install --no-audit --no-fund \
    gifenc@1.0.3 upng-js@2.1.0 mp4-muxer@5.1.3 webm-muxer@5.0.3 fflate@0.8.2 \
    @techstark/opencv-js@4.10.0-release.1 utif@3.1.0 pako@1.0.11 lucide-static@0.460.0 >/dev/null )
N="$TMP/node_modules"
V=app/assets/www/vendor
mkdir -p "$V"
cp "$N/gifenc/dist/gifenc.esm.js" "$V/gifenc.js"
cp "$N/mp4-muxer/build/mp4-muxer.mjs" "$V/mp4-muxer.js"
cp "$N/webm-muxer/build/webm-muxer.mjs" "$V/webm-muxer.js"
cp "$N/fflate/esm/browser.js" "$V/fflate.js"
cp "$N/upng-js/UPNG.js" "$V/UPNG.js"
cp "$N/pako/dist/pako.min.js" "$V/pako.min.js"
cp "$N/utif/UTIF.js" "$V/UTIF.js"
cp "$N/@techstark/opencv-js/dist/opencv.js" "$V/opencv.js"
for p in gifenc upng-js mp4-muxer webm-muxer fflate utif pako lucide-static; do
    cp "$N/$p/LICENSE"* "$V/LICENSE-$p.txt" 2>/dev/null || true
done
cp "$N/@techstark/opencv-js/LICENSE" "$V/LICENSE-opencv.txt"
python3 tools/make_icon_js.py "$N/lucide-static/icons" app/assets/www/js/icons.js
rm -rf "$TMP"
echo "vendor libraries updated"
