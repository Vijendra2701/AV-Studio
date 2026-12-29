package com.avstudio.app

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import androidx.hilt.work.HiltWorkerFactory
import androidx.work.Configuration
import dagger.hilt.android.HiltAndroidApp
import javax.inject.Inject

@HiltAndroidApp
class AvStudioApplication : Application(), Configuration.Provider {

    @Inject
    lateinit var workerFactory: HiltWorkerFactory

    override val workManagerConfiguration: Configuration
        get() = Configuration.Builder()
            .setWorkerFactory(workerFactory)
            .build()

    override fun onCreate() {
        super.onCreate()
        createNotificationChannels()
    }

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java) ?: return
            val progressChannel = NotificationChannel(
                CHANNEL_PROCESSING,
                "AV Studio AI Processing",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Background media uploads, AI rendering, and export progress"
            }
            val resultChannel = NotificationChannel(
                CHANNEL_RESULTS,
                "AV Studio Completed & Alerts",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "Notifications when your edited video is ready or needs attention"
            }
            nm.createNotificationChannel(progressChannel)
            nm.createNotificationChannel(resultChannel)
        }
    }

    companion object {
        const val CHANNEL_PROCESSING = "av_studio_processing"
        const val CHANNEL_RESULTS = "av_studio_results"
    }
}
