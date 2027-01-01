"""Resolution helpers and 4.4 AI Creative Director."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_ai.agents.style_presets import EditingStyleProfile, resolve_editing_style
from av_backend.schemas.editing_plan import ResolutionSpec
from av_video.effects.stabilizer import resolve_effective_stabilization_level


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
    stabilization_mode: str = "auto"
    stabilization_strength: str = "none"
    quality_enhancement_mode: str = "auto"
    deblock: bool = False
    deblur: bool = False
    flicker_reduction: bool = False
    overexposed_recovery: bool = False
    white_balance_rs: float = 0.0
    white_balance_gs: float = 0.0
    white_balance_bs: float = 0.0
    face_clarity: float = 0.0
    sharpen_amount: float = 0.0
    gaming_mode: bool = False
    gaming_style: str | None = None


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

    # Stabilisation Mode & Measured Trajectory Analysis (Top Priority — skip already-stable clips unless forced)
    stab_profiles = [m.get("stabilization_profile") or {} for m in media_analyses if m.get("stabilization_profile")]
    worst_shake = max(stab_profiles, key=lambda p: float(p.get("shake_score", 0.0)), default=None)
    if worst_shake is None and has_shaky:
        worst_shake = {"is_shaky": True, "recommended_level": "medium", "shake_score": 0.35}
    stab_mode = getattr(intent, "stabilization_mode", "auto")
    from av_ai.agents.gaming_director import classify_game_and_category, detect_is_gaming_context, resolve_gaming_style

    is_gaming = bool(getattr(intent, "gaming_mode", False)) or detect_is_gaming_context(
        intent.raw_instruction, style_profile.style_id, media_analyses
    )
    resolved_gaming_prof = None
    if is_gaming:
        g_info = classify_game_and_category(intent.raw_instruction, media_analyses)
        resolved_gaming_prof = resolve_gaming_style(
            getattr(intent, "gaming_style", None), intent.raw_instruction, g_info, media_analyses
        )
        if not intent.color_preset and not ref.get("recommended_color_preset"):
            color_preset = resolved_gaming_prof.color_preset
        if not intent.transition_style and not ref.get("recommended_transition_style"):
            transition_style = resolved_gaming_prof.transition_style
            transition_duration = resolved_gaming_prof.transition_duration
        if not intent.music_mood and not ref.get("recommended_music_mood"):
            music_mood = resolved_gaming_prof.music_mood
        if not intent.aspect_ratio and not getattr(intent, "aspect_ratio_explicitly_requested", False):
            aspect_ratio = "original"
        elif intent.aspect_ratio == "16:9":
            aspect_ratio = "16:9"

    if is_gaming and stab_mode == "auto" and not intent.stabilize:
        stab_strength = "none"
        should_stabilize = False
    else:
        stab_strength = resolve_effective_stabilization_level(
            stab_mode,
            worst_shake,
            explicit_requested=intent.stabilize,
        )
        should_stabilize = stab_strength != "none"

    # Intelligent Video Quality Analysis (skip aggressive filters on clean high-quality sources)
    qual_mode = getattr(intent, "quality_enhancement_mode", "auto")
    q_profiles = [m.get("quality_profile") or {} for m in media_analyses if m.get("quality_profile")]
    overall_q = "high" if q_profiles and all(q.get("overall_quality") == "high" for q in q_profiles) else (
        q_profiles[0].get("overall_quality", "medium") if q_profiles else "medium"
    )
    needs_denoise = any(q.get("needs_denoise") for q in q_profiles) or (not q_profiles and (has_blur or has_dark))
    needs_deblur = any(q.get("needs_deblur") for q in q_profiles) or (not q_profiles and has_blur)
    needs_low_light = any(q.get("needs_low_light") for q in q_profiles) or has_dark
    needs_overexposed = any(q.get("needs_highlight_recovery") for q in q_profiles)
    needs_flicker = any(q.get("needs_flicker_reduction") for q in q_profiles)
    needs_deblock = any(q.get("needs_deblock") for q in q_profiles)
    needs_wb = any(q.get("needs_white_balance") for q in q_profiles)
    wb_rs = float(q_profiles[0].get("wb_rs", 0.0)) if (q_profiles and needs_wb) else 0.0
    wb_gs = float(q_profiles[0].get("wb_gs", 0.0)) if (q_profiles and needs_wb) else 0.0
    wb_bs = float(q_profiles[0].get("wb_bs", 0.0)) if (q_profiles and needs_wb) else 0.0

    if qual_mode == "off":
        denoise_video = False
        deblur = False
        low_light_boost = False
        overexposed_recovery = False
        flicker_reduction = False
        deblock = False
        wb_rs = wb_gs = wb_bs = 0.0
        sharpen_amount = 0.0
        face_clarity = 0.0
    elif qual_mode in {"high", "maximum"}:
        denoise_video = bool(needs_denoise or qual_mode == "maximum")
        deblur = True
        low_light_boost = bool(needs_low_light)
        overexposed_recovery = bool(needs_overexposed)
        flicker_reduction = bool(needs_flicker)
        deblock = True
        sharpen_amount = 0.70 if qual_mode == "maximum" else 0.50
        face_clarity = 0.35 if has_faces else 0.0
    else:
        # Auto: enhance only detected issues, keep native high-quality footage pristine
        is_clean_hi = overall_q == "high" and not (needs_denoise or needs_deblur or needs_low_light or needs_overexposed or needs_flicker)
        denoise_video = bool(needs_denoise and not is_clean_hi)
        deblur = bool(needs_deblur and not is_clean_hi)
        low_light_boost = bool(needs_low_light)
        overexposed_recovery = bool(needs_overexposed)
        flicker_reduction = bool(needs_flicker)
        deblock = bool(needs_deblock and not is_clean_hi)
        sharpen_amount = 0.45 if deblur else (0.22 if denoise_video else 0.0)
        face_clarity = 0.28 if (has_faces and (deblur or denoise_video or low_light_boost)) else 0.0

    target_shot_dur = float(ref.get("avg_shot_duration_seconds") or style_profile.target_shot_duration or 3.0)
    sub_style = (
        intent.subtitle_style
        or brand.get("caption_style_json", {}).get("style")
        or prefs.get("preferred_subtitle_style")
        or (resolved_gaming_prof.subtitle_style if resolved_gaming_prof else style_profile.subtitle_style)
    )

    if not (is_gaming or intent.color_preset or ref or intent.use_reference_style or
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
        stabilize=should_stabilize,
        low_light_boost=low_light_boost,
        denoise_video=denoise_video,
        target_shot_duration=target_shot_dur,
        style_profile=style_profile,
        stabilization_mode=stab_mode,
        stabilization_strength=stab_strength,
        quality_enhancement_mode=qual_mode,
        deblock=deblock,
        deblur=deblur,
        flicker_reduction=flicker_reduction,
        overexposed_recovery=overexposed_recovery,
        white_balance_rs=wb_rs,
        white_balance_gs=wb_gs,
        white_balance_bs=wb_bs,
        face_clarity=face_clarity,
        sharpen_amount=sharpen_amount,
        gaming_mode=is_gaming,
        gaming_style=resolved_gaming_prof.style_id if resolved_gaming_prof else None,
    )
