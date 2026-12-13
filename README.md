# CORE E EDITOR

A layer-based photo editor and animator for **Mac, Windows and Android**.

© 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.

## Download

Get the latest version from **[Releases](../../releases)**:

| System | File | How |
|---|---|---|
| Mac (Apple Silicon, M1 and newer) | `CORE-E-EDITOR-Mac.dmg` | Open it, drag **CORE E EDITOR** to Applications. First time: right-click the app → **Open** → **Open** |
| Windows 10/11 | `CORE-E-EDITOR-Windows.exe` | Run it (no install needed). If SmartScreen warns: **More info → Run anyway** |
| Android 7+ | `CORE-E-EDITOR.apk` | Copy it to the phone and tap it |

The security warnings appear because the app isn't signed with a paid Apple or Microsoft developer certificate.

## Features

Layers · editable text with your own fonts · crop with ratios · smart background removal · new backgrounds (color, gradient, texture, photo, blurred) · see-through backgrounds · move, resize and rotate pictures · brush, eraser and fill · create, pick and extract colors with a saved palette · selections with Cut / Copy / Paste · filters · an ImageReady-style animator with tweening · export to PNG, JPG, WEBP, GIF, TIFF, BMP, ICO and PDF, plus animated GIF and MP4 / MOV / WEBM movies · `.pie` projects that open on every version.

## How the builds are made

`.github/workflows/build.yml` builds all three on GitHub's own Mac, Windows and Ubuntu machines.

- **Every push to `main`:** builds everything. The files are on the **Actions** tab → newest run → **Artifacts** (you must be signed in to GitHub).
- **Push a tag such as `v1.0.1`:** also publishes a **Release** with the downloads.
- **Actions tab → Build CORE E EDITOR → Run workflow:** builds on demand.

## Build it yourself

| System | Folder | Command |
|---|---|---|
| Windows | `desktop/` | double-click `build.bat` |
| Mac | `desktop/` | double-click `build.command` |
| Android (on Ubuntu/WSL) | `android/` | `bash build_apk.sh` |

See `desktop/README.md` and `android/README.md` for details.

## Android signing key

Android only installs an update over the app if it's signed with the same key. That key (`core-e-editor.jks`) is **not** stored in this public repository. For GitHub to sign with your key, add two repository secrets under **Settings → Secrets and variables → Actions**:

- `ANDROID_KEYSTORE_B64` — the keystore file in base64 (`base64 -w0 core-e-editor.jks`)
- `ANDROID_KEYSTORE_PASS` — its password

Without these secrets, GitHub signs with a temporary key. That APK still works, but you have to uninstall the old version before installing it.
