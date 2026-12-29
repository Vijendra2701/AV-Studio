package com.avstudio.app

import com.avstudio.core.model.EditInstructionDto
import com.avstudio.core.model.ExportRequestDto
import com.avstudio.core.model.ProjectDto
import com.avstudio.core.model.VersionCompareDto
import com.avstudio.core.model.YouTubeContentPackageDto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
            generateYoutubePackage = true
        )
        assertTrue(instr.internetSearchEnabled)
        assertTrue(instr.strictCc0Only)
        assertEquals("professional_youtube", instr.editingStyle)
        assertTrue(instr.generateYoutubePackage)
        assertEquals("replace_with_music", audioPreferenceParam("song"))
        assertEquals("add_background_music", audioPreferenceParam("add_background_music"))
        assertEquals("change_voice", audioPreferenceParam("narrator_pro"))
    }

    @Test
    fun `youtube studio catalog has 30 styles and export supports original fps h265 and bitrate`() {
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
            description = "Full Chapters"
        )
        assertEquals("YouTube Guide", yt.titles.first())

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
    }
}
