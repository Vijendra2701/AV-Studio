# Run from the ORIGINAL Windows project. Existing signing identity only.
[CmdletBinding()]
param([switch]$Publish, [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
$repo = 'Vijendra2701/AV-Studio'
$commit = 'c9894e563fe48c7e034be00774ac81b4bc89e540'
$expected = '58c450aa26e3991f094423188cd2c501cad085fd2d3ef4a00c7b3a93f0c3899d'
$root = Split-Path -Parent $PSScriptRoot
$tools = Join-Path $root '.tools'
$envFile = Join-Path $tools 'env.ps1'
if (Test-Path -LiteralPath $envFile) { . $envFile }
if (!$env:AV_KEYSTORE_PATH) {
    $env:AV_KEYSTORE_PATH = Join-Path $tools 'local-dev-signing.jks'
    if (!(Test-Path -LiteralPath $env:AV_KEYSTORE_PATH -PathType Leaf)) {
        throw "Original .tools/local-dev-signing.jks missing. Restore its backup or configure AV_KEYSTORE_PATH and signing variables. No key generated."
    }
    # Use the same local development defaults as build_android_packages.ps1.
    if (!$env:AV_KEYSTORE_PASS) {
        $config = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'build_android_packages.ps1')
        if ($config -notmatch '\$env:AV_KEYSTORE_PASS\s*=\s*"([^"]+)"') { throw 'Configure signing variables locally.' }
        $env:AV_KEYSTORE_PASS = $Matches[1]
    }
    if (!$env:AV_KEY_ALIAS) { $env:AV_KEY_ALIAS = 'avstudio-local' }
    if (!$env:AV_KEY_PASS) { $env:AV_KEY_PASS = $env:AV_KEYSTORE_PASS }
}
if (!$env:AV_KEYSTORE_PASS -or !$env:AV_KEY_ALIAS -or !$env:AV_KEY_PASS) {
    throw 'Set the existing signing variables locally. Do not send passwords in chat.'
}
$env:AV_KEYSTORE_PATH = (Resolve-Path -LiteralPath $env:AV_KEYSTORE_PATH).Path
$cert = [System.IO.Path]::GetTempFileName()
try {
    & keytool -exportcert -keystore $env:AV_KEYSTORE_PATH -storepass:env AV_KEYSTORE_PASS -alias $env:AV_KEY_ALIAS -file $cert
    if ($LASTEXITCODE -ne 0) { throw 'Cannot open the original alias.' }
    if ((Get-FileHash -LiteralPath $cert -Algorithm SHA256).Hash -ne $expected) {
        throw 'Certificate mismatch with AV Studio 1.0.7. No release will be published.'
    }
} finally { Remove-Item -LiteralPath $cert -Force }
Write-Host 'Certificate matches AV Studio 1.0.7.'
if ($CheckOnly) { return }
if ($Publish) {
    $login = gh api user --jq .login
    if ($LASTEXITCODE -ne 0 -or $login -ne 'Vijendra2701') { throw 'Select Vijendra2701 with gh auth switch before publishing.' }
    $current = gh api "repos/$repo/releases/latest" --jq .tag_name
    if ($LASTEXITCODE -ne 0 -or $current -ne 'v1.0.7') { throw 'Check the current stable release first. No changes made.' }
}
$bt = Join-Path $env:ANDROID_HOME 'build-tools\35.0.0'
$signer = Join-Path $bt 'apksigner.bat'
$aapt = Join-Path $bt 'aapt.exe'
if (!(Test-Path $signer) -or !(Test-Path $aapt)) { throw 'Android SDK build tools 35.0.0 required.' }
$env:GRADLE_USER_HOME = Join-Path $tools 'gradle-home'
$env:ANDROID_USER_HOME = Join-Path $tools 'android-user'
$env:AV_CLOUD_URL = 'https://kumawatvijay901--av-studio-api.us-east.modal.run/'
$env:AV_PREVIEW = 'false'
$stage = Join-Path $tools ("signed108-" + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $stage | Out-Null
$src = Join-Path $stage 'source'
# Build the reviewed source in isolation. Preserve the user's working tree.
git clone --quiet --no-checkout "https://github.com/$repo.git" $src
if ($LASTEXITCODE -ne 0) { throw 'Cannot fetch original project.' }
git -C $src checkout --quiet --detach $commit
if ($LASTEXITCODE -ne 0) { throw 'Reviewed commit unavailable.' }
Push-Location (Join-Path $src 'android')
try {
    & .\gradlew.bat --no-daemon --max-workers=2 assembleStandardRelease assembleLiteRelease
    if ($LASTEXITCODE -ne 0) { throw 'Release build failed. No debug fallback.' }
    foreach ($flavor in 'standard','lite') {
        $apk = "app\build\outputs\apk\$flavor\release\app-$flavor-release.apk"
        $info = & $signer verify --print-certs $apk
        if ($LASTEXITCODE -ne 0 -or !($info -match "^Signer #1 certificate SHA-256 digest: $expected\s*$")) { throw "Invalid $flavor signature." }
        $package = 'com.avstudio.app'
        $name = 'AV-Studio.apk'
        if ($flavor -eq 'lite') { $package += '.lite'; $name = 'AV-Studio-Lite.apk' }
        $meta = & $aapt dump badging $apk
        if ($LASTEXITCODE -ne 0 -or !$meta[0].StartsWith("package: name='$package' versionCode='9' versionName='1.0.8")) { throw "Wrong $flavor package or version." }
        Copy-Item -LiteralPath $apk -Destination (Join-Path $stage $name)
    }
} finally { Pop-Location }
Write-Host "Both signed updates verified in $stage"
if ($Publish) {
    $standard = Join-Path $stage 'AV-Studio.apk'
    $lite = Join-Path $stage 'AV-Studio-Lite.apk'
    gh release create v1.0.8 $standard $lite --repo $repo --target $commit --title 'AV Studio v1.0.8' --notes 'In-place update for the corresponding v1.0.7 edition. Improved editing commands, YouTube preview colour references and animated Subscribe and bell graphics.' --latest
    if ($LASTEXITCODE -ne 0) { throw 'Publication failed. Check GitHub Releases before retrying.' }
    gh release view v1.0.8 --repo $repo --json url,assets --jq '.url, .assets[].name'
    if ($LASTEXITCODE -ne 0) { throw 'Recheck release status on GitHub.' }
}
