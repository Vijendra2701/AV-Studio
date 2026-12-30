package com.avstudio.core.network

import com.avstudio.core.model.*
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.*

interface AvStudioApi {

    // Auth
    @POST("api/v1/auth/register")
    suspend fun register(@Body body: RegisterRequestDto): RegisterResponseDto

    @POST("api/v1/auth/verify-email")
    suspend fun verifyEmail(@Body body: VerifyEmailRequestDto): Map<String, Boolean>

    @POST("api/v1/auth/login")
    suspend fun login(@Body body: LoginRequestDto): TokenResponseDto

    @POST("api/v1/auth/refresh")
    suspend fun refresh(@Body body: RefreshRequestDto): Response<TokenResponseDto>

    @POST("api/v1/auth/logout")
    suspend fun logout(@Body body: LogoutRequestDto): Map<String, Boolean>

    @POST("api/v1/auth/password-reset/request")
    suspend fun requestPasswordReset(@Body body: PasswordResetRequestDto): kotlinx.serialization.json.JsonObject

    @POST("api/v1/auth/password-reset/confirm")
    suspend fun confirmPasswordReset(@Body body: PasswordResetConfirmDto): Map<String, Boolean>

    @GET("api/v1/auth/me")
    suspend fun getMe(): UserProfileDto

    @PATCH("api/v1/auth/profile")
    suspend fun updateProfile(@Body body: UpdateProfileRequestDto): UserProfileDto

    @POST("api/v1/auth/change-password")
    suspend fun changePassword(@Body body: ChangePasswordRequestDto): Map<String, Boolean>

    @POST("api/v1/auth/logout-all")
    suspend fun logoutAllDevices(): kotlinx.serialization.json.JsonObject

    @POST("api/v1/auth/delete-personal-data")
    suspend fun deletePersonalData(@Body body: DeletePersonalDataRequestDto): WipeUserResultDto

    @POST("api/v1/auth/account/delete")
    suspend fun deleteAccountPermanent(@Body body: DeleteAccountRequestDto): WipeUserResultDto

    @DELETE("api/v1/auth/account")
    suspend fun deleteAccount(): Map<String, Boolean>

    // Storage Management
    @GET("api/v1/storage/summary")
    suspend fun getStorageSummary(): StorageSummaryDto

    @POST("api/v1/storage/clean")
    suspend fun cleanStorage(@Body body: StorageCleanRequestDto): StorageCleanResponseDto

    // System
    @GET("api/v1/system/health")
    suspend fun pingHealth(): kotlinx.serialization.json.JsonObject

    @GET("api/v1/system/capabilities")
    suspend fun getCapabilities(): SystemCapabilitiesDto

    @GET("api/v1/system/app-update")
    suspend fun checkAppUpdate(): AppUpdateInfoDto

    // Media
    @POST("api/v1/media/upload/init")
    suspend fun initChunkedUpload(@Body body: InitUploadDto): UploadSessionDto

    @GET("api/v1/media/upload/{uploadId}")
    suspend fun getUploadStatus(@Path("uploadId") uploadId: String): UploadSessionDto

    @Multipart
    @PUT("api/v1/media/upload/{uploadId}/chunk")
    suspend fun uploadChunk(
        @Path("uploadId") uploadId: String,
        @Query("chunk_index") chunkIndex: Int,
        @Part file: MultipartBody.Part
    ): UploadSessionDto

    @POST("api/v1/media/upload/{uploadId}/complete")
    suspend fun completeChunkedUpload(@Path("uploadId") uploadId: String): SourceMediaDto

    @Multipart
    @POST("api/v1/media/upload/direct")
    suspend fun directUpload(
        @Part("media_type") mediaType: RequestBody,
        @Part("project_id") projectId: RequestBody?,
        @Part file: MultipartBody.Part
    ): SourceMediaDto

    @GET("api/v1/media/project/{projectId}")
    suspend fun listProjectMedia(@Path("projectId") projectId: String): List<SourceMediaDto>

    // Projects & AI Editing
    @POST("api/v1/projects")
    suspend fun createProject(@Body body: ProjectCreateDto): ProjectDto

    @GET("api/v1/projects")
    suspend fun listProjects(): List<ProjectDto>

    @GET("api/v1/projects/{projectId}")
    suspend fun getProject(@Path("projectId") projectId: String): ProjectDto

    @POST("api/v1/projects/manage/{action}")
    suspend fun manageProjects(@Path("action") action: String, @Body ids: List<String>): Map<String, Boolean>

    @POST("api/v1/projects/cleanup")
    suspend fun cleanupProjects(@Body body: ProjectCleanupRequestDto): ProjectCleanupResponseDto

    @DELETE("api/v1/projects/{projectId}")
    suspend fun deleteProject(@Path("projectId") projectId: String): Map<String, Boolean>

    @POST("api/v1/projects/{projectId}/edit")
    suspend fun startAutonomousEdit(
        @Path("projectId") projectId: String,
        @Body body: EditInstructionDto
    ): List<ProcessingJobDto>

    @GET("api/v1/projects/{projectId}/versions")
    suspend fun listVersions(@Path("projectId") projectId: String): List<ProjectVersionDto>

    @POST("api/v1/projects/{projectId}/versions/{versionId}/restore")
    suspend fun restoreVersion(
        @Path("projectId") projectId: String,
        @Path("versionId") versionId: String
    ): ProjectDto

    @POST("api/v1/projects/{projectId}/undo")
    suspend fun undoVersion(@Path("projectId") projectId: String): ProjectDto

    @POST("api/v1/projects/{projectId}/redo")
    suspend fun redoVersion(@Path("projectId") projectId: String): ProjectDto

    @POST("api/v1/projects/{projectId}/restore-original")
    suspend fun restoreOriginalMedia(@Path("projectId") projectId: String): ProjectDto

    @DELETE("api/v1/projects/{projectId}/versions/{versionId}")
    suspend fun deleteVersion(
        @Path("projectId") projectId: String,
        @Path("versionId") versionId: String
    ): kotlinx.serialization.json.JsonObject

    @GET("api/v1/projects/{projectId}/versions/compare")
    suspend fun compareVersions(
        @Path("projectId") projectId: String,
        @Query("version_a") versionA: String,
        @Query("version_b") versionB: String
    ): VersionCompareDto

    @POST("api/v1/projects/{projectId}/duplicate")
    suspend fun duplicateProject(@Path("projectId") projectId: String): ProjectDto

    @GET("api/v1/projects/{projectId}/youtube-assistant")
    suspend fun getYouTubeAssistant(
        @Path("projectId") projectId: String,
        @Query("version_id") versionId: String? = null
    ): YouTubeContentPackageDto

    @POST("api/v1/projects/{projectId}/feedback")
    suspend fun submitFeedback(
        @Path("projectId") projectId: String,
        @Body body: FeedbackRequestDto
    ): kotlinx.serialization.json.JsonObject

    @GET("api/v1/projects/{projectId}/conversation")
    suspend fun getConversation(@Path("projectId") projectId: String): List<ConversationMessageDto>

    @GET("api/v1/projects/{projectId}/licences")
    suspend fun listProjectLicences(@Path("projectId") projectId: String): List<MediaLicenceRecordDto>

    // Jobs
    @GET("api/v1/jobs")
    suspend fun listJobs(@Query("project_id") projectId: String? = null): List<ProcessingJobDto>

    @GET("api/v1/jobs/{jobId}")
    suspend fun getJob(@Path("jobId") jobId: String): ProcessingJobDto

    @POST("api/v1/jobs/{jobId}/cancel")
    suspend fun cancelJob(@Path("jobId") jobId: String): ProcessingJobDto

    // Brand Kits, Voice Profiles, Preferences, References
    @POST("api/v1/brand-kits")
    suspend fun createBrandKit(@Body body: BrandProfileRequestDto): BrandProfileDto

    @GET("api/v1/brand-kits")
    suspend fun listBrandKits(): List<BrandProfileDto>

    @Multipart
    @POST("api/v1/brand-kits/{brandId}/logo")
    suspend fun uploadBrandLogo(
        @Path("brandId") brandId: String,
        @Part file: MultipartBody.Part
    ): kotlinx.serialization.json.JsonObject

    @DELETE("api/v1/brand-kits/{brandId}")
    suspend fun deleteBrandKit(@Path("brandId") brandId: String): Map<String, Boolean>

    @POST("api/v1/voice-profiles")
    suspend fun createVoiceProfile(@Body body: VoiceProfileCreateDto): VoiceProfileDto

    @GET("api/v1/voice-profiles")
    suspend fun listVoiceProfiles(): List<VoiceProfileDto>

    @DELETE("api/v1/voice-profiles/{profileId}")
    suspend fun deleteVoiceProfile(@Path("profileId") profileId: String): Map<String, Boolean>

    @GET("api/v1/preferences")
    suspend fun listPreferences(): List<UserPreferenceDto>

    @PATCH("api/v1/preferences/{prefId}")
    suspend fun patchPreference(
        @Path("prefId") prefId: String,
        @Body body: PreferencePatchDto
    ): Map<String, Boolean>

    @POST("api/v1/preferences/reset")
    suspend fun resetPreferences(): Map<String, Boolean>

    @POST("api/v1/memory/clear")
    suspend fun clearAiMemory(@Query("dry_run") dryRun: Boolean = false): MemoryClearResponseDto

    @POST("api/v1/references/analyze")
    suspend fun analyzeReferenceVideo(
        @Query("media_id") mediaId: String,
        @Query("name") name: String = "Reference Style",
        @Query("project_id") projectId: String? = null
    ): ProcessingJobDto

    @GET("api/v1/references")
    suspend fun listReferenceStyles(): List<ReferenceStyleDto>

    // Generative Media & Voice Command ASR
    @POST("api/v1/generate")
    suspend fun generateAsset(@Body body: GenerateAssetRequestDto): GeneratedAssetDto

    @GET("api/v1/generate/assets")
    suspend fun listGeneratedAssets(): List<GeneratedAssetDto>

    @Multipart
    @POST("api/v1/voice-commands/transcribe")
    suspend fun transcribeVoiceCommand(@Part file: MultipartBody.Part): VoiceTranscriptionDto

    // Exports
    @POST("api/v1/exports")
    suspend fun createExport(@Body body: ExportRequestDto): ExportDto

    @GET("api/v1/exports/project/{projectId}")
    suspend fun listProjectExports(@Path("projectId") projectId: String): List<ExportDto>

    @GET("api/v1/exports/{exportId}")
    suspend fun getExport(@Path("exportId") exportId: String): ExportDto

    @Streaming
    @GET
    suspend fun downloadFile(@Url absoluteUrl: String): ResponseBody
}
