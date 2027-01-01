"""Versioned, strictly validated AI Editing Plan schema (Section 18)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union
from pydantic import BaseModel, Field, model_validator


class ResolutionSpec(BaseModel):
    width: int = Field(ge=240, le=3840)
    height: int = Field(ge=240, le=3840)
    label: str = Field(default="1080p")
    upscale_method: Literal["native", "lanczos", "realesrgan"] = "native"


class VoicePreservationPolicy(BaseModel):
    source_audio: Literal["include", "mute", "replace"] = "include"
    preserve_original_voice: bool = True
    preserve_original_media: bool = True
    preserve_lip_sync: bool = True
    voice_modification_requested: bool = False
    pitch_semitones: float = Field(default=0.0, ge=-12.0, le=12.0)
    tempo_factor: float = Field(default=1.0, ge=0.5, le=2.0)
    voice_clarity_boost: bool = False
    noise_reduction: bool = False
    echo_reduction: bool = False
    loudness_normalize: bool = True
    eq_preset: Literal["none", "broadcast_pro", "soft_warm", "energetic_bright", "custom"] = "none"
    voice_style: Literal[
        "none",
        "deeper",
        "higher",
        "female_style",
        "male_style",
        "cartoon",
        "robotic",
        "narrator_pro",
        "narrator_documentary",
        "narrator_funny",
    ] = "none"
    wind_reduction: bool = False
    hum_removal: bool = False
    voice_isolation: bool = False
    bass_db: float = Field(default=0.0, ge=-12.0, le=12.0)
    mid_db: float = Field(default=0.0, ge=-12.0, le=12.0)
    treble_db: float = Field(default=0.0, ge=-12.0, le=12.0)
    de_ess: bool = False
    restore_original_voice: bool = False
    authorized_voice_profile_id: str | None = None


class TrimOperation(BaseModel):
    type: Literal["trim"] = "trim"
    source_id: str = Field(min_length=1, max_length=64)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    speed: float = Field(default=1.0, ge=0.25, le=4.0)
    reverse: bool = False

    @model_validator(mode="after")
    def _check_bounds(self) -> "TrimOperation":
        if self.end_seconds <= self.start_seconds:
            raise ValueError("end_seconds must be greater than start_seconds")
        return self


class RemoveSilenceOperation(BaseModel):
    type: Literal["remove_silence"] = "remove_silence"
    source_id: str = Field(min_length=1, max_length=64)
    noise_threshold_db: float = Field(default=-35.0, ge=-70.0, le=-10.0)
    min_silence_duration: float = Field(default=0.7, ge=0.2, le=10.0)


class TimeRangeSetting(BaseModel):
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    level: Literal["off", "auto", "low", "medium", "high", "maximum"] = "auto"


class TransformOperation(BaseModel):
    type: Literal["transform"] = "transform"
    crop_aspect: str | None = None
    rotate_degrees: Literal[0, 90, 180, 270] = 0
    flip_horizontal: bool = False
    flip_vertical: bool = False
    smart_reframe_face_track: bool = False
    stabilize: bool = False
    stabilization_mode: Literal["off", "auto", "low", "medium", "high", "maximum"] = "auto"
    stabilization_strength: Literal["none", "low", "medium", "high", "maximum"] = "none"
    stabilize_ranges: list[TimeRangeSetting] = Field(default_factory=list)
    remove_black_borders: bool = False
    crop_box_normalized: tuple[float, float, float, float] | None = None  # x, y, w, h in [0..1]


class SpeedRampOperation(BaseModel):
    type: Literal["speed_ramp"] = "speed_ramp"
    clip_index: int = Field(default=0, ge=0)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    speed: float = Field(ge=0.25, le=4.0)


class FreezeFrameOperation(BaseModel):
    type: Literal["freeze_frame"] = "freeze_frame"
    at_seconds: float = Field(ge=0.0)
    duration_seconds: float = Field(default=1.5, ge=0.3, le=10.0)


class KeyframeAnimationOperation(BaseModel):
    type: Literal["keyframe_animate"] = "keyframe_animate"
    target: Literal["video", "overlay"] = "video"
    effect: Literal["ken_burns_zoom_in", "ken_burns_zoom_out", "pan_left", "pan_right", "pulse", "rotate_subtle"] = "ken_burns_zoom_in"
    start_scale: float = Field(default=1.0, ge=0.5, le=3.0)
    end_scale: float = Field(default=1.15, ge=0.5, le=3.0)


class TransitionOperation(BaseModel):
    type: Literal["transition"] = "transition"
    style: Literal[
        "fade",
        "fade_in",
        "fade_out",
        "cross_dissolve",
        "dip_to_black",
        "dip_to_white",
        "zoom",
        "smooth_zoom",
        "slide",
        "slide_left",
        "slide_right",
        "swipe",
        "push",
        "wipe",
        "blur",
        "motion_blur",
        "spin",
        "glitch",
        "flash",
        "light_leak",
        "film_burn",
        "mask",
        "whip_pan",
        "match_cut",
        "jump_cut",
        "seamless",
        "speed_ramp",
        "camera_move",
        "l_cut",
        "j_cut",
        "audio_crossfade",
        "beat_sync",
    ] = "cross_dissolve"
    duration_seconds: float = Field(default=0.5, ge=0.05, le=2.5)
    between_clip_index: int = Field(default=0, ge=0)
    at_seconds: float | None = Field(default=None, ge=0.0)


class ColorGradeOperation(BaseModel):
    type: Literal["color_grade"] = "color_grade"
    preset: Literal[
        "none",
        "natural",
        "cinematic",
        "cinematic_warm",
        "warm",
        "cinematic_cool",
        "cool",
        "luxury",
        "moody",
        "vibrant_social",
        "moody_contrast",
        "dark_cinematic",
        "documentary",
        "bright_youtube",
        "clean_corporate",
        "professional_corporate",
        "black_and_white",
        "vintage",
        "vintage_film",
        "film_look",
        "teal_orange",
        "travel",
        "wedding",
        "product_ad",
        "custom",
    ] = "cinematic_warm"
    brightness: float = Field(default=0.0, ge=-0.5, le=0.5)
    contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    saturation: float = Field(default=1.0, ge=0.0, le=2.5)
    vibrance: float = Field(default=0.0, ge=-1.0, le=1.0)
    gamma: float = Field(default=1.0, ge=0.5, le=2.0)
    temperature_shift: float = Field(default=0.0, ge=-1.0, le=1.0)
    tint_shift: float = Field(default=0.0, ge=-0.5, le=0.5)
    vignette: float = Field(default=0.0, ge=0.0, le=1.0)


class VideoEnhancementOperation(BaseModel):
    type: Literal["video_enhance"] = "video_enhance"
    quality_mode: Literal["off", "auto", "high", "maximum"] = "auto"
    denoise: bool = False
    deblock: bool = False
    sharpen: float = Field(default=0.0, ge=0.0, le=2.0)
    face_clarity: float = Field(default=0.0, ge=0.0, le=1.0)
    low_light_boost: bool = False
    overexposed_recovery: bool = False
    deblur: bool = False
    flicker_reduction: bool = False
    white_balance_rs: float = Field(default=0.0, ge=-0.25, le=0.25)
    white_balance_gs: float = Field(default=0.0, ge=-0.25, le=0.25)
    white_balance_bs: float = Field(default=0.0, ge=-0.25, le=0.25)
    brightness: float = Field(default=0.0, ge=-0.4, le=0.4)
    contrast: float = Field(default=1.0, ge=0.6, le=1.8)
    saturation: float = Field(default=1.0, ge=0.2, le=2.0)
    background_blur: bool = False
    chroma_key_color: str | None = None
    frame_interpolate_fps: float | None = Field(default=None, ge=24.0, le=60.0)


class TimedVideoAdjustmentOperation(BaseModel):
    type: Literal["timed_video_adjustment"] = "timed_video_adjustment"
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    brightness: float = Field(default=0.0, ge=-0.4, le=0.4)
    contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    saturation: float = Field(default=1.0, ge=0.0, le=2.5)
    low_light_boost: bool = False
    sharpen: float = Field(default=0.0, ge=0.0, le=2.0)
    background_replace_color: str | None = None


class TimedAudioAdjustmentOperation(BaseModel):
    type: Literal["timed_audio_adjustment"] = "timed_audio_adjustment"
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    action: Literal["mute", "duck_music", "boost_music", "pitch_shift"] = "mute"
    pitch_semitones: float = Field(default=0.0, ge=-12.0, le=12.0)
    volume_factor: float = Field(default=1.0, ge=0.0, le=2.5)


class GenerateSubtitlesOperation(BaseModel):
    type: Literal["generate_subtitles"] = "generate_subtitles"
    language: str = Field(default="auto", max_length=16)
    translate_to: str | None = Field(default=None, max_length=16)
    style: Literal[
        "clean_modern",
        "karaoke_highlight",
        "word_pop",
        "gaming_neon",
        "minimal_cinema",
        "brand",
        "documentary",
        "youtube_shorts",
        "emoji_captions",
        "important_only",
    ] = "clean_modern"
    burn_in: bool = True
    position: Literal["auto_safe", "bottom", "top", "center_lower"] = "auto_safe"
    font_family: str = Field(default="Noto Sans", max_length=64)
    font_size: int = Field(default=44, ge=18, le=96)
    primary_color: str = Field(default="#FFFFFF", max_length=16)
    highlight_color: str = Field(default="#FACC15", max_length=16)
    outline_color: str = Field(default="#000000", max_length=16)
    important_keywords: list[str] = Field(default_factory=list)
    include_speaker_labels: bool = False


class TextOverlayOperation(BaseModel):
    type: Literal["text_overlay"] = "text_overlay"
    role: Literal["intro_hook", "title", "lower_third", "product_callout", "cta", "outro"] = "title"
    text: str = Field(min_length=1, max_length=180)
    start_seconds: float = Field(ge=0.0)
    end_seconds: float = Field(gt=0.0)
    position: Literal["top_center", "center", "bottom_third", "auto_safe"] = "auto_safe"
    font_color: str = Field(default="#FFFFFF", max_length=16)
    background_color: str | None = Field(default="#09090BCC", max_length=16)


class LogoOverlayOperation(BaseModel):
    type: Literal["logo_overlay"] = "logo_overlay"
    asset_storage_key: str = Field(min_length=1, max_length=512)
    position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "top_right"
    opacity: float = Field(default=0.8, ge=0.1, le=1.0)
    scale_width_ratio: float = Field(default=0.14, ge=0.05, le=0.4)
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float | None = None


class BackgroundMusicOperation(BaseModel):
    type: Literal["add_background_music"] = "add_background_music"
    source: Literal["uploaded_audio", "authorized_library", "generated_music", "internet_verified"] = "authorized_library"
    source_id: str | None = None
    external_asset_id: str | None = None
    licence_record_id: str | None = None
    search_query: str | None = None
    mood: Literal[
        "cinematic",
        "corporate",
        "ambient",
        "emotional",
        "energetic",
        "relaxing",
        "romantic",
        "sad",
        "happy",
        "motivational",
        "comedy",
        "suspense",
        "horror",
        "action",
        "victory",
        "gaming",
    ] = "cinematic"
    volume: float = Field(default=0.18, ge=0.0, le=1.0)
    duck_under_speech: bool = True
    fade_in_seconds: float = Field(default=1.0, ge=0.0, le=5.0)
    fade_out_seconds: float = Field(default=1.5, ge=0.0, le=5.0)
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float | None = None


class SoundEffectOperation(BaseModel):
    type: Literal["add_sound_effect"] = "add_sound_effect"
    query: str = Field(min_length=1, max_length=120)
    external_asset_id: str | None = None
    source_path: str | None = None
    start_seconds: float = Field(default=0.0, ge=0.0)
    duration_seconds: float = Field(default=3.0, ge=0.2, le=180.0)
    volume: float = Field(default=0.35, ge=0.02, le=1.0)
    loop: bool = False


class BrollOverlayOperation(BaseModel):
    type: Literal["add_broll_overlay"] = "add_broll_overlay"
    keyword: str = Field(min_length=1, max_length=120)
    media_type: Literal["image", "video"] = "image"
    external_asset_id: str | None = None
    source_path: str | None = None
    start_seconds: float = Field(default=0.4, ge=0.0)
    end_seconds: float = Field(default=3.4, gt=0.1)
    mode: Literal["pip", "cutaway"] = "pip"
    position: Literal["top_left", "top_right", "bottom_left", "bottom_right", "center"] = "top_right"
    scale_ratio: float = Field(default=0.40, ge=0.15, le=1.0)


class MemeEffectOperation(BaseModel):
    type: Literal["add_meme_effect"] = "add_meme_effect"
    effect_type: Literal["reaction_sticker", "zoom_punch", "camera_shake", "dramatic_bw", "freeze_reaction", "headshot_flash", "glitch_pulse"] = "reaction_sticker"
    caption: str = Field(default="", max_length=100)
    sfx_query: str = Field(default="cartoon boing pop", max_length=100)
    at_seconds: float = Field(default=1.0, ge=0.0)
    duration_seconds: float = Field(default=1.4, ge=0.3, le=5.0)


class MotionGraphicOperation(BaseModel):
    type: Literal["motion_graphic"] = "motion_graphic"
    graphic_kind: Literal[
        "animated_title",
        "lower_third",
        "chapter_card",
        "subscribe_cta",
        "like_comment_share",
        "bell_cta",
        "end_screen",
        "next_video_card",
        "progress_bar",
        "countdown_timer",
        "number_counter",
        "arrow_callout",
        "highlight_circle",
        "underline_highlight",
        "bullet_list",
        "quote_card",
        "comparison_card",
        "shortcut_badge",
        "qr_card",
        "infographic_chart",
        "social_handle",
        "location_date_badge",
        "gaming_intro",
        "gaming_outro",
        "kill_counter",
        "achievement_badge",
        "stats_highlight",
        "engagement_question",
    ] = "animated_title"
    title: str = Field(default="", max_length=160)
    subtitle: str = Field(default="", max_length=200)
    items: list[str] = Field(default_factory=list)
    chart_values: list[float] = Field(default_factory=list)
    url_for_qr: str | None = Field(default=None, max_length=512)
    start_seconds: float = Field(default=0.3, ge=0.0)
    end_seconds: float = Field(default=3.5, gt=0.1)
    position: Literal["top_center", "center", "bottom_third", "top_left", "top_right", "bottom_left", "bottom_right", "full"] = "bottom_third"
    accent_color: str = Field(default="#7C3AED", max_length=16)
    animation: Literal["pop", "slide_left", "slide_up", "typewriter", "fade", "pulse"] = "slide_up"


class CameraMotionOperation(BaseModel):
    type: Literal["camera_motion"] = "camera_motion"
    effect: Literal[
        "slow_cinematic_zoom",
        "dynamic_zoom",
        "fast_punch_in",
        "punch_out",
        "handheld",
        "dolly_zoom",
        "pan_left",
        "pan_right",
        "focus_blur_bg",
        "subject_center",
        "cursor_zoom",
    ] = "dynamic_zoom"
    at_seconds: float = Field(default=0.5, ge=0.0)
    duration_seconds: float = Field(default=2.0, ge=0.3, le=15.0)
    intensity: float = Field(default=1.18, ge=1.02, le=1.8)
    focus_x: float = Field(default=0.5, ge=0.05, le=0.95)
    focus_y: float = Field(default=0.5, ge=0.05, le=0.95)


class PrivacyBlurOperation(BaseModel):
    type: Literal["privacy_blur"] = "privacy_blur"
    mode: Literal["auto_faces", "sensitive_region", "background_blur", "background_replace"] = "sensitive_region"
    box_x: float = Field(default=0.35, ge=0.0, le=0.95)
    box_y: float = Field(default=0.35, ge=0.0, le=0.95)
    box_w: float = Field(default=0.30, ge=0.05, le=1.0)
    box_h: float = Field(default=0.20, ge=0.05, le=1.0)
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float | None = None
    background_image_path: str | None = None


class PictureInPictureOperation(BaseModel):
    type: Literal["pip_overlay"] = "pip_overlay"
    overlay_source_id: str = Field(min_length=1, max_length=64)
    position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "bottom_right"
    scale_ratio: float = Field(default=0.28, ge=0.12, le=0.5)
    start_seconds: float = Field(default=0.0, ge=0.0)
    end_seconds: float | None = None


class SplitScreenOperation(BaseModel):
    type: Literal["split_screen"] = "split_screen"
    secondary_source_id: str = Field(min_length=1, max_length=64)
    layout: Literal["horizontal", "vertical"] = "vertical"


class VoiceOverInsertOperation(BaseModel):
    type: Literal["add_voiceover"] = "add_voiceover"
    text: str = Field(min_length=1, max_length=1000)
    language: str = Field(default="en", max_length=16)
    voice_profile_id: str | None = None
    start_seconds: float = Field(default=0.0, ge=0.0)
    speed: float = Field(default=1.0, ge=0.7, le=1.4)
    replace_original_dialogue: bool = False  # Only true if explicitly commanded


PlanOperation = Annotated[
    Union[
        TrimOperation,
        RemoveSilenceOperation,
        TransformOperation,
        SpeedRampOperation,
        FreezeFrameOperation,
        KeyframeAnimationOperation,
        TransitionOperation,
        ColorGradeOperation,
        VideoEnhancementOperation,
        TimedVideoAdjustmentOperation,
        TimedAudioAdjustmentOperation,
        GenerateSubtitlesOperation,
        TextOverlayOperation,
        LogoOverlayOperation,
        BackgroundMusicOperation,
        SoundEffectOperation,
        BrollOverlayOperation,
        MemeEffectOperation,
        MotionGraphicOperation,
        CameraMotionOperation,
        PrivacyBlurOperation,
        PictureInPictureOperation,
        SplitScreenOperation,
        VoiceOverInsertOperation,
    ],
    Field(discriminator="type"),
]


class ExportSpec(BaseModel):
    format: Literal["mp4", "mov", "webm", "mkv", "gif", "mp3", "wav", "aac"] = "mp4"
    fps: float = Field(default=30.0, ge=0.0, le=60.0)  # 0.0 == preserve original FPS
    video_codec: Literal["libx264", "libx265", "libvpx-vp9", "prores", "gif"] = "libx264"
    audio_codec: Literal["aac", "libopus", "pcm_s16le", "libmp3lame"] = "aac"
    crf: int = Field(default=20, ge=12, le=35)
    custom_bitrate_kbps: int | None = Field(default=None, ge=300, le=65000)
    audio_bitrate_kbps: int = Field(default=192, ge=64, le=320)


class EditingPlanSchema(BaseModel):
    """Canonical validated JSON Editing Plan executed by the rendering tool registry."""

    schema_version: str = Field(default="1.0")
    project_id: str
    instruction: str
    detected_language: str = Field(default="en")
    creative_style: str = Field(default="premium_cinematic")
    editing_style: str = Field(default="auto_ai_director")
    target_platform: str = Field(default="instagram_reel")
    target_duration_seconds: float | None = Field(default=None, ge=1.0, le=3600.0)
    expected_duration_seconds: float | None = Field(default=None, ge=0.2, le=3600.0)
    preserve_duration: bool = True
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5", "4:3", "21:9", "original", "custom"] = "9:16"
    resolution: ResolutionSpec = Field(default_factory=lambda: ResolutionSpec(width=1080, height=1920, label="1080p"))
    preserve_original_media: bool = True
    preserve_original_voice: bool = True
    internet_search_enabled: bool = True
    strict_cc0_only: bool = True
    auto_select_media: bool = True
    auto_sync_media: bool = True
    youtube_mode: bool = False
    gaming_mode: bool = False
    gaming_profile: dict[str, Any] = Field(default_factory=dict)
    filler_removal_enabled: bool = False
    retention_applied: bool = False
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    requested_operations_tags: list[str] = Field(default_factory=list)
    voice_policy: VoicePreservationPolicy = Field(default_factory=VoicePreservationPolicy)
    operations: list[PlanOperation] = Field(min_length=1, max_length=120)
    export: ExportSpec = Field(default_factory=ExportSpec)
    quality_checks: list[
        Literal[
            "duration",
            "black_frames",
            "audio_sync",
            "audio_clipping",
            "voice_preservation",
            "subtitle_timing",
            "text_safe_area",
            "resolution",
            "aspect_ratio",
        ]
    ] = Field(
        default_factory=lambda: [
            "duration",
            "black_frames",
            "audio_sync",
            "audio_clipping",
            "voice_preservation",
            "subtitle_timing",
            "resolution",
            "aspect_ratio",
        ]
    )
    notes: str = Field(default="")
