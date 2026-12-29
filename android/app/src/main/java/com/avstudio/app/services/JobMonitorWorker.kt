package com.avstudio.app.services

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.hilt.work.HiltWorker
import androidx.work.*
import com.avstudio.app.AvStudioApplication
import com.avstudio.app.MainActivity
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.core.network.AvStudioApi
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.delay
import kotlin.math.abs

@HiltWorker
class JobMonitorWorker @AssistedInject constructor(
    @Assisted private val context: Context,
    @Assisted workerParams: WorkerParameters,
    private val api: AvStudioApi,
    private val dao: ProjectCacheDao
) : CoroutineWorker(context, workerParams) {

    override suspend fun doWork(): Result {
        val jobId = inputData.getString(KEY_JOB_ID) ?: return Result.failure()
        val projectId = inputData.getString(KEY_PROJECT_ID) ?: ""
        setForeground(createProgressForegroundInfo(context, projectId, "Your video is being edited.\nProgress: 5%", 5))
        return monitorJobLoop(context, api, dao, jobId, projectId, { isStopped }) { info ->
            setForeground(info)
        }
    }

    companion object {
        const val KEY_JOB_ID = "job_id"
        const val KEY_PROJECT_ID = "project_id"
        const val EXTRA_OPEN_PROJECT_ID = "open_project_id"
        const val NOTIF_ID = 4102

        fun buildProjectPendingIntent(context: Context, projectId: String): PendingIntent {
            val intent = Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
                if (projectId.isNotBlank()) {
                    putExtra(EXTRA_OPEN_PROJECT_ID, projectId)
                }
            }
            return PendingIntent.getActivity(
                context,
                abs(projectId.hashCode()),
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
        }

        fun formatStageText(stage: String, stageMessage: String, pct: Int): String {
            val pctSuffix = if (pct in 0..100) "\nProgress: $pct%" else ""
            return when (stage) {
                "rendering", "checking_quality", "self_correcting" ->
                    "Rendering your video.$pctSuffix"
                "analyzing_media", "understanding_instructions", "creating_plan",
                "searching_internet", "checking_licences", "downloading_assets",
                "generating_assets", "editing_video" ->
                    "Your video is being edited.$pctSuffix"
                else -> if (stageMessage.isNotBlank()) "$stageMessage$pctSuffix" else "Your video is being edited.$pctSuffix"
            }
        }

        fun createProgressForegroundInfo(
            context: Context,
            projectId: String,
            text: String,
            progress: Int
        ): ForegroundInfo {
            val builder = NotificationCompat.Builder(context, AvStudioApplication.CHANNEL_PROCESSING)
                .setContentTitle("AV Studio")
                .setContentText(text.substringBefore("\n"))
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setSmallIcon(android.R.drawable.ic_media_play)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setContentIntent(buildProjectPendingIntent(context, projectId))
            if (progress in 0..100) {
                builder.setProgress(100, progress, false)
            } else {
                builder.setProgress(0, 0, true)
            }
            val notification: Notification = builder.build()
            return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ForegroundInfo(NOTIF_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
            } else {
                ForegroundInfo(NOTIF_ID, notification)
            }
        }

        fun postTerminalNotification(context: Context, projectId: String, success: Boolean, detail: String? = null) {
            val nm = context.getSystemService(NotificationManager::class.java) ?: return
            val title = "AV Studio"
            val text = if (success) {
                "Your video is ready. Tap to preview and download."
            } else {
                "Editing failed. Tap to view details or retry."
            }
            val fullText = if (!success && !detail.isNullOrBlank()) "$text\n${detail.take(120)}" else text
            val notif = NotificationCompat.Builder(context, AvStudioApplication.CHANNEL_RESULTS)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(fullText))
                .setSmallIcon(if (success) android.R.drawable.stat_sys_download_done else android.R.drawable.stat_notify_error)
                .setAutoCancel(true)
                .setPriority(NotificationCompat.PRIORITY_HIGH)
                .setContentIntent(buildProjectPendingIntent(context, projectId))
                .build()
            nm.notify(4200 + abs(projectId.hashCode() % 500), notif)
        }

        suspend fun monitorJobLoop(
            context: Context,
            api: AvStudioApi,
            dao: ProjectCacheDao,
            jobId: String,
            projectId: String,
            stoppedCheck: () -> Boolean,
            updateForeground: suspend (ForegroundInfo) -> Unit
        ): ListenableWorker.Result {
            var transientFailures = 0
            repeat(900) {
                if (stoppedCheck()) return ListenableWorker.Result.retry()
                val res = runCatching { api.getJob(jobId) }
                val job = res.getOrNull()
                if (job != null) {
                    transientFailures = 0
                    val resolvedPid = job.projectId ?: projectId
                    dao.upsertJob(
                        ActiveJobEntity(
                            jobId = job.id,
                            projectId = resolvedPid,
                            jobType = job.jobType,
                            status = job.status,
                            stage = job.currentStage,
                            progressPercent = job.progressPercent,
                            message = job.stageMessage,
                            updatedAtEpochMs = System.currentTimeMillis()
                        )
                    )
                    val pct = job.progressPercent?.toInt() ?: -1
                    val msg = formatStageText(job.currentStage, job.stageMessage, pct)
                    runCatching { updateForeground(createProgressForegroundInfo(context, resolvedPid, msg, pct)) }

                    when (job.status) {
                        "completed" -> {
                            postTerminalNotification(context, resolvedPid, success = true)
                            return ListenableWorker.Result.success()
                        }
                        "failed" -> {
                            postTerminalNotification(context, resolvedPid, success = false, detail = job.errorMessage)
                            return ListenableWorker.Result.failure()
                        }
                        "cancelled" -> return ListenableWorker.Result.success()
                    }
                    delay(1800)
                } else {
                    // Network dropped/app backgrounded: wait with bounded exponential backoff, never falsely fail!
                    transientFailures++
                    val waitMs = (2000L * transientFailures.coerceAtMost(8))
                    if (transientFailures >= 20) {
                        return ListenableWorker.Result.retry()
                    }
                    delay(waitMs)
                }
            }
            return ListenableWorker.Result.retry()
        }

        fun enqueue(context: Context, jobId: String, projectId: String) {
            val req = OneTimeWorkRequestBuilder<JobMonitorWorker>()
                .setInputData(workDataOf(KEY_JOB_ID to jobId, KEY_PROJECT_ID to projectId))
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, java.util.concurrent.TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "av_job_$jobId",
                ExistingWorkPolicy.KEEP,
                req
            )
        }
    }
}