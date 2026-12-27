drd# AI Model & Provider Configuration Guide

AV Studio uses pluggable provider adapters (`ai-engine/providers/`) so free, open-source models can be enabled or swapped without rewriting the app.

## 1. Command & Planning LLM (Optional Enhancement)
- **Default fallback**: `AV_LLM_PROVIDER=rule_assisted` (deterministic multilingual parser supporting English, Hindi Devanagari, and Hinglish without requiring external GPU/VRAM).
- **Self-hosted Ollama**:
  ```bash
  ollama pull qwen2.5:3b
  ```
  Set `AV_LLM_PROVIDER=ollama`, `AV_LLM_BASE_URL=http://127.0.0.1:11434`, `AV_LLM_MODEL=qwen2.5:3b`.
- **Visual Understanding (`Qwen-VL`)**: `ollama pull qwen2.5vl:3b` and set `AV_VLM_MODEL=qwen2.5vl:3b`.

## 2. Speech Recognition (`Faster-Whisper`)
- Install optional ASR extra: `pip install ".[asr]"`
- Set `AV_ASR_PROVIDER=faster_whisper`, `AV_ASR_MODEL=base`, `AV_ASR_DEVICE=cpu`, `AV_ASR_COMPUTE_TYPE=int8` (fits comfortably in 8 GB RAM).

## 3. Generative AI Workers (Explicit GPU Offload)
- **Image Generation**: Configure Automatic1111 (`--api`) or Diffusers worker via `AV_IMAGE_GEN_PROVIDER=automatic1111` and `AV_IMAGE_GEN_URL=http://gpu-host:7860`.
- **Video Generation (Wan 2.1 / CogVideoX)**: Configure `AV_VIDEO_GEN_PROVIDER=wan_worker` and `AV_VIDEO_GEN_URL=http://gpu-host:8090`.
- **Music**: Procedural DSP harmonic synth (`av_procedural_synth`, CC0 internal) works out-of-the-box without external weights. To use a neural MusicGen worker, verify weight license compatibility (`CC-BY-NC`) and set `AV_MUSIC_GEN_PROVIDER=musicgen_worker`.
- **Voice / TTS / Cloning**: Install Piper binary & voice `.onnx` model (`AV_PIPER_BIN`, `AV_PIPER_MODEL_PATH`) or configure `AV_VOICE_CLONE_PROVIDER=openvoice_worker`.
