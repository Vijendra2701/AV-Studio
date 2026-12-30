package com.avstudio.app

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.avstudio.app.data.AppUpdater
import com.avstudio.app.data.ChunkedUploadManager
import com.avstudio.app.data.ProcessingPipelineState
import com.avstudio.app.data.ProcessingStateMachine
import com.avstudio.app.data.SettingsDataStore
import com.avstudio.app.data.UploadDiagnostics
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.app.data.local.CachedProjectEntity
import com.avstudio.app.data.local.PendingUploadJobEntity
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.app.domain.HybridTaskRouter
import com.avstudio.app.features.export.ExportSaver
import com.avstudio.app.features.voice_commands.VoiceCommandRecorder
import com.avstudio.app.services.JobMonitorWorker
import com.avstudio.app.services.StagedMediaSpec
import com.avstudio.app.services.UploadAndEditWorker
import com.avstudio.core.model.*
import com.avstudio.core.network.AvStudioApi
import com.avstudio.core.security.TokenStore
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.*
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import java.io.File
import java.util.UUID
import javax.inject.Inject

data class PendingUploadItem(
    val uri: Uri,
    val mediaType: String,
    val label: String
)

data class AppUiState(
    val isLoggedIn: Boolean = false,
    val onboardingSeen: Boolean = false,
    val userProfile: UserProfileDto? = null,
    val themeMode: String = "dark",
    val language: String = "auto",
    val backendBaseUrl: String = BuildConfig.DEFAULT_API_BASE_URL,
    val isBusy: Boolean = false,
    val statusBanner: String? = null,
    val errorBanner: String? = null,
    val projects: List<ProjectDto> = emptyList(),
    val activeProject: ProjectDto? = null,
    val projectMedia: List<SourceMediaDto> = emptyList(),
    val projectVersions: List<ProjectVersionDto> = emptyList(),
    val projectLicences: List<MediaLicenceRecordDto> = emptyList(),
    val conversation: List<ConversationMessageDto> = emptyList(),
    val activeJob: ProcessingJobDto? = null,
    val lastCommandText: String = "",
    val lastInputMode: String = "text",
    val lastInternetOptions: InternetMediaOptions = InternetMediaOptions(),
    val lastAudioPreference: String = "follow_command",
    val stabilizationMode: String = "auto",
    val qualityEnhancementMode: String = "auto",
    val currentPlaybackSeconds: Double? = null,
    val selectedStartSeconds: Double? = null,
    val selectedEndSeconds: Double? = null,
    val pipelineState: ProcessingPipelineState = ProcessingPipelineState.IDLE,
    val pipelineMessage: String? = null,
    val activePendingUpload: PendingUploadJobEntity? = null,
    val canRetryEditOnly: Boolean = false,
    val uploadProgress: Float? = null,
    val uploadStatusText: String? = null,
    val brandKits: List<BrandProfileDto> = emptyList(),
    val voiceProfiles: List<VoiceProfileDto> = emptyList(),
    val preferences: List<UserPreferenceDto> = emptyList(),
    val referenceStyles: List<ReferenceStyleDto> = emptyList(),
    val generatedAssets: List<GeneratedAssetDto> = emptyList(),
    val exports: List<ExportDto> = emptyList(),
    val youtubePackage: YouTubeContentPackageDto? = null,
    val versionCompare: VersionCompareDto? = null,
    val capabilities: SystemCapabilitiesDto? = null,
    val isRecordingVoice: Boolean = false,
    val recordedVoiceFile: File? = null,
    val voiceTranscriptDraft: String = "",
    val devAuthTokenHint: String? = null,
    val updateInfo: AppUpdateInfoDto? = null,
    val updateDownloadProgress: Float? = null,
    val downloadedUpdateFile: File? = null,
    val updateError: String? = null,
    val updateStatusMessage: String? = null,
    val installedCertPrefix: String? = null,
    val storageSummary: StorageSummaryDto? = null
)

@HiltViewModel
class AppViewModel @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: AvStudioApi,
    private val tokenStore: TokenStore,
    private val settingsStore: SettingsDataStore,
    private val cacheDao: ProjectCacheDao,
    private val uploadManager: ChunkedUploadManager,
    private val appUpdater: AppUpdater,
    val hybridRouter: HybridTaskRouter,
    val voiceRecorder: VoiceCommandRecorder,
    val exportSaver: ExportSaver
) : ViewModel() {

    private var pollingJob: Job? = null
    @Volatile
    private var submissionInFlight: Boolean = false

    private val _state = MutableStateFlow(
        AppUiState(
            isLoggedIn = tokenStore.isLoggedIn(),
            backendBaseUrl = tokenStore.getBackendBaseUrl(BuildConfig.DEFAULT_API_BASE_URL)
        )
    )
    val state: StateFlow<AppUiState> = _state.asStateFlow()

    val runningJobsFromDb: StateFlow<List<ActiveJobEntity>> =
        cacheDao.observeRunningJobs().stateIn(viewModelScope, SharingStarted.Lazily, emptyList())

    init {
        observeActiveProjectRoomState()
        viewModelScope.launch {
            settingsStore.themeMode.collect { mode ->
                _state.update { it.copy(themeMode = mode) }
            }
        }
        viewModelScope.launch {
            settingsStore.appLanguage.collect { lang ->
                _state.update { it.copy(language = lang) }
            }
        }
        viewModelScope.launch {
            settingsStore.onboardingSeen.collect { seen ->
                _state.update { it.copy(onboardingSeen = seen) }
            }
        }
        _state.update { it.copy(installedCertPrefix = appUpdater.getInstalledSigningSha256()?.take(16)) }
        if (tokenStore.isLoggedIn()) {
            refreshDashboard()
            resumeOngoingJobsIfAny()
        } else {
            wakeCloudBackend()
        }
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    private fun observeActiveProjectRoomState() {
        viewModelScope.launch {
            _state.map { it.activeProject?.id }
                .distinctUntilChanged()
                .flatMapLatest { pid ->
                    if (pid == null) flowOf(null to emptyList())
                    else combine(
                        cacheDao.observePendingUploadForProject(pid),
                        cacheDao.observeRunningJobs()
                    ) { pending, jobs -> pending to jobs.filter { it.projectId == pid } }
                }
                .collect { (pending, pidJobs) ->
                    val current = _state.value
                    val pid = current.activeProject?.id ?: return@collect
                    if (pending == null && pidJobs.isEmpty()) return@collect

                    val uploadRow = pidJobs.firstOrNull { it.jobType == "upload" }
                    val pendingState = ProcessingStateMachine.parse(pending?.state)
                    val safeNextState = if (pending != null) {
                        if (pendingState.isTerminal || current.pipelineState == ProcessingPipelineState.IDLE ||
                            ProcessingStateMachine.canTransition(current.pipelineState, pendingState)
                        ) pendingState else current.pipelineState
                    } else current.pipelineState

                    val upPct = (uploadRow?.progressPercent?.toFloat()?.div(100f))?.coerceIn(0f, 1f)
                        ?: when (safeNextState) {
                            ProcessingPipelineState.UPLOADED -> 1f
                            ProcessingPipelineState.CONFIRMING_UPLOAD -> 1f
                            else -> current.uploadProgress
                        }
                    val upText = uploadRow?.message ?: if (safeNextState.isUploadStage) {
                        ProcessingStateMachine.formatStageText(safeNextState, uploadPercent = ((upPct ?: 0f) * 100).toInt())
                    } else current.uploadStatusText

                    val retryEditOnly = (pending?.canRetryEditOnly == true) || current.projectMedia.isNotEmpty()
                    val stageMsg = pending?.errorMessage?.takeIf { safeNextState == ProcessingPipelineState.FAILED }
                        ?: uploadRow?.message
                        ?: current.pipelineMessage

                    _state.update { st ->
                        st.copy(
                            activePendingUpload = pending,
                            pipelineState = safeNextState,
                            pipelineMessage = stageMsg,
                            canRetryEditOnly = retryEditOnly,
                            uploadProgress = if (safeNextState.isUploadStage) upPct else null,
                            uploadStatusText = if (safeNextState.isUploadStage) upText else null,
                            errorBanner = if (safeNextState == ProcessingPipelineState.FAILED && !pending?.errorMessage.isNullOrBlank()) {
                                pending?.errorMessage
                            } else st.errorBanner
                        )
                    }

                    val editJobId = pending?.editingJobId
                    if (!editJobId.isNullOrBlank() && current.activeJob?.id != editJobId && safeNextState.isEditingStage) {
                        pollJobUntilDone(editJobId, pid)
                    }
                }
        }
    }

    fun onAppResumed() {
        if (!tokenStore.isLoggedIn()) return
        wakeCloudBackend()
        resumeOngoingJobsIfAny()
        _state.value.activeProject?.id?.let { openProject(it) }
    }

    private fun formatServerError(err: Throwable): String = when (err) {
        is retrofit2.HttpException -> when (err.code()) {
            401 -> "Authentication failed (HTTP 401). Please check your email and password."
            403 -> "Access denied (HTTP 403)."
            404 -> "Endpoint not found (HTTP 404). Verify the server URL."
            429 -> "Too many requests (HTTP 429). Please wait a moment and try again."
            502, 503, 504 -> "Cloud server is waking up (HTTP ${err.code()}). Please retry in a few seconds."
            else -> "Server error (HTTP ${err.code()}): ${err.message()}"
        }
        is java.net.UnknownHostException -> "Cannot resolve server address. Check internet connection or server URL."
        is java.net.SocketTimeoutException -> "Cloud server took too long to respond (cold start). Please tap retry."
        is java.io.IOException -> "Network connection error: ${err.message ?: "unable to reach server"}."
        else -> err.message ?: "Unexpected server error."
    }

    fun wakeCloudBackend(showErrors: Boolean = false) {
        viewModelScope.launch {
            runCatching { api.pingHealth() }
                .onSuccess { fetchCapabilities(showErrors = showErrors) }
                .onFailure { err ->
                    if (showErrors) {
                        _state.update { it.copy(errorBanner = "Server unreachable: ${formatServerError(err)}") }
                    }
                }
        }
    }

    fun clearMessages() {
        _state.update { it.copy(statusBanner = null, errorBanner = null) }
    }

    fun markOnboardingComplete() {
        viewModelScope.launch { settingsStore.setOnboardingSeen(true) }
    }

    fun setThemeMode(mode: String) {
        viewModelScope.launch { settingsStore.setThemeMode(mode) }
    }

    fun setLanguage(lang: String) {
        viewModelScope.launch { settingsStore.setLanguage(lang) }
    }

    fun updateBackendUrl(url: String) {
        val normalized = TokenStore.normalizeBaseUrl(url, BuildConfig.DEFAULT_API_BASE_URL)
        tokenStore.setBackendBaseUrl(normalized)
        _state.update {
            it.copy(
                backendBaseUrl = normalized,
                errorBanner = null,
                statusBanner = "Testing server connection..."
            )
        }
        viewModelScope.launch {
            runCatching {
                api.pingHealth()
                api.getCapabilities()
            }.onSuccess { caps ->
                _state.update {
                    it.copy(
                        capabilities = caps,
                        errorBanner = null,
                        statusBanner = "Connected to server (${caps.os}, FFmpeg: ${caps.ffmpegAvailable})."
                    )
                }
            }.onFailure { err ->
                _state.update {
                    it.copy(
                        statusBanner = null,
                        errorBanner = "Server connection failed: ${formatServerError(err)}"
                    )
                }
            }
        }
    }

    fun fetchCapabilities(showErrors: Boolean = true) {
        viewModelScope.launch {
            runCatching { api.getCapabilities() }
                .onSuccess { caps -> _state.update { it.copy(capabilities = caps) } }
                .onFailure { err ->
                    if (showErrors) {
                        _state.update { it.copy(errorBanner = "Server unreachable: ${formatServerError(err)}") }
                    }
                }
        }
    }

    fun register(email: String, password: String, displayName: String, onSuccess: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                api.register(RegisterRequestDto(email.trim(), password, displayName.trim(), _state.value.language))
            }.onSuccess { res ->
                _state.update {
                    it.copy(
                        isBusy = false,
                        statusBanner = res.message,
                        devAuthTokenHint = res.verificationTokenDevOnly
                    )
                }
                if (res.isVerified) {
                    login(email, password, onSuccess)
                } else {
                    onSuccess()
                }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Registration failed: ${err.message}") }
            }
        }
    }

    fun verifyEmail(token: String, onSuccess: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.verifyEmail(VerifyEmailRequestDto(token.trim())) }
                .onSuccess {
                    _state.update { it.copy(isBusy = false, statusBanner = "Email verified. You can now log in.") }
                    onSuccess()
                }
                .onFailure { err -> _state.update { it.copy(isBusy = false, errorBanner = err.message) } }
        }
    }

    fun login(email: String, password: String, onSuccess: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                api.login(LoginRequestDto(email.trim(), password, android.os.Build.MODEL))
            }.onSuccess { tok ->
                tokenStore.saveSession(tok.accessToken, tok.refreshToken, tok.userId, tok.email, tok.displayName)
                _state.update { it.copy(isBusy = false, isLoggedIn = true, statusBanner = "Welcome back, ${tok.displayName}") }
                refreshDashboard()
                onSuccess()
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Sign in failed: ${formatServerError(err)}") }
            }
        }
    }

    fun requestPasswordReset(email: String) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.requestPasswordReset(PasswordResetRequestDto(email.trim())) }
                .onSuccess { obj ->
                    val token = obj["reset_token_dev_only"]?.toString()?.trim('"')
                    _state.update {
                        it.copy(
                            isBusy = false,
                            devAuthTokenHint = token,
                            statusBanner = "Password reset instructions sent."
                        )
                    }
                }
                .onFailure { err -> _state.update { it.copy(isBusy = false, errorBanner = err.message) } }
        }
    }

    fun confirmPasswordReset(token: String, newPass: String, onDone: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.confirmPasswordReset(PasswordResetConfirmDto(token.trim(), newPass)) }
                .onSuccess {
                    _state.update { it.copy(isBusy = false, statusBanner = "Password updated successfully.") }
                    onDone()
                }
                .onFailure { err -> _state.update { it.copy(isBusy = false, errorBanner = err.message) } }
        }
    }

    fun logout(onDone: () -> Unit) {
        viewModelScope.launch {
            runCatching { api.logout(LogoutRequestDto(tokenStore.getRefreshToken())) }
            tokenStore.clearSession()
            cacheDao.clearProjects()
            cacheDao.clearJobs()
            cacheDao.clearPendingUploads()
            _state.update { AppUiState(onboardingSeen = it.onboardingSeen, themeMode = it.themeMode, backendBaseUrl = it.backendBaseUrl) }
            onDone()
        }
    }

    fun logoutAllDevices(onDone: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.logoutAllDevices() }
            tokenStore.clearSession()
            cacheDao.clearProjects()
            cacheDao.clearJobs()
            cacheDao.clearPendingUploads()
            _state.update { AppUiState(onboardingSeen = it.onboardingSeen, themeMode = it.themeMode, backendBaseUrl = it.backendBaseUrl, statusBanner = "Logged out from all devices.") }
            onDone()
        }
    }

    fun updateUserProfile(displayName: String, preferredLanguage: String) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                api.updateProfile(UpdateProfileRequestDto(displayName.trim(), preferredLanguage))
            }.onSuccess { updated ->
                settingsStore.setLanguage(updated.preferredLanguage)
                tokenStore.saveSession(
                    tokenStore.getAccessToken().orEmpty(),
                    tokenStore.getRefreshToken().orEmpty(),
                    updated.userId,
                    updated.email,
                    updated.displayName
                )
                _state.update {
                    it.copy(
                        isBusy = false,
                        userProfile = updated,
                        language = updated.preferredLanguage,
                        statusBanner = "Profile updated."
                    )
                }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Profile update failed: ${err.message}") }
            }
        }
    }

    fun changePassword(currentPassword: String, newPassword: String, onDone: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                api.changePassword(ChangePasswordRequestDto(currentPassword, newPassword))
            }.onSuccess {
                _state.update { it.copy(isBusy = false, statusBanner = "Password updated. Other device sessions signed out.") }
                onDone()
            }.onFailure { err ->
                val msg = if (err is retrofit2.HttpException && err.code() == 401) {
                    "Current password is incorrect."
                } else {
                    "Password update failed: ${err.message}"
                }
                _state.update { it.copy(isBusy = false, errorBanner = msg) }
            }
        }
    }

    fun previewClearAiMemory(onResult: (MemoryClearResponseDto) -> Unit) {
        viewModelScope.launch {
            runCatching { api.clearAiMemory(dryRun = true) }
                .onSuccess(onResult)
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun executeClearAiMemory() {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.clearAiMemory(dryRun = false) }
                .onSuccess { res ->
                    refreshDashboard()
                    _state.update { it.copy(isBusy = false, statusBanner = "Cleared ${res.affectedRecords} AI memory items & reference styles.") }
                }
                .onFailure { err -> _state.update { it.copy(isBusy = false, errorBanner = err.message) } }
        }
    }

    fun previewDeletePersonalData(onResult: (WipeUserResultDto) -> Unit) {
        viewModelScope.launch {
            runCatching { api.deletePersonalData(DeletePersonalDataRequestDto(dryRun = true)) }
                .onSuccess(onResult)
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun executeDeletePersonalData() {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.deletePersonalData(DeletePersonalDataRequestDto(dryRun = false)) }
                .onSuccess { res ->
                    cacheDao.clearProjects()
                    cacheDao.clearJobs()
                    cacheDao.clearUploadCheckpoints()
                    cacheDao.clearPendingUploads()
                    clearLocalAppTempFiles()
                    _state.update {
                        it.copy(
                            isBusy = false,
                            projects = emptyList(),
                            activeProject = null,
                            projectMedia = emptyList(),
                            projectVersions = emptyList(),
                            projectLicences = emptyList(),
                            conversation = emptyList(),
                            activeJob = null,
                            activePendingUpload = null,
                            brandKits = emptyList(),
                            voiceProfiles = emptyList(),
                            preferences = emptyList(),
                            referenceStyles = emptyList(),
                            generatedAssets = emptyList(),
                            exports = emptyList(),
                            youtubePackage = null,
                            versionCompare = null,
                            statusBanner = "Deleted all personal data (${res.affectedProjects} projects, ${res.affectedFiles} files). Account stays active."
                        )
                    }
                    refreshDashboard()
                }
                .onFailure { err ->
                    val msg = if (err is retrofit2.HttpException && err.code() == 409)
                        "Wait for active jobs or uploads to finish before deleting personal data." else err.message
                    _state.update { it.copy(isBusy = false, errorBanner = msg) }
                }
        }
    }

    fun previewDeleteAccount(onResult: (WipeUserResultDto) -> Unit) {
        viewModelScope.launch {
            runCatching { api.deleteAccountPermanent(DeleteAccountRequestDto(password = "", dryRun = true)) }
                .onSuccess(onResult)
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun deleteAccountWithPassword(password: String, onDone: () -> Unit) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                api.deleteAccountPermanent(DeleteAccountRequestDto(password = password, dryRun = false))
            }.onSuccess {
                tokenStore.clearSession()
                cacheDao.clearProjects()
                cacheDao.clearJobs()
                cacheDao.clearUploadCheckpoints()
                cacheDao.clearPendingUploads()
                clearLocalAppTempFiles()
                _state.update { AppUiState(onboardingSeen = it.onboardingSeen, themeMode = it.themeMode, backendBaseUrl = it.backendBaseUrl, statusBanner = "Account and all associated data permanently deleted.") }
                onDone()
            }.onFailure { err ->
                val msg = when {
                    err is retrofit2.HttpException && err.code() == 401 -> "Incorrect password. Re-authentication required."
                    err is retrofit2.HttpException && err.code() == 409 -> "Wait for active jobs to finish before deleting account."
                    else -> "Account deletion failed: ${err.message}"
                }
                _state.update { it.copy(isBusy = false, errorBanner = msg) }
            }
        }
    }

    fun deleteAccount(onDone: () -> Unit) {
        viewModelScope.launch {
            runCatching { api.deleteAccount() }
            tokenStore.clearSession()
            cacheDao.clearProjects()
            cacheDao.clearJobs()
            cacheDao.clearPendingUploads()
            _state.update { AppUiState(onboardingSeen = it.onboardingSeen, themeMode = it.themeMode, backendBaseUrl = it.backendBaseUrl) }
            onDone()
        }
    }

    fun refreshDashboard() {
        viewModelScope.launch {
            // Wake sleeping cloud container cleanly before issuing dashboard calls
            val woke = runCatching { api.pingHealth() }.isSuccess
            if (!woke) {
                _state.update { it.copy(errorBanner = "Cloud server is waking up or unreachable. Retrying shortly...") }
                return@launch
            }
            runCatching { api.getMe() }.onSuccess { me -> _state.update { it.copy(userProfile = me) } }
            runCatching { api.getStorageSummary() }.onSuccess { sum -> _state.update { it.copy(storageSummary = sum) } }
            runCatching { api.listProjects() }.onSuccess { list ->
                _state.update { it.copy(projects = list) }
                cacheDao.upsertProjects(list.map {
                    CachedProjectEntity(it.id, it.title, it.status, it.targetPlatform, it.aspectRatio, it.activeVersionId, it.updatedAt)
                })
            }
            runCatching { api.listBrandKits() }.onSuccess { kits -> _state.update { it.copy(brandKits = kits) } }
            runCatching { api.listVoiceProfiles() }.onSuccess { vps -> _state.update { it.copy(voiceProfiles = vps) } }
            runCatching { api.listPreferences() }.onSuccess { prefs -> _state.update { it.copy(preferences = prefs) } }
            runCatching { api.listReferenceStyles() }.onSuccess { refs -> _state.update { it.copy(referenceStyles = refs) } }
            runCatching { api.listGeneratedAssets() }.onSuccess { assets -> _state.update { it.copy(generatedAssets = assets) } }
            fetchCapabilities(showErrors = false)
        }
    }

    fun previewProjectsCleanup(scope: String, action: String, projectIds: List<String>, onResult: (ProjectCleanupResponseDto) -> Unit) {
        viewModelScope.launch {
            runCatching {
                api.cleanupProjects(ProjectCleanupRequestDto(scope = scope, action = action, projectIds = projectIds, dryRun = true))
            }.onSuccess(onResult)
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message ?: "Preview failed") } }
        }
    }

    fun executeProjectsCleanup(scope: String, action: String, projectIds: List<String>) {
        if (_state.value.isBusy) return
        _state.update { it.copy(isBusy = true, errorBanner = null, statusBanner = null) }
        viewModelScope.launch {
            try {
                val res = api.cleanupProjects(
                    ProjectCleanupRequestDto(scope = scope, action = action, projectIds = projectIds, dryRun = false)
                )
                val removedIds = res.projectIds.toSet()
                val isDelete = action == "delete_projects"
                if (isDelete) {
                    removedIds.forEach { id ->
                        cacheDao.deleteProject(id)
                        cacheDao.deleteProjectJobs(id)
                        cacheDao.deleteUploadCheckpoints(id)
                        cacheDao.deletePendingUploadsForProject(id)
                    }
                }
                _state.update { old ->
                    val activeAffected = old.activeProject?.id in removedIds
                    val resetActive = activeAffected && isDelete
                    old.copy(
                        isBusy = false,
                        projects = if (isDelete) old.projects.filterNot { it.id in removedIds } else old.projects,
                        activeProject = if (resetActive) null else old.activeProject,
                        activeJob = if (resetActive) null else old.activeJob,
                        projectVersions = if (resetActive) emptyList() else old.projectVersions,
                        projectLicences = if (resetActive) emptyList() else old.projectLicences,
                        projectMedia = if (resetActive) emptyList() else old.projectMedia,
                        exports = if (resetActive) emptyList() else old.exports,
                        youtubePackage = if (resetActive) null else old.youtubePackage,
                        versionCompare = if (resetActive) null else old.versionCompare,
                        conversation = if (activeAffected) emptyList() else old.conversation,
                        voiceTranscriptDraft = if (activeAffected) "" else old.voiceTranscriptDraft,
                        statusBanner = buildString {
                            append(if (isDelete) "Deleted ${res.affectedProjects} project(s)" else "Cleared chat for ${res.affectedProjects} project(s)")
                            if (res.skippedActiveCount > 0) append(" (${res.skippedActiveCount} active skipped safely)")
                        }
                    )
                }
                refreshDashboard()
            } catch (e: Exception) {
                val msg = if (e is retrofit2.HttpException && e.code() == 409)
                    "Wait for active uploads, edits and exports to finish." else (e.message ?: "Cleanup failed.")
                _state.update { it.copy(isBusy = false, errorBanner = msg) }
                refreshDashboard()
            }
        }
    }

    fun previewStorageClean(category: String, onResult: (StorageCleanResponseDto) -> Unit) {
        viewModelScope.launch {
            runCatching { api.cleanStorage(StorageCleanRequestDto(category = category, dryRun = true)) }
                .onSuccess { res ->
                    val localBytes = computeLocalTempBytes(category)
                    onResult(
                        res.copy(
                            recoverableBytes = res.recoverableBytes + localBytes,
                            affectedFiles = res.affectedFiles + (if (localBytes > 0L) 1 else 0)
                        )
                    )
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = "Storage check failed: ${err.message}") } }
        }
    }

    fun executeStorageClean(category: String) {
        if (_state.value.isBusy) return
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null, statusBanner = null) }
            runCatching {
                api.cleanStorage(StorageCleanRequestDto(category = category, dryRun = false))
            }.onSuccess { res ->
                when (category) {
                    "cache" -> context.cacheDir.listFiles()?.forEach { it.deleteRecursively() }
                    "temporary_files" -> clearLocalAppTempFiles()
                    "all_storage" -> {
                        clearLocalAppTempFiles()
                        context.cacheDir.listFiles()?.forEach { it.deleteRecursively() }
                    }
                }
                _state.update { old ->
                    old.copy(
                        isBusy = false,
                        storageSummary = res.summary,
                        userProfile = old.userProfile?.copy(storageUsedBytes = res.summary.usedBytes),
                        statusBanner = buildString {
                            append("Cleaned ${res.affectedFiles} item(s)")
                            if (res.skippedActiveCount > 0) append(" • ${res.skippedActiveCount} in-use item(s) protected")
                        }
                    )
                }
                refreshDashboard()
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Storage clean failed: ${err.message}") }
            }
        }
    }

    private fun computeLocalTempBytes(category: String): Long {
        fun dirBytes(f: File): Long {
            if (!f.exists()) return 0L
            return f.walkTopDown().filter { it.isFile }.sumOf { it.length() }
        }
        return when (category) {
            "cache" -> dirBytes(context.cacheDir)
            "temporary_files" -> dirBytes(File(context.filesDir, "staged_uploads")) + dirBytes(context.cacheDir)
            "all_storage" -> dirBytes(File(context.filesDir, "staged_uploads")) + dirBytes(context.cacheDir)
            else -> 0L
        }
    }

    private fun clearLocalAppTempFiles() {
        context.cacheDir.listFiles()?.forEach { it.deleteRecursively() }
        File(context.filesDir, "staged_uploads").takeIf { it.exists() }?.deleteRecursively()
    }

    fun manageProjects(ids: List<String>, historyOnly: Boolean) {
        if (ids.isEmpty() || _state.value.isBusy) return
        _state.update { it.copy(isBusy = true, errorBanner = null, statusBanner = null) }
        viewModelScope.launch {
            try {
                val action = if (historyOnly) "clear-chats" else "delete-projects"
                check(api.manageProjects(action, ids)["deleted"] == true)
                if (!historyOnly) ids.forEach { id ->
                    cacheDao.deleteProject(id)
                    cacheDao.deleteProjectJobs(id)
                    cacheDao.deleteUploadCheckpoints(id)
                }
                _state.update { old ->
                    val current = old.activeProject?.id in ids
                    val reset = current && !historyOnly
                    old.copy(
                        isBusy = false,
                        projects = if (historyOnly) old.projects else old.projects.filterNot { it.id in ids },
                        activeProject = if (reset) null else old.activeProject,
                        activeJob = if (reset) null else old.activeJob,
                        projectVersions = if (reset) emptyList() else old.projectVersions,
                        projectLicences = if (reset) emptyList() else old.projectLicences,
                        projectMedia = if (reset) emptyList() else old.projectMedia,
                        exports = if (reset) emptyList() else old.exports,
                        youtubePackage = if (reset) null else old.youtubePackage,
                        versionCompare = if (reset) null else old.versionCompare,
                        conversation = if (current) emptyList() else old.conversation,
                        voiceTranscriptDraft = if (current) "" else old.voiceTranscriptDraft,
                        statusBanner = if (historyOnly) "Chat history cleared" else "Deleted projects: ${ids.size}"
                    )
                }
            } catch (e: Exception) {
                val msg = if (e is retrofit2.HttpException && e.code() == 409)
                    "Wait for uploads, edits and exports to finish." else "Could not confirm deletion. Refresh your projects and retry."
                _state.update { it.copy(isBusy = false, errorBanner = msg) }
                refreshDashboard()
            }
        }
    }

    fun openProject(projectId: String) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true) }
            runCatching {
                val p = api.getProject(projectId)
                val media = api.listProjectMedia(projectId)
                val vers = api.listVersions(projectId)
                val licences = runCatching { api.listProjectLicences(projectId) }.getOrDefault(emptyList())
                val conv = api.getConversation(projectId)
                val exps = api.listProjectExports(projectId)
                val ytPkg = if (p.activeVersionId != null || vers.isNotEmpty()) {
                    runCatching { api.getYouTubeAssistant(projectId, p.activeVersionId) }.getOrNull()
                } else null
                val jobs = api.listJobs(projectId)
                val pending = cacheDao.getLatestPendingUploadForProject(projectId)
                val active = jobs.firstOrNull { it.status == "queued" || it.status == "running" }
                val latestJob = active ?: jobs.firstOrNull()
                val resolvedState = when {
                    active != null -> ProcessingStateMachine.mapServerStageToState(active.status, active.currentStage)
                    pending != null && ProcessingStateMachine.parse(pending.state).isUploadStage ->
                        ProcessingStateMachine.parse(pending.state)
                    latestJob != null -> ProcessingStateMachine.mapServerStageToState(latestJob.status, latestJob.currentStage)
                    pending != null -> ProcessingStateMachine.parse(pending.state)
                    else -> ProcessingPipelineState.IDLE
                }
                val retryEditOnly = (pending?.canRetryEditOnly == true) || media.isNotEmpty()
                _state.update {
                    it.copy(
                        isBusy = false,
                        activeProject = p,
                        projectMedia = media,
                        projectVersions = vers,
                        projectLicences = licences,
                        conversation = conv,
                        exports = exps,
                        youtubePackage = ytPkg,
                        versionCompare = null,
                        activeJob = active ?: latestJob?.takeIf { j -> j.status == "failed" },
                        activePendingUpload = pending,
                        pipelineState = resolvedState,
                        canRetryEditOnly = retryEditOnly,
                        currentPlaybackSeconds = null,
                        selectedStartSeconds = null,
                        selectedEndSeconds = null,
                        uploadProgress = if (resolvedState.isUploadStage) 0f else null,
                        uploadStatusText = if (resolvedState.isUploadStage) ProcessingStateMachine.formatStageText(resolvedState) else null
                    )
                }
                if (active != null) pollJobUntilDone(active.id, projectId)
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = err.message) }
            }
        }
    }

    fun setEnhancementModes(stabilizationMode: String? = null, qualityEnhancementMode: String? = null) {
        _state.update {
            it.copy(
                stabilizationMode = stabilizationMode ?: it.stabilizationMode,
                qualityEnhancementMode = qualityEnhancementMode ?: it.qualityEnhancementMode
            )
        }
    }

    fun captureCurrentPlaybackTimestamp(seconds: Double) {
        _state.update { it.copy(currentPlaybackSeconds = seconds.coerceAtLeast(0.0)) }
    }

    fun setSelectedStartTimestamp(seconds: Double) {
        val safeStart = seconds.coerceAtLeast(0.0)
        _state.update {
            it.copy(
                currentPlaybackSeconds = safeStart,
                selectedStartSeconds = safeStart,
                selectedEndSeconds = it.selectedEndSeconds?.takeIf { e -> e > safeStart + 0.1 }
            )
        }
    }

    fun setSelectedEndTimestamp(seconds: Double) {
        _state.update { st ->
            val safeEnd = seconds.coerceAtLeast((st.selectedStartSeconds ?: 0.0) + 0.2)
            st.copy(selectedEndSeconds = safeEnd)
        }
    }

    fun clearSelectedTimestamps() {
        _state.update {
            it.copy(
                currentPlaybackSeconds = null,
                selectedStartSeconds = null,
                selectedEndSeconds = null
            )
        }
    }

    fun createAndStartAutonomousProject(
        title: String,
        platform: String,
        aspectRatio: String,
        brandProfileId: String?,
        items: List<PendingUploadItem>,
        instruction: String,
        inputMode: String = "text",
        multiClipCount: Int? = null,
        internetOptions: InternetMediaOptions = InternetMediaOptions(),
        audioPreference: String = "follow_command",
        editingStyle: String? = null,
        generateYoutubePackage: Boolean = false,
        stabilizationMode: String = _state.value.stabilizationMode,
        qualityEnhancementMode: String = _state.value.qualityEnhancementMode,
        onStarted: (String) -> Unit
    ) {
        if (submissionInFlight || _state.value.isBusy) return
        submissionInFlight = true
        _state.update {
            it.copy(
                isBusy = true,
                errorBanner = null,
                pipelineState = ProcessingPipelineState.PREPARING,
                pipelineMessage = "Preparing video for upload...",
                canRetryEditOnly = false,
                uploadProgress = 0f,
                uploadStatusText = "Preparing video for upload...",
                lastCommandText = instruction,
                lastInputMode = inputMode,
                lastInternetOptions = internetOptions,
                lastAudioPreference = audioPreference,
                stabilizationMode = stabilizationMode,
                qualityEnhancementMode = qualityEnhancementMode
            )
        }
        viewModelScope.launch {
            try {
                val project = api.createProject(
                    ProjectCreateDto(
                        title = title.ifBlank { "AI Edit ${System.currentTimeMillis() / 1000}" },
                        targetPlatform = platform,
                        aspectRatio = aspectRatio,
                        brandProfileId = brandProfileId
                    )
                )
                val workId = UUID.randomUUID().toString()
                val stagedDir = File(context.filesDir, "staged_uploads/$workId").apply { mkdirs() }
                val stagedSpecs = withContext(Dispatchers.IO) {
                    items.mapIndexed { idx, item ->
                        var displayName = item.label.ifBlank { "media_${idx}_${System.currentTimeMillis()}" }
                        val resolvedMime = context.contentResolver.getType(item.uri) ?: when (item.mediaType) {
                            "image" -> "image/jpeg"
                            "audio" -> "audio/mp4"
                            else -> "video/mp4"
                        }
                        if ("content".equals(item.uri.scheme, ignoreCase = true)) {
                            context.contentResolver.query(
                                item.uri,
                                arrayOf(OpenableColumns.DISPLAY_NAME),
                                null,
                                null,
                                null
                            )?.use { cur ->
                                val nameIdx = cur.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                                if (cur.moveToFirst() && nameIdx >= 0) {
                                    cur.getString(nameIdx)?.takeIf { n -> n.isNotBlank() }?.let { n -> displayName = n }
                                }
                            }
                        }
                        val safeName = ChunkedUploadManager.ensureFilenameExtension(displayName, resolvedMime, item.mediaType)
                        val stagedFile = File(stagedDir, "${idx}_$safeName")
                        val copied = runCatching {
                            context.contentResolver.openInputStream(item.uri)?.use { inp ->
                                stagedFile.outputStream().use { out -> inp.copyTo(out, 256 * 1024) }
                            }
                            stagedFile.exists() && stagedFile.length() > 0
                        }.getOrDefault(false)
                        if (copied) {
                            StagedMediaSpec(
                                uriString = Uri.fromFile(stagedFile).toString(),
                                mediaType = item.mediaType,
                                label = item.label,
                                isTempCopy = true,
                                originalFilename = safeName,
                                mimeType = resolvedMime
                            )
                        } else {
                            runCatching {
                                context.contentResolver.takePersistableUriPermission(
                                    item.uri, android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION
                                )
                            }
                            StagedMediaSpec(
                                uriString = item.uri.toString(),
                                mediaType = item.mediaType,
                                label = item.label,
                                isTempCopy = false,
                                originalFilename = safeName,
                                mimeType = resolvedMime
                            )
                        }
                    }
                }
                val pendingEntity = PendingUploadJobEntity(
                    workId = workId,
                    projectId = project.id,
                    title = project.title,
                    platform = platform,
                    aspectRatio = aspectRatio,
                    brandProfileId = brandProfileId,
                    stagedMediaJson = UploadAndEditWorker.encodeSpecs(stagedSpecs),
                    instruction = instruction,
                    inputMode = inputMode,
                    multiClipCount = multiClipCount,
                    internetOptionsJson = UploadAndEditWorker.encodeInet(internetOptions),
                    audioPreference = audioPreference,
                    editingStyle = editingStyle,
                    generateYoutubePackage = generateYoutubePackage,
                    status = "uploading",
                    createdAtEpochMs = System.currentTimeMillis(),
                    state = ProcessingPipelineState.UPLOADING.name,
                    confirmedMediaIdsJson = "{}",
                    editingJobId = null,
                    retryCount = 0,
                    errorMessage = null,
                    canRetryEditOnly = false,
                    updatedAtEpochMs = System.currentTimeMillis(),
                    stabilizationMode = stabilizationMode,
                    qualityEnhancementMode = qualityEnhancementMode
                )
                cacheDao.upsertPendingUploadJob(pendingEntity)
                cacheDao.upsertJob(
                    ActiveJobEntity(
                        jobId = "upload_$workId",
                        projectId = project.id,
                        jobType = "upload",
                        status = "running",
                        stage = "uploading",
                        progressPercent = 0.0,
                        message = "Uploading video — 0%",
                        updatedAtEpochMs = System.currentTimeMillis()
                    )
                )
                UploadDiagnostics.log(
                    event = "submission_enqueued",
                    projectId = project.id,
                    workerId = workId,
                    stateChange = "PREPARING->UPLOADING"
                )
                UploadAndEditWorker.enqueue(context, workId)
                _state.update {
                    it.copy(
                        isBusy = false,
                        activeProject = project,
                        projectMedia = emptyList(),
                        projectVersions = emptyList(),
                        activeJob = null,
                        activePendingUpload = pendingEntity,
                        pipelineState = ProcessingPipelineState.UPLOADING,
                        uploadProgress = 0f,
                        uploadStatusText = "Uploading video — 0%",
                        canRetryEditOnly = false,
                        voiceTranscriptDraft = ""
                    )
                }
                onStarted(project.id)
                openProject(project.id)
            } catch (err: Throwable) {
                _state.update {
                    it.copy(
                        isBusy = false,
                        pipelineState = ProcessingPipelineState.FAILED,
                        uploadProgress = null,
                        uploadStatusText = null,
                        errorBanner = "Project failed: ${err.message}"
                    )
                }
            } finally {
                submissionInFlight = false
            }
        }
    }

    fun sendConversationalInstruction(
        instruction: String,
        inputMode: String = "text",
        song: Uri? = null,
        internetOptions: InternetMediaOptions = InternetMediaOptions(),
        audioPreference: String = "follow_command",
        stabilizationMode: String = _state.value.stabilizationMode,
        qualityEnhancementMode: String = _state.value.qualityEnhancementMode
    ) {
        val st = _state.value
        val projectId = st.activeProject?.id ?: return
        if (submissionInFlight || st.isBusy || st.pipelineState.isUploadStage || st.pipelineState.isEditingStage) return
        submissionInFlight = true
        val reqId = UUID.randomUUID().toString()
        _state.update {
            it.copy(
                isBusy = true,
                errorBanner = null,
                pipelineState = if (song != null) ProcessingPipelineState.UPLOADING else ProcessingPipelineState.QUEUED,
                pipelineMessage = if (song != null) "Uploading audio track..." else "Queued for AI editing...",
                lastCommandText = instruction,
                lastInputMode = inputMode,
                lastInternetOptions = internetOptions,
                lastAudioPreference = audioPreference,
                stabilizationMode = stabilizationMode,
                qualityEnhancementMode = qualityEnhancementMode
            )
        }
        viewModelScope.launch {
            try {
                if (song != null) {
                    val track = uploadManager.uploadMediaResumable(projectId, song, "audio") { _ -> }
                    _state.update { it.copy(projectMedia = it.projectMedia + track, canRetryEditOnly = true) }
                }
                val jobs = api.startAutonomousEdit(
                    projectId,
                    EditInstructionDto(
                        instruction = instruction,
                        inputMode = inputMode,
                        internetSearchEnabled = internetOptions.autoSearchInternet,
                        strictCc0Only = internetOptions.verifiedCopyrightFreeOnly,
                        autoSelectMedia = internetOptions.autoSelectMedia,
                        preserveOriginalVoice = internetOptions.preserveOriginalVoice,
                        autoSyncMedia = internetOptions.autoSyncMedia,
                        audioPreference = audioPreference,
                        clientRequestId = reqId,
                        stabilizationMode = stabilizationMode,
                        qualityEnhancementMode = qualityEnhancementMode,
                        currentPlaybackSeconds = st.currentPlaybackSeconds,
                        selectedStartSeconds = st.selectedStartSeconds,
                        selectedEndSeconds = st.selectedEndSeconds
                    )
                )
                val job = jobs.first()
                UploadDiagnostics.log(
                    event = "followup_edit_reusing_media",
                    projectId = projectId,
                    editingJobId = job.id,
                    stateChange = "UPLOADED->QUEUED",
                    transmissionCount = if (song != null) 1 else 0
                )
                cacheDao.getLatestPendingUploadForProject(projectId)?.let { pending ->
                    cacheDao.updatePendingUploadDetails(
                        workId = pending.workId,
                        status = job.status,
                        state = ProcessingPipelineState.QUEUED.name,
                        confirmedMediaIdsJson = pending.confirmedMediaIdsJson,
                        editingJobId = job.id,
                        retryCount = 0,
                        errorMessage = null,
                        canRetryEditOnly = true
                    )
                }
                JobMonitorWorker.enqueue(context, job.id, projectId)
                _state.update {
                    it.copy(
                        isBusy = false,
                        activeJob = job,
                        pipelineState = ProcessingPipelineState.QUEUED,
                        pipelineMessage = "Queued for AI editing...",
                        canRetryEditOnly = true,
                        uploadProgress = null,
                        uploadStatusText = null,
                        voiceTranscriptDraft = ""
                    )
                }
                pollJobUntilDone(job.id, projectId)
            } catch (err: Throwable) {
                _state.update {
                    it.copy(
                        isBusy = false,
                        pipelineState = ProcessingPipelineState.FAILED,
                        errorBanner = ProcessingStateMachine.friendlyErrorMessage(err)
                    )
                }
            } finally {
                submissionInFlight = false
            }
        }
    }

    fun retryLastFailedInstruction() {
        val st = _state.value
        val pending = st.activePendingUpload
        // If upload itself failed before server confirmed media_id, resume the existing checkpoint worker (NEVER recreate project).
        if (!st.canRetryEditOnly && pending != null && pending.editingJobId.isNullOrBlank()) {
            viewModelScope.launch {
                cacheDao.updatePendingUploadDetails(
                    workId = pending.workId,
                    status = "uploading",
                    state = ProcessingPipelineState.UPLOADING.name,
                    confirmedMediaIdsJson = pending.confirmedMediaIdsJson,
                    editingJobId = null,
                    retryCount = 0,
                    errorMessage = null,
                    canRetryEditOnly = false
                )
                _state.update {
                    it.copy(
                        errorBanner = null,
                        pipelineState = ProcessingPipelineState.UPLOADING,
                        uploadProgress = 0f,
                        uploadStatusText = "Resuming upload..."
                    )
                }
                UploadAndEditWorker.enqueue(context, pending.workId, replaceExisting = true)
            }
            return
        }

        // Media already exists on the server: retry ONLY editing using existing media IDs!
        val fallbackCmd = st.lastCommandText.ifBlank {
            pending?.instruction ?: st.conversation.lastOrNull { it.role == "user" }?.messageText ?: "Retry edit"
        }
        sendConversationalInstruction(
            instruction = fallbackCmd,
            inputMode = st.lastInputMode,
            internetOptions = st.lastInternetOptions,
            audioPreference = st.lastAudioPreference,
            stabilizationMode = st.stabilizationMode,
            qualityEnhancementMode = st.qualityEnhancementMode
        )
    }

    private fun resumeOngoingJobsIfAny() {
        viewModelScope.launch {
            runCatching {
                val jobs = api.listJobs()
                val active = jobs.firstOrNull { it.status == "queued" || it.status == "running" }
                val activePid = active?.projectId
                if (active != null && activePid != null) {
                    JobMonitorWorker.enqueue(context, active.id, activePid)
                    _state.update { it.copy(activeJob = active) }
                    pollJobUntilDone(active.id, activePid)
                }
                // Ensure any pending upload that hasn't reached COMPLETED/FAILED continues with ExistingWorkPolicy.KEEP
                val pendingUploads = cacheDao.listActivePendingUploadJobs()
                pendingUploads.firstOrNull { it.editingJobId.isNullOrBlank() && it.state != ProcessingPipelineState.FAILED.name }?.let { pending ->
                    UploadAndEditWorker.enqueue(context, pending.workId, replaceExisting = false)
                }
            }
        }
    }

    private fun pollJobUntilDone(jobId: String, projectId: String) {
        pollingJob?.cancel()
        pollingJob = viewModelScope.launch {
            var backoff = 0
            while (true) {
                val job = runCatching { api.getJob(jobId) }.getOrNull()
                if (job != null) {
                    backoff = 0
                    val mapped = ProcessingStateMachine.mapServerStageToState(job.status, job.currentStage)
                    val pct = job.progressPercent?.toInt()
                    val msg = ProcessingStateMachine.formatStageText(mapped, job.currentStage, editPercent = pct)
                    _state.update { st ->
                        val nextState = if (st.activeProject?.id == projectId) {
                            ProcessingStateMachine.transition(st.pipelineState, mapped, "ui_poll")
                        } else st.pipelineState
                        st.copy(
                            activeJob = job,
                            pipelineState = if (st.activeProject?.id == projectId) nextState else st.pipelineState,
                            pipelineMessage = if (st.activeProject?.id == projectId) msg else st.pipelineMessage,
                            uploadProgress = null,
                            uploadStatusText = null
                        )
                    }
                    cacheDao.upsertJob(
                        ActiveJobEntity(job.id, projectId, job.jobType, job.status, job.currentStage, job.progressPercent, msg, System.currentTimeMillis())
                    )
                    if (job.status == "completed" || job.status == "failed" || job.status == "cancelled") {
                        refreshDashboard()
                        if (_state.value.activeProject?.id == projectId) {
                            runCatching {
                                val latestPending = cacheDao.getLatestPendingUploadForProject(projectId)
                                _state.update {
                                    it.copy(
                                        activeProject = api.getProject(projectId),
                                        projectMedia = api.listProjectMedia(projectId),
                                        projectVersions = api.listVersions(projectId),
                                        projectLicences = runCatching { api.listProjectLicences(projectId) }.getOrDefault(emptyList()),
                                        conversation = api.getConversation(projectId),
                                        exports = api.listProjectExports(projectId),
                                        youtubePackage = runCatching { api.getYouTubeAssistant(projectId) }.getOrNull(),
                                        versionCompare = null,
                                        activePendingUpload = latestPending,
                                        canRetryEditOnly = true
                                    )
                                }
                            }
                        }
                        break
                    }
                    delay(1400)
                } else {
                    backoff = (backoff + 1).coerceAtMost(6)
                    delay(2000L * backoff)
                }
            }
        }
    }

    fun cancelActiveJob() {
        val jobId = _state.value.activeJob?.id ?: return
        viewModelScope.launch {
            runCatching { api.cancelJob(jobId) }.onSuccess { j ->
                _state.update { it.copy(activeJob = j, statusBanner = "Processing cancelled.") }
            }
        }
    }

    fun approveVersion(versionId: String) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.submitFeedback(pid, FeedbackRequestDto(versionId, "approve", 5)) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Approved! Preferences learned for future edits.") }
                    openProject(pid)
                    refreshDashboard()
                }
        }
    }

    fun restoreVersion(versionId: String) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.restoreVersion(pid, versionId) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Version restored.") }
                    openProject(pid)
                }
        }
    }

    fun undoLastEdit() {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.undoVersion(pid) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Reverted to previous version.") }
                    openProject(pid)
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message ?: "Nothing earlier to undo.") } }
        }
    }

    fun redoLastEdit() {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.redoVersion(pid) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Restored next version.") }
                    openProject(pid)
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message ?: "Nothing to redo.") } }
        }
    }

    fun restoreOriginalMedia() {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.restoreOriginalMedia(pid) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Restored unedited original view.") }
                    openProject(pid)
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun deleteVersion(versionId: String) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.deleteVersion(pid, versionId) }
                .onSuccess {
                    _state.update { it.copy(statusBanner = "Version deleted.", versionCompare = null) }
                    openProject(pid)
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun compareVersions(versionAId: String, versionBId: String) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.compareVersions(pid, versionAId, versionBId) }
                .onSuccess { cmp -> _state.update { it.copy(versionCompare = cmp) } }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun duplicateActiveProject(onDuplicated: () -> Unit = {}) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching { api.duplicateProject(pid) }
                .onSuccess { copyProj ->
                    refreshDashboard()
                    _state.update { it.copy(isBusy = false, statusBanner = "Duplicated as '${copyProj.title}'") }
                    openProject(copyProj.id)
                    onDuplicated()
                }
                .onFailure { err -> _state.update { it.copy(isBusy = false, errorBanner = err.message) } }
        }
    }

    fun fetchYouTubeAssistant(versionId: String? = null) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            runCatching { api.getYouTubeAssistant(pid, versionId) }
                .onSuccess { pkg -> _state.update { it.copy(youtubePackage = pkg) } }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun startVoiceRecording() {
        val ok = voiceRecorder.startRecording()
        if (ok) {
            _state.update { it.copy(isRecordingVoice = true, recordedVoiceFile = null, errorBanner = null) }
        } else {
            _state.update { it.copy(errorBanner = "Microphone permission or audio device unavailable.") }
        }
    }

    fun stopVoiceRecordingAndTranscribe() {
        viewModelScope.launch {
            val wav = voiceRecorder.stopRecording()
            _state.update { it.copy(isRecordingVoice = false, recordedVoiceFile = wav) }
            if (wav != null) {
                val part = MultipartBody.Part.createFormData("file", wav.name, wav.asRequestBody("audio/wav".toMediaTypeOrNull()))
                runCatching { api.transcribeVoiceCommand(part) }
                    .onSuccess { res ->
                        _state.update { it.copy(voiceTranscriptDraft = res.transcript, statusBanner = "Detected (${res.detectedLanguage}): edit or send command") }
                    }
                    .onFailure { err ->
                        _state.update { it.copy(errorBanner = "Voice transcription unavailable: ${err.message}. You can type or edit the command directly.") }
                    }
            }
        }
    }

    fun setVoiceTranscriptDraft(text: String) {
        _state.update { it.copy(voiceTranscriptDraft = text) }
    }

    fun createExport(
        versionId: String,
        resolution: String,
        fps: Int,
        format: String,
        quality: String,
        watermark: Boolean,
        codec: String = "h264",
        customBitrateKbps: Int? = null
    ) {
        val pid = _state.value.activeProject?.id ?: return
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                val exp = api.createExport(ExportRequestDto(versionId, resolution, fps, format, quality, codec, customBitrateKbps, watermark))
                _state.update { it.copy(isBusy = false, statusBanner = "Export queued ($resolution ${format.uppercase()})") }
                repeat(120) {
                    val refreshed = api.getExport(exp.id)
                    _state.update { st ->
                        st.copy(exports = listOf(refreshed) + st.exports.filterNot { it.id == refreshed.id })
                    }
                    if (refreshed.status == "completed" || refreshed.status == "failed") return@repeat
                    delay(1500)
                }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = err.message) }
            }
        }
    }

    fun saveAndShareExport(export: ExportDto, share: Boolean, onIntent: (android.content.Intent) -> Unit) {
        val url = export.downloadUrl ?: return
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true) }
            runCatching {
                val ext = export.outputFormat
                val filename = "AVStudio_${export.resolutionLabel}_${System.currentTimeMillis()}.$ext"
                val file = exportSaver.downloadExportToCache(url, filename)
                val mime = when (ext) {
                    "mp3" -> "audio/mpeg"
                    "wav" -> "audio/wav"
                    "aac" -> "audio/aac"
                    "gif" -> "image/gif"
                    "webm" -> "video/webm"
                    "mov" -> "video/quicktime"
                    else -> "video/mp4"
                }
                if (share) {
                    onIntent(exportSaver.buildShareIntent(file, mime))
                } else {
                    exportSaver.saveToGallery(file, mime, filename)
                }
                _state.update {
                    it.copy(isBusy = false, statusBanner = if (share) "Ready to share" else "Saved to Gallery/Movies/AV Studio")
                }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Export save failed: ${err.message}") }
            }
        }
    }

    fun createBrandKit(req: BrandProfileRequestDto, logoUri: Uri?) {
        viewModelScope.launch {
            runCatching {
                val created = api.createBrandKit(req)
                if (logoUri != null) {
                    val temp = File(context.cacheDir, "logo_${System.currentTimeMillis()}.png")
                    context.contentResolver.openInputStream(logoUri)?.use { inp ->
                        temp.outputStream().use { out -> inp.copyTo(out) }
                    }
                    val part = MultipartBody.Part.createFormData("file", temp.name, temp.asRequestBody("image/png".toMediaTypeOrNull()))
                    api.uploadBrandLogo(created.id, part)
                    temp.delete()
                }
                refreshDashboard()
                _state.update { it.copy(statusBanner = "Brand Kit '${created.name}' saved.") }
            }.onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun deleteBrandKit(id: String) {
        viewModelScope.launch {
            runCatching { api.deleteBrandKit(id) }.onSuccess { refreshDashboard() }
        }
    }

    fun createVoiceProfile(name: String, language: String, ownerName: String, consent: Boolean) {
        viewModelScope.launch {
            runCatching { api.createVoiceProfile(VoiceProfileCreateDto(name, language, consent, ownerName)) }
                .onSuccess {
                    refreshDashboard()
                    _state.update { it.copy(statusBanner = "Voice profile created.") }
                }
                .onFailure { err -> _state.update { it.copy(errorBanner = err.message) } }
        }
    }

    fun deleteVoiceProfile(id: String) {
        viewModelScope.launch {
            runCatching { api.deleteVoiceProfile(id) }.onSuccess {
                refreshDashboard()
                _state.update { it.copy(statusBanner = "Voice profile permanently deleted.") }
            }
        }
    }

    fun togglePreference(prefId: String, enabled: Boolean) {
        viewModelScope.launch {
            runCatching { api.patchPreference(prefId, PreferencePatchDto(enabled)) }.onSuccess { refreshDashboard() }
        }
    }

    fun resetLearnedPreferences() {
        viewModelScope.launch {
            runCatching { api.resetPreferences() }.onSuccess {
                refreshDashboard()
                _state.update { it.copy(statusBanner = "All learned AI preferences reset.") }
            }
        }
    }

    fun generateAsset(type: String, prompt: String, mood: String?, aspectRatio: String) {
        if (_state.value.isBusy || prompt.isBlank()) return
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null, statusBanner = null) }
            runCatching {
                api.generateAsset(
                    GenerateAssetRequestDto(
                        assetType = type,
                        prompt = prompt.trim(),
                        projectId = _state.value.activeProject?.id,
                        aspectRatio = aspectRatio,
                        mood = mood,
                        durationSeconds = if (type == "music") 20.0 else if (type == "video") 5.0 else null
                    )
                )
            }.onSuccess { res ->
                refreshDashboard()
                val msg = if (res.status == "completed") "Generated ${res.assetType} ready (${res.providerName})." else res.errorMessage
                _state.update {
                    it.copy(
                        isBusy = false, generatedAssets = listOf(res) + it.generatedAssets.filterNot { old -> old.id == res.id },
                        statusBanner = if (res.status == "completed") msg else null,
                        errorBanner = if (res.status != "completed") msg else null
                    )
                }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = err.message) }
            }
        }
    }

    fun clearLocalCache() {
        context.cacheDir.listFiles()?.forEach { it.deleteRecursively() }
        _state.update { it.copy(statusBanner = "Local temporary cache cleared.") }
    }

    fun saveThumbnailToGallery(thumbnailUrl: String, styleLabel: String) {
        viewModelScope.launch {
            _state.update { it.copy(isBusy = true, errorBanner = null) }
            runCatching {
                val cleanTag = styleLabel.replace(Regex("[^a-zA-Z0-9_-]"), "_")
                val fname = "AVStudio_Thumb_${cleanTag}_${System.currentTimeMillis()}.jpg"
                val f = exportSaver.downloadExportToCache(thumbnailUrl, fname)
                exportSaver.saveToGallery(f, "image/jpeg", fname)
            }.onSuccess {
                _state.update { it.copy(isBusy = false, statusBanner = "Thumbnail saved to Gallery/Pictures/AV Studio") }
            }.onFailure { err ->
                _state.update { it.copy(isBusy = false, errorBanner = "Could not save thumbnail: ${err.message}") }
            }
        }
    }

    fun checkForUpdates() {
        viewModelScope.launch {
            _state.update { it.copy(updateError = null, updateStatusMessage = "Checking latest release...") }
            runCatching { api.checkAppUpdate() }
                .onSuccess { info ->
                    val available = info.latestVersionCode > BuildConfig.VERSION_CODE
                    _state.update {
                        it.copy(
                            updateInfo = info,
                            updateStatusMessage = if (available) {
                                "Update v${info.latestVersionName} available!"
                            } else {
                                "You are on the latest version (${BuildConfig.VERSION_NAME})."
                            }
                        )
                    }
                }
                .onFailure { err ->
                    _state.update { it.copy(updateStatusMessage = null, updateError = "Update check failed: ${err.message}") }
                }
        }
    }

    fun downloadUpdate() {
        val info = _state.value.updateInfo ?: return
        val url = if (BuildConfig.IS_LITE_VARIANT) info.liteApkDownloadUrl else info.apkDownloadUrl
        viewModelScope.launch {
            _state.update { it.copy(updateError = null, updateDownloadProgress = 0f, updateStatusMessage = "Downloading v${info.latestVersionName}...") }
            runCatching {
                appUpdater.downloadApk(url, info.expectedSigningSha256) { frac ->
                    _state.update { it.copy(updateDownloadProgress = frac) }
                }
            }.onSuccess { (file, verification) ->
                if (verification.compatible) {
                    _state.update {
                        it.copy(
                            updateDownloadProgress = null,
                            downloadedUpdateFile = file,
                            updateError = null,
                            updateStatusMessage = "Verified v${info.latestVersionName} APK ready to install without uninstalling."
                        )
                    }
                } else {
                    _state.update {
                        it.copy(
                            updateDownloadProgress = null,
                            downloadedUpdateFile = null,
                            updateError = verification.errorReason ?: "Signature verification failed.",
                            updateStatusMessage = null
                        )
                    }
                }
            }.onFailure { err ->
                _state.update {
                    it.copy(
                        updateDownloadProgress = null,
                        updateError = "Download failed: ${err.message}",
                        updateStatusMessage = null
                    )
                }
            }
        }
    }

    fun buildInstallUpdateIntent(): android.content.Intent? {
        val f = _state.value.downloadedUpdateFile ?: return null
        return appUpdater.buildInstallIntent(f)
    }
}
