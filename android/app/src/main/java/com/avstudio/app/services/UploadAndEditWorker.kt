package com.avstudio.app.services

import android.content.Context
import android.net.Uri
import androidx.hilt.work.HiltWorker
import androidx.work.*
import com.avstudio.app.InternetMediaOptions
import com.avstudio.app.data.ChunkedUploadManager
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.app.data.local.PendingUploadJobEntity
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
import java.io.File
import java.util.concurrent.TimeUnit

@Serializable
data class StagedMediaSpec(
    val uriString: String,
    val mediaType: String,
    val label: String,
    val isTempCopy: Boolean = false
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
        val task = dao.getPendingUploadJob(workId) ?: return Result.failure()
        val mediaSpecs = json.decodeFromString<List<StagedMediaSpec>>(task.stagedMediaJson)
        val inet = json.decodeFromString<SerializableInternetOptions>(task.internetOptionsJson)

        setForeground(
            JobMonitorWorker.createProgressForegroundInfo(
                context, task.projectId, "Uploading media for editing...\nProgress: 5%", 5
            )
        )

        return try {
            coroutineScope {
                val workerScope = this
                val uploadedIds = mutableMapOf<Int, String>()
                var refMediaId: String? = null
                for ((idx, spec) in mediaSpecs.withIndex()) {
                    if (isStopped) return@coroutineScope Result.retry()
                    val pctBase = ((idx.toFloat() / mediaSpecs.size.coerceAtLeast(1)) * 100f).toInt()
                    setForeground(
                        JobMonitorWorker.createProgressForegroundInfo(
                            context, task.projectId, "Uploading ${spec.label}...\nProgress: $pctBase%", pctBase
                        )
                    )
                    var lastReportedPct = -5
                    val uploaded = uploadManager.uploadMediaResumable(
                        task.projectId,
                        Uri.parse(spec.uriString),
                        spec.mediaType
                    ) { frac ->
                        val overall = (((idx + frac) / mediaSpecs.size.coerceAtLeast(1)) * 100f).toInt().coerceIn(1, 99)
                        if (overall - lastReportedPct >= 4 || overall == 99) {
                            lastReportedPct = overall
                            workerScope.launch {
                                dao.upsertJob(
                                    ActiveJobEntity(
                                        jobId = "upload_${task.workId}",
                                        projectId = task.projectId,
                                        jobType = "upload",
                                        status = "running",
                                        stage = "uploading",
                                        progressPercent = overall.toDouble(),
                                        message = "Uploading ${spec.label} ($overall%)",
                                        updatedAtEpochMs = System.currentTimeMillis()
                                    )
                                )
                            }
                            setForegroundAsync(
                                JobMonitorWorker.createProgressForegroundInfo(
                                    context, task.projectId, "Uploading ${spec.label}...\nProgress: $overall%", overall
                                )
                            )
                        }
                    }
                    uploadedIds[idx] = uploaded.id
                    if (spec.mediaType == "reference_video") {
                        refMediaId = uploaded.id
                    }
                    if (spec.isTempCopy) {
                        runCatching {
                            val path = Uri.parse(spec.uriString).path
                            if (path != null) File(path).delete()
                        }
                    }
                }

                if (refMediaId != null) {
                    setForeground(
                        JobMonitorWorker.createProgressForegroundInfo(
                            context, task.projectId, "Analyzing reference style...", -1
                        )
                    )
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
                        clientRequestId = task.workId
                    )
                )
                dao.updatePendingUploadStatus(task.workId, "submitted")
                val firstJob = jobs.first()
                dao.deleteProjectJobs(task.projectId)
                dao.upsertJob(
                    ActiveJobEntity(
                        jobId = firstJob.id,
                        projectId = task.projectId,
                        jobType = firstJob.jobType,
                        status = firstJob.status,
                        stage = firstJob.currentStage,
                        progressPercent = firstJob.progressPercent,
                        message = firstJob.stageMessage,
                        updatedAtEpochMs = System.currentTimeMillis()
                    )
                )

                JobMonitorWorker.monitorJobLoop(
                    context = context,
                    api = api,
                    dao = dao,
                    jobId = firstJob.id,
                    projectId = task.projectId,
                    stoppedCheck = { isStopped },
                    updateForeground = { info -> setForeground(info) }
                )
            }
        } catch (ex: Exception) {
            if (runAttemptCount < 4) {
                Result.retry()
            } else {
                dao.updatePendingUploadStatus(task.workId, "failed")
                JobMonitorWorker.postTerminalNotification(context, task.projectId, success = false, detail = ex.message)
                Result.failure()
            }
        }
    }

    companion object {
        const val KEY_WORK_ID = "work_id"

        fun enqueue(context: Context, workId: String) {
            val req = OneTimeWorkRequestBuilder<UploadAndEditWorker>()
                .setInputData(workDataOf(KEY_WORK_ID to workId))
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "av_upload_edit_$workId",
                ExistingWorkPolicy.KEEP,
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