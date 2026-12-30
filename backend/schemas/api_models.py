"""API request & response DTOs for AV Studio endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_platform: str = Field(default="instagram_reel", max_length=40)
    aspect_ratio: str = Field(default="9:16", max_length=16)
    brand_profile_id: str | None = None


class ProjectResponse(BaseModel):
    id: str
    title: str
    description: str | None
    status: str
    target_platform: str
    aspect_ratio: str
    brand_profile_id: str | None
    reference_style_id: str | None
    active_version_id: str | None
    created_at: datetime
    updated_at: datetime


class InitUploadRequest(BaseModel):
    project_id: str | None = None
    media_type: Literal["video", "image", "audio", "reference_video"]
    filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(min_length=3, max_length=120)
    total_size_bytes: int = Field(gt=0)
    chunk_size_bytes: int = Field(default=1024 * 1024, ge=65536, le=16 * 1024 * 1024)
    expected_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    upload_id: str | None = Field(default=None, max_length=64)


class UploadSessionResponse(BaseModel):
    upload_id: str
    status: str
    received_bytes: int
    total_size_bytes: int
    received_chunks: list[int]
    source_media_id: str | None = None
    media: SourceMediaResponse | None = None


class SourceMediaResponse(BaseModel):
    id: str
    project_id: str | None
    media_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool
    analysis_status: str
    analysis_summary: dict[str, Any] = Field(default_factory=dict)
    signed_url: str | None = None
    thumbnail_url: str | None = None
    created_at: datetime


class EditInstructionRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)
    input_mode: Literal["text", "voice"] = "text"
    target_platform: str | None = None
    aspect_ratio: str | None = None
    brand_profile_id: str | None = None
    reference_style_id: str | None = None
    multi_clip_count: int | None = Field(default=None, ge=1, le=10)
    internet_search_enabled: bool = True
    strict_cc0_only: bool = True
    auto_select_media: bool = True
    preserve_original_voice: bool = True
    auto_sync_media: bool = True
    audio_preference: str | None = None
    editing_style: str | None = None
    generate_youtube_package: bool = False
    stabilization_mode: Literal["off", "auto", "low", "medium", "high", "maximum"] = "auto"
    quality_enhancement_mode: Literal["off", "auto", "high", "maximum"] = "auto"
    current_playback_seconds: float | None = Field(default=None, ge=0.0)
    selected_start_seconds: float | None = Field(default=None, ge=0.0)
    selected_end_seconds: float | None = Field(default=None, gt=0.0)
    client_request_id: str | None = Field(default=None, max_length=64)


class ThumbnailVariantResponse(BaseModel):
    style: str
    label: str
    url: str


class YouTubeContentPackageResponse(BaseModel):
    id: str
    project_id: str
    version_id: str
    titles: list[str] = Field(default_factory=list)
    description: str = ""
    seo_keywords: list[str] = Field(default_factory=list)
    hashtags: list[str] = Field(default_factory=list)
    chapters: list[dict[str, Any]] = Field(default_factory=list)
    summary: str = ""
    transcript_text: str = ""
    pinned_comment: str = ""
    thumbnail_text: str = ""
    thumbnail_suggestions: list[str] = Field(default_factory=list)
    thumbnail_url: str | None = None
    thumbnail_variants: list[ThumbnailVariantResponse] = Field(default_factory=list)
    shorts_suggestions: list[dict[str, Any]] = Field(default_factory=list)
    social_captions: dict[str, str] = Field(default_factory=dict)
    created_at: datetime


class VersionCompareResponse(BaseModel):
    project_id: str
    version_a: int
    version_b: int
    duration_diff_seconds: float
    resolution_a: str
    resolution_b: str
    operations_added: list[str] = Field(default_factory=list)
    operations_removed: list[str] = Field(default_factory=list)
    voice_preserved_a: bool
    voice_preserved_b: bool
    qa_passed_a: bool
    qa_passed_b: bool


class MediaLicenceRecordResponse(BaseModel):
    id: str
    asset_id: str | None
    asset_name: str
    creator: str
    original_url: str
    download_source: str
    licence_url: str
    licence_type: str
    verification_status: str
    verification_date: datetime
    file_checksum: str | None
    usage_permissions: dict[str, Any] = Field(default_factory=dict)
    project_id: str | None
    notes: str = ""


class ProcessingJobResponse(BaseModel):
    id: str
    project_id: str | None
    job_type: str
    status: str
    current_stage: str
    progress_percent: float | None
    stage_message: str
    result_json: dict[str, Any]
    error_message: str | None
    retry_count: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None


class ProjectVersionResponse(BaseModel):
    id: str
    project_id: str
    version_number: int
    duration_seconds: float
    width: int
    height: int
    fps: float
    has_audio: bool
    original_voice_preserved: bool
    qa_passed: bool
    qa_report_json: dict[str, Any]
    is_approved: bool
    change_summary: str
    preview_url: str | None
    thumbnail_url: str | None
    srt_url: str | None
    vtt_url: str | None
    plan_json: dict[str, Any] | None = None
    created_at: datetime


class ConversationMessageResponse(BaseModel):
    id: str
    role: str
    message_text: str
    input_mode: str
    detected_language: str
    version_id: str | None
    created_at: datetime


class FeedbackRequest(BaseModel):
    version_id: str
    feedback_type: Literal["approve", "reject", "revise"]
    rating: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=1000)


class BrandProfileRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    tagline: str | None = Field(default=None, max_length=240)
    website: str | None = Field(default=None, max_length=256)
    contact_info: str | None = Field(default=None, max_length=256)
    primary_color: str = Field(default="#7C3AED", max_length=16)
    secondary_color: str = Field(default="#18181B", max_length=16)
    accent_color: str = Field(default="#A78BFA", max_length=16)
    font_family: str = Field(default="Noto Sans", max_length=80)
    visual_style: str = Field(default="modern_clean", max_length=64)
    watermark_enabled: bool = False
    watermark_position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "top_right"
    watermark_opacity: float = Field(default=0.75, ge=0.1, le=1.0)
    is_default: bool = False


class BrandProfileResponse(BrandProfileRequest):
    id: str
    logo_url: str | None = None
    created_at: datetime
    updated_at: datetime


class VoiceProfileCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    language: str = Field(default="en", max_length=16)
    consent_confirmed: bool
    consent_owner_name: str = Field(min_length=1, max_length=120)
    pitch_default_semitones: float = Field(default=0.0, ge=-12.0, le=12.0)
    speed_default: float = Field(default=1.0, ge=0.7, le=1.4)


class VoiceProfileResponse(BaseModel):
    id: str
    name: str
    language: str
    provider_name: str
    consent_confirmed: bool
    consent_owner_name: str | None
    pitch_default_semitones: float
    speed_default: float
    sample_url: str | None = None
    created_at: datetime


class ExportRequest(BaseModel):
    version_id: str
    resolution: Literal["480p", "720p", "1080p", "1440p", "4k"] = "1080p"
    fps: Literal[0, 24, 25, 30, 50, 60] = 30
    format: Literal["mp4", "mov", "webm", "mkv", "gif", "mp3", "wav", "aac"] = "mp4"
    quality: Literal["standard", "high", "ultra"] = "high"
    codec: Literal["h264", "h265"] = "h264"
    custom_bitrate_kbps: int | None = Field(default=None, ge=300, le=65000)
    include_brand_watermark: bool = False


class ExportResponse(BaseModel):
    id: str
    project_id: str
    version_id: str
    resolution_label: str
    width: int
    height: int
    fps: float
    output_format: str
    bitrate_kbps: int
    estimated_size_bytes: int
    file_size_bytes: int
    sha256_checksum: str | None
    status: str
    download_url: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None


class GenerateAssetRequest(BaseModel):
    asset_type: Literal["image", "video", "music", "voice"]
    prompt: str = Field(min_length=1, max_length=1500)
    project_id: str | None = None
    duration_seconds: float | None = Field(default=None, ge=1.0, le=120.0)
    aspect_ratio: str = Field(default="9:16", max_length=16)
    language: str = Field(default="en", max_length=16)
    voice_profile_id: str | None = None
    mood: str | None = None
    style: str | None = None


class AIGeneratedAssetResponse(BaseModel):
    id: str
    asset_type: str
    provider_name: str
    model_name: str
    prompt_text: str
    mime_type: str | None
    file_size_bytes: int
    duration_seconds: float | None
    width: int | None
    height: int | None
    license_tag: str
    status: str
    error_message: str | None
    asset_url: str | None = None
    created_at: datetime


class PreferenceUpdateRequest(BaseModel):
    is_enabled: bool | None = None
    value_json: dict[str, Any] | None = None


class AppUpdateInfoResponse(BaseModel):
    latest_version_name: str
    latest_version_code: int
    release_notes: str = ""
    apk_download_url: str
    lite_apk_download_url: str
    expected_signing_sha256: str
    release_page_url: str


class ProjectCleanupRequest(BaseModel):
    scope: Literal["selected", "failed", "completed", "cancelled", "all"] = "selected"
    action: Literal["clear_chats", "delete_projects"] = "delete_projects"
    project_ids: list[str] = Field(default_factory=list)
    dry_run: bool = False


class StorageCleanRequest(BaseModel):
    category: Literal[
        "uploaded_videos",
        "uploaded_images",
        "uploaded_audio",
        "ai_generated_media",
        "edited_videos",
        "failed_project_files",
        "temporary_files",
        "cache",
        "unused_storage",
        "all_storage",
    ]
    dry_run: bool = False
