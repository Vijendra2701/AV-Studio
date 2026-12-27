package com.avstudio.app.domain

import com.avstudio.app.BuildConfig
import com.avstudio.core.media.DeviceCapabilities
import com.avstudio.core.media.LocalMediaInspector
import javax.inject.Inject
import javax.inject.Singleton

enum class ExecutionTarget { LOCAL_DEVICE, BACKEND_WORKER }

@Singleton
class HybridTaskRouter @Inject constructor(
    private val mediaInspector: LocalMediaInspector
) {
    fun getDeviceCapabilities(): DeviceCapabilities = mediaInspector.detectDeviceCapabilities()

    fun isLiteVariant(): Boolean = BuildConfig.IS_LITE_VARIANT

    fun routeTask(taskKind: String): ExecutionTarget {
        if (BuildConfig.IS_LITE_VARIANT) {
            return when (taskKind) {
                "media_probe", "playback_preview" -> ExecutionTarget.LOCAL_DEVICE
                else -> ExecutionTarget.BACKEND_WORKER
            }
        }
        val caps = getDeviceCapabilities()
        return when (taskKind) {
            "media_probe", "thumbnail_extract", "playback_preview" -> ExecutionTarget.LOCAL_DEVICE
            "lightweight_trim" -> if (!caps.lowMemoryDevice && caps.availableStorageMb > 500) ExecutionTarget.LOCAL_DEVICE else ExecutionTarget.BACKEND_WORKER
            else -> ExecutionTarget.BACKEND_WORKER
        }
    }
}
