package com.avstudio.app.data

import android.content.Context
import androidx.datastore.preferences.core.*
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.map
import javax.inject.Inject
import javax.inject.Singleton

private val Context.dataStore by preferencesDataStore(name = "av_studio_settings")

@Singleton
class SettingsDataStore @Inject constructor(
    @ApplicationContext private val context: Context
) {
    val themeMode: Flow<String> = context.dataStore.data.map { it[KEY_THEME] ?: "dark" }
    val appLanguage: Flow<String> = context.dataStore.data.map { it[KEY_LANG] ?: "auto" }
    val onboardingSeen: Flow<Boolean> = context.dataStore.data.map { it[KEY_ONBOARDING] ?: false }
    val defaultResolution: Flow<String> = context.dataStore.data.map { it[KEY_RES] ?: "1080p" }
    val defaultFps: Flow<Int> = context.dataStore.data.map { it[KEY_FPS] ?: 30 }

    suspend fun setThemeMode(mode: String) {
        context.dataStore.edit { it[KEY_THEME] = mode }
    }

    suspend fun setLanguage(lang: String) {
        context.dataStore.edit { it[KEY_LANG] = lang }
    }

    suspend fun setOnboardingSeen(seen: Boolean) {
        context.dataStore.edit { it[KEY_ONBOARDING] = seen }
    }

    suspend fun setExportDefaults(resolution: String, fps: Int) {
        context.dataStore.edit {
            it[KEY_RES] = resolution
            it[KEY_FPS] = fps
        }
    }

    companion object {
        private val KEY_THEME = stringPreferencesKey("theme_mode")
        private val KEY_LANG = stringPreferencesKey("app_language")
        private val KEY_ONBOARDING = booleanPreferencesKey("onboarding_seen")
        private val KEY_RES = stringPreferencesKey("default_resolution")
        private val KEY_FPS = intPreferencesKey("default_fps")
    }
}
