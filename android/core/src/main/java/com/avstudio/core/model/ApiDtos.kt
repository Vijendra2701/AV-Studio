package com.avstudio.core.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject

@Serializable
data class RegisterRequestDto(
    val email: String,
    val password: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("preferred_language") val preferredLanguage: String = "auto"
)

@Serializable
data class RegisterResponseDto(
    @SerialName("user_id") val userId: String,
    val email: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("is_verified") val isVerified: Boolean,
    @SerialName("verification_token_dev_only") val verificationTokenDevOnly: String? = null,
    val message: String
)

@Serializable
data class LoginRequestDto(
    val email: String,
    val password: String,
    @SerialName("device_name") val deviceName: String? = null
)

@Serializable
data class VerifyEmailRequestDto(val token: String)

@Serializable
data class RefreshRequestDto(@SerialName("refresh_token") val refreshToken: String)

@Serializable
data class LogoutRequestDto(@SerialName("refresh_token") val refreshToken: String? = null)

@Serializable
data class PasswordResetRequestDto(val email: String)

@Serializable
data class PasswordResetConfirmDto(
    val token: String,
    @SerialName("new_password") val newPassword: String
)

@Serializable
data class TokenResponseDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in_seconds") val expiresInSeconds: Int,
    @SerialName("user_id") val userId: String,
    val email: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("is_verified") val isVerified: Boolean
)

@Serializable
data class UserProfileDto(
    @SerialName("user_id") val userId: String,
    val email: String,
    @SerialName("display_name") val displayName: String,
    @SerialName("preferred_language") val preferredLanguage: String,
    @SerialName("is_verified") val isVerified: Boolean,
    @SerialName("storage_quota_bytes") val storageQuotaBytes: Long,
    @SerialName("storage_used_bytes") val storageUsedBytes: Long
)

@Serializable
data class ProjectCreateDto(
    val title: String,
    val description: String? = null,
    @SerialName("target_platform") val targetPlatform: String = "instagram_reel",
    @SerialName("aspect_ratio") val aspectRatio: String = "9:16",
    @SerialName("brand_profile_id") val brandProfileId: String? = null
)

@Serializable
data class ProjectDto(
    val id: String,
    val title: String,
    val description: String? = null,
    val status: String,
    @SerialName("target_platform") val targetPlatform: String,
    @SerialName("aspect_ratio") val aspectRatio: String,
    @SerialName("brand_profile_id") val brandProfileId: String? = null,
    @SerialName("reference_style_id") val referenceStyleId: String? = null,
    @SerialName("active_version_id") val activeVersionId: String? = null,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class InitUploadDto(
    @SerialName("project_id") val projectId: String? = null,
    @SerialName("media_type") val mediaType: String,
    val filename: String,
    @SerialName("mime_type") val mimeType: String,
    @SerialName("total_size_bytes") val totalSizeBytes: Long,
    @SerialName("chunk_size_bytes") val chunkSizeBytes: Int = 1048576,
    @SerialName("expected_sha256") val expectedSha256: String? = null,
    @SerialName("upload_id") val uploadId: String? = null
)

@Serializable
data class UploadSessionDto(
    @SerialName("upload_id") val uploadId: String,
    val status: String,
    @SerialName("received_bytes") val receivedBytes: Long,
    @SerialName("total_size_bytes") val totalSizeBytes: Long,
    @SerialName("received_chunks") val receivedChunks: List<Int> = emptyList(),
    @SerialName("source_media_id") val sourceMediaId: String? = null,
    val media: SourceMediaDto? = null
)

@Serializable
data class SourceMediaDto(
    val id: String,
    @SerialName("project_id") val projectId: String? = null,
    @SerialName("media_type") val mediaType: String,
    @SerialName("original_filename") val originalFilename: String,
    @SerialName("mime_type") val mimeType: String,
    @SerialName("file_size_bytes") val fileSizeBytes: Long,
    @SerialName("sha256_checksum") val sha256Checksum: String,
    @SerialName("duration_seconds") val durationSeconds: Double? = null,
    val width: Int? = null,
    val height: Int? = null,
    val fps: Double? = null,
    @SerialName("has_audio") val hasAudio: Boolean = false,
    @SerialName("analysis_status") val analysisStatus: String = "pending",
    @SerialName("signed_url") val signedUrl: String? = null,
    @SerialName("thumbnail_url") val thumbnailUrl: String? = null
)

@Serializable
data class EditInstructionDto(
    val instruction: String,
    @SerialName("input_mode") val inputMode: String = "text",
    @SerialName("target_platform") val targetPlatform: String? = null,
    @SerialName("aspect_ratio") val aspectRatio: String? = null,
    @SerialName("brand_profile_id") val brandProfileId: String? = null,
    @SerialName("reference_style_id") val referenceStyleId: String? = null,
    @SerialName("multi_clip_count") val multiClipCount: Int? = null,
    @SerialName("internet_search_enabled") val internetSearchEnabled: Boolean = true,
    @SerialName("strict_cc0_only") val strictCc0Only: Boolean = true,
    @SerialName("auto_select_media") val autoSelectMedia: Boolean = true,
    @SerialName("preserve_original_voice") val preserveOriginalVoice: Boolean = true,
    @SerialName("auto_sync_media") val autoSyncMedia: Boolean = true,
    @SerialName("audio_preference") val audioPreference: String? = null,
    @SerialName("editing_style") val editingStyle: String? = null,
    @SerialName("generate_youtube_package") val generateYoutubePackage: Boolean = false,
    @SerialName("client_request_id") val clientRequestId: String? = null,
    @SerialName("stabilization_mode") val stabilizationMode: String = "auto",
    @SerialName("quality_enhancement_mode") val qualityEnhancementMode: String = "auto",
    @SerialName("current_playback_seconds") val currentPlaybackSeconds: Double? = null,
    @SerialName("selected_start_seconds") val selectedStartSeconds: Double? = null,
    @SerialName("selected_end_seconds") val selectedEndSeconds: Double? = null
)

@Serializable
data class ThumbnailVariantDto(
    val style: String,
    val label: String,
    val url: String
)

@Serializable
data class YouTubeContentPackageDto(
    val id: String,
    @SerialName("project_id") val projectId: String,
    @SerialName("version_id") val versionId: String,
    val titles: List<String> = emptyList(),
    val description: String = "",
    @SerialName("seo_keywords") val seoKeywords: List<String> = emptyList(),
    val hashtags: List<String> = emptyList(),
    val chapters: List<JsonObject> = emptyList(),
    val summary: String = "",
    @SerialName("transcript_text") val transcriptText: String = "",
    @SerialName("pinned_comment") val pinnedComment: String = "",
    @SerialName("thumbnail_text") val thumbnailText: String = "",
    @SerialName("thumbnail_suggestions") val thumbnailSuggestions: List<String> = emptyList(),
    @SerialName("thumbnail_url") val thumbnailUrl: String? = null,
    @SerialName("thumbnail_variants") val thumbnailVariants: List<ThumbnailVariantDto> = emptyList(),
    @SerialName("shorts_suggestions") val shortsSuggestions: List<JsonObject> = emptyList(),
    @SerialName("social_captions") val socialCaptions: Map<String, String> = emptyMap(),
    @SerialName("created_at") val createdAt: String = ""
)

@Serializable
data class VersionCompareDto(
    @SerialName("project_id") val projectId: String,
    @SerialName("version_a") val versionA: Int,
    @SerialName("version_b") val versionB: Int,
    @SerialName("duration_diff_seconds") val durationDiffSeconds: Double,
    @SerialName("resolution_a") val resolutionA: String,
    @SerialName("resolution_b") val resolutionB: String,
    @SerialName("operations_added") val operationsAdded: List<String> = emptyList(),
    @SerialName("operations_removed") val operationsRemoved: List<String> = emptyList(),
    @SerialName("voice_preserved_a") val voicePreservedA: Boolean,
    @SerialName("voice_preserved_b") val voicePreservedB: Boolean,
    @SerialName("qa_passed_a") val qaPassedA: Boolean,
    @SerialName("qa_passed_b") val qaPassedB: Boolean
)

@Serializable
data class MediaLicenceRecordDto(
    val id: String,
    @SerialName("asset_id") val assetId: String? = null,
    @SerialName("asset_name") val assetName: String,
    val creator: String,
    @SerialName("original_url") val originalUrl: String,
    @SerialName("download_source") val downloadSource: String,
    @SerialName("licence_url") val licenceUrl: String,
    @SerialName("licence_type") val licenceType: String,
    @SerialName("verification_status") val verificationStatus: String,
    @SerialName("verification_date") val verificationDate: String,
    @SerialName("file_checksum") val fileChecksum: String? = null,
    val notes: String = ""
)

@Serializable
data class ProcessingJobDto(
    val id: String,
    @SerialName("project_id") val projectId: String? = null,
    @SerialName("job_type") val jobType: String,
    val status: String,
    @SerialName("current_stage") val currentStage: String,
    @SerialName("progress_percent") val progressPercent: Double? = null,
    @SerialName("stage_message") val stageMessage: String,
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("retry_count") val retryCount: Int = 0,
    @SerialName("created_at") val createdAt: String,
    @SerialName("updated_at") val updatedAt: String
)

@Serializable
data class ProjectVersionDto(
    val id: String,
    @SerialName("project_id") val projectId: String,
    @SerialName("version_number") val versionNumber: Int,
    @SerialName("duration_seconds") val durationSeconds: Double,
    val width: Int,
    val height: Int,
    val fps: Double,
    @SerialName("has_audio") val hasAudio: Boolean,
    @SerialName("original_voice_preserved") val originalVoicePreserved: Boolean,
    @SerialName("qa_passed") val qaPassed: Boolean,
    @SerialName("qa_report_json") val qaReportJson: JsonObject = JsonObject(emptyMap()),
    @SerialName("is_approved") val isApproved: Boolean,
    @SerialName("change_summary") val changeSummary: String,
    @SerialName("preview_url") val previewUrl: String? = null,
    @SerialName("thumbnail_url") val thumbnailUrl: String? = null,
    @SerialName("srt_url") val srtUrl: String? = null,
    @SerialName("vtt_url") val vttUrl: String? = null,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class ConversationMessageDto(
    val id: String,
    val role: String,
    @SerialName("message_text") val messageText: String,
    @SerialName("input_mode") val inputMode: String,
    @SerialName("detected_language") val detectedLanguage: String,
    @SerialName("version_id") val versionId: String? = null,
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class FeedbackRequestDto(
    @SerialName("version_id") val versionId: String,
    @SerialName("feedback_type") val feedbackType: String,
    val rating: Int? = null,
    val notes: String? = null
)

@Serializable
data class BrandProfileRequestDto(
    val name: String,
    val tagline: String? = null,
    val website: String? = null,
    @SerialName("contact_info") val contactInfo: String? = null,
    @SerialName("primary_color") val primaryColor: String = "#7C3AED",
    @SerialName("secondary_color") val secondaryColor: String = "#18181B",
    @SerialName("accent_color") val accentColor: String = "#A78BFA",
    @SerialName("font_family") val fontFamily: String = "Noto Sans",
    @SerialName("visual_style") val visualStyle: String = "modern_clean",
    @SerialName("watermark_enabled") val watermarkEnabled: Boolean = false,
    @SerialName("is_default") val isDefault: Boolean = false
)

@Serializable
data class BrandProfileDto(
    val id: String,
    val name: String,
    val tagline: String? = null,
    val website: String? = null,
    @SerialName("contact_info") val contactInfo: String? = null,
    @SerialName("primary_color") val primaryColor: String,
    @SerialName("secondary_color") val secondaryColor: String,
    @SerialName("accent_color") val accentColor: String,
    @SerialName("font_family") val fontFamily: String,
    @SerialName("visual_style") val visualStyle: String,
    @SerialName("watermark_enabled") val watermarkEnabled: Boolean,
    @SerialName("is_default") val isDefault: Boolean,
    @SerialName("logo_url") val logoUrl: String? = null
)

@Serializable
data class VoiceProfileCreateDto(
    val name: String,
    val language: String = "en",
    @SerialName("consent_confirmed") val consentConfirmed: Boolean,
    @SerialName("consent_owner_name") val consentOwnerName: String
)

@Serializable
data class VoiceProfileDto(
    val id: String,
    val name: String,
    val language: String,
    @SerialName("provider_name") val providerName: String,
    @SerialName("consent_confirmed") val consentConfirmed: Boolean,
    @SerialName("consent_owner_name") val consentOwnerName: String? = null,
    @SerialName("sample_url") val sampleUrl: String? = null
)

@Serializable
data class UserPreferenceDto(
    val id: String,
    val category: String,
    val key: String,
    val value: JsonElement? = null,
    val source: String,
    val confidence: Double,
    @SerialName("is_enabled") val isEnabled: Boolean
)

@Serializable
data class PreferencePatchDto(
    @SerialName("is_enabled") val isEnabled: Boolean? = null
)

@Serializable
data class ExportRequestDto(
    @SerialName("version_id") val versionId: String,
    val resolution: String = "1080p",
    val fps: Int = 30,
    val format: String = "mp4",
    val quality: String = "high",
    val codec: String = "h264",
    @SerialName("custom_bitrate_kbps") val customBitrateKbps: Int? = null,
    @SerialName("include_brand_watermark") val includeBrandWatermark: Boolean = false
)

@Serializable
data class ExportDto(
    val id: String,
    @SerialName("project_id") val projectId: String,
    @SerialName("version_id") val versionId: String,
    @SerialName("resolution_label") val resolutionLabel: String,
    val width: Int,
    val height: Int,
    val fps: Double,
    @SerialName("output_format") val outputFormat: String,
    @SerialName("bitrate_kbps") val bitrateKbps: Int,
    @SerialName("estimated_size_bytes") val estimatedSizeBytes: Long,
    @SerialName("file_size_bytes") val fileSizeBytes: Long,
    val status: String,
    @SerialName("download_url") val downloadUrl: String? = null,
    @SerialName("error_message") val errorMessage: String? = null
)

@Serializable
data class GenerateAssetRequestDto(
    @SerialName("asset_type") val assetType: String,
    val prompt: String,
    @SerialName("project_id") val projectId: String? = null,
    @SerialName("duration_seconds") val durationSeconds: Double? = null,
    @SerialName("aspect_ratio") val aspectRatio: String = "9:16",
    val language: String = "en",
    @SerialName("voice_profile_id") val voiceProfileId: String? = null,
    val mood: String? = null
)

@Serializable
data class GeneratedAssetDto(
    val id: String,
    @SerialName("asset_type") val assetType: String,
    @SerialName("provider_name") val providerName: String,
    @SerialName("model_name") val modelName: String,
    @SerialName("prompt_text") val promptText: String,
    @SerialName("mime_type") val mimeType: String? = null,
    @SerialName("file_size_bytes") val fileSizeBytes: Long = 0,
    @SerialName("license_tag") val licenseTag: String,
    val status: String,
    @SerialName("error_message") val errorMessage: String? = null,
    @SerialName("asset_url") val assetUrl: String? = null
)

@Serializable
data class VoiceTranscriptionDto(
    val transcript: String,
    @SerialName("detected_language") val detectedLanguage: String
)

@Serializable
data class ReferenceStyleDto(
    val id: String,
    val name: String,
    @SerialName("style_profile") val styleProfile: JsonObject = JsonObject(emptyMap()),
    @SerialName("created_at") val createdAt: String
)

@Serializable
data class SystemCapabilitiesDto(
    val os: String,
    @SerialName("cpu_cores") val cpuCores: Int,
    @SerialName("nvidia_gpu_available") val nvidiaGpuAvailable: Boolean,
    @SerialName("ffmpeg_available") val ffmpegAvailable: Boolean,
    @SerialName("max_export_resolution") val maxExportResolution: String,
    @SerialName("h265_supported") val h265Supported: Boolean = false,
    @SerialName("editing_styles_count") val editingStylesCount: Int = 30,
    @SerialName("youtube_assistant_enabled") val youtubeAssistantEnabled: Boolean = true
)

@Serializable
data class AppUpdateInfoDto(
    @SerialName("latest_version_name") val latestVersionName: String,
    @SerialName("latest_version_code") val latestVersionCode: Int,
    @SerialName("release_notes") val releaseNotes: String = "",
    @SerialName("apk_download_url") val apkDownloadUrl: String,
    @SerialName("lite_apk_download_url") val liteApkDownloadUrl: String,
    @SerialName("expected_signing_sha256") val expectedSigningSha256: String,
    @SerialName("release_page_url") val releasePageUrl: String
)

@Serializable
data class UpdateProfileRequestDto(
    @SerialName("display_name") val displayName: String,
    @SerialName("preferred_language") val preferredLanguage: String = "auto"
)

@Serializable
data class ChangePasswordRequestDto(
    @SerialName("current_password") val currentPassword: String,
    @SerialName("new_password") val newPassword: String
)

@Serializable
data class DeletePersonalDataRequestDto(
    @SerialName("dry_run") val dryRun: Boolean = false
)

@Serializable
data class DeleteAccountRequestDto(
    val password: String = "",
    @SerialName("dry_run") val dryRun: Boolean = false
)

@Serializable
data class ProjectCleanupRequestDto(
    val scope: String = "selected",
    val action: String = "delete_projects",
    @SerialName("project_ids") val projectIds: List<String> = emptyList(),
    @SerialName("dry_run") val dryRun: Boolean = false
)

@Serializable
data class ProjectCleanupResponseDto(
    val scope: String = "selected",
    val action: String = "delete_projects",
    @SerialName("dry_run") val dryRun: Boolean = false,
    @SerialName("affected_projects") val affectedProjects: Int = 0,
    @SerialName("affected_files") val affectedFiles: Int = 0,
    @SerialName("recoverable_bytes") val recoverableBytes: Long = 0L,
    @SerialName("skipped_active_count") val skippedActiveCount: Int = 0,
    val deleted: Boolean = false,
    @SerialName("project_ids") val projectIds: List<String> = emptyList()
)

@Serializable
data class StorageCategoryDto(
    val key: String,
    val label: String,
    @SerialName("file_count") val fileCount: Int = 0,
    val bytes: Long = 0L
)

@Serializable
data class StorageSummaryDto(
    @SerialName("total_quota_bytes") val totalQuotaBytes: Long = 1L,
    @SerialName("used_bytes") val usedBytes: Long = 0L,
    @SerialName("remaining_bytes") val remainingBytes: Long = 0L,
    @SerialName("active_jobs_count") val activeJobsCount: Int = 0,
    val categories: List<StorageCategoryDto> = emptyList()
)

@Serializable
data class StorageCleanRequestDto(
    val category: String,
    @SerialName("dry_run") val dryRun: Boolean = false
)

@Serializable
data class StorageCleanResponseDto(
    val category: String,
    @SerialName("dry_run") val dryRun: Boolean = false,
    val cleared: Boolean = false,
    @SerialName("affected_files") val affectedFiles: Int = 0,
    @SerialName("affected_projects") val affectedProjects: Int = 0,
    @SerialName("recoverable_bytes") val recoverableBytes: Long = 0L,
    @SerialName("skipped_active_count") val skippedActiveCount: Int = 0,
    val summary: StorageSummaryDto = StorageSummaryDto()
)

@Serializable
data class WipeUserResultDto(
    @SerialName("dry_run") val dryRun: Boolean = false,
    val deleted: Boolean = false,
    @SerialName("affected_projects") val affectedProjects: Int = 0,
    @SerialName("affected_files") val affectedFiles: Int = 0,
    @SerialName("recoverable_bytes") val recoverableBytes: Long = 0L,
    @SerialName("active_jobs_count") val activeJobsCount: Int = 0
)

@Serializable
data class MemoryClearResponseDto(
    @SerialName("dry_run") val dryRun: Boolean = false,
    val cleared: Boolean = false,
    @SerialName("affected_records") val affectedRecords: Int = 0
)
