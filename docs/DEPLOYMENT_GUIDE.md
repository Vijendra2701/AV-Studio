# Deployment & Backup Guide

## Production Hardening Checklist
- Set `AV_ENV=production` (enforces startup failure if dev JWT/signing secrets or `AV_DEV_EXPOSE_VERIFICATION_TOKENS=true` remain).
- Terminate TLS 1.2/1.3 at Nginx (`infrastructure/deployment/nginx.conf`) with `proxy_buffering off` for SSE live progress streams and `client_max_body_size 2048M` for large uploads.
- Keep `AV_MAX_CONCURRENT_RENDERS=1` per 8 GB worker node; scale horizontally with additional `worker-cpu` or `worker-gpu` (`infrastructure/docker/Dockerfile.worker-gpu`) containers.
- Never commit `.env`, `*.jks`, `*.keystore`, or `keystore.properties` to source control.

## Database & Object Storage Backups
- **PostgreSQL**: `pg_dump -U avstudio -Fc avstudio > backup_$(date +%F).dump`
- **SQLite (dev)**: `sqlite3 backend/avstudio_dev.db ".backup 'backup.db'"`
- **Media Storage**: Sync MinIO bucket or `backend/storage/users/` to encrypted off-site storage.
