package com.avstudio.app.services

import android.content.Context
import android.net.Uri
import androidx.hilt.work.HiltWorker
import androidx.work.*
import com.avstudio.app.InternetMediaOptions
import com.avstudio.app.data.ChunkedUploadManager
import com.avstudio.app.data.ProcessingPipelineState
import com.avstudio.app.data.ProcessingStateMachine
import com.avstudio.app.data.UploadDiagnostics
import com.avstudio.app.data.UploadFatalException
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.core.model.EditInstructionDto
import com.avstudio.core.network.AvStudioApi
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import retrofit2.HttpException
import java.io.File
import java.util.concurrent.TimeUnit

@Serializable
data class StagedMediaSpec(
    val uriString: String,
    val mediaType: String,
    val label: String,
    val isTempCopy: Boolean = false,
    val originalFilename: String? = null,
    val mimeType: String? = null
)

@Serializable
data class SerializableInternetOptions(
    val autoSearchInternet: Boolean = true,
    val verifiedCopyrightFreeOnly: Boolean = true,
    val autoSelectMedia: Boolean = true,
    val preserveOriginalVoice: Boolean = true,
    val autoSyncMedia: Boolean = true
) {
    fun toOptions(): InternetMediaOptions = InternetMediaOptions(
        autoSearchInternet = autoSearchInternet,
        verifiedCopyrightFreeOnly = verifiedCopyrightFreeOnly,
        autoSelectMedia = autoSelectMedia,
        preserveOriginalVoice = preserveOriginalVoice,
        autoSyncMedia = autoSyncMedia
    )
}

/**
 * Stage-1 Worker: Uploads source media AT MOST ONCE, confirms & saves each mediaId in Room,
 * submits a single idempotent autonomous editing job, hands off monitoring to JobMonitorWorker,
 * and completes cleanly so rendering/background pauses NEVER restart uploads.
 */
@HiltWorker
class UploadAndEditWorker @AssistedInject constructor(
    @Assisted private val context: Context,
    @Assisted workerParams: WorkerParameters,
    private val api: AvStudioApi,
    private val dao: ProjectCacheDao,
    private val uploadManager: ChunkedUploadManager
) : CoroutineWorker(context, workerParams) {

    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = true }

    override suspend fun doWork(): Result {
        val workId = inputData.getString(KEY_WORK_ID) ?: return Result.failure()
        val workerUuid = id.toString()
        val task = dao.getPendingUploadJob(workId) ?: return Result.failure()

        var currentState = ProcessingStateMachine.parse(task.state)
        val confirmedIds = runCatching {
            json.decodeFromString<Map<String, String>>(task.confirmedMediaIdsJson)
        }.getOrDefault(emptyMap()).toMutableMap()

        // If an editing job was already submitted or pipeline already finished, NEVER re-upload.
        if (!task.editingJobId.isNullOrBlank()) {
            UploadDiagnostics.log(
                event = "worker_skip_already_submitted",
                projectId = task.projectId,
                workerId = workerUuid,
                editingJobId = task.editingJobId,
                stateChange = "${currentState.name}->QUEUED"
            )
            if (currentState.isEditingStage) {
                JobMonitorWorker.enqueue(context, task.editingJobId, task.projectId)
            }
            return Result.success()
        }

        val mediaSpecs = json.decodeFromString<List<StagedMediaSpec>>(task.stagedMediaJson)
        val inet = json.decodeFromString<SerializableInternetOptions>(task.internetOptionsJson)

        runCatching {
            setForeground(
                JobMonitorWorker.createProgressForegroundInfo(
                    context, task.projectId, "Uploading video — 0%", 0
                )
            )
        }

        return try {
            coroutineScope {
                val workerScope = this
                var refMediaId: String? = null

                for ((idx, spec) in mediaSpecs.withIndex()) {
                    val idxKey = idx.toString()
                    val alreadyMediaId = confirmedIds[idxKey]
                    if (!alreadyMediaId.isNullOrBlank()) {
                        if (spec.mediaType == "reference_video") {
                            refMediaId = alreadyMediaId
                        }
                        UploadDiagnostics.log(
                            event = "media_already_confirmed_skipped",
                            projectId = task.projectId,
                            workerId = workerUuid,
                            mediaId = alreadyMediaId,
                            bytesTransferred = 0L,
                            transmissionCount = 0
                        )
                        continue
                    }

                    if (currentState.rank >= ProcessingPipelineState.UPLOADED.rank && confirmedIds.size == mediaSpecs.size) {
                        break
                    }

                    if (isStopped) {
                        UploadDiagnostics.log(
                            event = "worker_stopped_during_upload",
                            projectId = task.projectId,
                            workerId = workerUuid,
                            attempt = runAttemptCount + 1,
                            retryReason = "worker_stopped"
                        )
                        return@coroutineScope if (runAttemptCount < MAX_WORK_RETRIES) Result.retry() else Result.failure()
                    }

                    val pctBase = ((idx.toFloat() / mediaSpecs.size.coerceAtLeast(1)) * 100f).toInt()
                    currentState = ProcessingStateMachine.transition(currentState, ProcessingPipelineState.UPLOADING, "media_$idx")
                    dao.updatePendingUploadDetails(
                        workId = task.workId,
                        status = "uploading",
                        state = currentState.name,
                        confirmedMediaIdsJson = json.encodeToString(confirmedIds),
                        editingJobId = task.editingJobId,
                        retryCount = runAttemptCount,
                        errorMessage = null,
                        canRetryEditOnly = false
                    )
                    runCatching {
                        setForeground(
                            JobMonitorWorker.createProgressForegroundInfo(
                                context, task.projectId, "Uploading video — $pctBase%", pctBase
                            )
                        )
                    }

                    var lastReportedPct = -5
                    val uploaded = uploadManager.uploadMediaResumable(
                        projectId = task.projectId,
                        uri = Uri.parse(spec.uriString),
                        mediaType = spec.mediaType,
                        explicitFilename = spec.originalFilename,
                        explicitMimeType = spec.mimeType,
                        workerId = workerUuid,
                        onStage = { subState, frac ->
                            val nextState = ProcessingStateMachine.transition(currentState, subState, "chunk_stage")
                            if (nextState != currentState) {
                                currentState = nextState
                            }
                            val overall = (((idx + frac) / mediaSpecs.size.coerceAtLeast(1)) * 100f).toInt().coerceIn(0, 100)
                            val label = ProcessingStateMachine.formatStageText(currentState, uploadPercent = overall)
                            workerScope.launch {
                                dao.upsertJob(
                                    ActiveJobEntity(
                                        jobId = "upload_${task.workId}",
                                        projectId = task.projectId,
                                        jobType = "upload",
                                        status = "running",
                                        stage = currentState.name.lowercase(),
                                        progressPercent = overall.toDouble(),
                                        message = label,
                                        updatedAtEpochMs = System.currentTimeMillis()
                                    )
                                )
                            }
                            runCatching {
                                setForegroundAsync(
                                    JobMonitorWorker.createProgressForegroundInfo(
                                        context, task.projectId, label, overall
                                    )
                                )
                            }
                        }
                    ) { frac ->
                        val overall = (((idx + frac) / mediaSpecs.size.coerceAtLeast(1)) * 100f).toInt().coerceIn(0, 100)
                        if (overall - lastReportedPct >= 4 || overall == 100) {
                            lastReportedPct = overall
                            val label = "Uploading video — $overall%"
                            workerScope.launch {
                                dao.upsertJob(
                                    ActiveJobEntity(
                                        jobId = "upload_${task.workId}",
                                        projectId = task.projectId,
                                        jobType = "upload",
                                        status = "running",
                                        stage = "uploading",
                                        progressPercent = overall.toDouble(),
                                        message = label,
                                        updatedAtEpochMs = System.currentTimeMillis()
                                    )
                                )
                            }
                            runCatching {
                                setForegroundAsync(
                                    JobMonitorWorker.createProgressForegroundInfo(
                                        context, task.projectId, label, overall
                                    )
                                )
                            }
                        }
                    }

                    // Persist confirmed media ID immediately BEFORE cleaning up local copy
                    confirmedIds[idxKey] = uploaded.id
                    if (spec.mediaType == "reference_video") {
                        refMediaId = uploaded.id
                    }
                    val allDone = confirmedIds.size == mediaSpecs.size
                    if (allDone) {
                        currentState = ProcessingStateMachine.transition(currentState, ProcessingPipelineState.UPLOADED, "all_media_confirmed")
                    }
                    dao.updatePendingUploadDetails(
                        workId = task.workId,
                        status = if (allDone) "uploaded" else "uploading",
                        state = currentState.name,
                        confirmedMediaIdsJson = json.encodeToString(confirmedIds),
                        editingJobId = task.editingJobId,
                        retryCount = runAttemptCount,
                        errorMessage = null,
                        canRetryEditOnly = allDone
                    )
                    if (spec.isTempCopy) {
                        runCatching {
                            val path = Uri.parse(spec.uriString).path
                            if (path != null) File(path).delete()
                        }
                    }
                }

                // Mark upload cleanly confirmed in Stage 1 notification & DB before Stage 2
                currentState = ProcessingStateMachine.transition(currentState, ProcessingPipelineState.UPLOADED, "stage1_complete")
                dao.updatePendingUploadDetails(
                    workId = task.workId,
                    status = "uploaded",
                    state = currentState.name,
                    confirmedMediaIdsJson = json.encodeToString(confirmedIds),
                    editingJobId = task.editingJobId,
                    retryCount = runAttemptCount,
                    errorMessage = null,
                    canRetryEditOnly = true
                )
                runCatching {
                    setForeground(
                        JobMonitorWorker.createProgressForegroundInfo(
                            context, task.projectId, "Upload confirmed successfully.", 100
                        )
                    )
                }

                if (refMediaId != null) {
                    runCatching {
                        setForeground(
                            JobMonitorWorker.createProgressForegroundInfo(
                                context, task.projectId, "Analysing reference video style...", -1
                            )
                        )
                    }
                    val refJob = api.analyzeReferenceVideo(refMediaId!!, "Project Reference", task.projectId)
                    repeat(60) {
                        val checked = api.getJob(refJob.id)
                        if (checked.status == "completed" || checked.status == "failed") return@repeat
                        delay(1000)
                    }
                }

                val jobs = api.startAutonomousEdit(
                    task.projectId,
                    EditInstructionDto(
                        instruction = task.instruction,
                        inputMode = task.inputMode,
                        targetPlatform = task.platform,
                        aspectRatio = task.aspectRatio,
                        brandProfileId = task.brandProfileId,
                        multiClipCount = task.multiClipCount,
                        internetSearchEnabled = inet.autoSearchInternet,
                        strictCc0Only = inet.verifiedCopyrightFreeOnly,
                        autoSelectMedia = inet.autoSelectMedia,
                        preserveOriginalVoice = inet.preserveOriginalVoice,
                        autoSyncMedia = inet.autoSyncMedia,
                        audioPreference = task.audioPreference,
                        editingStyle = task.editingStyle,
                        generateYoutubePackage = task.generateYoutubePackage,
                        clientRequestId = task.workId,
                        stabilizationMode = task.stabilizationMode,
                        qualityEnhancementMode = task.qualityEnhancementMode
                    )
                )

                val firstJob = jobs.first()
                currentState = ProcessingStateMachine.transition(currentState, ProcessingPipelineState.QUEUED, "editing_job_created")
                dao.updatePendingUploadDetails(
                    workId = task.workId,
                    status = "submitted",
                    state = currentState.name,
                    confirmedMediaIdsJson = json.encodeToString(confirmedIds),
                    editingJobId = firstJob.id,
                    retryCount = runAttemptCount,
                    errorMessage = null,
                    canRetryEditOnly = true
                )
                dao.deleteProjectJobs(task.projectId)
                dao.upsertJob(
                    ActiveJobEntity(
                        jobId = firstJob.id,
                        projectId = task.projectId,
                        jobType = firstJob.jobType,
                        status = firstJob.status,
                        stage = firstJob.currentStage,
                        progressPercent = firstJob.progressPercent,
                        message = "Queued for AI editing...",
                        updatedAtEpochMs = System.currentTimeMillis()
                    )
                )

                UploadDiagnostics.log(
                    event = "upload_handed_off_to_editor",
                    projectId = task.projectId,
                    workerId = workerUuid,
                    editingJobId = firstJob.id,
                    stateChange = "UPLOADED->QUEUED"
                )

                // Separate monitoring into JobMonitorWorker so background polling NEVER re-runs UploadAndEditWorker
                JobMonitorWorker.enqueue(context, firstJob.id, task.projectId)
                Result.success()
            }
        } catch (ex: Throwable) {
            val freshTask = dao.getPendingUploadJob(workId) ?: task
            val savedConfirmed = runCatching {
                json.decodeFromString<Map<String, String>>(freshTask.confirmedMediaIdsJson)
            }.getOrDefault(emptyMap())
            val allConfirmed = savedConfirmed.size >= mediaSpecs.size
            val permanent = ProcessingStateMachine.isPermanentFailure(ex)
            val errMsg = ProcessingStateMachine.friendlyErrorMessage(ex)
            val code = (ex as? HttpException)?.code() ?: ((ex as? UploadFatalException)?.cause as? HttpException)?.code()

            UploadDiagnostics.log(
                event = "upload_worker_exception",
                projectId = task.projectId,
                workerId = workerUuid,
                editingJobId = freshTask.editingJobId,
                attempt = runAttemptCount + 1,
                httpStatus = code,
                stateChange = "${freshTask.state}->${if (!permanent && runAttemptCount < MAX_WORK_RETRIES) "RETRY" else "FAILED"}",
                retryReason = if (!permanent && runAttemptCount < MAX_WORK_RETRIES) errMsg else null,
                failureReason = errMsg
            )

            return if (!permanent && runAttemptCount < MAX_WORK_RETRIES) {
                dao.updatePendingUploadDetails(
                    workId = task.workId,
                    status = if (allConfirmed) "uploaded" else "uploading",
                    state = if (allConfirmed) ProcessingPipelineState.UPLOADED.name else ProcessingPipelineState.UPLOADING.name,
                    confirmedMediaIdsJson = json.encodeToString(savedConfirmed),
                    editingJobId = freshTask.editingJobId,
                    retryCount = runAttemptCount + 1,
                    errorMessage = errMsg,
                    canRetryEditOnly = allConfirmed
                )
                Result.retry()
            } else {
                dao.updatePendingUploadDetails(
                    workId = task.workId,
                    status = "failed",
                    state = ProcessingPipelineState.FAILED.name,
                    confirmedMediaIdsJson = json.encodeToString(savedConfirmed),
                    editingJobId = freshTask.editingJobId,
                    retryCount = runAttemptCount,
                    errorMessage = errMsg,
                    canRetryEditOnly = allConfirmed
                )
                dao.deleteProjectJobs(task.projectId)
                dao.upsertJob(
                    ActiveJobEntity(
                        jobId = "upload_${task.workId}",
                        projectId = task.projectId,
                        jobType = if (allConfirmed) "edit_submit" else "upload",
                        status = "failed",
                        stage = "failed",
                        progressPercent = if (allConfirmed) 100.0 else 0.0,
                        message = errMsg,
                        updatedAtEpochMs = System.currentTimeMillis()
                    )
                )
                JobMonitorWorker.postTerminalNotification(context, task.projectId, success = false, detail = errMsg)
                Result.failure()
            }
        }
    }

    companion object {
        const val KEY_WORK_ID = "work_id"
        const val MAX_WORK_RETRIES = 3

        fun enqueue(context: Context, workId: String, replaceExisting: Boolean = false) {
            val req = OneTimeWorkRequestBuilder<UploadAndEditWorker>()
                .setInputData(workDataOf(KEY_WORK_ID to workId))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "av_upload_edit_$workId",
                if (replaceExisting) ExistingWorkPolicy.REPLACE else ExistingWorkPolicy.KEEP,
                req
            )
        }

        fun encodeSpecs(specs: List<StagedMediaSpec>): String = Json.encodeToString(specs)
        fun encodeInet(opts: InternetMediaOptions): String = Json.encodeToString(
            SerializableInternetOptions(
                opts.autoSearchInternet,
                opts.verifiedCopyrightFreeOnly,
                opts.autoSelectMedia,
                opts.preserveOriginalVoice,
                opts.autoSyncMedia
            )
        )
    }
}
