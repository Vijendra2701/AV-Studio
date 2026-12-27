# Security Architecture & Privacy Controls

1. **Authentication & Sessions**: Passwords hashed with Argon2id (`time_cost=2, memory_cost=64MiB`). Access tokens are short-lived HS256 JWTs; refresh tokens are cryptographically random, stored SHA-256 hashed in `sessions`, and rotated on every refresh.
2. **Android Credential Protection**: Tokens and backend endpoint configuration are stored in `EncryptedSharedPreferences` backed by Android Keystore AES-256-GCM.
3. **Media Ownership & Signed URLs**: Every project, media file, version, brand kit, voice profile, and export enforces `user_id` ownership checks and expiring HMAC-SHA256 signed streaming URLs.
4. **Upload Validation**: Enforces file size limits, extension allowlists, path-traversal isolation (`safe_join_under_root`), and magic-byte header verification (`ftyp`, EBML, RIFF, PNG, JPEG, ID3/MP3, OggS, fLaC).
5. **No Arbitrary AI Shell Execution**: The LLM/Command agent never produces raw CLI strings. All operations pass strict Pydantic schema validation (`EditingPlanSchema`), ownership/bounds checks (`validate_editing_plan`), and an allowlisted parameterized FFmpeg compiler (`shell=False`).
6. **Prompt Injection Isolation**: Filenames, transcripts, and metadata pass through `sanitize_untrusted_text` before LLM inspection.
7. **Original Media & Voice Immutability**: Source uploads are immutable (`is_immutable=True`) and never overwritten; speaker voice identity is preserved by default (`enforce_voice_preservation`).
8. **Log Redaction**: `RedactingFilter` masks Bearer tokens, passwords, and signed URL secrets in logs.
