# Known Limitations and External Environment Blockers

1. **No NVIDIA GPU or Local Model Weights on Host**:
   - The inspected Windows host has 7.75 GB RAM, Intel(R) UHD Graphics, and no CUDA GPU, Ollama service, or downloaded HuggingFace/Whisper weights.
   - Neural AI video generation (Wan 2.1 / CogVideoX), Diffusion image generation, and OpenVoice cloning require connecting an external GPU worker via `.env` (`AV_VIDEO_GEN_URL`, `AV_IMAGE_GEN_URL`, `AV_VOICE_CLONE_URL`). When unconfigured, AV Studio explicitly reports `unavailable` rather than simulating outputs.
   - Speech-to-text subtitles require installing the optional `[asr]` extra (`faster-whisper`) or configuring an ASR worker; without it, command parsing works cleanly while spoken-dialogue subtitle extraction reports that ASR weights are absent.
2. **Headless Windows Media Foundation Absence**:
   - On Windows hosts lacking `mfplat.dll`/`mf.dll`, prebuilt `opencv-python` fails DLL loading. `video-engine/analysis/video_analyzer.py` automatically detects this and falls back to real FFmpeg RGB24 pixel-pipe + NumPy analysis (`scene_count`, brightness, Laplacian sharpness, motion score, dHash duplicates, color palette). Note that Haar face detection is active when OpenCV loads cleanly on Linux/standard Windows and falls back to center framing in the FFmpeg+NumPy fallback.
3. **Android Device / Emulator Execution**:
   - All Android APK (`AV-Studio.apk`, `AV-Studio-Lite.apk`) and AAB (`AV-Studio.aab`) packages compiled, passed lint, passed JVM unit tests, and passed signature verification (`apksigner`/`jarsigner`). Live device UI execution (`connectedAndroidTest`) requires attaching a physical Android 10+ device or starting an AVD emulator.
4. **Release Keystore**:
   - Local builds in `releases/` were signed using an ephemeral gitignored local development keystore (`CN=AV Studio Local Dev`). Before Play Store or public distribution, supply a production release keystore via `AV_KEYSTORE_PATH`, `AV_KEYSTORE_PASS`, `AV_KEY_ALIAS`, and `AV_KEY_PASS`.
5. **Docker Desktop Not Installed Locally**:
   - `docker-compose.yml`, `Dockerfile.backend`, `Dockerfile.worker-gpu`, and `nginx.conf` were authored for production deployment but not executed locally because Docker is not installed on the host.
