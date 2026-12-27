package com.avstudio.app.services

import android.app.Notification
import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.hilt.work.HiltWorker
import androidx.work.*
import com.avstudio.app.AvStudioApplication
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.core.network.AvStudioApi
import dagger.assisted.Assisted
import dagger.assisted.AssistedInject
import kotlinx.coroutines.delay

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

        setForeground(createForegroundInfo("Starting autonomous AI edit...", 5))

        repeat(600) {
            if (isStopped) return Result.success()
            val job = runCatching { api.getJob(jobId) }.getOrNull()
            if (job != null) {
                dao.upsertJob(
                    ActiveJobEntity(
                        jobId = job.id,
                        projectId = job.projectId ?: projectId,
                        jobType = job.jobType,
                        status = job.status,
                        stage = job.currentStage,
                        progressPercent = job.progressPercent,
                        message = job.stageMessage,
                        updatedAtEpochMs = System.currentTimeMillis()
                    )
                )
                val pct = job.progressPercent?.toInt() ?: -1
                setForeground(createForegroundInfo(job.stageMessage, pct))

                when (job.status) {
                    "completed" -> return Result.success()
                    "failed", "cancelled" -> return Result.failure()
                }
            }
            delay(1500)
        }
        return Result.retry()
    }

    private fun createForegroundInfo(message: String, progress: Int): ForegroundInfo {
        val builder = NotificationCompat.Builder(context, AvStudioApplication.CHANNEL_PROCESSING)
            .setContentTitle("AV Studio Autonomous Editor")
            .setContentText(message)
            .setSmallIcon(android.R.drawable.ic_media_play)
            .setOngoing(true)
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

    companion object {
        const val KEY_JOB_ID = "job_id"
        const val KEY_PROJECT_ID = "project_id"
        private const val NOTIF_ID = 4102

        fun enqueue(context: Context, jobId: String, projectId: String) {
            val req = OneTimeWorkRequestBuilder<JobMonitorWorker>()
                .setInputData(workDataOf(KEY_JOB_ID to jobId, KEY_PROJECT_ID to projectId))
                .setConstraints(
                    Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
                )
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(
                "av_job_$jobId",
                ExistingWorkPolicy.REPLACE,
                req
            )
        }
    }
}
