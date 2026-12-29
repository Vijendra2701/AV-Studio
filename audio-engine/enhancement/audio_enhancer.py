"""Audio enhancement & voice-preserving FFmpeg DSP filter chain builder."""

from __future__ import annotations

from av_backend.schemas.editing_plan import VoicePreservationPolicy


def build_voice_audio_filter_chain(policy: VoicePreservationPolicy, sample_rate: int = 48000) -> str | None:
    """
    Construct parameterized FFmpeg audio filter chain honoring voice preservation policy.
    Returns None when original voice must pass completely untouched (except container resample).
    """
    if policy.restore_original_voice:
        return None

    filters: list[str] = []

    # 1. Noise, wind, hum, & echo reduction (without altering speaker identity)
    if policy.noise_reduction:
        filters.append("highpass=f=80")
        filters.append("afftdn=nf=-25")
    if policy.wind_reduction:
        filters.append("highpass=f=125")
        filters.append("afftdn=nf=-22")
    if policy.hum_removal:
        filters.append("bandreject=f=50:width_type=q:width=4")
        filters.append("bandreject=f=60:width_type=q:width=4")
    if policy.echo_reduction:
        filters.append("agate=threshold=-42dB:ratio=2.5:attack=10:release=120")
    if policy.voice_isolation:
        filters.extend([
            "highpass=f=95",
            "lowpass=f=7600",
            "equalizer=f=300:width_type=q:width=1.0:g=2.0",
            "equalizer=f=2800:width_type=q:width=1.2:g=3.5",
        ])

    # 2. Voice EQ & Clarity (explicit clarity/broadcast/soft/energetic or custom bass/mid/treble)
    if policy.voice_clarity_boost or policy.eq_preset == "broadcast_pro":
        filters.extend([
            "highpass=f=85",
            "equalizer=f=220:width_type=q:width=1.2:g=1.5",
            "equalizer=f=3200:width_type=q:width=1.4:g=3.0",
            "acompressor=threshold=-18dB:ratio=3:attack=15:release=180",
        ])
    elif policy.eq_preset == "soft_warm":
        filters.extend([
            "equalizer=f=250:width_type=q:width=1.2:g=2.5",
            "equalizer=f=5500:width_type=q:width=1.2:g=-2.5",
            "acompressor=threshold=-20dB:ratio=2.2:attack=20:release=220",
        ])
    elif policy.eq_preset == "energetic_bright":
        filters.extend([
            "equalizer=f=180:width_type=q:width=1.2:g=1.5",
            "equalizer=f=4500:width_type=q:width=1.2:g=3.5",
            "acompressor=threshold=-16dB:ratio=3.5:attack=10:release=140",
        ])

    if abs(policy.bass_db) > 0.1:
        filters.append(f"equalizer=f=120:width_type=q:width=1.0:g={policy.bass_db:.1f}")
    if abs(policy.mid_db) > 0.1:
        filters.append(f"equalizer=f=1000:width_type=q:width=1.0:g={policy.mid_db:.1f}")
    if abs(policy.treble_db) > 0.1:
        filters.append(f"equalizer=f=6000:width_type=q:width=1.0:g={policy.treble_db:.1f}")

    if policy.de_ess:
        filters.append("equalizer=f=6500:width_type=q:width=2.2:g=-4.0")

    # 3. Explicit Pitch & Tempo & Synthetic Style modification (only when voice_modification_requested=True)
    if policy.voice_modification_requested:
        style = (policy.voice_style or "none").lower()
        effective_semitones = policy.pitch_semitones
        effective_tempo = policy.tempo_factor

        # Style-specific tonal & resonance shaping when preset chosen
        if style == "female_style":
            if abs(effective_semitones) < 0.05:
                effective_semitones = 4.5
            filters.extend(["highpass=f=140", "equalizer=f=3600:width_type=q:width=1.2:g=3.0"])
        elif style == "male_style":
            if abs(effective_semitones) < 0.05:
                effective_semitones = -3.5
            filters.extend(["equalizer=f=140:width_type=q:width=1.1:g=4.0", "equalizer=f=4500:width_type=q:width=1.2:g=-2.0"])
        elif style == "cartoon":
            if abs(effective_semitones) < 0.05:
                effective_semitones = 6.0
            effective_tempo = max(effective_tempo, 1.05)
            filters.append("equalizer=f=2400:width_type=q:width=1.2:g=4.0")
        elif style == "robotic":
            if abs(effective_semitones) < 0.05:
                effective_semitones = -1.5
            filters.extend([
                "aphaser=in_gain=0.6:out_gain=0.75:delay=3.0:decay=0.45:speed=2.0:type=t",
                "aecho=0.8:0.85:14:0.45",
                "equalizer=f=1200:width_type=q:width=1.5:g=5.0",
            ])

        pitch_ratio = 2.0 ** (effective_semitones / 12.0)
        if abs(effective_semitones) > 0.05:
            # Shift pitch using asetrate + aresample, then compensate tempo via atempo
            filters.append(f"aresample={sample_rate}")
            filters.append(f"asetrate={int(round(sample_rate * pitch_ratio))}")
            filters.append(f"aresample={sample_rate}")
            comp_tempo = max(0.5, min(2.0, effective_tempo / pitch_ratio))
            filters.append(f"atempo={comp_tempo:.4f}")
        elif abs(effective_tempo - 1.0) > 0.02:
            filters.append(f"atempo={max(0.5, min(2.0, effective_tempo)):.4f}")

    # 4. Loudness normalization & peak limiter (prevents clipping)
    if policy.loudness_normalize:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    filters.append("alimiter=limit=0.92")

    return ",".join(filters) if filters else None
