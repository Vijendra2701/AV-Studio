"""Mandatory Original Voice Preservation Policy Guard (Section 6)."""

from __future__ import annotations

from av_backend.schemas.editing_plan import EditingPlanSchema, VoicePreservationPolicy


def enforce_voice_preservation(plan: EditingPlanSchema) -> EditingPlanSchema:
    """
    Guarantee original speaker voice, pitch, speed, and identity are preserved
    unless explicitly requested otherwise by the user.
    """
    policy: VoicePreservationPolicy = plan.voice_policy

    if policy.restore_original_voice or not policy.voice_modification_requested:
        policy.source_audio = "include"
    else:
        plan.preserve_original_voice = policy.preserve_original_voice = False

    if policy.restore_original_voice:
        # Bit-exact reversal of all pitch/tempo/EQ/profile modifications
        plan.preserve_original_voice = True
        policy.preserve_original_voice = True
        policy.voice_modification_requested = False
        policy.pitch_semitones = 0.0
        policy.tempo_factor = 1.0
        policy.eq_preset = "none"
        policy.voice_style = "none"
        policy.bass_db = 0.0
        policy.mid_db = 0.0
        policy.treble_db = 0.0
        policy.authorized_voice_profile_id = None
        return plan

    if not policy.voice_modification_requested:
        # Mandatory invariant: never silently shift pitch, speaking speed, or substitute speaker
        plan.preserve_original_voice = True
        policy.preserve_original_voice = True
        policy.pitch_semitones = 0.0
        policy.tempo_factor = 1.0
        policy.voice_style = "none"
        policy.authorized_voice_profile_id = None

    return plan
