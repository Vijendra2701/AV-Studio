$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvScript = Join-Path $RepoRoot ".tools\env.ps1"
if (Test-Path $EnvScript) { . $EnvScript }

$VenvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
Push-Location $RepoRoot
try {
    & $VenvPy -m pytest -v backend/tests
    if ($LASTEXITCODE -ne 0) { throw "Backend pytest failed" }
} finally {
    Pop-Location
}
