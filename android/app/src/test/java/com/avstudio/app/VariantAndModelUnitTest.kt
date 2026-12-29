package com.avstudio.app

import com.avstudio.app.data.ChunkedUploadManager
import com.avstudio.app.data.ProcessingPipelineState
import com.avstudio.app.data.ProcessingStateMachine
import com.avstudio.app.data.UploadFatalException
import com.avstudio.app.data.local.AvStudioDatabase
import com.avstudio.app.services.JobMonitorWorker
import com.avstudio.core.model.AppUpdateInfoDto
import com.avstudio.core.model.EditInstructionDto
import com.avstudio.core.model.ExportRequestDto
import com.avstudio.core.model.InitUploadDto
import com.avstudio.core.model.ProjectDto
import com.avstudio.core.model.ThumbnailVariantDto
import com.avstudio.core.model.UploadSessionDto
import com.avstudio.core.model.VersionCompareDto
import com.avstudio.core.model.YouTubeContentPackageDto
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import retrofit2.HttpException
import retrofit2.Response
import java.io.IOException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VariantAndModelUnitTest {

    @Test
    fun `project dto retains aspect ratio and active version id`() {
        val dto = ProjectDto(
            id = "p1",
            title = "Product Launch",
            status = "completed",
            targetPlatform = "instagram_reel",
            aspectRatio = "9:16",
            activeVersionId = "v1",
            createdAt = "2026-12-24T00:00:00Z",
            updatedAt = "2026-12-24T00:01:00Z"
        )
        assertEquals("9:16", dto.aspectRatio)
        assertEquals("v1", dto.activeVersionId)
    }

    @Test
    fun `app ui state and internet media options start safe with internet enabled`() {
        val state = AppUiState()
        assertFalse(state.isLoggedIn)
        assertFalse(state.isBusy)

        val opts = InternetMediaOptions()
        assertTrue(opts.autoSearchInternet)
        assertTrue(opts.verifiedCopyrightFreeOnly)
        assertTrue(opts.preserveOriginalVoice)

        val instr = EditInstructionDto(
            instruction = "Add emotional music",
            editingStyle = "professional_youtube",
            generateYoutubePackage = true,
            clientRequestId = "req-123"
        )
        assertTrue(instr.internetSearchEnabled)
        assertTrue(instr.strictCc0Only)
        assertEquals("professional_youtube", instr.editingStyle)
        assertTrue(instr.generateYoutubePackage)
        assertEquals("req-123", instr.clientRequestId)
        assertEquals("replace_with_music", audioPreferenceParam("song"))
        assertEquals("add_background_music", audioPreferenceParam("add_background_music"))
        assertEquals("change_voice", audioPreferenceParam("narrator_pro"))
    }

    @Test
    fun `youtube studio catalog updates migration and background notifications are wired`() {
        assertEquals(30, ALL_30_EDITING_STYLES.size)
        assertTrue(ALL_30_EDITING_STYLES.any { it.first == "auto_ai_director" })
        assertTrue(ALL_30_EDITING_STYLES.any { it.first == "professional_youtube" })

        val exp = ExportRequestDto(
            versionId = "v2",
            resolution = "1080p",
            fps = 0,
            format = "mp4",
            quality = "high",
            codec = "h265",
            customBitrateKbps = 16000
        )
        assertEquals(0, exp.fps)
        assertEquals("h265", exp.codec)
        assertEquals(16000, exp.customBitrateKbps)

        val yt = YouTubeContentPackageDto(
            id = "yt1",
            projectId = "p1",
            versionId = "v2",
            titles = listOf("YouTube Guide"),
            description = "Full Chapters",
            thumbnailVariants = listOf(ThumbnailVariantDto("minimal", "Minimal Studio", "https://example.com/t.jpg"))
        )
        assertEquals("YouTube Guide", yt.titles.first())
        assertEquals(1, yt.thumbnailVariants.size)

        val cmp = VersionCompareDto(
            projectId = "p1",
            versionA = 1,
            versionB = 2,
            durationDiffSeconds = -1.5,
            resolutionA = "1280x720",
            resolutionB = "1920x1080",
            voicePreservedA = true,
            voicePreservedB = true,
            qaPassedA = true,
            qaPassedB = true
        )
        assertEquals(2, cmp.versionB)

        // Two-stage notification/progress labels & non-destructive migrations
        assertEquals("Rendering video — 85%", JobMonitorWorker.formatStageText("rendering", "Rendering", 85))
        assertEquals("Analysing video...", JobMonitorWorker.formatStageText("analyzing_media", "Analysing", 15))
        assertEquals("Validating final video...", JobMonitorWorker.formatStageText("checking_quality", "QA", 90))
        assertNotNull(AvStudioDatabase.MIGRATION_1_2)
        assertNotNull(AvStudioDatabase.MIGRATION_2_3)

        val upd = AppUpdateInfoDto(
            latestVersionName = "1.0.7",
            latestVersionCode = 8,
            apkDownloadUrl = "https://github.com/Vijendra2701/AV-Studio/releases/download/v1.0.7/AV-Studio.apk",
            liteApkDownloadUrl = "https://github.com/Vijendra2701/AV-Studio/releases/download/v1.0.7/AV-Studio-Lite.apk",
            expectedSigningSha256 = "58c450aa",
            releasePageUrl = "https://github.com/Vijendra2701/AV-Studio/releases/latest"
        )
        assertEquals(8, upd.latestVersionCode)
    }

    @Test
    fun `upload state machine blocks backward transitions and preserves file extensions`() {
        // Verify strict forward progression and backward upload lock
        assertTrue(ProcessingStateMachine.canTransition(ProcessingPipelineState.PREPARING, ProcessingPipelineState.UPLOADING))
        assertTrue(ProcessingStateMachine.canTransition(ProcessingPipelineState.UPLOADING, ProcessingPipelineState.CONFIRMING_UPLOAD))
        assertTrue(ProcessingStateMachine.canTransition(ProcessingPipelineState.CONFIRMING_UPLOAD, ProcessingPipelineState.UPLOADED))
        assertFalse(ProcessingStateMachine.canTransition(ProcessingPipelineState.UPLOADED, ProcessingPipelineState.UPLOADING))
        assertFalse(ProcessingStateMachine.canTransition(ProcessingPipelineState.EDITING, ProcessingPipelineState.UPLOADING))
        assertFalse(ProcessingStateMachine.canTransition(ProcessingPipelineState.RENDERING, ProcessingPipelineState.CONFIRMING_UPLOAD))
        assertFalse(ProcessingStateMachine.canTransition(ProcessingPipelineState.COMPLETED, ProcessingPipelineState.UPLOADING))
        assertTrue(ProcessingStateMachine.canTransition(ProcessingPipelineState.COMPLETED, ProcessingPipelineState.QUEUED))

        // Transition helper refuses invalid backward transition
        val stuck = ProcessingStateMachine.transition(ProcessingPipelineState.RENDERING, ProcessingPipelineState.UPLOADING, "test")
        assertEquals(ProcessingPipelineState.RENDERING, stuck)

        // Extension preservation for extensionless staged URIs
        assertEquals("media_0_17669.mp4", ChunkedUploadManager.ensureFilenameExtension("media_0_17669", "video/mp4", "video"))
        assertEquals("clip.mov", ChunkedUploadManager.ensureFilenameExtension("clip.mov", "video/quicktime", "video"))
        assertEquals("frame_1.jpg", ChunkedUploadManager.ensureFilenameExtension("frame_1", "image/jpeg", "image"))
        assertEquals("song.mp3", ChunkedUploadManager.ensureFilenameExtension("song.mp3", "audio/mpeg", "audio"))

        // Recoverable vs Permanent error classification
        val err400 = HttpException(Response.error<String>(400, "{\"detail\":\"bad\"}".toResponseBody("application/json".toMediaType())))
        val err503 = HttpException(Response.error<String>(503, "busy".toResponseBody("text/plain".toMediaType())))
        assertTrue(ProcessingStateMachine.isPermanentFailure(err400))
        assertTrue(ProcessingStateMachine.isPermanentFailure(UploadFatalException("fatal")))
        assertFalse(ProcessingStateMachine.isPermanentFailure(err503))
        assertFalse(ProcessingStateMachine.isPermanentFailure(IOException("timeout")))

        val initReq = InitUploadDto(projectId = "p1", mediaType = "video", filename = "clip.mp4", mimeType = "video/mp4", totalSizeBytes = 1024L, uploadId = "u1")
        assertEquals("u1", initReq.uploadId)
        val sess = UploadSessionDto(uploadId = "u1", status = "completed", receivedBytes = 1024L, totalSizeBytes = 1024L, sourceMediaId = "m1")
        assertEquals("m1", sess.sourceMediaId)
    }
}
