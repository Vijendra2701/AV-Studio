# Troubleshooting Guide

- **Android cannot connect to local backend**: Verify backend runs on `0.0.0.0:8000`, Android Emulator uses `http://10.0.2.2:8000/`, or physical devices on the same Wi-Fi use your host LAN IP with firewall port `8000` permitted (or HTTPS reverse proxy).
- **Gradle OOM on 8 GB RAM**: Ensure `android/gradle.properties` retains `-Xmx2048m`, `org.gradle.workers.max=2`, and pass `--no-daemon`.
- **Voice transcription returns HTTP 503**: Install optional `faster-whisper` (`pip install ".[asr]"`) and verify model download access.
- **AI Video / Image generation reports `unavailable`**: Configure a real remote GPU worker (`AV_VIDEO_GEN_PROVIDER`, `AV_IMAGE_GEN_PROVIDER`) — AV Studio never fakes unconfigured neural generation.
- **Interrupted uploads**: Use the resumable chunked flow (`GET /api/v1/media/upload/{id}` returns `received_chunks` so only missing chunks re-upload).
