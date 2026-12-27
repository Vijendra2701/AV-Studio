# Android Installation Guide — AV Studio

## Release Packages (`releases/`)
- `AV-Studio.apk` — Standard variant with on-device Media3 Transformer & Effects (`com.avstudio.app`).
- `AV-Studio-Lite.apk` — Lightweight variant optimized for low-memory devices; routes heavy transforms to backend (`com.avstudio.app.lite`).
- `AV-Studio.aab` — Android App Bundle for Google Play / store distribution.

## Installing APK on Device or Emulator
```powershell
adb install -r releases\AV-Studio.apk
# Or lightweight variant:
adb install -r releases\AV-Studio-Lite.apk
```

## Building from Source
1. Run `scripts\setup_dev_toolchain.ps1` (installs portable JDK 17, Gradle 8.10.2, Android SDK 35).
2. Optional production signing: export `AV_KEYSTORE_PATH`, `AV_KEYSTORE_PASS`, `AV_KEY_ALIAS`, and `AV_KEY_PASS`.
3. Run `scripts\build_android_packages.ps1`.

## Connecting to Your Backend
- In **Debug** builds, the default URL targets `http://10.0.2.2:8000/` (Android Emulator loopback to host).
- In **Release** builds, `localhost` is never hardcoded; tap **Server** on the Login screen or open **Settings -> Backend & Hardware Capabilities** to enter your HTTPS backend URL (or LAN IP during local testing).
