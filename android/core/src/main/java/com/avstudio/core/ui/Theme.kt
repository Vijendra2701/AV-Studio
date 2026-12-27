package com.avstudio.core.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

// Charcoal & Violet Dark Palette
val CharcoalBg = Color(0xFF0D0E12)
val CharcoalSurface = Color(0xFF15171E)
val CharcoalElevated = Color(0xFF1F222D)
val VioletPrimary = Color(0xFF8B5CF6)
val VioletAccent = Color(0xFFA78BFA)
val VioletDeep = Color(0xFF6D28D9)
val TextPrimaryDark = Color(0xFFF4F4F5)
val TextMutedDark = Color(0xFFA1A1AA)

// Clean Light Palette
val LightBg = Color(0xFFFAFAFC)
val LightSurface = Color(0xFFFFFFFF)
val LightElevated = Color(0xFFF1F0F7)
val TextPrimaryLight = Color(0xFF111118)
val TextMutedLight = Color(0xFF52525B)

private val DarkColorScheme = darkColorScheme(
    primary = VioletPrimary,
    onPrimary = Color.White,
    primaryContainer = VioletDeep,
    onPrimaryContainer = Color(0xFFEDE9FE),
    secondary = VioletAccent,
    onSecondary = CharcoalBg,
    background = CharcoalBg,
    onBackground = TextPrimaryDark,
    surface = CharcoalSurface,
    onSurface = TextPrimaryDark,
    surfaceVariant = CharcoalElevated,
    onSurfaceVariant = TextMutedDark,
    outline = Color(0xFF2E3242),
    error = Color(0xFFEF4444)
)

private val LightColorScheme = lightColorScheme(
    primary = Color(0xFF6D28D9),
    onPrimary = Color.White,
    primaryContainer = Color(0xFFEDE9FE),
    onPrimaryContainer = Color(0xFF2E1065),
    secondary = VioletPrimary,
    onSecondary = Color.White,
    background = LightBg,
    onBackground = TextPrimaryLight,
    surface = LightSurface,
    onSurface = TextPrimaryLight,
    surfaceVariant = LightElevated,
    onSurfaceVariant = TextMutedLight,
    outline = Color(0xFFE4E4EC),
    error = Color(0xFFDC2626)
)

val AvStudioTypography = Typography(
    headlineLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Bold, fontSize = 28.sp, lineHeight = 34.sp),
    headlineMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold, fontSize = 22.sp, lineHeight = 28.sp),
    titleMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 22.sp),
    bodyLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 15.sp, lineHeight = 22.sp),
    bodyMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 13.sp, lineHeight = 19.sp),
    labelMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = 16.sp)
)

@Composable
fun AvStudioTheme(
    themeMode: String = "system",
    content: @Composable () -> Unit
) {
    val useDark = when (themeMode) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }
    MaterialTheme(
        colorScheme = if (useDark) DarkColorScheme else LightColorScheme,
        typography = AvStudioTypography,
        content = content
    )
}
