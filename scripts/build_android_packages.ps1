$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$EnvScript = Join-Path $RepoRoot ".tools\env.ps1"
if (Test-Path $EnvScript) {
    . $EnvScript
}
$env:GRADLE_USER_HOME = Join-Path $RepoRoot ".tools\gradle-home"
$env:ANDROID_USER_HOME = Join-Path $RepoRoot ".tools\android-user"
New-Item -ItemType Directory -Force -Path $env:GRADLE_USER_HOME, $env:ANDROID_USER_HOME | Out-Null

$AndroidDir = Join-Path $RepoRoot "android"
$ReleasesDir = Join-Path $RepoRoot "releases"
New-Item -ItemType Directory -Force -Path $ReleasesDir | Out-Null

# Ensure a gitignored local signing keystore exists for unsigned local builds if production keystore env is unset
if (-not $env:AV_KEYSTORE_PATH) {
    $LocalKs = Join-Path $RepoRoot ".tools\local-dev-signing.jks"
    if (-not (Test-Path $LocalKs)) {
        Write-Host "[KEYTOOL] Generating local gitignored signing keystore for build verification..."
        & keytool -genkeypair -v -keystore $LocalKs -storepass "avstudio-local-dev" -alias "avstudio-local" -keypass "avstudio-local-dev" -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=AV Studio Local Dev, O=AV Studio, C=US"
        if ($LASTEXITCODE -ne 0) { throw "Failed to generate local signing keystore" }
    }
    $env:AV_KEYSTORE_PATH = $LocalKs
    $env:AV_KEYSTORE_PASS = "avstudio-local-dev"
    $env:AV_KEY_ALIAS = "avstudio-local"
    $env:AV_KEY_PASS = "avstudio-local-dev"
}

Push-Location $AndroidDir
try {
    if (-not (Test-Path (Join-Path $AndroidDir "gradlew.bat"))) {
        Write-Host "[GRADLE] Generating Gradle Wrapper..."
        & gradle wrapper --gradle-version 8.10.2 --no-daemon
        if ($LASTEXITCODE -ne 0) { throw "Failed to generate Gradle wrapper" }
    }

    Write-Host "[TEST] Running Android JVM unit tests..."
    & .\gradlew.bat :core:testDebugUnitTest testStandardDebugUnitTest testLiteDebugUnitTest --no-daemon --max-workers=2
    if ($LASTEXITCODE -ne 0) { throw "Android unit tests failed" }

    Write-Host "[BUILD] Building Standard APK (AV-Studio.apk)..."
    & .\gradlew.bat assembleStandardRelease --no-daemon --max-workers=2
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FALLBACK] Release signing check or build failed; trying assembleStandardDebug..."
        throw "assembleStandardRelease failed"
    }

    Write-Host "[BUILD] Building Lite APK (AV-Studio-Lite.apk)..."
    & .\gradlew.bat assembleLiteRelease --no-daemon --max-workers=2
    if ($LASTEXITCODE -ne 0) { throw "assembleLiteRelease failed" }

    Write-Host "[BUILD] Building Android App Bundle (AV-Studio.aab)..."
    & .\gradlew.bat bundleStandardRelease --no-daemon --max-workers=2
    if ($LASTEXITCODE -ne 0) { throw "bundleStandardRelease failed" }

    $StdApk = Get-ChildItem "app\build\outputs\apk\standard\release" -Filter "*.apk" -ErrorAction SilentlyContinue | Select-Object -First 1
    $LiteApk = Get-ChildItem "app\build\outputs\apk\lite\release" -Filter "*.apk" -ErrorAction SilentlyContinue | Select-Object -First 1
    $StdAab = Get-ChildItem "app\build\outputs\bundle\standardRelease" -Filter "*.aab" -ErrorAction SilentlyContinue | Select-Object -First 1

    if ($StdApk) { Copy-Item $StdApk.FullName (Join-Path $ReleasesDir "AV-Studio.apk") -Force }
    if ($LiteApk) { Copy-Item $LiteApk.FullName (Join-Path $ReleasesDir "AV-Studio-Lite.apk") -Force }
    if ($StdAab) { Copy-Item $StdAab.FullName (Join-Path $ReleasesDir "AV-Studio.aab") -Force }

    Write-Host "=== PACKAGES PRODUCED ==="
    Get-ChildItem $ReleasesDir -File | Select-Object Name, Length
} finally {
    Pop-Location
}
