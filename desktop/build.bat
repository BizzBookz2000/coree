@echo off
setlocal EnableExtensions
title CORE E EDITOR - Build
cd /d "%~dp0"

echo ============================================================
echo   CORE E EDITOR build script
echo   (c) 2026 Corey T. Lawson for ILLAHTAINMENT. All rights reserved.
echo   Makes:  "dist\CORE E EDITOR.exe"
echo ============================================================
echo.

rem ---------- 1. Find Python 3.9+ ----------
set "PY="
where py >nul 2>nul && (py -3 -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>nul && set "PY=py -3")
if not defined PY (
    where python >nul 2>nul && (python -c "import sys; sys.exit(0 if sys.version_info>=(3,9) else 1)" >nul 2>nul && set "PY=python")
)
if not defined PY (
    echo [ERROR] Python 3.9 or newer was not found.
    echo.
    echo  1. Download it from https://www.python.org/downloads/windows/
    echo  2. During install, TICK "Add python.exe to PATH"
    echo  3. Run build.bat again
    echo.
    if not defined CI pause
    exit /b 1
)
echo [1/5] Using Python:
%PY% --version

rem ---------- 2. Virtual environment ----------
if not exist ".venv\Scripts\python.exe" (
    echo [2/5] Creating virtual environment .venv ...
    %PY% -m venv .venv || goto :fail
) else (
    echo [2/5] Virtual environment already exists.
)
set "VPY=%CD%\.venv\Scripts\python.exe"

rem ---------- 3. Dependencies ----------
echo [3/5] Installing dependencies (first run takes a few minutes) ...
"%VPY%" -m pip install --upgrade pip >nul
"%VPY%" -m pip install -r requirements.txt pyinstaller || goto :fail

set "AI=N"
if /i "%~1"=="ai"   set "AI=Y"
if /i "%~1"=="noai" set "AI=N"
if "%~1"=="" (
    echo.
    echo Include AI background removal? It is more accurate on busy photos
    echo but adds ~500 MB. Without it the built-in smart cut-out is used.
    choice /C YN /T 20 /D N /M "Include AI (auto-answers N in 20s)"
    if errorlevel 2 (set "AI=N") else (set "AI=Y")
)
set "AIFLAGS="
if "%AI%"=="Y" (
    echo Installing AI background removal ...
    "%VPY%" -m pip install -r requirements-ai.txt && set "AIFLAGS=--collect-all rembg --collect-all onnxruntime --collect-all pymatting --collect-all pooch --collect-submodules skimage --collect-submodules scipy"
    if not defined AIFLAGS echo [WARN] AI install failed - building without it.
)

rem ---------- FFmpeg (movie export) is bundled into the EXE ----------
set "FFFLAGS="
set "FFBIN="
for /f "usebackq delims=" %%F in (`call "%VPY%" ffmpeg_path.py`) do set "FFBIN=%%F"
if defined FFBIN (
    set "FFFLAGS=--collect-submodules imageio_ffmpeg --add-binary "%FFBIN%;imageio_ffmpeg/binaries""
) else (
    echo [WARN] FFmpeg not found - MP4/MOV export will need FFmpeg installed on the PC.
)

rem ---------- 4. Build ----------
echo.
echo [4/5] Building the EXE ...
if exist build rmdir /s /q build
"%VPY%" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name "CORE E EDITOR" ^
    --version-file version_info.txt ^
    --collect-submodules editor ^
    --exclude-module tkinter ^
    --exclude-module PySide6.QtWebEngineCore --exclude-module PySide6.QtWebEngineWidgets ^
    --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick --exclude-module PySide6.QtQml ^
    --exclude-module PySide6.QtMultimedia --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization ^
    %FFFLAGS% ^
    %AIFLAGS% ^
    main.py
if errorlevel 1 (
    if defined AIFLAGS (
        echo [WARN] Build with AI failed - retrying without AI ...
        "%VPY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name "CORE E EDITOR" --version-file version_info.txt --collect-submodules editor %FFFLAGS% --exclude-module tkinter --exclude-module rembg main.py || goto :fail
    ) else (
        goto :fail
    )
)

rem ---------- 5. Optional installer ----------
set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if defined ISCC (
    echo [5/5] Inno Setup found - building installer ...
    "%ISCC%" /Q installer.iss && echo Installer: "%CD%\installer_output\CORE-E-EDITOR-Setup.exe"
) else (
    echo [5/5] Inno Setup not installed - skipping the optional installer.
)

echo.
echo ============================================================
echo   DONE!  Your app:  "%CD%\dist\CORE E EDITOR.exe"
echo ============================================================
if not defined CI start "" explorer "%CD%\dist"
if not defined CI pause
exit /b 0

:fail
echo.
echo [ERROR] Build failed. Scroll up to see the first error message.
if not defined CI pause
exit /b 1
