package com.avstudio.core

import com.avstudio.core.model.ProjectCreateDto
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertTrue
import org.junit.Test

class CoreModelTest {
    @Test
    fun `project create dto serializes snake case keys`() {
        val json = Json { encodeDefaults = true }
        val raw = json.encodeToString(ProjectCreateDto(title = "Test", targetPlatform = "instagram_reel", aspectRatio = "9:16"))
        assertTrue(raw.contains("target_platform"))
        assertTrue(raw.contains("aspect_ratio"))
    }
}
