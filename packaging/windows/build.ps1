# SPDX-License-Identifier: GPL-3.0-or-later
<#
.SYNOPSIS
Build OctaLab-<version>-windows-<arch>.exe: ONE bare, monolithic portable executable
carrying unmodified GNU Octave, Python 3.12 + PyQt6 + NumPy + Matplotlib + SciPy +
SymPy, OctaLab, vendor/octalink, and monolithic octc.exe.

.DESCRIPTION
Zero ZIPs, zero installers, zero external VC++ redistributables (statically linked /MT).
Run from a Visual Studio developer environment (vcvarsall x64 or amd64_arm64):
    pwsh packaging/windows/build.ps1 -Arch x86_64 -Out dist
    pwsh packaging/windows/build.ps1 -Arch arm64  -Out dist
#>
param(
    [Parameter(Mandatory)][ValidateSet("x86_64", "arm64")][string]$Arch,
    [Parameter(Mandatory)][string]$Out
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path "$PSScriptRoot/../..").Path
$Work = if ($env:WORK) { $env:WORK } else { Join-Path $Root "build/release-windows-$Arch" }
$Version = (python "$Root/packaging/bundle.py" version).Trim()
$Name = "OctaLab-$Version-windows-$Arch"

New-Item -ItemType Directory -Force $Out, $Work | Out-Null
$Out = (Resolve-Path $Out).Path

function Invoke-Checked([string]$Label, [scriptblock]$Block) {
    & $Block
    if ($LASTEXITCODE -ne 0) { throw "$Label failed with exit code $LASTEXITCODE" }
}

$Payload = Join-Path $Work "payload"
if (Test-Path $Payload) { Remove-Item -Recurse -Force $Payload }
New-Item -ItemType Directory -Force (Join-Path $Payload "octc"), (Join-Path $Payload "octalab") | Out-Null

# 1. Assemble relocatable Python 3.12 + PyQt6 + scientific stack via micromamba
$MambaExe = Join-Path $Work "micromamba.exe"
if (-not (Test-Path $MambaExe)) {
    $MambaTar = Join-Path $Work "micromamba.tar.bz2"
    Invoke-WebRequest "https://micro.mamba.pm/api/micromamba/win-64/latest" -OutFile $MambaTar
    Invoke-Checked "extract micromamba" { tar -xf $MambaTar -C $Work "Library/bin/micromamba.exe" }
    Copy-Item (Join-Path $Work "Library/bin/micromamba.exe") $MambaExe -Force
}

$EnvDir = Join-Path $Payload "env"
Invoke-Checked "micromamba create" {
    & $MambaExe create -y -p $EnvDir -c conda-forge --override-channels --platform win-64 `
        python=3.12 vc14_runtime numpy matplotlib-base scipy sympy pip zstandard
}
Invoke-Checked "pip PyQt6" {
    & (Join-Path $EnvDir "python.exe") -m pip install --no-cache-dir "PyQt6==6.7.1"
}
Invoke-Checked "verify Windows PyQt6 import" {
    $env:CONDA_DLL_SEARCH_MODIFICATION_ENABLE = "1"
    & (Join-Path $EnvDir "python.exe") -c "import PyQt6.QtWidgets, numpy, matplotlib, scipy, sympy; print('WIN_DEPS_OK')"
}

# 1b. Fetch official unmodified portable GNU Octave Windows release (.7z)
# From ftp.gnu.org, because ftpmirror.gnu.org can redirect to a mirror with a wrong certificate.
# The SHA-256 is that of the archive whose .sig is a good signature by the Octave maintainer,
# key DBD9C84E39FE1AAE99F04446B05F05B75D36644B of https://ftp.gnu.org/gnu/gnu-keyring.gpg.
$OctaveVer = "11.3.0"
$OctaveSha256 = "fd3cf0e885467a15211b8ceded42800432a5462481324d49a896ef257e05d1a0"
$Octave7z = Join-Path $Work "octave-$OctaveVer-w64.7z"
if (-not (Test-Path $Octave7z)) {
    $OctaveUrl = "https://ftp.gnu.org/gnu/octave/windows/octave-$OctaveVer-w64.7z"
    Write-Host "Downloading official GNU Octave $OctaveVer portable archive..."
    Invoke-WebRequest $OctaveUrl -OutFile $Octave7z -MaximumRetryCount 3 -RetryIntervalSec 15
}
$Actual = (Get-FileHash $Octave7z -Algorithm SHA256).Hash
if ($Actual -ne $OctaveSha256) {
    Remove-Item $Octave7z
    throw "SHA-256 mismatch for GNU Octave ${OctaveVer}: expected $OctaveSha256, got $Actual"
}
$SevenZip = (Get-Command 7z -ErrorAction SilentlyContinue).Source
if (-not $SevenZip -and (Test-Path "$env:ProgramFiles\7-Zip\7z.exe")) { $SevenZip = "$env:ProgramFiles\7-Zip\7z.exe" }
if (-not $SevenZip) { throw "7-Zip (7z.exe) is required on the build runner to unpack GNU Octave's .7z" }

$OctUnpack = Join-Path $Work "octave_unpack"
if (Test-Path $OctUnpack) { Remove-Item -Recurse -Force $OctUnpack }
Invoke-Checked "7z extract Octave" { & $SevenZip x -y -bso0 -bsp0 "-o$OctUnpack" $Octave7z }
$OctTop = Get-ChildItem $OctUnpack -Directory | Select-Object -First 1
if (-not $OctTop -or -not (Test-Path (Join-Path $OctTop.FullName "mingw64/bin/octave-cli.exe"))) {
    throw "Expected mingw64/bin/octave-cli.exe inside $Octave7z"
}
Move-Item $OctTop.FullName (Join-Path $Payload "octave")

# Trim build-only & non-runtime bloat from Octave & conda env (cuts ~46k files / ~1.7 GB
# uncompressed so first-run portable unpack finishes in seconds instead of minutes).
$OctDir = Join-Path $Payload "octave"
foreach ($rel in @(
    "usr", "var", "etc",
    "mingw64/include", "mingw64/libexec",
    "mingw64/lib/gcc", "mingw64/lib/cmake", "mingw64/lib/pkgconfig",
    "mingw64/share/doc", "mingw64/share/gtk-doc", "mingw64/share/info",
    "mingw64/share/man", "mingw64/share/locale", "mingw64/share/texinfo"
)) {
    $p = Join-Path $OctDir $rel
    if (Test-Path $p) { Remove-Item -Recurse -Force $p -ErrorAction SilentlyContinue }
}
# Octave's print converts figures with octave-svgconvert, which needs Qt's platform plugins.
Get-ChildItem (Join-Path $OctDir "mingw64/qt6") | Where-Object Name -ne "plugins" | Remove-Item -Recurse -Force
Get-ChildItem (Join-Path $OctDir "mingw64/qt6/plugins") | Where-Object Name -ne "platforms" | Remove-Item -Recurse -Force
Get-ChildItem (Join-Path $OctDir "mingw64/share") -Directory -Filter "cmake*" -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem (Join-Path $OctDir "mingw64/lib") -Filter "*.a" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem $EnvDir -Recurse -Directory -Include "__pycache__","tests","test" -ErrorAction SilentlyContinue | Where-Object { $_.FullName -notmatch 'sympy\\core|scipy\\stats|numpy\\testing' } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
foreach ($rel in @("Library/include", "Library/share/doc", "Library/share/man", "Library/share/info")) {
    $p = Join-Path $EnvDir $rel
    if (Test-Path $p) { Remove-Item -Recurse -Force $p -ErrorAction SilentlyContinue }
}

# Prove trimmed GNU Octave still runs cleanly before packing
Invoke-Checked "verify trimmed Octave" {
    $env:OCTAVE_HOME = Join-Path $OctDir "mingw64"
    & (Join-Path $OctDir "mingw64/bin/octave-cli.exe") --no-gui --quiet --eval "v=eig([1 2;3 4]); printf('TRIMMED_OCTAVE_OK %s %.3f\n', version, real(v(1)));"
}

# Prove that figures can still be converted. Without Qt's plugins octave-svgconvert never ends.
$Svg = Join-Path $Work "check.svg"
$Pdf = Join-Path $Work "check.pdf"
Set-Content $Svg '<svg xmlns="http://www.w3.org/2000/svg" width="100px" height="50px" viewBox="0 0 100 50"><rect width="50" height="50"/></svg>'
Remove-Item $Pdf -ErrorAction SilentlyContinue
$env:QT_PLUGIN_PATH = Join-Path $OctDir "mingw64/qt6/plugins"
$Convert = Start-Process (Join-Path $OctDir "mingw64/bin/octave-svgconvert.exe") -PassThru -NoNewWindow `
    -ArgumentList "`"$Svg`"", "pdf", "96.00", "none", "1", "`"$Pdf`""
$null = $Convert.Handle  # keeps the exit code readable
if (-not $Convert.WaitForExit(120000)) { $Convert.Kill(); throw "octave-svgconvert did not end" }
if ($Convert.ExitCode -ne 0 -or -not (Test-Path $Pdf)) { throw "octave-svgconvert failed with exit code $($Convert.ExitCode)" }
Remove-Item Env:QT_PLUGIN_PATH
Write-Host "TRIMMED_SVGCONVERT_OK"

# 2. Fetch SHA-256-verified monolithic octc binary for target Windows architecture
Invoke-Checked "fetch octc" {
    python "$Root/packaging/bundle.py" fetch-octc "windows-$Arch" (Join-Path $Payload "octc/octc.exe")
}

# 3. Stage OctaLab + unmodified vendor/octalink + vendor/octc
Invoke-Checked "stage octalab" {
    python "$Root/packaging/bundle.py" stage (Join-Path $Payload "octalab")
}

# 4. Fetch SHA-256-verified zstd 1.5.7 decompressor sources & compile static MSVC /MT launcher
Invoke-Checked "fetch zstd" {
    python "$Root/packaging/bundle.py" fetch-zstd $Work
}

$ZstdLib = Join-Path $Work "zstd-1.5.7/lib"
$ZstdSrcs = @(
    "$ZstdLib/common/debug.c",
    "$ZstdLib/common/entropy_common.c",
    "$ZstdLib/common/error_private.c",
    "$ZstdLib/common/fse_decompress.c",
    "$ZstdLib/common/xxhash.c",
    "$ZstdLib/common/zstd_common.c",
    "$ZstdLib/decompress/huf_decompress.c",
    "$ZstdLib/decompress/zstd_ddict.c",
    "$ZstdLib/decompress/zstd_decompress.c",
    "$ZstdLib/decompress/zstd_decompress_block.c"
)

$ObjDir = Join-Path $Work "obj"
New-Item -ItemType Directory -Force $ObjDir | Out-Null
$StubExe = Join-Path $Work "octalab_stub.exe"

Invoke-Checked "cl static launcher" {
    & cl.exe /nologo /O2 /MT /DZSTD_DISABLE_ASM `
        "/I$ZstdLib" "/I$ZstdLib/common" "/I$ZstdLib/decompress" `
        "/Fo$ObjDir\" "/Fe$StubExe" `
        "$Root/packaging/sfx/octalab_launcher.c" @ZstdSrcs `
        user32.lib gdi32.lib
}

# Verify zero dynamic VC++ / UCRT runtime dependency (hardware & OS agnostic)
$Deps = & dumpbin.exe /dependents $StubExe | Out-String
Write-Host $Deps
if ($Deps -match "vcruntime|msvcp|ucrtbase") {
    throw "Dynamic VC++/UCRT runtime dependency detected in $StubExe!"
}

# 5. Append zstd-compressed payload + 96-byte footer -> ONE monolithic portable .exe
$FinalExe = Join-Path $Out "$Name.exe"
Invoke-Checked "sfx pack" {
    & (Join-Path $EnvDir "python.exe") "$Root/packaging/sfx/sfx_pack.py" `
        --src $Payload `
        --version $Version `
        --stub $StubExe `
        --level 15 `
        --out $FinalExe
}

Get-Item $FinalExe | Format-Table Name, Length
