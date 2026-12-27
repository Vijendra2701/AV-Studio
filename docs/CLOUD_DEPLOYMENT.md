# Free Cloud Deployment Guide — AV Studio

This guide deploys AV Studio **100% remotely on free-tier infrastructure** with zero localhost dependency and automated GitHub deployment.

## Recommended Free Cloud Architecture (Zero Credit Card)

| Layer | Free Service | Free Tier Allowance & Limits |
|---|---|---|
| Backend + FFmpeg + OpenCV + Faster-Whisper | **Hugging Face Spaces (Docker SDK, CPU Basic)** | **2 vCPU, 16 GB RAM, 50 GB ephemeral disk**, built-in HTTPS (`https://<user>-av-studio.hf.space`). Sleeps after 48h inactivity (cold start ~25–45s). CPU-only (no GPU). |
| Alternative Backend Host | **Render.com (`render.yaml`)** | 512 MB RAM, sleeps after 15 min inactivity (tight for 4K / Whisper; use HF Spaces 16 GB RAM for reliable video rendering). |
| Persistent PostgreSQL | **Neon (`neon.tech`) Free Tier** | 0.5 GB Postgres, auto-scales & wakes cleanly, no credit card, persists accounts/projects across container restarts. |
| Persistent Media Storage | **Cloudflare R2 or Supabase Storage (S3)** | R2: 10 GB/mo free; Supabase: 1 GB free. Prevents uploaded/rendered videos from resetting on ephemeral Space rebuilds. |
| CI/CD Automation | **GitHub Actions** | [`infrastructure/ci/ci-and-deploy.yml`](../infrastructure/ci/ci-and-deploy.yml) (copy to `.github/workflows/` via GitHub UI or after `gh auth refresh -s workflow`) runs `pytest` on `main` and automatically deploys to Hugging Face Space or Render. |

## Features Supported vs. Limited on Free CPU Cloud
- **Works fully in the cloud**: Account auth (Argon2id + JWT), chunked resumable uploads, autonomous multilingual English/Hindi/Hinglish editing, scene/blur/brightness/motion analysis, FFmpeg trimming/merging/transitions/color grading/keyframe zoom, original voice preservation, pitch/clarity/noise DSP, procedural BGM synthesis + ducking, SRT/VTT/ASS subtitles (`faster-whisper` `tiny` `int8` CPU), QA & bounded self-correction, Brand Kits, Preference Memory, and up to 4K export.
- **Not supported without an external GPU worker**: Neural text-to-video (`Wan 2.1` / `CogVideoX`), Stable Diffusion image generation, and `OpenVoice` neural voice cloning require GPU VRAM (`>= 8–16 GB`). On CPU-only free cloud tiers, AV Studio honestly reports those generators as `unavailable` rather than fabricating fake output.

## Deployment Steps
1. Create a free **Neon** database and copy its `postgresql://...` connection string (`backend/config.py` automatically normalizes it to `postgresql+psycopg://`).
2. Create a free **Hugging Face** account and **Space** (`Docker` SDK, `CPU basic`), then set Space Secrets:
   - `AV_ENV=production`
   - `AV_JWT_SECRET_KEY=<64-char random hex>`
   - `AV_MEDIA_SIGNING_SECRET=<64-char random hex>`
   - `AV_DATABASE_URL=<Neon postgres URL>`
   - Optional S3 persistence (`AV_STORAGE_BACKEND=s3`, `AV_S3_ENDPOINT_URL`, `AV_S3_ACCESS_KEY`, `AV_S3_SECRET_KEY`, `AV_S3_BUCKET`).
3. Add GitHub Repository Variable `HF_SPACE_ID` (e.g. `Vijendra2701/av-studio`) and Secret `HF_TOKEN` (Hugging Face `write` token) in `Vijendra2701/AV-Studio` → Settings → Secrets and variables → Actions.
4. Push to `main` — GitHub Actions tests and deploys automatically to `https://<space>.hf.space`.
5. Build the Android APK pointing to your live URL:
   ```powershell
   cd android
   .\gradlew.bat assembleStandardRelease -PAV_CLOUD_URL="https://<your-space>.hf.space/"
   ```
