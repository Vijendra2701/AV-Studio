package com.avstudio.app.data

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.FileProvider
import com.avstudio.app.BuildConfig
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import javax.inject.Inject
import javax.inject.Singleton

data class ApkVerificationResult(
    val compatible: Boolean,
    val downloadedVersionCode: Long,
    val downloadedSha256: String?,
    val installedSha256: String?,
    val errorReason: String? = null
)

@Singleton
class AppUpdater @Inject constructor(
    @ApplicationContext private val context: Context
) {
    // Dedicated external OkHttpClient without AV Studio backend host rewrite or auth header leak
    private val downloadClient = OkHttpClient.Builder()
        .connectTimeout(30, TimeUnit.SECONDS)
        .readTimeout(300, TimeUnit.SECONDS)
        .followRedirects(true)
        .build()

    fun getInstalledSigningSha256(): String? = runCatching {
        val pm = context.packageManager
        val pkgInfo = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        } else {
            @Suppress("DEPRECATION")
            pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNATURES)
        }
        val sigBytes = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            pkgInfo.signingInfo?.apkContentsSigners?.firstOrNull()?.toByteArray()
        } else {
            @Suppress("DEPRECATION")
            pkgInfo.signatures?.firstOrNull()?.toByteArray()
        } ?: return@runCatching null
        sha256Hex(sigBytes)
    }.getOrNull()

    suspend fun downloadApk(
        downloadUrl: String,
        expectedSha256Cert: String?,
        onProgress: (Float) -> Unit
    ): Pair<File, ApkVerificationResult> = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "updates").apply { mkdirs() }
        val target = File(dir, "AVStudio_update.apk")
        val req = Request.Builder().url(downloadUrl).build()
        downloadClient.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) error("Download failed (HTTP ${resp.code})")
            val body = resp.body ?: error("Empty download body")
            val total = body.contentLength()
            body.byteStream().use { inp ->
                FileOutputStream(target).use { out ->
                    val buf = ByteArray(64 * 1024)
                    var readTotal = 0L
                    while (true) {
                        val r = inp.read(buf)
                        if (r <= 0) break
                        out.write(buf, 0, r)
                        readTotal += r
                        if (total > 0) {
                            onProgress((readTotal.toFloat() / total.toFloat()).coerceIn(0f, 1f))
                        }
                    }
                }
            }
        }
        onProgress(1f)
        val ver = verifyDownloadedApk(target, expectedSha256Cert)
        target to ver
    }

    fun verifyDownloadedApk(apkFile: File, expectedSha256Cert: String?): ApkVerificationResult {
        val pm = context.packageManager
        val flags = PackageManager.GET_SIGNING_CERTIFICATES
        val archiveInfo = pm.getPackageArchiveInfo(apkFile.absolutePath, flags)
            ?: return ApkVerificationResult(
                compatible = false,
                downloadedVersionCode = 0L,
                downloadedSha256 = null,
                installedSha256 = getInstalledSigningSha256(),
                errorReason = "Downloaded file is not a valid Android APK package."
            )

        if (archiveInfo.packageName != context.packageName) {
            return ApkVerificationResult(
                compatible = false,
                downloadedVersionCode = archiveInfo.longVersionCode,
                downloadedSha256 = null,
                installedSha256 = getInstalledSigningSha256(),
                errorReason = "APK package (${archiveInfo.packageName}) does not match installed app (${context.packageName})."
            )
        }

        val apkSigBytes = archiveInfo.signingInfo?.apkContentsSigners?.firstOrNull()?.toByteArray()
        val downloadedSha = apkSigBytes?.let { sha256Hex(it) }
        val installedSha = getInstalledSigningSha256()

        if (downloadedSha != null && installedSha != null && !downloadedSha.equals(installedSha, ignoreCase = true)) {
            return ApkVerificationResult(
                compatible = false,
                downloadedVersionCode = archiveInfo.longVersionCode,
                downloadedSha256 = downloadedSha,
                installedSha256 = installedSha,
                errorReason = "Signing certificate mismatch (installed: ${installedSha.take(12)} vs update: ${downloadedSha.take(12)}). An older debug build cannot be upgraded in place without a one-time reinstall."
            )
        }
        if (!expectedSha256Cert.isNullOrBlank() && downloadedSha != null && !downloadedSha.equals(expectedSha256Cert, ignoreCase = true)) {
            return ApkVerificationResult(
                compatible = false,
                downloadedVersionCode = archiveInfo.longVersionCode,
                downloadedSha256 = downloadedSha,
                installedSha256 = installedSha,
                errorReason = "Downloaded APK certificate did not match expected release key."
            )
        }
        if (archiveInfo.longVersionCode < BuildConfig.VERSION_CODE) {
            return ApkVerificationResult(
                compatible = false,
                downloadedVersionCode = archiveInfo.longVersionCode,
                downloadedSha256 = downloadedSha,
                installedSha256 = installedSha,
                errorReason = "Update version (${archiveInfo.longVersionCode}) is older than installed (${BuildConfig.VERSION_CODE})."
            )
        }
        return ApkVerificationResult(
            compatible = true,
            downloadedVersionCode = archiveInfo.longVersionCode,
            downloadedSha256 = downloadedSha,
            installedSha256 = installedSha
        )
    }

    fun buildInstallIntent(apkFile: File): Intent {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", apkFile)
        return Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
    }

    private fun sha256Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
}