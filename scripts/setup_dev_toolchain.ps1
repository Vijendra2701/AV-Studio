$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ToolsDir = Join-Path $RepoRoot ".tools"
$DownloadsDir = Join-Path $ToolsDir "downloads"

New-Item -ItemType Directory -Force -Path $ToolsDir, $DownloadsDir | Out-Null

function Download-File {
    param([string]$Url, [string]$OutFile, [string]$Label)
    if (Test-Path $OutFile) {
        $size = (Get-Item $OutFile).Length
        if ($size -gt 1024) {
            Write-Host "[SKIP] $Label already downloaded ($size bytes)"
            return
        }
    }
    Write-Host "[DOWNLOAD] $Label from $Url"
    & curl.exe -sS -L --fail --retry 3 --retry-delay 2 -o $OutFile $Url
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to download $Label from $Url"
    }
}

# 1. Astral uv + Standalone CPython 3.12
$UvDir = Join-Path $ToolsDir "uv"
$UvExe = Join-Path $UvDir "uv.exe"
$PythonInstallDir = Join-Path $ToolsDir "python"
if (-not (Test-Path $UvExe)) {
    $UvZip = Join-Path $DownloadsDir "uv-win64.zip"
    Download-File "https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip" $UvZip "Astral uv"
    New-Item -ItemType Directory -Force -Path $UvDir | Out-Null
    & tar.exe -xf $UvZip -C $UvDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract uv" }
}
$env:UV_PYTHON_INSTALL_DIR = $PythonInstallDir
$PyExe = Get-ChildItem $PythonInstallDir -Filter "python.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $PyExe) {
    Write-Host "[INSTALL] Python 3.12 via uv..."
    & $UvExe python install 3.12
    if ($LASTEXITCODE -ne 0) { throw "Failed to install Python 3.12 via uv" }
    $PyExe = Get-ChildItem $PythonInstallDir -Filter "python.exe" -Recurse | Select-Object -First 1 -ExpandProperty FullName
}
Write-Host "[OK] Python: $PyExe"

# 2. FFmpeg & FFprobe (Windows x64)
$FfmpegDir = Join-Path $ToolsDir "ffmpeg"
$FfmpegExe = Get-ChildItem $FfmpegDir -Filter "ffmpeg.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $FfmpegExe) {
    $FfmpegZip = Join-Path $DownloadsDir "ffmpeg-win64-gpl.zip"
    Download-File "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" $FfmpegZip "FFmpeg Win64 GPL"
    New-Item -ItemType Directory -Force -Path $FfmpegDir | Out-Null
    & tar.exe -xf $FfmpegZip -C $FfmpegDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract FFmpeg" }
    $FfmpegExe = Get-ChildItem $FfmpegDir -Filter "ffmpeg.exe" -Recurse | Select-Object -First 1 -ExpandProperty FullName
}
$FfmpegBinDir = Split-Path -Parent $FfmpegExe
Write-Host "[OK] FFmpeg bin: $FfmpegBinDir"

# 3. Eclipse Temurin JDK 17
$JdkBaseDir = Join-Path $ToolsDir "jdk-17"
$JavaExe = Get-ChildItem $JdkBaseDir -Filter "java.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $JavaExe) {
    $JdkZip = Join-Path $DownloadsDir "temurin-jdk17-win64.zip"
    Download-File "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse" $JdkZip "Eclipse Temurin JDK 17"
    New-Item -ItemType Directory -Force -Path $JdkBaseDir | Out-Null
    & tar.exe -xf $JdkZip -C $JdkBaseDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract JDK 17" }
    $JavaExe = Get-ChildItem $JdkBaseDir -Filter "java.exe" -Recurse | Select-Object -First 1 -ExpandProperty FullName
}
$JavaHome = Split-Path -Parent (Split-Path -Parent $JavaExe)
Write-Host "[OK] JAVA_HOME: $JavaHome"

# 4. Gradle 8.10.2
$GradleBaseDir = Join-Path $ToolsDir "gradle"
$GradleBat = Get-ChildItem $GradleBaseDir -Filter "gradle.bat" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if (-not $GradleBat) {
    $GradleZip = Join-Path $DownloadsDir "gradle-8.10.2-bin.zip"
    Download-File "https://services.gradle.org/distributions/gradle-8.10.2-bin.zip" $GradleZip "Gradle 8.10.2"
    New-Item -ItemType Directory -Force -Path $GradleBaseDir | Out-Null
    & tar.exe -xf $GradleZip -C $GradleBaseDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract Gradle" }
    $GradleBat = Get-ChildItem $GradleBaseDir -Filter "gradle.bat" -Recurse | Select-Object -First 1 -ExpandProperty FullName
}
$GradleBinDir = Split-Path -Parent $GradleBat
Write-Host "[OK] Gradle bin: $GradleBinDir"

# 5. Android SDK Command-Line Tools & SDK 35
$AndroidSdkDir = Join-Path $ToolsDir "android-sdk"
$CmdlineToolsDir = Join-Path $AndroidSdkDir "cmdline-tools"
$LatestToolsDir = Join-Path $CmdlineToolsDir "latest"
$SdkManagerBat = Join-Path $LatestToolsDir "bin\sdkmanager.bat"
if (-not (Test-Path $SdkManagerBat)) {
    $CmdZip = Join-Path $DownloadsDir "commandlinetools-win.zip"
    Download-File "https://dl.google.com/android/repository/commandlinetools-win-11076708_latest.zip" $CmdZip "Android Command-Line Tools"
    New-Item -ItemType Directory -Force -Path $CmdlineToolsDir | Out-Null
    $TempExtract = Join-Path $ToolsDir "cmdline-tmp"
    if (Test-Path $TempExtract) { Remove-Item -Recurse -Force $TempExtract }
    New-Item -ItemType Directory -Force -Path $TempExtract | Out-Null
    & tar.exe -xf $CmdZip -C $TempExtract
    if ($LASTEXITCODE -ne 0) { throw "Failed to extract Android cmdline-tools" }
    if (Test-Path $LatestToolsDir) { Remove-Item -Recurse -Force $LatestToolsDir }
    Move-Item (Join-Path $TempExtract "cmdline-tools") $LatestToolsDir
    Remove-Item -Recurse -Force $TempExtract
}

$env:JAVA_HOME = $JavaHome
$env:ANDROID_HOME = $AndroidSdkDir
$env:ANDROID_SDK_ROOT = $AndroidSdkDir
$env:PATH = "$JavaHome\bin;$FfmpegBinDir;$GradleBinDir;$UvDir;$(Split-Path -Parent $PyExe);$LatestToolsDir\bin;$AndroidSdkDir\platform-tools;$env:PATH"

$PlatformJar = Join-Path $AndroidSdkDir "platforms\android-35\android.jar"
$BuildToolsDir = Join-Path $AndroidSdkDir "build-tools\35.0.0"
if (-not (Test-Path $PlatformJar) -or -not (Test-Path $BuildToolsDir)) {
    Write-Host "[INSTALL] Accepting Android SDK licenses and installing platform-tools, android-35, build-tools;35.0.0..."
    $YesLines = (1..20 | ForEach-Object { "y" }) -join "`n"
    $ErrorActionPreference = "Continue"
    $YesLines | & $SdkManagerBat --sdk_root=$AndroidSdkDir --licenses | Out-Null
    & $SdkManagerBat --sdk_root=$AndroidSdkDir "platform-tools" "platforms;android-35" "build-tools;35.0.0"
    $SdkExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($SdkExit -ne 0) { throw "sdkmanager failed with exit code $SdkExit" }
}
Write-Host "[OK] Android SDK: $AndroidSdkDir"

# 6. Write workspace env helper and android/local.properties
$EnvScriptPath = Join-Path $ToolsDir "env.ps1"
@"
`$env:JAVA_HOME = "$JavaHome"
`$env:ANDROID_HOME = "$AndroidSdkDir"
`$env:ANDROID_SDK_ROOT = "$AndroidSdkDir"
`$env:AV_FFMPEG_BIN = "$FfmpegBinDir\ffmpeg.exe"
`$env:AV_FFPROBE_BIN = "$FfmpegBinDir\ffprobe.exe"
`$env:PATH = "$JavaHome\bin;$FfmpegBinDir;$GradleBinDir;$UvDir;$(Split-Path -Parent $PyExe);$LatestToolsDir\bin;$AndroidSdkDir\platform-tools;" + `$env:PATH
"@ | Set-Content -Encoding UTF8 $EnvScriptPath

$AndroidDir = Join-Path $RepoRoot "android"
New-Item -ItemType Directory -Force -Path $AndroidDir | Out-Null
$EscapedSdk = $AndroidSdkDir.Replace("\", "\\").Replace(":", "\:")
"sdk.dir=$EscapedSdk" | Set-Content -Encoding ASCII (Join-Path $AndroidDir "local.properties")

Write-Host "=== TOOLCHAIN READY ==="
& java -version
& $PyExe --version
& $FfmpegExe -version | Select-Object -First 2
& $GradleBat --version | Select-Object -First 4
