#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build OctaLab-<version>-linux-<arch>.AppImage:
#   ONE bare, hardware/vendor-agnostic monolithic portable executable.
#   Contains: relocatable GNU Octave + Python 3.12 + PyQt6 + NumPy + Matplotlib
#             + SciPy + SymPy + OctaLab + vendor/octalink + static octc binary.
#
# Usage (run on native target architecture: x86_64 or aarch64):
#   packaging/linux/build.sh <x86_64|aarch64> <output-dir>
set -euo pipefail

ARCH="${1:?usage: build.sh <x86_64|aarch64> <output-dir>}"
OUT="$(mkdir -p "${2:?output-dir}" && cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/packaging/linux"
WORK="${WORK:-$ROOT/build/release-linux-$ARCH}"
VERSION="$(python3 "$ROOT/packaging/bundle.py" version)"
NAME="OctaLab-$VERSION-linux-$ARCH"

case "$ARCH" in
    x86_64)
        MAMBA_SUBDIR="linux-64"
        MAMBA_URL="https://micro.mamba.pm/api/micromamba/linux-64/latest"
        APPIMAGETOOL_SHA="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
        ;;
    aarch64)
        MAMBA_SUBDIR="linux-aarch64"
        MAMBA_URL="https://micro.mamba.pm/api/micromamba/linux-aarch64/latest"
        APPIMAGETOOL_SHA="f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158"
        ;;
    *)
        echo "Unsupported Linux architecture: $ARCH" >&2
        exit 2
        ;;
esac

[ "$(uname -m)" = "$ARCH" ] || { echo "Build $ARCH on a native $ARCH host (got $(uname -m))." >&2; exit 2; }

mkdir -p "$WORK"
cd "$WORK"
rm -rf AppDir

# 1. Fetch micromamba to assemble a self-contained, relocatable Octave + Python + PyQt6 runtime
MAMBA="$WORK/bin/micromamba"
if [ ! -x "$MAMBA" ]; then
    mkdir -p "$WORK/bin"
    curl -fsSL "$MAMBA_URL" | tar -xj -C "$WORK" bin/micromamba
fi

mkdir -p AppDir/usr/bin AppDir/usr/share/octalab

"$MAMBA" create -y -p "$WORK/AppDir/usr/env" \
    -c conda-forge --override-channels --platform "$MAMBA_SUBDIR" \
    python=3.12 \
    octave \
    gnuplot \
    fonts-conda-forge \
    numpy \
    matplotlib-base \
    scipy \
    sympy \
    pip

"$WORK/AppDir/usr/env/bin/pip" install --no-cache-dir "PyQt6>=6.6"

# Trim non-runtime bloat (headers, static archives, tests, caches) to keep AppImage lean
find "$WORK/AppDir/usr/env" -type d \( -name "__pycache__" -o -name "tests" -o -name "test" \) -prune -exec rm -rf {} + 2>/dev/null || true
find "$WORK/AppDir/usr/env" -name "*.a" -delete 2>/dev/null || true
rm -rf "$WORK/AppDir/usr/env/pkgs" "$WORK/AppDir/usr/env/conda-meta"/*.json 2>/dev/null || true

# 2. Fetch SHA-256-verified monolithic static octc binary
python3 "$ROOT/packaging/bundle.py" fetch-octc "linux-$ARCH" "$WORK/AppDir/usr/bin/octc"

# 3. Stage OctaLab + unmodified vendor/octalink + vendor/octc
python3 "$ROOT/packaging/bundle.py" stage "$WORK/AppDir/usr/share/octalab"

# 4. Install AppRun, desktop metadata, and rendered PNG icon
install -m 755 "$HERE/AppRun" "$WORK/AppDir/AppRun"
sed "s/@VERSION@/$VERSION/g" "$HERE/octalab.desktop" > "$WORK/AppDir/octalab.desktop"
"$WORK/AppDir/usr/env/bin/python" -c "
from pathlib import Path
from PyQt6.QtCore import QByteArray, QSize, Qt
from PyQt6.QtGui import QGuiApplication, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
app = QGuiApplication([])
svg = Path('$ROOT/packaging/icons/octalab.svg').read_bytes()
r = QSvgRenderer(QByteArray(svg))
pix = QPixmap(QSize(256, 256))
pix.fill(Qt.GlobalColor.transparent)
p = QPainter(pix); r.render(p); p.end()
pix.save('$WORK/AppDir/octalab.png', 'PNG')
"
ln -sf octalab.png "$WORK/AppDir/.DirIcon"
install -D -m 644 "$WORK/AppDir/octalab.png" "$WORK/AppDir/usr/share/icons/hicolor/256x256/apps/octalab.png"
install -D -m 644 "$WORK/AppDir/octalab.desktop" "$WORK/AppDir/usr/share/applications/octalab.desktop"

# 5. Pack with SHA-256-verified appimagetool 1.9.1 (zstd SquashFS)
TOOL="$WORK/appimagetool-$ARCH.AppImage"
if [ ! -f "$TOOL" ] || ! echo "$APPIMAGETOOL_SHA  $TOOL" | sha256sum -c --quiet; then
    curl -fsSL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-$ARCH.AppImage"
    echo "$APPIMAGETOOL_SHA  $TOOL" | sha256sum -c
fi
chmod +x "$TOOL"

APPIMAGE_EXTRACT_AND_RUN=1 ARCH="$ARCH" "$TOOL" --no-appstream --comp zstd \
    "$WORK/AppDir" "$OUT/$NAME.AppImage"
chmod +x "$OUT/$NAME.AppImage"
ls -lh "$OUT/$NAME.AppImage"
