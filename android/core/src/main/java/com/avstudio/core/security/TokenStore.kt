package com.avstudio.core.security

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import dagger.hilt.android.qualifiers.ApplicationContext
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Android Keystore-backed encrypted credential and backend endpoint store.
 * Never persists plaintext JWTs or refresh tokens on disk.
 */
@Singleton
class TokenStore @Inject constructor(
    @ApplicationContext context: Context
) {
    private val masterKey = MasterKey.Builder(context)
        .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
        .build()

    private val prefs: SharedPreferences = EncryptedSharedPreferences.create(
        context,
        "av_studio_secure_vault",
        masterKey,
        EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
        EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM
    )

    fun saveSession(accessToken: String, refreshToken: String, userId: String, email: String, displayName: String) {
        prefs.edit()
            .putString(KEY_ACCESS, accessToken)
            .putString(KEY_REFRESH, refreshToken)
            .putString(KEY_USER_ID, userId)
            .putString(KEY_EMAIL, email)
            .putString(KEY_DISPLAY_NAME, displayName)
            .apply()
    }

    fun getAccessToken(): String? = prefs.getString(KEY_ACCESS, null)
    fun getRefreshToken(): String? = prefs.getString(KEY_REFRESH, null)
    fun getUserId(): String? = prefs.getString(KEY_USER_ID, null)
    fun getEmail(): String? = prefs.getString(KEY_EMAIL, null)
    fun getDisplayName(): String? = prefs.getString(KEY_DISPLAY_NAME, null)
    fun isLoggedIn(): Boolean = !getAccessToken().isNullOrBlank() && !getRefreshToken().isNullOrBlank()

    fun setBackendBaseUrl(url: String) {
        val currentFallback = prefs.getString(KEY_BASE_URL, null)
            ?.takeUnless { isRetiredLegacyHost(it) }
            ?: DEFAULT_OFFICIAL_CLOUD_URL
        val clean = normalizeBaseUrl(url, currentFallback)
        prefs.edit().putString(KEY_BASE_URL, clean).apply()
    }

    fun getBackendBaseUrl(fallback: String): String {
        val stored = prefs.getString(KEY_BASE_URL, null)
        val normalized = normalizeBaseUrl(stored ?: fallback, fallback)
        if (stored != null && stored != normalized) {
            prefs.edit().putString(KEY_BASE_URL, normalized).apply()
        }
        return normalized
    }

    fun clearSession() {
        prefs.edit()
            .remove(KEY_ACCESS)
            .remove(KEY_REFRESH)
            .remove(KEY_USER_ID)
            .remove(KEY_EMAIL)
            .remove(KEY_DISPLAY_NAME)
            .apply()
    }

    companion object {
        private const val KEY_ACCESS = "access_token"
        private const val KEY_REFRESH = "refresh_token"
        private const val KEY_USER_ID = "user_id"
        private const val KEY_EMAIL = "email"
        private const val KEY_DISPLAY_NAME = "display_name"
        private const val KEY_BASE_URL = "backend_base_url"
        const val DEFAULT_OFFICIAL_CLOUD_URL = "https://kumawatvijay901--av-studio-api.us-east.modal.run/"
        private val RETIRED_LEGACY_HOSTS = setOf("vijendra2701-av-studio.hf.space")

        fun isRetiredLegacyHost(rawUrl: String): Boolean {
            val lower = rawUrl.trim().lowercase()
            return RETIRED_LEGACY_HOSTS.any { lower.contains(it) }
        }

        fun normalizeBaseUrl(rawUrl: String, fallback: String): String {
            val safeFallback = ensureTrailingSlash(fallback.trim().ifBlank { DEFAULT_OFFICIAL_CLOUD_URL })
            val trimmed = rawUrl.trim()
            if (trimmed.isBlank() || isRetiredLegacyHost(trimmed)) return safeFallback
            val withScheme = if (trimmed.startsWith("http://", ignoreCase = true) || trimmed.startsWith("https://", ignoreCase = true)) {
                trimmed
            } else {
                "https://$trimmed"
            }
            val stripped = withScheme
                .trimEnd('/')
                .removeSuffix("/api/v1")
                .removeSuffix("/api")
            return ensureTrailingSlash(stripped)
        }

        private fun ensureTrailingSlash(url: String): String =
            if (url.endsWith("/")) url else "$url/"
    }
}
