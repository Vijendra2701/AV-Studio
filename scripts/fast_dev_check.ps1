<#
.SYNOPSIS
    Fast change-based verification, cached Android incremental build, and stall-safe process guard.
.EXAMPLE
    .\scripts\fast_dev_check.ps1
    .\scripts\fast_dev_check.ps1 -All
    .\scripts\fast_dev_check.ps1 -BuildAndroidRelease
#>
param(
    [switch]$All,
    [switch]$BuildAndroidRelease,
    [int]$PytestTimeoutSeconds = 300,
    [int]$GradleTimeoutSeconds = 900
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

. .\.tools\env.ps1

function Invoke-BoundedProcess {
    param([string]$FilePath, [string[]]$ArgumentList, [int]$TimeoutSeconds, [string]$Label)
    Write-Host "==> Starting $Label (timeout=${TimeoutSeconds}s)..."
    $proc = Start-Process -FilePath $FilePath -ArgumentList $ArgumentList -NoNewWindow -PassThru
    $finished = $proc.WaitForExit($TimeoutSeconds * 1000)
    if (-not $finished) {
        Write-Warning "$Label stalled past ${TimeoutSeconds}s; terminating cleanly..."
        Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
        throw "$Label timed out after ${TimeoutSeconds}s"
    }
    if ($proc.ExitCode -ne 0) {
        throw "$Label failed with exit code $($proc.ExitCode)"
    }
    Write-Host "==> Completed $Label cleanly."
}

$changed = @()
try {
    $changed = @(git diff --name-only HEAD) + @(git ls-files --others --exclude-standard) | Sort-Object -Unique
} catch {
    $changed = @()
}

$pyTargets = New-Object System.Collections.Generic.List[string]
if ($All) {
    $pyTargets.Add("backend/tests")
} else {
    foreach ($f in $changed) {
        if ($f -match "^backend/(api|authentication|schemas|services)/(auth|storage|projects|creative|jobs)|^backend/main\.py|^backend/tests/test_history_storage_account") {
            if (-not $pyTargets.Contains("backend/tests/test_history_storage_account.py")) {
                $pyTargets.Add("backend/tests/test_history_storage_account.py")
            }
            if (-not $pyTargets.Contains("backend/tests/test_project_management.py")) {
                $pyTargets.Add("backend/tests/test_project_management.py")
            }
        }
        if ($f -match "^video-engine/|^ai-engine/|^audio-engine/") {
            if (-not $pyTargets.Contains("backend/tests/test_stabilization_quality_timestamps.py")) {
                $pyTargets.Add("backend/tests/test_stabilization_quality_timestamps.py")
            }
            if (-not $pyTargets.Contains("backend/tests/test_audio_choices.py")) {
                $pyTargets.Add("backend/tests/test_audio_choices.py")
            }
        }
    }
    if ($pyTargets.Count -eq 0 -and ($changed | Where-Object { $_ -match "\.py$" })) {
        $pyTargets.Add("backend/tests/test_history_storage_account.py")
        $pyTargets.Add("backend/tests/test_project_management.py")
    }
}

if ($pyTargets.Count -gt 0) {
    $env:PYTHONUNBUFFERED = "1"
    $pyArgs = @("-u", "-m", "pytest", "-v") + $pyTargets.ToArray()
    Invoke-BoundedProcess -FilePath ".\.venv\Scripts\python.exe" -ArgumentList $pyArgs -TimeoutSeconds $PytestTimeoutSeconds -Label "Python Tests"
} else {
    Write-Host "==> Skipping Python tests (no changed backend/AI/video files)."
}

$androidChanged = $All -or $BuildAndroidRelease -or ($changed | Where-Object { $_ -match "^android/" })
if ($androidChanged) {
    $env:GRADLE_USER_HOME = Join-Path $RepoRoot ".tools\gradle-home"
    $env:ANDROID_USER_HOME = Join-Path $RepoRoot ".tools\android-user"
    $env:LOCALAPPDATA = Join-Path $RepoRoot ".tools\android-user\local"
    $env:GRADLE_OPTS = "-Duser.home=`"$($env:ANDROID_USER_HOME)`""

    Push-Location (Join-Path $RepoRoot "android")
    try {
        $tasks = if ($BuildAndroidRelease) {
            @("assembleStandardRelease", "assembleLiteRelease", "bundleStandardRelease")
        } else {
            @(":core:testDebugUnitTest", ":app:testStandardDebugUnitTest")
        }
        $gradleArgs = $tasks + @("--offline", "--parallel", "--build-cache", "--configuration-cache", "--max-workers=2", "--console=plain")
        Invoke-BoundedProcess -FilePath (Join-Path $RepoRoot "android\gradlew.bat") -ArgumentList $gradleArgs -TimeoutSeconds $GradleTimeoutSeconds -Label "Android Gradle Build"
    } finally {
        Pop-Location
    }
}
