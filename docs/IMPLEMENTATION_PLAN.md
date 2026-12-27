# AV Studio — Implementation Plan

## 1. Verified Environment Audit

Conducted directly on the target development host before implementation:

| Component | Detected State | Impact & Action |
|---|---|---|
| OS | Windows 64-bit, 4 logical processors | Target Windows toolchain & cross-platform backend |
| RAM | 7.75 GB total (~2.16 GB free at audit) | Enforce `-Xmx2048m` Gradle/Kotlin caps, single concurrent render worker (`AV_MAX_CONCURRENT_RENDERS=1`), streaming I/O, CPU `int8` Whisper/ONNX models, GPU worker offload for heavy video generation |
| GPU | Intel(R) UHD Graphics (no NVIDIA/CUDA) | Software encoding (`libx264` ultrafast/medium) + CPU OpenCV/FFmpeg/Faster-Whisper locally; remote GPU worker adapters for Diffusion/Wan/CogVideoX/MusicGen/OpenVoice |
| Disk | C: 305.95 GB free, D: 261.25 GB free, E: 251.50 GB free | Sufficient for Android SDK, Python venv, FFmpeg, and test media |
| Git / Node | Git 2.56.0, Node.js 26.13.0 | Ready |
| JDK / Gradle / Android SDK | Not installed | Bootstrap portable JDK 17, Gradle 8.10.2, Android SDK (`platform-tools`, `platforms;android-35`, `build-tools;35.0.0`) into `.tools/` via `scripts/setup_dev_toolchain.ps1` |
| Python | MS Store stub only (not installed) | Bootstrap standalone Python 3.12 via Astral `uv` into `.tools/` |
| FFmpeg / FFprobe | Not installed globally | Bootstrap Windows FFmpeg/FFprobe static binaries into `.tools/ffmpeg/` |
| Docker | Not installed; WSL has no distros | Ship full production `docker-compose.yml` + Dockerfiles + Nginx configs while executing live backend natively in Python venv for local runtime & testing on 8 GB RAM |

---

## 2. Architecture & Design Decisions

1. **Monorepo Organization**: Matches the modular layout (`android/`, `backend/`, `ai-engine/`, `video-engine/`, `audio-engine/`, `infrastructure/`, `scripts/`, `docs/`, `test-assets/`, `releases/`, `LICENSES/`).
2. **Strict Non-Simulation Policy**:
   - All video/audio edits compile from a strictly validated JSON `EditingPlan` into parameterized FFmpeg/OpenCV/Media3 operations through an allowlisted `ToolRegistry`.
   - Zero arbitrary AI shell execution; zero hardcoded video responses; zero fake AI media generation. If an external GPU generative worker (e.g. ComfyUI/Wan/CogVideoX/MusicGen/OpenVoice) is not configured or reachable, the system cleanly reports the capability status and requirement rather than substituting fake media.
3. **Original Voice Preservation Invariant**:
   - `preserve_original_voice` defaults to `true`.
   - Original uploaded files are stored immutably (read-only + SHA-256 verified) and never overwritten.
   - Audio processing separates dialogue (`original_dialogue_stream`) from background music (`music_stream`), applies automatic ducking, and stores reversible voice transform descriptors so `"restore original voice"` restores exact source dialogue.
4. **Hybrid Local + Online Execution**:
   - **Android Standard (`AV-Studio.apk` & `AV-Studio.aab`)**: Media3 ExoPlayer, Media3 Transformer (local proxy/trim/lightweight transcode), local media metadata extraction, device capability telemetry, Android Keystore token protection, WorkManager background sync, Google Photo Picker & SAF, Compose Material 3 dark/light UI.
   - **Android Lite (`AV-Studio-Lite.apk`)**: Identical autonomous workflow, UI, chat, voice commands, brand kits, preview, and export—configured to offload heavy local transforms to the backend and strip heavy local ML/codec native binaries for smaller APK size.
   - **Backend + Engines**: FastAPI + Pydantic v2 + SQLAlchemy 2.0 (SQLite local dev / PostgreSQL prod) + Alembic migrations + durable async job worker (Celery/Redis prod or SQLite/asyncio worker dev) + SSE real-time progress + signed URLs + FFmpeg/OpenCV/PySceneDetect/Faster-Whisper/Ollama adapters.

---

## 3. Execution Phases

- **Phase 0 (Toolchain)**: Bootstrap JDK 17, Android SDK 35, Gradle, Python 3.12, and FFmpeg/FFprobe inside `.tools/` (gitignored).
- **Phase 1 (Foundation)**: Backend Auth (Argon2id + JWT rotation), SQLite/PostgreSQL schema + Alembic, chunked resumable media upload with SHA-256 & magic-byte validation, Project & Job API, Command Understanding + Editing Planner + FFmpeg Execution + MP4 export, Android Core/Auth/Home/New Project/Upload/Chat/Preview/Export foundation.
- **Phase 2 (Autonomous Editing Engine)**: PySceneDetect + OpenCV shot/blur/shake/black-frame analysis, Faster-Whisper multilingual ASR (English/Hindi/Hinglish), highlight selector, ASS/SRT/VTT animated & Devanagari-safe subtitles, FFmpeg color grading + transitions (`xfade`), audio ducking & music mixing, conversational plan diffing & version history.
- **Phase 3 (Professional Editing & Voice Control)**: Keyframe zoom/pan/position/scale/rotation/opacity, OpenCV face/subject tracking + smart 9:16 reframing, vidstab/optical stabilization, chroma key & background blur, noise/echo reduction, EBU R128 loudness normalization, formant-aware pitch & tempo control, voice/music separation & reversible voice restoration.
- **Phase 4 (Generative AI & Voice Commands)**: Pluggable adapters for Image (Diffusers/ComfyUI), Video (Wan/CogVideoX), Music (MusicGen + authorized royalty-free stem mixer), Voice/TTS (Piper/Kokoro + authorized OpenVoice profile management), Android microphone voice commands with editable transcription & multilingual detection.
- **Phase 5 (Intelligent Personalization & Social Media)**: Reference video style extractor & reusable style profiles (without copying copyrighted assets), Brand Kits (logos, colors, fonts, intros/outros), Preference Memory & feedback learning with user reset/delete, multi-clip long-to-short extraction (`9:16`, `16:9`, `1:1`, `4:5`, `4:3`, `21:9`), multi-platform export presets.
- **Phase 6 (QA, Self-Correction, Security & Packaging)**: Automated QA Agent (duration, black frames, sync, clipping, subtitle overflow, aspect ratio, voice preservation), bounded Self-Correction Agent (max 3 retries), security hardening & prompt-injection isolation, 4K export support, full automated test execution (Tests 1–14), Docker/Nginx deployment bundle, `AV-Studio.apk`, `AV-Studio-Lite.apk`, `AV-Studio.aab`, and complete docs.
