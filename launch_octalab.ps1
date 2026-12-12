$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($env:OCTALAB_PYTHON) {
    $py = $env:OCTALAB_PYTHON
} elseif (Test-Path (Join-Path $dir ".venv\Scripts\python.exe")) {
    $py = Join-Path $dir ".venv\Scripts\python.exe"
} else {
    $py = "python"
}
& $py (Join-Path $dir "launch_octalab.py") @args
