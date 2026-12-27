package com.avstudio.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import com.avstudio.app.features.authentication.OnboardingScreen
import com.avstudio.core.ui.AvStudioTheme
import org.junit.Rule
import org.junit.Test

class ComposeSmokeTest {
    @get:Rule
    val composeRule = createComposeRule()

    @Test
    fun onboardingDisplaysCoreAutonomousValueProps() {
        composeRule.setContent {
            AvStudioTheme(themeMode = "dark") {
                OnboardingScreen(onFinish = {})
            }
        }
        composeRule.onNodeWithText("Welcome to AV Studio").assertIsDisplayed()
        composeRule.onNodeWithText("Original Voice Preserved").assertIsDisplayed()
    }
}
