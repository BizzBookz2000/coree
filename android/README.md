# CORE E EDITOR for Android

A layer-based photo editor and animator for Android phones and tablets.

© 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.

## Install the APK

1. Copy `CORE-E-EDITOR.apk` to the phone (Google Drive, email, USB, or download it on the phone).
2. Tap it in **Files** or **Downloads**.
3. The first time, Android asks to allow installs from that app: **Settings → Allow from this source**, then go back and tap **Install**.
4. Play Protect may say it doesn't recognize the developer. Tap **More details → Install anyway**. This happens because the app isn't from the Play Store.

Works on Android 7 and newer. Phones and tablets, portrait and landscape. On tablets, the Colors and Layers panels stay open on the right side.

## Build it yourself (Ubuntu)

```bash
bash build_apk.sh
```

The script installs Ubuntu's own Android tools (`aapt`, `dalvik-exchange`, `zipalign`, `apksigner`, `android-sdk-platform-23` and a Java compiler) if they're missing. It then builds and signs `dist/CORE-E-EDITOR.apk`. No Android Studio or Gradle is needed. It also works in WSL on Windows.

**Keep `keystore/core-e-editor.jks` safe.** Android only installs an update over the app if it's signed with the same key. If you lose this file, people have to uninstall the old version first. To use your own password, set `CORE_E_KS_PASS` before building, and use the same password every time.

To release an update, raise `android:versionCode` (and `versionName`) in `app/AndroidManifest.xml` and `APP_VERSION` in `app/assets/www/js/app.js`.

## What's in it

Everything from the desktop version, redesigned for touch.

| Feature | How |
|---|---|
| Layers | Stack button: add, duplicate, reorder, merge, delete, show/hide, lock, opacity, blend modes. ⋮ on a layer: rename, resize, rotate, flip, center, fit |
| Text | Text tool → tap. Fonts, size, bold/italic/underline, color, outline, shadow, alignment. Tap the text again to edit it. **Import your own fonts** (.ttf/.otf/.woff), which are remembered |
| Crop | Crop tool → drag the corners. Ratios: free, 1:1, 4:5, 9:16, 16:9, 4:3, 3:2, 2:3, original |
| Select & cut | Box, Oval, Lasso, Polygon, Magic wand. New / Add / Subtract / Overlap modes. Buttons appear on the picture: **Cut, Copy, Paste, To new layer, Delete, Invert, Crop, Deselect**. With Move, drag inside a selection to move just that piece |
| Backgrounds | Menu → Background: smart remove (OpenCV GrabCut, same as desktop), remove plain background, remove a color, magic eraser, one-step color, gradients, texture, photo, blurred photo, empty paint layer, see-through |
| Move | Move tool → drag. Option: two fingers **resize and rotate the layer** (snaps to straight angles) |
| Paint | Brush, Eraser, Fill. **Hold still** with the Brush or Fill to pick up the color under your finger |
| Colors | Color picker (wheel + HEX/RGB), eyedropper, extract a palette from the picture/layer/a file, saved palette (tap to use, hold for more), load/save palette files |
| Filters | Brightness/contrast/saturation/hue (live preview), black & white, invert, blur, sharpen. They stay inside a selection |
| Animation | Film button: ImageReady-style frames, tween (movement + fades), per-frame delays, loop count, play, frames from layers, reverse. Opens animated GIFs and videos as frames |
| Save | **Gallery, Files or Share**: PNG, JPG, WEBP, GIF, TIFF, BMP, ICO, PDF, **.pie project** |
| Video export | Animated GIF, animated PNG, **MP4, MOV, M4V** (H.264), **MKV, WEBM** (VP9), PNG/JPG frame sequences (.zip) |
| Projects | `.pie` files open on Android, Windows and Mac: layers, editable text and animation frames |
| Autosave | Your work is kept if you leave the app or Android closes it |
| Open from other apps | Gallery / Files: **Share → CORE E EDITOR** or **Open with** |
| Keyboards | Chromebooks, DeX and Bluetooth keyboards get the desktop shortcuts (Ctrl+Z, Ctrl+X/C/V, tool letters…) |

**Differences from the desktop version:**
- Fonts installed on the phone aren't listed one by one. Use **Import font** in the Text tool.
- The movie formats with see-through backgrounds (ProRes MOV, transparent WEBM) and AVI are desktop-only. For see-through animation on Android, use GIF or animated PNG.
- Very large photos (over about 18 megapixels) are scaled down when opened, so the phone doesn't run out of memory.

## Project layout

```
build_apk.sh                 the Ubuntu build script
app/AndroidManifest.xml      app name, version, permissions, "Open with" / "Share to"
app/java/.../MainActivity.java   Android shell: web view, file picker, camera, Gallery/Files/Share, Back button
app/java/.../FilesProvider.java  hands files to Share and the camera
app/res/                     icons and theme
app/assets/www/              the editor itself (HTML/CSS/JavaScript)
  js/doc.js        layers, undo, animation frames (same model as desktop)
  js/view.js       canvas, touch gestures, tools
  js/app.js        panels, tool options, animation bar
  js/commands.js   every command, menus, open/save, Android hooks
  js/ops.js        fill, magic wand, background removal, palettes, filters
  js/selection.js  selections
  js/files.js      file formats, .pie projects, autosave
  js/anim.js       GIF / APNG / MP4 / MOV / MKV / WEBM export
  vendor/          OpenCV, fflate, gifenc, UPNG, UTIF, pako, mp4-muxer, webm-muxer (licenses included)
tools/               icon drawing + library update scripts
keystore/            your signing key (keep it!)
```
