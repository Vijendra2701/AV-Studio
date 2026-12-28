"""Voice transformation preset & narration resolution service (Section 8)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class VoicePresetSpec:
    style: str
    pitch_semitones: float
    tempo_factor: float
    eq_preset: str
    voice_clarity_boost: bool
    note: str


VOICE_PRESET_TABLE: dict[str, VoicePresetSpec] = {
    "deeper": VoicePresetSpec("deeper", -3.0, 1.0, "soft_warm", False, "Lowered vocal pitch by 3 semitones."),
    "higher": VoicePresetSpec("higher", 3.0, 1.0, "energetic_bright", False, "Raised vocal pitch by 3 semitones."),
    "female_style": VoicePresetSpec("female_style", 4.5, 1.0, "energetic_bright", True, "Applied synthetic higher-formant vocal style (+4.5st)."),
    "male_style": VoicePresetSpec("male_style", -3.5, 1.0, "soft_warm", True, "Applied deeper synthetic vocal resonance (-3.5st)."),
    "cartoon": VoicePresetSpec("cartoon", 6.0, 1.06, "energetic_bright", True, "Applied cartoon vocal transform (+6st)."),
    "robotic": VoicePresetSpec("robotic", -1.0, 1.0, "broadcast_pro", True, "Applied robotic synthetic modulation filter."),
    "narrator_pro": VoicePresetSpec("narrator_pro", -0.5, 1.0, "broadcast_pro", True, "Applied studio broadcast narrator clarity & compression."),
    "narrator_documentary": VoicePresetSpec("narrator_documentary", -1.8, 0.96, "soft_warm", True, "Applied warm documentary narrator tone."),
    "narrator_funny": VoicePresetSpec("narrator_funny", 2.0, 1.05, "energetic_bright", True, "Applied lively comedic narrator delivery."),
}


def resolve_voice_preset(style: str | None) -> VoicePresetSpec | None:
    if not style or style == "none":
        return None
    return VOICE_PRESET_TABLE.get(style.lower().strip())
