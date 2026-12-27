package com.avstudio.app.data

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.app.data.local.UploadCheckpointEntity
import com.avstudio.core.model.InitUploadDto
import com.avstudio.core.model.SourceMediaDto
import com.avstudio.core.network.AvStudioApi
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.security.MessageDigest
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Resumable chunked streaming uploader that computes SHA-256 and streams 1 MB chunks
 * directly from Android ContentResolver without loading large videos into RAM.
 */
@Singleton
class ChunkedUploadManager @Inject constructor(
    @ApplicationContext private val context: Context,
    private val api: AvStudioApi,
    private val dao: ProjectCacheDao
) {
    suspend fun uploadMediaResumable(
        projectId: String,
        uri: Uri,
        mediaType: String,
        onProgress: (Float) -> Unit
    ): SourceMediaDto = withContext(Dispatchers.IO) {
        val resolver = context.contentResolver
        val mime = resolver.getType(uri) ?: when (mediaType) {
            "image" -> "image/jpeg"
            "audio" -> "audio/mp4"
            else -> "video/mp4"
        }

        var filename = "media_${System.currentTimeMillis()}"
        var totalSize = -1L
        resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) {
                val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                if (nameIdx >= 0) filename = cursor.getString(nameIdx) ?: filename
                if (sizeIdx >= 0) totalSize = cursor.getLong(sizeIdx)
            }
        }

        // Compute SHA-256 streaming in 256 KB buffer
        val digest = MessageDigest.getInstance("SHA-256")
        var measuredSize = 0L
        resolver.openInputStream(uri)?.use { stream ->
            val buf = ByteArray(256 * 1024)
            while (true) {
                val r = stream.read(buf)
                if (r <= 0) break
                digest.update(buf, 0, r)
                measuredSize += r
            }
        } ?: error("Cannot read selected file URI")

        if (totalSize <= 0L) totalSize = measuredSize
        val sha256 = digest.digest().joinToString("") { "%02x".format(it) }

        val chunkSize = 1024 * 1024 // 1 MB safe for low-memory devices
        val initRes = api.initChunkedUpload(
            InitUploadDto(
                projectId = projectId,
                mediaType = mediaType,
                filename = filename,
                mimeType = mime,
                totalSizeBytes = totalSize,
                chunkSizeBytes = chunkSize,
                expectedSha256 = sha256
            )
        )

        val localCheckpointId = UUID.randomUUID().toString()
        dao.upsertUploadCheckpoint(
            UploadCheckpointEntity(
                localId = localCheckpointId,
                projectId = projectId,
                uriString = uri.toString(),
                mediaType = mediaType,
                filename = filename,
                mimeType = mime,
                totalBytes = totalSize,
                uploadId = initRes.uploadId,
                sha256 = sha256,
                completed = false
            )
        )

        val alreadySent = initRes.receivedChunks.toSet()
        val totalChunks = ((totalSize + chunkSize - 1) / chunkSize).toInt().coerceAtLeast(1)

        resolver.openInputStream(uri)?.use { stream ->
            val buf = ByteArray(chunkSize)
            var chunkIndex = 0
            while (true) {
                var offset = 0
                while (offset < chunkSize) {
                    val read = stream.read(buf, offset, chunkSize - offset)
                    if (read <= 0) break
                    offset += read
                }
                if (offset <= 0) break

                if (!alreadySent.contains(chunkIndex)) {
                    val partBody = buf.copyOf(offset).toRequestBody("application/octet-stream".toMediaTypeOrNull())
                    val part = MultipartBody.Part.createFormData("file", filename, partBody)
                    api.uploadChunk(initRes.uploadId, chunkIndex, part)
                }
                chunkIndex++
                onProgress((chunkIndex.toFloat() / totalChunks.toFloat()).coerceIn(0f, 0.98f))
            }
        }

        val completed = api.completeChunkedUpload(initRes.uploadId)
        dao.upsertUploadCheckpoint(
            UploadCheckpointEntity(
                localId = localCheckpointId,
                projectId = projectId,
                uriString = uri.toString(),
                mediaType = mediaType,
                filename = filename,
                mimeType = mime,
                totalBytes = totalSize,
                uploadId = initRes.uploadId,
                sha256 = sha256,
                completed = true
            )
        )
        onProgress(1f)
        completed
    }
}
