#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Build OctaLab-<version>-macos-<arch>:
#   ONE bare, monolithic, self-extracting Mach-O executable (NO .zip, NO .dmg!).
#   Download, chmod +x, and run directly.
#
# Runs on Linux x86_64, because GitHub often has no Mac runner to give. The method and the
# pinned tools (toolchain.toml) come from https://github.com/Foadsf/floss-macos-gui-mwe:
# zig cc compiles and links, rcodesign signs, micromamba and pip install packages for macOS.
# Nothing built for macOS runs here; check_dist.py inspects the result.
#
# Embeds the zstd-compressed payload (relocatable GNU Octave + Python 3.12 +
# PyQt6 + NumPy + Matplotlib + SciPy + SymPy + OctaLab + vendor/octalink +
# native octc binary) directly inside Mach-O section __DATA,__octalab_sfx so
# the ad-hoc signature covers the entire binary.
#
# Needs python3.12 with venv, curl and llvm-install-name-tool (Ubuntu: apt install llvm-18).
#
# Usage: packaging/macos/build.sh <arm64|x86_64> <output-dir>
set -euo pipefail

ARCH="${1:?usage: build.sh <arm64|x86_64> <output-dir>}"
OUT="$(mkdir -p "${2:?output-dir}" && cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/packaging/macos"
WORK="${WORK:-$ROOT/build/release-macos-$ARCH}"
VERSION="$(python3 "$ROOT/packaging/bundle.py" version)"
NAME="OctaLab-$VERSION-macos-$ARCH"
MIN_MACOS="15.0"
# conda packages have their install path compiled in, and some look there before anywhere else.
# It must be a path that does not exist on a Mac and that only an administrator can create. The
# build directory will not do: macOS automounts /home, and a lookup there hung fc-list.
PREFIX="/opt/octalab/env"

case "$ARCH" in
    arm64)  MAMBA_SUBDIR="osx-arm64"; ZIG_ARCH="aarch64" ;;
    x86_64) MAMBA_SUBDIR="osx-64";    ZIG_ARCH="x86_64" ;;
    *)
        echo "Unsupported macOS architecture: $ARCH" >&2
        exit 2
        ;;
esac

INSTALL_NAME_TOOL="$(command -v llvm-install-name-tool || command -v llvm-install-name-tool-18)" || {
    echo "llvm-install-name-tool is missing (Ubuntu: apt install llvm-18)." >&2
    exit 2
}

mkdir -p "$WORK"
cd "$WORK"
rm -rf payload

python3 "$HERE/bootstrap.py" "$WORK/tools"
TOOLS="$WORK/tools/bin"
python3 -m venv "$WORK/host"
HOST_PYTHON="$WORK/host/bin/python"
"$HOST_PYTHON" -m pip install --quiet --disable-pip-version-check "zstandard>=0.22"

# 1. Assemble relocatable Octave + Python + PyQt6 runtime for macOS with micromamba and pip
mkdir -p payload/octc payload/octalab

# The overrides stand for the Mac that the solver cannot ask: its macOS version and a plain CPU.
# --no-pyc: compiling would need the macOS Python.
MAMBA_ROOT_PREFIX="$WORK/mamba" \
CONDA_OVERRIDE_OSX="$MIN_MACOS" \
CONDA_OVERRIDE_ARCHSPEC="$ARCH" \
"$TOOLS/micromamba" create -y --no-rc --always-copy --no-pyc \
    -p "$WORK/payload/env" --relocate-prefix "$PREFIX" \
    -c conda-forge --override-channels --platform "$MAMBA_SUBDIR" \
    python=3.12 \
    octave \
    gnuplot \
    numpy \
    matplotlib-base \
    scipy \
    sympy \
    pip

# A post-link script runs programs of its package, so on Linux it cannot do its work.
POST_LINK="$(find "$WORK/payload/env/bin" -name ".*-post-link.sh")"
if [ -n "$POST_LINK" ]; then
    echo "These packages must finish their installation on a Mac:" >&2
    echo "$POST_LINK" >&2
    exit 1
fi

SITE="$WORK/payload/env/lib/python3.12/site-packages"
"$HOST_PYTHON" -m pip install --no-cache-dir --disable-pip-version-check --no-compile \
    --platform "macosx_${MIN_MACOS/./_}_$ARCH" --python-version 3.12 --implementation cp \
    --only-binary=:all: --target "$SITE" "PyQt6>=6.6" "zstandard>=0.22"
# Command-line helpers of PyQt6 (pyuic6, pylupdate6): OctaLab does not use them, and pip
# wrote them for the Python of this machine.
rm -rf "$SITE/bin"

find "$WORK/payload/env" -type d \( -name "__pycache__" -o -name "tests" -o -name "test" \) -prune -exec rm -rf {} +
find "$WORK/payload/env" -name "*.a" -delete

# 2. Fetch SHA-256-verified native octc binary
python3 "$ROOT/packaging/bundle.py" fetch-octc "macos-$ARCH" "$WORK/payload/octc/octc"

# 3. Stage OctaLab + unmodified vendor/octalink + vendor/octc
python3 "$ROOT/packaging/bundle.py" stage "$WORK/payload/octalab"

# 4. Make the Mach-O files relocatable and sign what has no valid signature
"$HOST_PYTHON" "$HERE/relocate_and_sign.py" "$WORK/payload" --prefix "$PREFIX" \
    --install-name-tool "$INSTALL_NAME_TOOL" --rcodesign "$TOOLS/rcodesign"

# 5. Pack payload as Mach-O section blob
"$HOST_PYTHON" "$ROOT/packaging/sfx/sfx_pack.py" \
    --src "$WORK/payload" \
    --version "$VERSION" \
    --macho-section \
    --level 15 \
    --out "$WORK/payload.sect"

# 6. Fetch SHA-256-verified zstd 1.5.7 decompressor sources & compile monolithic Mach-O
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

# -headerpad_max_install_names leaves room for the signature's load command.
ZIG_GLOBAL_CACHE_DIR="$WORK/zig-cache" ZIG_LOCAL_CACHE_DIR="$WORK/zig-cache" \
"$TOOLS/zig" cc -target "$ZIG_ARCH-macos.$MIN_MACOS" -std=c11 -O2 -s \
    -DZSTD_DISABLE_ASM -DOCTALAB_MACHO_SECTION \
    -I"$ZSTD_DIR" -I"$ZSTD_DIR/common" -I"$ZSTD_DIR/decompress" -I"$WORK" \
    "$ROOT/packaging/sfx/octalab_launcher.c" \
    "$HERE/payload.S" \
    "${ZSTD_SRCS[@]}" \
    -Wl,-headerpad_max_install_names \
    -o "$OUT/$NAME"

chmod +x "$OUT/$NAME"
"$TOOLS/rcodesign" sign --binary-identifier "$NAME" "$OUT/$NAME"

# 7. Check the finished file
"$HOST_PYTHON" "$HERE/check_dist.py" "$OUT/$NAME" --arch "$ARCH" --version "$VERSION" \
    --min-macos "$MIN_MACOS" --prefix "$PREFIX" --build-root "$ROOT" --build-root "$WORK"
ls -lh "$OUT/$NAME"
