# AV Studio — Third-Party Software & AI Model License Inventory

Every dependency and optional AI model candidate used by AV Studio has been audited for license terms, commercial distribution compatibility, and attribution requirements.

## 1. Android Application Stack

| Component | License | Usage | Redistribution / Notes |
|---|---|---|---|
| Kotlin & Coroutines | Apache-2.0 | Language & async runtime | Permissive |
| Jetpack Compose & Material 3 | Apache-2.0 | UI framework | Permissive |
| AndroidX Media3 (ExoPlayer / Transformer) | Apache-2.0 | Playback & on-device transforms | Permissive |
| Hilt / Dagger | Apache-2.0 | Dependency injection | Permissive |
| Room & DataStore | Apache-2.0 | Local persistence | Permissive |
| WorkManager | Apache-2.0 | Reliable background tasks | Permissive |
| Retrofit & OkHttp | Apache-2.0 | Chunked network transport | Permissive |
| AndroidX Security Crypto / Keystore | Apache-2.0 | Token encryption | Permissive |
| Coil | Apache-2.0 | Image/thumbnail loading | Permissive |

## 2. Backend & Media Processing Stack

| Component | License | Usage | Notes |
|---|---|---|---|
| Python 3.12 | PSF License | Backend & engines | Permissive |
| FastAPI | MIT | Async REST & SSE API | Permissive |
| Pydantic v2 | MIT | Strict schema validation | Permissive |
| SQLAlchemy & Alembic | MIT | ORM & migrations | Permissive |
| Argon2-cffi | MIT | Argon2id password hashing | Permissive |
| PyJWT / Cryptography | MIT / Apache-2.0 | JWT & HMAC signatures | Permissive |
| Celery & Redis-py | BSD-3-Clause / MIT | Distributed task queue | Permissive |
| OpenCV (`opencv-python-headless`) | Apache-2.0 | Frame, blur, face, motion analysis | Permissive (headless avoids GPL Qt deps) |
| PySceneDetect | BSD-3-Clause | Shot boundary detection | Permissive |
| NumPy / SciPy | BSD-3-Clause | DSP & array processing | Permissive |
| Pillow & qrcode | HPND / BSD-3-Clause | Motion graphics, thumbnails & QR badges | Permissive |
| FFmpeg / FFprobe (LGPL build or GPL build) | LGPL-2.1+ or GPL-3.0 | Video/audio rendering & inspection | **Important**: `BtbN` GPL build includes `libx264`/`libx265` (`GPL-2.0/3.0`). Self-hosted backend execution respects GPL; for LGPL-only redistribution switch to LGPL FFmpeg + OpenH264 (`BSD-2-Clause`) or hardware MediaCodec. |

## 3. Optional AI Model Adapters & Weight License Audit

| Capability | Candidate Model / Tool | Code License | Model Weight License / Caveats | Default Policy |
|---|---|---|---|---|
| Command LLM | Qwen 2.5 (3B/7B via Ollama / llama.cpp) | Apache-2.0 | Apache-2.0 (Qwen 2.5 <=32B open weights; verify exact variant tag) | Permitted, self-hosted |
| Visual Understanding | Qwen2.5-VL | Apache-2.0 | Qwen Research / Apache-2.0 (check specific 7B/3B card) | Permitted, self-hosted |
| Speech Recognition | Faster-Whisper / Whisper | MIT | MIT | Permitted, commercial-friendly |
| Text-to-Speech | Piper / Kokoro | MIT / Apache-2.0 | Per-voice licenses vary (MIT/CC0/CC-BY); enforce per-voice attribution | Check voice card before shipping |
| Music Generation | AudioCraft MusicGen | MIT (code) | **CC-BY-NC 4.0 (Non-Commercial)** for Meta MusicGen pretrained weights! | **Blocked for commercial SaaS** unless replaced with Apache/CC0 music models (e.g. Stable Audio Open Small/Riffusion or CC0 royalty-free tracks) |
| Image Generation | Stable Diffusion XL / SD 1.5 | CreativeML OpenRAIL-M / OpenRAIL++ | Commercial allowed with usage restrictions (no harmful content) | Optional GPU worker |
| Video Generation | Wan 2.1 / CogVideoX | Apache-2.0 | Apache-2.0 (Wan 2.1 / CogVideoX-2B) | Optional remote GPU worker only |
| Audio Separation | Demucs v4 | MIT | MIT | Permissive |
| Noise Reduction | DeepFilterNet | MIT / Apache-2.0 | MIT / Apache-2.0 | Permissive |
| Pitch Processing | Rubber Band Library | GPL-2.0+ (or commercial) | GPL-2.0+ when linked natively | Use FFmpeg `asetrate`/`atempo` or GPL-compliant worker |
| Frame Upscaling | Real-ESRGAN | BSD-3-Clause | BSD-3-Clause | Permissive; outputs tagged `upscaled` (never claimed as native) |
| Frame Interpolation | RIFE | MIT | MIT | Permissive |

> **Compliance Rule**: No unlicensed stock music, copyrighted reference footage, or non-commercial (`CC-BY-NC`) pretrained weights are bundled in AV Studio releases.

## 4. Internet Media Search Provider Policies

| Provider | API & Tier Policy | Asset Licence Policy Enforced in AV Studio |
|---|---|---|
| Openverse (`api.openverse.org/v1`) | Keyless free tier (~20 req/min) + optional OAuth bearer | Filtered strictly to `cc0` & `pdm` in default mode |
| Wikimedia Commons (`commons.wikimedia.org/w/api.php`) | Keyless Action API with identifying User-Agent | Inspects `extmetadata` `LicenseShortName`/`LicenseUrl`; accepts verified `CC0`/`Public domain` only |
| Internet Archive (`archive.org/advancedsearch.php`) | Keyless Advanced Search + Metadata API | Queries restricted to `publicdomain` / `zero/1.0` `licenseurl` |
| Freesound (`freesound.org/apiv2`) | Free API key (`AV_FREESOUND_API_KEY`), HQ preview download | Restricted strictly via `filter=license:"Creative Commons 0"` |
| Pexels / Pixabay (Optional) | Free API keys (`AV_PEXELS_API_KEY`, `AV_PIXABAY_API_KEY`) | Disabled in strict CC0 mode; visuals only when opted in; never used for external music |

