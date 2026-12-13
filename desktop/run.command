#!/bin/bash
# Runs CORE E EDITOR straight from the source (no .app build).
# Run build.command once first so the libraries are installed.
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv-mac/bin/python" ]; then
    echo "Run build.command first to install everything."
    read -r -p "Press Return to close..." _
    exit 1
fi
exec ".venv-mac/bin/python" main.py "$@"
