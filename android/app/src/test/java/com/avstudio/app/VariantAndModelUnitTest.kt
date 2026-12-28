package com.avstudio.app

import com.avstudio.core.model.EditInstructionDto
import com.avstudio.core.model.ProjectDto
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

        val instr = EditInstructionDto(instruction = "Add emotional music")
        assertTrue(instr.internetSearchEnabled)
        assertTrue(instr.strictCc0Only)
        assertEquals("replace_with_music", audioPreferenceParam("song"))
        assertEquals("add_background_music", audioPreferenceParam("add_background_music"))
    }
}
