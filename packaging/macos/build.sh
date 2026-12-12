#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build OctaLab-<version>-macos-<arch>:
#   ONE bare, monolithic, self-extracting Mach-O executable (NO .zip, NO .dmg!).
#   Download, chmod +x, and run directly.
#
# Embeds the zstd-compressed payload (relocatable GNU Octave + Python 3.12 +
# PyQt6 + NumPy + Matplotlib + SciPy + SymPy + OctaLab + vendor/octalink +
# native octc binary) directly inside Mach-O section __DATA,__octalab_sfx so
# ad-hoc `codesign --force --sign -` signs the entire binary cleanly.
#
# Usage (run on native macOS host: arm64 or x86_64):
#   packaging/macos/build.sh <arm64|x86_64> <output-dir>
set -euo pipefail

ARCH="${1:?usage: build.sh <arm64|x86_64> <output-dir>}"
OUT="$(mkdir -p "${2:?output-dir}" && cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="${WORK:-$ROOT/build/release-macos-$ARCH}"
VERSION="$(python3 "$ROOT/packaging/bundle.py" version)"
NAME="OctaLab-$VERSION-macos-$ARCH"

case "$ARCH" in
    arm64)
        MAMBA_SUBDIR="osx-arm64"
        MAMBA_URL="https://micro.mamba.pm/api/micromamba/osx-arm64/latest"
        ;;
    x86_64)
        MAMBA_SUBDIR="osx-64"
        MAMBA_URL="https://micro.mamba.pm/api/micromamba/osx-64/latest"
        ;;
    *)
        echo "Unsupported macOS architecture: $ARCH" >&2
        exit 2
        ;;
esac

[ "$(uname -m)" = "$ARCH" ] || { echo "Build $ARCH on a native $ARCH Mac (got $(uname -m))." >&2; exit 2; }

mkdir -p "$WORK"
cd "$WORK"
rm -rf payload

# 1. Assemble relocatable Octave + Python + PyQt6 runtime with micromamba
MAMBA="$WORK/bin/micromamba"
if [ ! -x "$MAMBA" ]; then
    mkdir -p "$WORK/bin"
    curl -fsSL "$MAMBA_URL" | tar -xj -C "$WORK" bin/micromamba
fi

mkdir -p payload/octc payload/octalab

"$MAMBA" create -y -p "$WORK/payload/env" \
    -c conda-forge --override-channels --platform "$MAMBA_SUBDIR" \
    python=3.12 \
    octave \
    gnuplot \
    numpy \
    matplotlib-base \
    scipy \
    sympy \
    pip

"$WORK/payload/env/bin/pip" install --no-cache-dir "PyQt6>=6.6" "zstandard>=0.22"

find "$WORK/payload/env" -type d \( -name "__pycache__" -o -name "tests" -o -name "test" \) -prune -exec rm -rf {} + 2>/dev/null || true
find "$WORK/payload/env" -name "*.a" -delete 2>/dev/null || true

# Make conda-forge octave-cli relocatable across arbitrary runtime cache directories
OCT_VER_DIR="$(ls -d "$WORK/payload/env/lib/octave"/* 2>/dev/null | head -n 1 || true)"
OCT_VER_NAME="$(basename "${OCT_VER_DIR:-}")"
for bin in "$WORK/payload/env/bin"/octave-cli*; do
    [ -f "$bin" ] && [ ! -L "$bin" ] || continue
    install_name_tool -add_rpath "@executable_path/../lib" "$bin" 2>/dev/null || true
    if [ -n "$OCT_VER_NAME" ]; then
        install_name_tool -add_rpath "@executable_path/../lib/octave/$OCT_VER_NAME" "$bin" 2>/dev/null || true
    fi
    codesign --force --sign - "$bin" 2>/dev/null || true
done

# 2. Fetch SHA-256-verified native octc binary
python3 "$ROOT/packaging/bundle.py" fetch-octc "macos-$ARCH" "$WORK/payload/octc/octc"

# 3. Stage OctaLab + unmodified vendor/octalink + vendor/octc
python3 "$ROOT/packaging/bundle.py" stage "$WORK/payload/octalab"

# 4. Pack payload as Mach-O section blob
"$WORK/payload/env/bin/python" "$ROOT/packaging/sfx/sfx_pack.py" \
    --src "$WORK/payload" \
    --version "$VERSION" \
    --macho-section \
    --level 15 \
    --out "$WORK/payload.sect"

# 5. Fetch SHA-256-verified zstd 1.5.7 decompressor sources & compile monolithic Mach-O
python3 "$ROOT/packaging/bundle.py" fetch-zstd "$WORK"
ZSTD_DIR="$WORK/zstd-1.5.7/lib"
ZSTD_SRCS=(
    "$ZSTD_DIR/common/debug.c"
    "$ZSTD_DIR/common/entropy_common.c"
    "$ZSTD_DIR/common/error_private.c"
    "$ZSTD_DIR/common/fse_decompress.c"
    "$ZSTD_DIR/common/xxhash.c"
    "$ZSTD_DIR/common/zstd_common.c"
    "$ZSTD_DIR/decompress/huf_decompress.c"
    "$ZSTD_DIR/decompress/zstd_ddict.c"
    "$ZSTD_DIR/decompress/zstd_decompress.c"
    "$ZSTD_DIR/decompress/zstd_decompress_block.c"
)

clang -std=c11 -O2 -arch "$ARCH" \
    -DZSTD_DISABLE_ASM -DOCTALAB_MACHO_SECTION \
    -I"$ZSTD_DIR" -I"$ZSTD_DIR/common" -I"$ZSTD_DIR/decompress" \
    "$ROOT/packaging/sfx/octalab_launcher.c" \
    "${ZSTD_SRCS[@]}" \
    -Wl,-sectcreate,__DATA,__octalab_sfx,"$WORK/payload.sect" \
    -o "$OUT/$NAME"

chmod +x "$OUT/$NAME"
codesign --force --sign - "$OUT/$NAME"
codesign --verify --verbose "$OUT/$NAME"
file "$OUT/$NAME"
ls -lh "$OUT/$NAME"
