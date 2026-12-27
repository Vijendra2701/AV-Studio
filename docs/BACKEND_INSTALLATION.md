# Backend Installation Guide — AV Studio

## Option A: Local Development / Single-Host Python Runtime (8 GB RAM Friendly)
1. Bootstrap toolchain:
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup_dev_toolchain.ps1
   ```
2. Create virtual environment and install project:
   ```powershell
   .tools\uv\uv.exe venv .venv --python .tools\python\cpython-3.12.16-windows-x86_64-none\python.exe
   .tools\uv\uv.exe pip install --python .venv\Scripts\python.exe -e .
   ```
3. Copy `.env.example` to `.env` and update `AV_JWT_SECRET_KEY` and `AV_MEDIA_SIGNING_SECRET`.
4. Run database migrations and start API server:
   ```powershell
   scripts\run_backend.ps1
   ```

## Option B: Production Docker Compose Stack
1. Configure `.env` with `AV_ENV=production`, strong random secrets, and TLS certificates in `infrastructure/deployment/certs/`.
2. Launch PostgreSQL, Redis, MinIO (S3), FastAPI backend, Celery worker, and Nginx:
   ```bash
   docker compose up -d --build
   ```
