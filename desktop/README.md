# CORE E EDITOR

A layer-based, Photoshop-style image editor for Windows and macOS (Python + PySide6).

© 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.

## Build the EXE

1. Install **Python 3.9+** from https://www.python.org/downloads/windows/ — tick **"Add python.exe to PATH"**.
2. Double-click **`build.bat`**.
   - First run downloads the libraries (a few minutes).
   - It asks whether to include **AI background removal** (bigger download; answer N if unsure — the built-in smart cut-out is used instead).
   - Skip the question with `build.bat ai` or `build.bat noai`.
3. Your app appears at **`dist\CORE E EDITOR.exe`** — copy it anywhere, no install needed.
4. Optional: if **Inno Setup 6** is installed, build.bat also makes `installer_output\CORE-E-EDITOR-Setup.exe` (Start-menu shortcut, desktop icon, opens `.pie` files).

`run.bat` runs the app straight from the source after build.bat has been run once (handy while changing code).

## Build the Mac app (.app)

Works on macOS 12 or newer, on both Apple Silicon (M1–M4) and Intel Macs. The app is built for the kind of Mac you build it on.

1. Install **Python 3.9+ for macOS** from https://www.python.org/downloads/macos/ (or `brew install python`).
2. Double-click **`build.command`**.
   - **If macOS blocks it** ("cannot be opened" / "Apple could not verify"): right-click it → **Open** → **Open**.
     On macOS 15 or newer: try to open it once, then go to **System Settings → Privacy & Security** and click **Open Anyway**.
   - **Or skip all that:** open **Terminal**, type `bash ` (with a space), drag `build.command` into the window, press Return.
3. Same AI question as Windows (`bash build.command ai` / `noai` to skip it).
4. You get **`dist/CORE E EDITOR.app`** and **`dist/CORE-E-EDITOR.dmg`**. The script offers to copy the app into **Applications**.

`run.command` runs the app from source after build.command has run once.

**On the Mac:** Cmd replaces Ctrl in every shortcut. Two-finger scroll moves around the image, pinch zooms, and a mouse wheel zooms. The delete key clears a layer. Option+click picks a color with the Brush. Double-clicking a `.pie` file in Finder opens it in CORE E EDITOR. Fonts installed with Font Book appear in the Text tool (restart the app after installing).

**Sharing the Mac app:** it is signed only for your own Mac. Another Mac shows a security warning the first time — right-click → Open, or System Settings → Privacy & Security → Open Anyway. Removing that warning entirely needs an Apple Developer account ($99/year) for signing and notarization.

## Features

| You want to… | How |
|---|---|
| Add / delete layers | Layers panel: **+**, **🗑**, **Dup**, **▲▼**, **Merge**. Tick box = show/hide, double-click = rename, Lock, Opacity, Blend modes |
| Add text | **Text tool (T)** → click the image. Font, size, bold/italic/underline, color, outline, shadow, alignment. Click existing text to edit it |
| Crop | **Crop tool (C)** → drag → **Enter** (or double-click). Ratios: Free, 1:1, 4:3, 3:2, 16:9, 9:16, 4:5. Also *Crop to Layer* |
| Extract background | **Background → Remove Background** (AI if installed, otherwise smart cut-out). **Remove Plain Background** for white/solid backdrops. **Magic Eraser (W)**: click a color to make it transparent |
| Transparent background | Remove/hide the background, then **File → Export → PNG** |
| Add / create backgrounds | **Background** menu: one-step solid color (**Ctrl+Shift+F**), gradient (vertical/horizontal/diagonal/radial), texture, image, blurred photo |
| Paint backgrounds | **Background → New Empty Background Layer**, then **Brush (B)** and **Fill (G)** |
| Move images | **Move tool (V)** → drag. Ctrl+click selects the layer under the mouse; arrow keys nudge (Shift = 10px). Drag image files onto the window to add them as layers |
| Create colors | Click the big color swatch, or type a HEX code |
| Select & cut out pieces | **Rectangle (M)**, **Ellipse (Shift+M)**, **Lasso (L)**, **Polygon Lasso (Shift+L)**, **Magic Wand (W)**. Shift = add to the selection, Alt/Option = subtract. **Ctrl+X** cut, **Ctrl+C** copy, **Ctrl+V** paste as a new layer, **Ctrl+Shift+J** cut to new layer, **Ctrl+J** copy to new layer, **Delete** erases the selected pixels. Drag inside a selection with the **Move tool** to move just that piece (Alt/Option+drag moves a copy). **Select** menu: All, Deselect (Ctrl+D), Inverse, Select Layer Content, Feather, Crop to Selection. Brush, Fill and Filters stay inside a selection |
| Animate | **Animation** panel at the bottom (ImageReady-style) — see below |
| Extract & reuse colors | **Eyedropper (I)**, or **Extract from image** to build a palette. Click a swatch to reuse it; right-click for more. Palette is remembered between sessions; Save/Load palettes as `.json` |

Also: unlimited-style undo/redo (40 steps), filters (brightness/contrast/saturation/hue, blur, sharpen, grayscale, invert), resize, canvas size, rotate, flip, scale/rotate layers, paste from clipboard, dark theme.

## Animation

Works like the ImageReady animator from Photoshop 6: **each frame remembers which layers are visible, where they sit and their opacity.**

1. Put each moving part on its own layer.
2. Click **+ Frame** in the Animation panel. Frame 1 keeps the picture as it was; you're now on frame 2.
3. Move a layer, show/hide layers, or change opacity — that only changes the current frame.
4. **Tween…** fills in smooth in-between frames (movement and fades) with the next, previous or first frame.
5. Set each frame's **Delay**, choose **Loop forever / Play once / N times**, press **▶ Play**.
6. **Export Animation / Video…** (Ctrl+Shift+E).

Also: **Frames from Layers** (flip-book: one frame per layer), Reverse, move/delete frames, `,` and `.` step through frames, Ctrl+Return plays/stops.
Painting or editing pixels on a layer changes it in every frame — just like ImageReady.
**Open** an animated GIF/WEBP/APNG or a **video** (MP4, MOV, AVI, MKV, WEBM…) to edit it frame by frame.
Projects (.pie) keep all frames.

| Export as | Transparency | Notes |
|---|---|---|
| Animated GIF | ✔ | Plays everywhere; 256 colors |
| Animated WEBP / APNG | ✔ | Full color, small files |
| MP4, M4V, MKV (H.264) | – | Best for sharing / social media |
| MOV (H.264) | – | Apple / iMovie / Final Cut friendly |
| MOV (ProRes 4444) | ✔ | For video editors (large files) |
| WEBM (VP9) | ✔ | Web video |
| AVI (Motion JPEG) | – | Older editors |
| PNG / JPG frame sequence | PNG ✔ | A folder of numbered images |

Movies let you choose frame rate, size, quality, background color and how many times to repeat. **File → Save As** also lists the movie types.

## Saving & file types

**File → Save As** (Ctrl+Shift+S) saves as **PNG, JPG/JPEG, GIF, TIFF, BMP, WEBP, ICO, PDF**, a **.pie project**, or a movie (**MP4, MOV, M4V, MKV, AVI, WEBM**). When the picture has animation frames, saving as GIF or WEBP offers to save the whole animation.

| Format | Transparency | Notes |
|---|---|---|
| PNG | ✔ | Best all-round choice, no quality loss |
| JPG / JPEG | – (white) | Smallest photos; asks for quality 1–100 |
| GIF | ✔ | Up to 256 colors |
| TIFF | ✔ | Lossless, for print / archiving |
| BMP | – (white) | Uncompressed |
| WEBP | ✔ | Small web images; asks for quality |
| ICO | ✔ | Windows icon, up to 256 × 256 |
| PDF | – (white) | One-page PDF |
| .pie project | ✔ | Keeps every layer and editable text |

- **Save** (Ctrl+S) writes back to the file you opened or last saved, in the same format.
- **Export a Copy As** (Ctrl+Alt+E) saves a copy without changing which file you're working on.
- **Export Active Layer As** saves just the selected layer.
- Image files save one flat picture. Use **Save Project (.pie)** to keep layers editable for later.
- Opens PNG, JPG/JPEG/JFIF, GIF, TIFF, BMP, WEBP, ICO, TGA, .pie, animated GIF/WEBP/APNG and videos.

## Shortcuts

V Move · M Rectangle Select · Shift+M Ellipse Select · L Lasso · Shift+L Polygon Lasso · W Magic Wand · B Brush · E Eraser · G Fill · I Eyedropper · Y Magic Eraser · T Text · C Crop · H Hand · X swap colors · [ ] brush size
Ctrl+X cut · Ctrl+C copy · Ctrl+V paste · Ctrl+A select all · Ctrl+D deselect · Ctrl+Shift+I inverse · Ctrl+Shift+J cut to new layer · Ctrl+J copy to new layer
Ctrl+Shift+E export animation/video · Ctrl+Return play/stop · , and . previous/next frame · Ctrl+Alt+F new frame
Ctrl+S save · Ctrl+Shift+S save as · Ctrl+Alt+E export copy · Ctrl+Shift+O import image as layer · Ctrl+Z undo · Ctrl+Y redo · Ctrl+E merge down · Ctrl+Shift+N new layer · Ctrl+Shift+B remove background
Mouse wheel = zoom · Space or middle-mouse drag = pan (Mac: two-finger scroll pans, pinch zooms, Cmd replaces Ctrl) · Ctrl+0 fit · Ctrl+1 100% · F1 quick guide

## Project layout

```
main.py               entry point + dark theme
editor/document.py    layers, compositing, undo/redo
editor/canvas.py      zoom/pan and all mouse tools
editor/imageops.py    background removal, palettes, filters, gradients
editor/selection.py   selection masks (marquee, lasso, magic wand)
editor/animation.py   animated GIF/WEBP/APNG + movie export and import (FFmpeg)
editor/animpanel.py   Animation panel, Tween / Export / Open Video dialogs
editor/panels.py      Layers & Colors panels, Text/New/Adjust dialogs
editor/mainwindow.py  menus, commands, file I/O
build.bat             builds "dist\CORE E EDITOR.exe" (Windows)
build.command         builds "dist/CORE E EDITOR.app" + .dmg (Mac)
run.bat / run.command run from source
installer.iss         optional Inno Setup installer
version_info.txt      name/copyright shown in the EXE's Windows Properties
```
