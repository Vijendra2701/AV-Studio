$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvScript = Join-Path $RepoRoot ".tools\env.ps1"
if (Test-Path $EnvScript) { . $EnvScript }

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPy)) { throw "Python venv missing at $VenvPy" }

Push-Location $RepoRoot
try {
    & $VenvPy -m alembic upgrade head
    & $VenvPy -m uvicorn av_backend.main:app --host 0.0.0.0 --port 8000
} finally {
    Pop-Location
}
