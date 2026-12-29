"""Resolution helpers and 4.4 AI Creative Director."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_ai.agents.style_presets import EditingStyleProfile, resolve_editing_style
from av_backend.schemas.editing_plan import ResolutionSpec


def resolve_dimensions(aspect_ratio: str, resolution_label: str = "1080p", source_w: int = 1080, source_h: int = 1920) -> ResolutionSpec:
    """Compute even-aligned pixel dimensions for every aspect ratio (including 'original') and resolution up to 4K."""
    short_edge = {
        "480p": 480,
        "720p": 720,
        "1080p": 1080,
        "1440p": 1440,
        "4k": 2160,
    }.get(resolution_label.lower(), 1080)

    if aspect_ratio == "original" and source_w > 0 and source_h > 0:
        rw, rh = source_w, source_h
    else:
        ratios = {
            "16:9": (16, 9),
            "9:16": (9, 16),
            "1:1": (1, 1),
            "4:5": (4, 5),
            "4:3": (4, 3),
            "21:9": (21, 9),
        }
        rw, rh = ratios.get(aspect_ratio, (9, 16))
    if rw >= rh:
        h = short_edge
        w = int(round(h * (rw / rh)))
        if w > 3840:
            w = 3840
            h = int(round(w * (rh / rw)))
    else:
        w = short_edge
        h = int(round(w * (rh / rw)))
        if h > 3840:
            h = 3840
            w = int(round(h * (rw / rh)))

    w = max(240, (w // 2) * 2)
    h = max(240, (h // 2) * 2)
    return ResolutionSpec(width=w, height=h, label=resolution_label.lower())


@dataclass
class CreativeDirection:
    creative_style: str
    editing_style: str
    target_platform: str
    aspect_ratio: str
    color_preset: str
    transition_style: str
    transition_duration: float
    music_mood: str
    music_volume: float
    subtitle_style: str
    use_subtitles: bool
    smart_reframe: bool
    stabilize: bool
    low_light_boost: bool
    denoise_video: bool
    target_shot_duration: float
    style_profile: EditingStyleProfile | None = None


def direct_creative_plan(
    intent: ParsedCommandIntent,
    media_analyses: list[dict[str, Any]],
    brand_profile: dict[str, Any] | None = None,
    reference_style: dict[str, Any] | None = None,
    learned_prefs: dict[str, Any] | None = None,
) -> CreativeDirection:
    """
    Combine user explicit intent, media diagnostics, brand kit, reference video style,
    and user preference memory into coherent artistic direction without overriding user intent.
    """
    prefs = learned_prefs or {}
    ref = reference_style or {}
    brand = brand_profile or {}

    style_profile = resolve_editing_style(
        getattr(intent, "editing_style", None),
        intent.target_platform or prefs.get("preferred_platform"),
        intent.raw_instruction,
        media_analyses,
    )

    platform = intent.target_platform or prefs.get("preferred_platform") or (
        "youtube_video" if style_profile.enable_youtube_structure else "instagram_reel"
    )
    default_ar = "original" if not getattr(intent, "aspect_ratio_explicitly_requested", False) and not intent.aspect_ratio else (
        "9:16" if platform in {"instagram_reel", "youtube_shorts", "whatsapp_status"} else (
            "4:5" if platform == "instagram_feed" else style_profile.aspect_ratio
        )
    )
    aspect_ratio = intent.aspect_ratio or ref.get("aspect_ratio") or prefs.get("preferred_aspect_ratio") or default_ar

    style = intent.creative_style or brand.get("visual_style") or prefs.get("preferred_style") or style_profile.style_id

    color_preset = (
        intent.color_preset
        or ref.get("recommended_color_preset")
        or prefs.get("preferred_color_preset")
        or style_profile.color_preset
    )

    transition_style = intent.transition_style or ref.get("recommended_transition_style") or prefs.get("preferred_transition") or style_profile.transition_style
    transition_duration = float(ref.get("recommended_transition_duration") or style_profile.transition_duration or 0.45)
    music_mood = intent.music_mood or ref.get("recommended_music_mood") or brand.get("music_preferences_json", {}).get("mood") or style_profile.music_mood
    music_volume = float(prefs.get("preferred_music_volume") or 0.16)

    if intent.music_volume_delta == "softer":
        music_volume = 0.08
    elif intent.music_volume_delta == "louder":
        music_volume = 0.30
    elif intent.music_volume_delta == "mute":
        music_volume = 0.0

    has_dark = any(m.get("quality_flags", {}).get("has_dark_scenes") for m in media_analyses)
    has_shaky = any(m.get("quality_flags", {}).get("has_shaky_scenes") for m in media_analyses)
    has_blur = any(m.get("quality_flags", {}).get("has_blurry_scenes") for m in media_analyses)
    has_faces = any(m.get("has_faces") for m in media_analyses)

    target_shot_dur = float(ref.get("avg_shot_duration_seconds") or style_profile.target_shot_duration or 3.0)
    sub_style = intent.subtitle_style or brand.get("caption_style_json", {}).get("style") or prefs.get("preferred_subtitle_style") or style_profile.subtitle_style

    # A platform selection alone is not a request to restyle footage.
    if not (intent.color_preset or ref or intent.use_reference_style or
            intent.editing_style not in (None, "", "auto_ai_director")):
        color_preset = "none"
    return CreativeDirection(
        creative_style=style,
        editing_style=style_profile.style_id,
        target_platform=platform,
        aspect_ratio=aspect_ratio,
        color_preset=color_preset,
        transition_style=transition_style,
        transition_duration=transition_duration,
        music_mood=music_mood,
        music_volume=music_volume,
        subtitle_style=sub_style,
        use_subtitles=intent.subtitles_requested,
        smart_reframe=(has_faces or aspect_ratio in {"9:16", "4:5", "1:1"}) and aspect_ratio != "original",
        stabilize=intent.stabilize or has_shaky,
        low_light_boost=has_dark,
        denoise_video=has_blur or has_dark,
        target_shot_duration=target_shot_dur,
        style_profile=style_profile,
    )
