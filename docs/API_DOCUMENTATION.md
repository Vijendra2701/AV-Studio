# API Documentation — AV Studio v1

Base path: `/api/v1` (interactive OpenAPI docs served at `/docs` when backend is running).

## Authentication (`/api/v1/auth`)
- `POST /register` — Create user (Argon2id hash)
- `POST /verify-email` — Confirm verification token
- `POST /login` — Issue short-lived JWT + rotating refresh token
- `POST /refresh` — Rotate refresh token & reissue JWT
- `POST /logout` — Revoke active session
- `POST /password-reset/request` & `/password-reset/confirm`
- `GET /me` & `DELETE /account`

## Media Uploads & Streaming (`/api/v1/media`)
- `POST /upload/init`, `GET /upload/{id}`, `PUT /upload/{id}/chunk`, `POST /upload/{id}/complete` — Resumable SHA-256 chunked transfer
- `POST /upload/direct` — Single multipart upload
- `GET /project/{project_id}`, `GET /stream/{media_id}` (HTTP 206 Range + signed URL), `GET /thumbnail/{media_id}`, `DELETE /{media_id}`

## Projects, Autonomous Editing & Revisions (`/api/v1/projects`)
- `POST /`, `GET /`, `GET /{id}`, `DELETE /{id}`
- `POST /{id}/edit` — Queue autonomous edit / multi-clip / conversational revision
- `GET /{id}/versions`, `POST /{id}/versions/{ver_id}/restore`, `POST /{id}/feedback`, `GET /{id}/conversation`
- `GET /{id}/versions/{ver_id}/stream`, `GET /{id}/versions/{ver_id}/subtitles/{srt|vtt}`

## Jobs, Creative, AI Generation & Exports
- `GET /jobs`, `GET /jobs/{id}`, `GET /jobs/{id}/events` (SSE), `POST /jobs/{id}/cancel`
- `POST/GET/DELETE /brand-kits`, `POST /brand-kits/{id}/logo`
- `POST/GET/DELETE /voice-profiles` (requires `consent_confirmed=true`)
- `GET/PATCH /preferences`, `POST /preferences/reset`
- `POST /references/analyze`, `GET /references`
- `POST /generate`, `GET /generate/assets`
- `POST /voice-commands/transcribe`
- `POST /exports`, `GET /exports/project/{project_id}`, `GET /exports/{id}`, `GET /exports/{id}/download`
- `GET /system/health`, `GET /system/capabilities`
