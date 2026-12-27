# Actual Test Execution Report — AV Studio

All tests below were executed directly in this workspace after final source edits.

## 1. Backend, AI, Video, and Audio Automated Suite (`pytest`)
- **Command**: `.venv\Scripts\python.exe -m pytest -v backend/tests`
- **Outcome**: **9 passed, 0 failed** in `190.00s` (with `2` harmless `aiosqlite` event-loop teardown thread warnings).

| Test Case | Verified Scope | Result |
|---|---|---|
| `test_devanagari_and_hinglish_subtitles_generation` | SRT, VTT, and ASS subtitle file generation with Devanagari and Hinglish Unicode | PASSED |
| `test_self_correction_fixes_clipping_and_black_frames` | Bounded QA self-correction mutating trim, music gain, and duration bounds | PASSED |
| `test_brand_kit_voice_consent_and_memory_lifecycle` | Brand Kit CRUD, mandatory speaker consent enforcement on voice profiles, profile deletion | PASSED |
| `test_e2e_scenarios_1_to_14` | End-to-end real FFmpeg video generation, resumable chunked upload recovery, cross-user 404 isolation, autonomous 9:16 edit + QA + original 165Hz voice preservation, pitch lowering ("Make my voice deeper") verified via FFT, original voice restoration verified via FFT, conversational music-only revision preserving unaffected settings, Hinglish instruction, reference style extraction, 4K `2160x3840` export verified via FFprobe, procedural BGM synthesis + honest unconfigured GPU video worker reporting, source SHA-256 immutability | PASSED |
| `test_worker_restart_recovery_multiclip_and_memory_learning` | `DurableJobCoordinator.start()` recovery of interrupted `running` jobs, multi-clip (`2` shorts) generation, feedback approval learning into `user_preferences` and reset | PASSED |
| `test_multilingual_commands_english_hindi_hinglish` | Command Understanding Agent parsing Hinglish, Hindi Devanagari, typos, and multi-clip counts | PASSED |
| `test_voice_preservation_guard_blocks_unauthorized_pitch_change` | Voice Preservation Guard zeroing unauthorized pitch/tempo shifts | PASSED |
| `test_plan_validator_rejects_unowned_media_and_4k_overflow` | Ownership validation on `EditingPlanSchema` | PASSED |
| `test_security_sanitizers_block_traversal_and_prompt_injection` | Path traversal filename sanitization & prompt-injection filtering | PASSED |

## 2. Database Migration Verification (`Alembic`)
- **Command**: `alembic revision --autogenerate -m "initial_schema"` followed by `alembic upgrade head` against SQLite.
- **Outcome**: Generated [da7c5cf31bcb_initial_schema.py](file:///e:/AV%20Studio/backend/database/migrations/versions/da7c5cf31bcb_initial_schema.py) and upgraded all 18 tables and indexes cleanly.

## 3. Android JVM Unit Tests & Release Packaging (`Gradle`)
- **Commands**: `scripts/build_android_packages.ps1` (`:core:testDebugUnitTest`, `testStandardDebugUnitTest`, `testLiteDebugUnitTest`, `assembleStandardRelease`, `assembleLiteRelease`, `bundleStandardRelease`)
- **Outcome**:
  - `:core:testDebugUnitTest` (`CoreModelTest`): **1 passed, 0 failed**
  - `testStandardDebugUnitTest` (`VariantAndModelUnitTest`): **2 passed, 0 failed**
  - `testLiteDebugUnitTest` (`VariantAndModelUnitTest`): **2 passed, 0 failed**
  - `:app:lintVitalStandardRelease`: **PASSED** (0 errors)
  - Release packages produced and verified:
    - [AV-Studio.apk](file:///e:/AV%20Studio/releases/AV-Studio.apk) (`5,338,391` bytes) — `apksigner verify` passed
    - [AV-Studio-Lite.apk](file:///e:/AV%20Studio/releases/AV-Studio-Lite.apk) (`4,951,261` bytes) — `apksigner verify` passed
    - [AV-Studio.aab](file:///e:/AV%20Studio/releases/AV-Studio.aab) (`6,566,744` bytes) — `jarsigner -verify` passed

## 4. Not Executed in Local Environment (Hardware/Runtime Boundaries)
- Android instrumented Compose tests (`connectedAndroidTest` in [ComposeSmokeTest.kt](file:///e:/AV%20Studio/android/app/src/androidTest/java/com/avstudio/app/ComposeSmokeTest.kt)) were written but not executed on-device because no Android physical device or AVD emulator is attached (`adb` has no devices).
- Docker Compose (`docker compose up`) was not executed locally because Docker Desktop / WSL Linux distros are not installed on this 8 GB host.
- External GPU neural workers (Ollama Qwen, Faster-Whisper model download, Wan/CogVideoX, Stable Diffusion, MusicGen, OpenVoice) were not executed live because no NVIDIA GPU or downloaded model weights are present locally.
