package com.avstudio.app.features.export

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import androidx.core.content.FileProvider
import com.avstudio.core.network.AvStudioApi
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import javax.inject.Inject
import javax.inject.Singleton

@Singleton
class ExportSaver @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: AvStudioApi
) {
    suspend fun downloadExportToCache(downloadUrl: String, filename: String): File = withContext(Dispatchers.IO) {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val target = File(dir, filename)
        val body = api.downloadFile(downloadUrl)
        body.byteStream().use { input ->
            FileOutputStream(target).use { output ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val r = input.read(buf)
                    if (r <= 0) break
                    output.write(buf, 0, r)
                }
            }
        }
        target
    }

    suspend fun saveToGallery(localFile: File, mimeType: String, displayName: String): Uri = withContext(Dispatchers.IO) {
        val resolver = context.contentResolver
        val isAudio = mimeType.startsWith("audio/")
        val isImage = mimeType.startsWith("image/")
        val collection = when {
            isAudio -> MediaStore.Audio.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            isImage -> MediaStore.Images.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
            else -> MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY)
        }
        val relPath = when {
            isAudio -> Environment.DIRECTORY_MUSIC + "/AV Studio"
            isImage -> Environment.DIRECTORY_PICTURES + "/AV Studio"
            else -> Environment.DIRECTORY_MOVIES + "/AV Studio"
        }
        val values = ContentValues().apply {
            put(MediaStore.MediaColumns.DISPLAY_NAME, displayName)
            put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
            put(MediaStore.MediaColumns.RELATIVE_PATH, relPath)
            put(MediaStore.MediaColumns.IS_PENDING, 1)
        }
        val uri = resolver.insert(collection, values) ?: error("Unable to create MediaStore gallery entry")
        resolver.openOutputStream(uri)?.use { out ->
            localFile.inputStream().use { inp -> inp.copyTo(out, 64 * 1024) }
        }
        values.clear()
        values.put(MediaStore.MediaColumns.IS_PENDING, 0)
        resolver.update(uri, values, null, null)
        uri
    }

    fun buildShareIntent(localFile: File, mimeType: String): Intent {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", localFile)
        return Intent(Intent.ACTION_SEND).apply {
            type = mimeType
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
    }
}
