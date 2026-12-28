"""Versioned, strictly validated AI Editing Plan schema (Section 18)."""

from __future__ import annotations

from typing import Annotated, Literal, Union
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


class TransformOperation(BaseModel):
    type: Literal["transform"] = "transform"
    crop_aspect: str | None = None
    rotate_degrees: Literal[0, 90, 180, 270] = 0
    flip_horizontal: bool = False
    flip_vertical: bool = False
    smart_reframe_face_track: bool = False
    stabilize: bool = False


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
        "cross_dissolve",
        "zoom",
        "slide_left",
        "slide_right",
        "wipe",
        "blur",
        "spin",
        "glitch",
        "flash",
        "whip_pan",
        "beat_sync",
    ] = "cross_dissolve"
    duration_seconds: float = Field(default=0.5, ge=0.1, le=2.5)
    between_clip_index: int = Field(default=0, ge=0)


class ColorGradeOperation(BaseModel):
    type: Literal["color_grade"] = "color_grade"
    preset: Literal[
        "none",
        "cinematic_warm",
        "cinematic_cool",
        "vibrant_social",
        "moody_contrast",
        "clean_corporate",
        "black_and_white",
        "vintage_film",
        "custom",
    ] = "cinematic_warm"
    brightness: float = Field(default=0.0, ge=-0.5, le=0.5)
    contrast: float = Field(default=1.0, ge=0.5, le=2.0)
    saturation: float = Field(default=1.0, ge=0.0, le=2.5)
    gamma: float = Field(default=1.0, ge=0.5, le=2.0)
    temperature_shift: float = Field(default=0.0, ge=-1.0, le=1.0)
    vignette: float = Field(default=0.0, ge=0.0, le=1.0)


class VideoEnhancementOperation(BaseModel):
    type: Literal["video_enhance"] = "video_enhance"
    denoise: bool = False
    sharpen: float = Field(default=0.0, ge=0.0, le=2.0)
    low_light_boost: bool = False
    deblur: bool = False
    background_blur: bool = False
    chroma_key_color: str | None = None


class GenerateSubtitlesOperation(BaseModel):
    type: Literal["generate_subtitles"] = "generate_subtitles"
    language: str = Field(default="auto", max_length=16)
    translate_to: str | None = Field(default=None, max_length=16)
    style: Literal["clean_modern", "karaoke_highlight", "word_pop", "minimal_cinema", "brand"] = "clean_modern"
    burn_in: bool = True
    position: Literal["auto_safe", "bottom", "top", "center_lower"] = "auto_safe"
    font_family: str = Field(default="Noto Sans", max_length=64)
    font_size: int = Field(default=44, ge=18, le=96)
    primary_color: str = Field(default="#FFFFFF", max_length=16)
    highlight_color: str = Field(default="#A78BFA", max_length=16)
    outline_color: str = Field(default="#000000", max_length=16)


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
    ] = "cinematic"
    volume: float = Field(default=0.18, ge=0.0, le=1.0)
    duck_under_speech: bool = True
    fade_in_seconds: float = Field(default=1.0, ge=0.0, le=5.0)
    fade_out_seconds: float = Field(default=1.5, ge=0.0, le=5.0)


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
    effect_type: Literal["reaction_sticker", "zoom_punch", "camera_shake", "dramatic_bw"] = "reaction_sticker"
    caption: str = Field(default="", max_length=100)
    sfx_query: str = Field(default="cartoon boing pop", max_length=100)
    at_seconds: float = Field(default=1.0, ge=0.0)
    duration_seconds: float = Field(default=1.4, ge=0.3, le=5.0)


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
        GenerateSubtitlesOperation,
        TextOverlayOperation,
        LogoOverlayOperation,
        BackgroundMusicOperation,
        SoundEffectOperation,
        BrollOverlayOperation,
        MemeEffectOperation,
        PictureInPictureOperation,
        SplitScreenOperation,
        VoiceOverInsertOperation,
    ],
    Field(discriminator="type"),
]


class ExportSpec(BaseModel):
    format: Literal["mp4", "mov", "webm", "mkv", "gif", "mp3", "wav", "aac"] = "mp4"
    fps: float = Field(default=30.0, ge=15.0, le=60.0)
    video_codec: Literal["libx264", "libx265", "libvpx-vp9", "prores", "gif"] = "libx264"
    audio_codec: Literal["aac", "libopus", "pcm_s16le", "libmp3lame"] = "aac"
    crf: int = Field(default=20, ge=12, le=35)
    audio_bitrate_kbps: int = Field(default=192, ge=64, le=320)


class EditingPlanSchema(BaseModel):
    """Canonical validated JSON Editing Plan executed by the rendering tool registry."""

    schema_version: str = Field(default="1.0")
    project_id: str
    instruction: str
    detected_language: str = Field(default="en")
    creative_style: str = Field(default="premium_cinematic")
    target_platform: str = Field(default="instagram_reel")
    target_duration_seconds: float | None = Field(default=None, ge=1.0, le=1800.0)
    aspect_ratio: Literal["9:16", "16:9", "1:1", "4:5", "4:3", "21:9", "custom"] = "9:16"
    resolution: ResolutionSpec = Field(default_factory=lambda: ResolutionSpec(width=1080, height=1920, label="1080p"))
    preserve_original_media: bool = True
    preserve_original_voice: bool = True
    internet_search_enabled: bool = True
    strict_cc0_only: bool = True
    auto_select_media: bool = True
    auto_sync_media: bool = True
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
