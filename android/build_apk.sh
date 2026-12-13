#!/bin/bash
# =====================================================================
#  CORE E EDITOR - Android build script (Ubuntu / Debian / WSL)
#  (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
#
#  Makes:  dist/CORE-E-EDITOR.apk   (signed, ready to install)
#
#  Usage:  bash build_apk.sh
#  Uses only Ubuntu's own Android packages (no Android Studio / Gradle needed).
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")"

APP_NAME="CORE E EDITOR"
PKG_PATH="com/illahtainment/coreeeditor"
OUT_APK="dist/CORE-E-EDITOR.apk"
KEYSTORE="keystore/core-e-editor.jks"
KEY_ALIAS="core-e-editor"
# Keep this keystore safe: Android only installs updates signed with the same key.
KS_PASS="${CORE_E_KS_PASS:-illahtainment-core-e}"

echo "============================================================"
echo "  $APP_NAME - Android build"
echo "  (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved."
echo "============================================================"

# ---------- 1. Tools ----------
need=()
command -v aapt      >/dev/null || need+=(aapt)
command -v zipalign  >/dev/null || need+=(zipalign)
command -v apksigner >/dev/null || need+=(apksigner)
command -v javac     >/dev/null || need+=(openjdk-17-jdk-headless)
[ -f /usr/lib/android-sdk/platforms/android-23/android.jar ] || need+=(android-sdk-platform-23)
[ -f /usr/lib/android-sdk/build-tools/debian/lib/dx.jar ] || need+=(dalvik-exchange)
if [ ${#need[@]} -gt 0 ]; then
    echo "[1/6] Installing Android build tools from Ubuntu: ${need[*]}"
    sudo apt-get update -qq
    sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${need[@]}"
else
    echo "[1/6] Android build tools found."
fi
ANDROID_JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
DX_JAR=/usr/lib/android-sdk/build-tools/debian/lib/dx.jar

BUILD=build
rm -rf "$BUILD"
mkdir -p "$BUILD/classes" "$BUILD/gen" dist

# ---------- 2. App icons ----------
if [ ! -f app/res/mipmap-xxxhdpi/ic_launcher.png ] && command -v python3 >/dev/null; then
    echo "[2/6] Drawing app icons ..."
    python3 tools/make_icons.py app/res
else
    echo "[2/6] App icons ready."
fi

# ---------- 3. Compile Java ----------
echo "[3/6] Compiling the Android shell ..."
aapt package -f -m -J "$BUILD/gen" -M app/AndroidManifest.xml -S app/res -I "$ANDROID_JAR"
javac -source 8 -target 8 -nowarn -Xlint:-options -encoding UTF-8 \
    -bootclasspath "$ANDROID_JAR" -classpath "$ANDROID_JAR" \
    -d "$BUILD/classes" \
    "$BUILD/gen/$PKG_PATH/R.java" app/java/$PKG_PATH/*.java

# ---------- 4. Convert to Android bytecode ----------
echo "[4/6] Converting to Android bytecode (dex) ..."
java -jar "$DX_JAR" --dex --min-sdk-version=24 --output="$BUILD/classes.dex" "$BUILD/classes"

# ---------- 5. Package ----------
echo "[5/6] Packaging the app and the editor ..."
aapt package -f -M app/AndroidManifest.xml -S app/res -A app/assets -I "$ANDROID_JAR" \
    -0 wasm -0 png -0 jpg \
    -F "$BUILD/unsigned.apk"
( cd "$BUILD" && aapt add -f unsigned.apk classes.dex >/dev/null )
zipalign -f -p 4 "$BUILD/unsigned.apk" "$BUILD/aligned.apk"

# ---------- 6. Sign ----------
if [ ! -f "$KEYSTORE" ]; then
    echo "[6/6] Creating your signing key ($KEYSTORE) - back this file up!"
    mkdir -p "$(dirname "$KEYSTORE")"
    keytool -genkeypair -noprompt -keystore "$KEYSTORE" -alias "$KEY_ALIAS" \
        -keyalg RSA -keysize 2048 -validity 36500 \
        -storepass "$KS_PASS" -keypass "$KS_PASS" \
        -dname "CN=Corey T. Lawson, O=ILLAHTAINMENT, C=US" >/dev/null
else
    echo "[6/6] Signing with $KEYSTORE ..."
fi
apksigner sign --ks "$KEYSTORE" --ks-key-alias "$KEY_ALIAS" \
    --ks-pass "pass:$KS_PASS" --key-pass "pass:$KS_PASS" \
    --min-sdk-version 24 \
    --out "$OUT_APK" "$BUILD/aligned.apk"
apksigner verify "$OUT_APK"
rm -f "$OUT_APK.idsig"

echo
echo "============================================================"
echo "  DONE!  $PWD/$OUT_APK  ($(du -h "$OUT_APK" | cut -f1))"
echo "  Copy it to your phone and tap it to install."
echo "============================================================"
