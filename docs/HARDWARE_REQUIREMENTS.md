# Hardware Requirements — AV Studio

## Minimum Development & Single-Node Host (Verified 8 GB Baseline)
- **RAM**: 8 GB system RAM (backend enforces `AV_MAX_CONCURRENT_RENDERS=1` and `AV_LOW_MEMORY_MODE=true`; Android Gradle capped at `-Xmx2048m`).
- **CPU**: 4 logical cores x86_64/ARM64 (software H.264 `libx264` + Faster-Whisper `int8` CPU inference supported).
- **Disk**: 15 GB free minimum for Android SDK, Python venv, FFmpeg, and media workspace.
- **GPU**: Optional for core editing. Required (`>= 8–16 GB VRAM` NVIDIA CUDA) only for neural AI video generation (Wan 2.1 / CogVideoX), Stable Diffusion XL, or MusicGen GPU workers.

## Android Client Requirements
- **OS**: Android 10 (API 29) or newer; Target SDK 35.
- **AV-Studio-Lite.apk**: Recommended for low-RAM (2–4 GB) Android devices; offloads heavy media transforms to the configured backend.
- **AV-Studio.apk / .aab**: Full standard variant with Media3 Transformer & Effects.
