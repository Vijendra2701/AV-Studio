package com.avstudio.core.media

import android.app.ActivityManager
import android.content.Context
import android.media.MediaCodecList
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.StatFs
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

data class LocalMediaMetadata(
    val durationMs: Long,
    val width: Int,
    val height: Int,
    val hasAudio: Boolean,
    val mimeType: String?
)

data class DeviceCapabilities(
    val totalRamMb: Long,
    val availableStorageMb: Long,
    val sdkInt: Int,
    val hasHardwareHevcEncoder: Boolean,
    val lowMemoryDevice: Boolean
)

@Singleton
class LocalMediaInspector @Inject constructor(
    @ApplicationContext private val context: Context
) {
    fun inspectUri(uri: Uri): LocalMediaMetadata {
        val retriever = MediaMetadataRetriever()
        return try {
            retriever.setDataSource(context, uri)
            val dur = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: 0L
            val w = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: 0
            val h = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: 0
            val hasAudio = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes"
            val mime = retriever.extractMetadata(MediaMetadataRetriever.METADATA_KEY_MIMETYPE)
            LocalMediaMetadata(dur, w, h, hasAudio, mime)
        } finally {
            runCatching { retriever.release() }
        }
    }

    fun detectDeviceCapabilities(): DeviceCapabilities {
        val am = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        am.getMemoryInfo(memInfo)
        val totalRamMb = memInfo.totalMem / (1024 * 1024)

        val stat = StatFs(context.filesDir.absolutePath)
        val availStorageMb = (stat.availableBlocksLong * stat.blockSizeLong) / (1024 * 1024)

        val hasHevc = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { info ->
            info.isEncoder && info.supportedTypes.any { it.equals("video/hevc", ignoreCase = true) }
        }

        return DeviceCapabilities(
            totalRamMb = totalRamMb,
            availableStorageMb = availStorageMb,
            sdkInt = Build.VERSION.SDK_INT,
            hasHardwareHevcEncoder = hasHevc,
            lowMemoryDevice = am.isLowRamDevice || totalRamMb <= 4096
        )
    }
}
