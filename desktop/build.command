#!/bin/bash
# =====================================================================
#  CORE E EDITOR - macOS build script
#  (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
#
#  Double-click this file in Finder. It makes:
#     dist/CORE E EDITOR.app      (the app)
#     dist/CORE-E-EDITOR.dmg      (disk image for sharing / installing)
#
#  Options when run from Terminal:   bash build.command ai | noai
# =====================================================================

cd "$(dirname "$0")" || exit 1

APP="CORE E EDITOR"
BUNDLE_ID="com.illahtainment.coreeeditor"
COPYRIGHT="© 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved."
VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' editor/__init__.py)"
VERSION="${VERSION:-1.0.0}"
VENV=".venv-mac"

finish() {
    echo
    [ -n "${CI:-}" ] || read -r -p "Press Return to close this window..." _
    exit "${1:-0}"
}
fail() {
    echo
    echo "[ERROR] $*"
    echo "Scroll up to see the first error message."
    finish 1
}

clear
echo "============================================================"
echo "  $APP - Mac build"
echo "  $COPYRIGHT"
echo "  Makes:  dist/$APP.app"
echo "============================================================"
echo

[ "$(uname -s)" = "Darwin" ] || fail "This script is for macOS. On Windows, run build.bat instead."

# ---------- 1. Find Python 3.9+ ----------
PY=""
for c in python3.13 python3.12 python3.11 python3.10 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 \
         /Library/Frameworks/Python.framework/Versions/Current/bin/python3 python3; do
    if command -v "$c" >/dev/null 2>&1 && \
       "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
        PY="$(command -v "$c")"
        break
    fi
done
if [ -z "$PY" ]; then
    echo "[ERROR] Python 3.9 or newer was not found."
    echo
    echo "  1. Install Python for macOS from python.org (opening it now)"
    echo "  2. Run build.command again"
    open "https://www.python.org/downloads/macos/" 2>/dev/null
    finish 1
fi
echo "[1/6] Using Python: $PY ($("$PY" --version 2>&1)) on $(uname -m)"

# ---------- 2. Virtual environment ----------
if [ ! -x "$VENV/bin/python" ]; then
    echo "[2/6] Creating virtual environment $VENV ..."
    "$PY" -m venv "$VENV" || fail "Could not create the virtual environment."
else
    echo "[2/6] Virtual environment already exists."
fi
VPY="$PWD/$VENV/bin/python"

# ---------- 3. Dependencies ----------
echo "[3/6] Installing libraries (first run takes a few minutes) ..."
"$VPY" -m pip install --upgrade pip >/dev/null
"$VPY" -m pip install -r requirements.txt pyinstaller || fail "Library install failed (check your internet connection)."

AI="n"
case "${1:-}" in
    ai)   AI="y" ;;
    noai) AI="n" ;;
    *)
        echo
        echo "Include AI background removal? More accurate on busy photos,"
        echo "but adds ~500 MB. Without it the built-in smart cut-out is used."
        if read -r -t 20 -p "Include AI? [y/N] (auto-answers N in 20s): " ans; then
            case "$ans" in [yY]*) AI="y" ;; esac
        else
            echo
        fi
        ;;
esac
AIFLAGS=()
if [ "$AI" = "y" ]; then
    echo "Installing AI background removal ..."
    if "$VPY" -m pip install -r requirements-ai.txt; then
        AIFLAGS=(--collect-all rembg --collect-all onnxruntime --collect-all pymatting --collect-all pooch
                 --collect-submodules skimage --collect-submodules scipy)
    else
        echo "[WARN] AI install failed - building without it."
    fi
fi

# ---------- FFmpeg (movie export) is bundled into the app ----------
FFFLAGS=()
if FFBIN="$("$VPY" ffmpeg_path.py)" && [ -n "$FFBIN" ]; then
    FFFLAGS=(--collect-submodules imageio_ffmpeg --add-binary "$FFBIN:imageio_ffmpeg/binaries")
else
    echo "[WARN] FFmpeg not found - MP4/MOV export will need FFmpeg installed (brew install ffmpeg)."
fi

# ---------- 4. Build the .app ----------
echo
echo "[4/6] Building $APP.app ..."
rm -rf build "dist/$APP.app" "dist/$APP"
build_app() {
    "$VPY" -m PyInstaller --noconfirm --clean --windowed \
        --name "$APP" \
        --osx-bundle-identifier "$BUNDLE_ID" \
        --collect-submodules editor \
        --exclude-module tkinter \
        --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets \
        --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml \
        --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtCharts \
        --exclude-module PySide6.QtDataVisualization \
        ${FFFLAGS[@]+"${FFFLAGS[@]}"} \
        "$@" \
        main.py
}
if ! build_app ${AIFLAGS[@]+"${AIFLAGS[@]}"}; then
    if [ ${#AIFLAGS[@]} -gt 0 ]; then
        echo "[WARN] Build with AI failed - retrying without AI ..."
        rm -rf build "dist/$APP.app" "dist/$APP"
        build_app --exclude-module rembg || fail "Build failed."
    else
        fail "Build failed."
    fi
fi
APPDIR="dist/$APP.app"
[ -d "$APPDIR" ] || fail "The build finished but $APPDIR is missing."
rm -rf "dist/$APP"   # PyInstaller's loose folder; everything needed is inside the .app

# ---------- 5. App name, version, copyright, file types ----------
echo "[5/6] Adding name, version, copyright and file types ..."
PLIST="$APPDIR/Contents/Info.plist"
plutil -replace CFBundleName -string "$APP" "$PLIST"
plutil -replace CFBundleDisplayName -string "$APP" "$PLIST"
plutil -replace CFBundleShortVersionString -string "$VERSION" "$PLIST"
plutil -replace CFBundleVersion -string "$VERSION" "$PLIST"
plutil -replace NSHumanReadableCopyright -string "$COPYRIGHT" "$PLIST"
plutil -replace NSHighResolutionCapable -bool YES "$PLIST"
plutil -replace LSApplicationCategoryType -string "public.app-category.graphics-design" "$PLIST"
plutil -replace UTExportedTypeDeclarations -json '[{
    "UTTypeIdentifier": "com.illahtainment.coreeeditor.project",
    "UTTypeDescription": "CORE E EDITOR Project",
    "UTTypeConformsTo": ["public.data"],
    "UTTypeTagSpecification": {"public.filename-extension": ["pie"]}
}]' "$PLIST"
plutil -replace CFBundleDocumentTypes -json '[
  {"CFBundleTypeName": "CORE E EDITOR Project", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Owner",
   "LSItemContentTypes": ["com.illahtainment.coreeeditor.project"]},
  {"CFBundleTypeName": "Image", "CFBundleTypeRole": "Editor", "LSHandlerRank": "Alternate",
   "LSItemContentTypes": ["public.png", "public.jpeg", "com.compuserve.gif", "public.tiff",
                          "com.microsoft.bmp", "org.webmproject.webp", "com.microsoft.ico", "public.image"]}
]' "$PLIST"
plutil -lint "$PLIST" >/dev/null || fail "Info.plist is invalid."

# Re-sign (ad-hoc) because Info.plist changed - required on Apple Silicon Macs.
codesign --force --deep --sign - "$APPDIR" >/dev/null 2>&1 || echo "[WARN] codesign failed - the app may need right-click > Open."
xattr -cr "$APPDIR" 2>/dev/null

# ---------- 6. Disk image ----------
echo "[6/6] Making the disk image (.dmg) ..."
DMG="dist/CORE-E-EDITOR.dmg"
STAGE="$(mktemp -d)"
cp -R "$APPDIR" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
if hdiutil create -volname "$APP" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null; then
    echo "      $DMG"
else
    echo "[WARN] Could not make the .dmg (the .app is still fine)."
fi
rm -rf "$STAGE"

echo
echo "============================================================"
echo "  DONE!  Your app:  $PWD/$APPDIR"
echo "============================================================"
echo
if [ -z "${CI:-}" ] && read -r -t 30 -p "Copy it to your Applications folder now? [y/N]: " ans; then
    case "$ans" in
        [yY]*)
            rm -rf "/Applications/$APP.app"
            if ditto "$APPDIR" "/Applications/$APP.app"; then
                echo "Installed to /Applications. Find it in Launchpad or Spotlight."
            else
                echo "[WARN] Couldn't copy (permission?). Drag the app from the dist folder instead."
            fi
            ;;
    esac
else
    echo
fi
[ -n "${CI:-}" ] || open dist
finish 0
