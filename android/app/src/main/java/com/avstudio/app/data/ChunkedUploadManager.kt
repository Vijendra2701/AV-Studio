package com.avstudio.app.data

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import com.avstudio.app.data.local.ProjectCacheDao
import com.avstudio.app.data.local.UploadCheckpointEntity
import com.avstudio.core.model.InitUploadDto
import com.avstudio.core.model.SourceMediaDto
import com.avstudio.core.model.UploadSessionDto
import com.avstudio.core.network.AvStudioApi
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import retrofit2.HttpException
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

internal data class ResolvedUploadMedia(
    val filename: String,
    val mimeType: String,
    val totalSize: Long
)

internal interface UploadMediaReader {
    fun resolveInfo(sourceKey: String, mediaType: String, explicitFilename: String?, explicitMimeType: String?): ResolvedUploadMedia
    fun openStream(sourceKey: String): InputStream
}

internal class ContentResolverUploadReader(private val context: Context) : UploadMediaReader {
    override fun resolveInfo(sourceKey: String, mediaType: String, explicitFilename: String?, explicitMimeType: String?): ResolvedUploadMedia {
        val uri = Uri.parse(sourceKey)
        val resolver = context.contentResolver
        val rawMime = explicitMimeType ?: resolver.getType(uri) ?: when (mediaType) {
            "image" -> "image/jpeg"
            "audio" -> "audio/mp4"
            else -> "video/mp4"
        }
        var rawFilename = explicitFilename?.takeIf { it.isNotBlank() }
        var totalSize = -1L
        if ("content".equals(uri.scheme, ignoreCase = true)) {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                    val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
                    if (nameIdx >= 0 && rawFilename.isNullOrBlank()) {
                        rawFilename = cursor.getString(nameIdx)
                    }
                    if (sizeIdx >= 0) {
                        totalSize = cursor.getLong(sizeIdx)
                    }
                }
            }
        } else if (rawFilename.isNullOrBlank()) {
            rawFilename = uri.lastPathSegment?.substringAfterLast('/')
        }
        val filename = ChunkedUploadManager.ensureFilenameExtension(
            candidate = rawFilename ?: "media_${System.currentTimeMillis()}",
            mimeType = rawMime,
            mediaType = mediaType
        )
        return ResolvedUploadMedia(filename, rawMime, totalSize)
    }

    override fun openStream(sourceKey: String): InputStream {
        val uri = Uri.parse(sourceKey)
        return context.contentResolver.openInputStream(uri)
            ?: throw UploadFatalException("Cannot read selected file URI")
    }
}

/**
 * Resumable chunked streaming uploader that guarantees at-most-once upload semantics per file,
 * preserves extensions across content:// and staged file:// URIs, recovers lost /complete confirmations,
 * and persists confirmed media IDs in Room checkpoints.
 */
@Singleton
class ChunkedUploadManager internal constructor(
    private val api: AvStudioApi,
    private val dao: ProjectCacheDao,
    private val reader: UploadMediaReader
) {
    @Inject
    constructor(
        @ApplicationContext context: Context,
        api: AvStudioApi,
        dao: ProjectCacheDao
    ) : this(api, dao, ContentResolverUploadReader(context))

    suspend fun uploadMediaResumable(
        projectId: String,
        uri: Uri,
        mediaType: String,
        explicitFilename: String? = null,
        explicitMimeType: String? = null,
        workerId: String? = null,
        onStage: (state: ProcessingPipelineState, progress: Float) -> Unit = { _, _ -> },
        onProgress: (Float) -> Unit
    ): SourceMediaDto = uploadMediaWithSourceKey(
        projectId = projectId,
        sourceKey = uri.toString(),
        mediaType = mediaType,
        explicitFilename = explicitFilename,
        explicitMimeType = explicitMimeType,
        workerId = workerId,
        onStage = onStage,
        onProgress = onProgress
    )

    internal suspend fun uploadMediaWithSourceKey(
        projectId: String,
        sourceKey: String,
        mediaType: String,
        explicitFilename: String? = null,
        explicitMimeType: String? = null,
        workerId: String? = null,
        onStage: (state: ProcessingPipelineState, progress: Float) -> Unit = { _, _ -> },
        onProgress: (Float) -> Unit
    ): SourceMediaDto = withContext(Dispatchers.IO) {
        val resolved = reader.resolveInfo(sourceKey, mediaType, explicitFilename, explicitMimeType)
        val rawMime = resolved.mimeType
        val filename = resolved.filename
        var totalSize = resolved.totalSize

        onStage(ProcessingPipelineState.PREPARING, 0f)

        // Compute SHA-256 streaming in 256 KB buffer
        val digest = MessageDigest.getInstance("SHA-256")
        var measuredSize = 0L
        reader.openStream(sourceKey).use { stream ->
            val buf = ByteArray(256 * 1024)
            while (true) {
                val r = stream.read(buf)
                if (r <= 0) break
                digest.update(buf, 0, r)
                measuredSize += r
            }
        }

        if (totalSize <= 0L) totalSize = measuredSize
        if (totalSize <= 0L) throw UploadFatalException("Selected media file is empty ($filename)")
        val sha256 = digest.digest().joinToString("") { "%02x".format(it) }

        // 1. Reuse already-confirmed local checkpoint -> server SourceMedia (NEVER re-upload)
        val existingCheckpoint = dao.getCheckpointBySha(projectId, sha256, mediaType)
        if (existingCheckpoint != null && existingCheckpoint.completed && !existingCheckpoint.mediaId.isNullOrBlank()) {
            val serverMedia = runCatching {
                api.listProjectMedia(projectId).firstOrNull {
                    it.id == existingCheckpoint.mediaId || it.sha256Checksum.equals(sha256, ignoreCase = true)
                }
            }.getOrNull()
            if (serverMedia != null) {
                UploadDiagnostics.log(
                    event = "upload_reused_checkpoint",
                    projectId = projectId,
                    uploadSessionId = existingCheckpoint.uploadId,
                    workerId = workerId,
                    mediaId = serverMedia.id,
                    bytesTransferred = 0L,
                    stateChange = "PREPARING->UPLOADED",
                    transmissionCount = 0
                )
                onProgress(1f)
                onStage(ProcessingPipelineState.UPLOADED, 1f)
                return@withContext serverMedia
            }
        }

        val chunkSize = 1024 * 1024 // 1 MB safe for 8 GB devices
        val totalChunks = ((totalSize + chunkSize - 1) / chunkSize).toInt().coerceAtLeast(1)

        // 2. Check existing upload session on server BEFORE creating a new session (recover lost confirmation!)
        var sessionDto: UploadSessionDto? = null
        if (existingCheckpoint?.uploadId != null) {
            val existingStatus = runCatching { api.getUploadStatus(existingCheckpoint.uploadId) }.getOrNull()
            if (existingStatus != null) {
                if (existingStatus.status == "completed" && existingStatus.media != null) {
                    val media = existingStatus.media!!
                    persistCompletedCheckpoint(
                        existingCheckpoint.localId, projectId, sourceKey, mediaType, filename, rawMime,
                        totalSize, existingStatus.uploadId, sha256, totalChunks, media.id
                    )
                    UploadDiagnostics.log(
                        event = "upload_recovered_from_status",
                        projectId = projectId,
                        uploadSessionId = existingStatus.uploadId,
                        workerId = workerId,
                        mediaId = media.id,
                        bytesTransferred = 0L,
                        stateChange = "CONFIRMING_UPLOAD->UPLOADED",
                        transmissionCount = 0
                    )
                    onProgress(1f)
                    onStage(ProcessingPipelineState.UPLOADED, 1f)
                    return@withContext media
                }
                if (existingStatus.status == "active" && existingStatus.totalSizeBytes == totalSize) {
                    sessionDto = existingStatus
                }
            }
        }

        // 3. Init upload (server also deduplicates by project + sha256 + uploadId)
        val initRes = sessionDto ?: api.initChunkedUpload(
            InitUploadDto(
                projectId = projectId,
                mediaType = mediaType,
                filename = filename,
                mimeType = rawMime,
                totalSizeBytes = totalSize,
                chunkSizeBytes = chunkSize,
                expectedSha256 = sha256,
                uploadId = existingCheckpoint?.uploadId
            )
        )

        val localCheckpointId = existingCheckpoint?.localId ?: UUID.randomUUID().toString()
        if (initRes.status == "completed" && initRes.media != null) {
            val media = initRes.media!!
            persistCompletedCheckpoint(
                localCheckpointId, projectId, sourceKey, mediaType, filename, rawMime,
                totalSize, initRes.uploadId, sha256, totalChunks, media.id
            )
            UploadDiagnostics.log(
                event = "upload_deduplicated_by_server",
                projectId = projectId,
                uploadSessionId = initRes.uploadId,
                workerId = workerId,
                mediaId = media.id,
                bytesTransferred = 0L,
                stateChange = "PREPARING->UPLOADED",
                transmissionCount = 0
            )
            onProgress(1f)
            onStage(ProcessingPipelineState.UPLOADED, 1f)
            return@withContext media
        }

        var attemptCount = (existingCheckpoint?.attemptCount ?: 0) + 1
        dao.upsertUploadCheckpoint(
            UploadCheckpointEntity(
                localId = localCheckpointId,
                projectId = projectId,
                uriString = sourceKey,
                mediaType = mediaType,
                filename = filename,
                mimeType = rawMime,
                totalBytes = totalSize,
                uploadId = initRes.uploadId,
                sha256 = sha256,
                completed = false,
                mediaId = null,
                lastUploadedChunk = initRes.receivedChunks.maxOrNull() ?: 0,
                totalChunks = totalChunks,
                state = ProcessingPipelineState.UPLOADING.name,
                attemptCount = attemptCount,
                updatedAtEpochMs = System.currentTimeMillis()
            )
        )

        val alreadySent = initRes.receivedChunks.toMutableSet()
        var bytesTransferredNow = 0L
        var transmissionCount = 0

        UploadDiagnostics.log(
            event = "upload_session_active",
            projectId = projectId,
            uploadSessionId = initRes.uploadId,
            workerId = workerId,
            attempt = attemptCount,
            bytesTransferred = initRes.receivedBytes,
            stateChange = "PREPARING->UPLOADING"
        )

        val initialFrac = (alreadySent.size.toFloat() / totalChunks.toFloat()).coerceIn(0f, 0.99f)
        onProgress(initialFrac)
        onStage(ProcessingPipelineState.UPLOADING, initialFrac)

        // 4. Transfer ONLY unconfirmed chunks, with per-chunk recoverable retry + status check
        reader.openStream(sourceKey).use { stream ->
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
                    val chunkBytes = buf.copyOf(offset)
                    uploadChunkWithRecoverableRetries(
                        projectId = projectId,
                        uploadId = initRes.uploadId,
                        chunkIndex = chunkIndex,
                        filename = filename,
                        chunkBytes = chunkBytes,
                        alreadySent = alreadySent,
                        workerId = workerId
                    ) { txBytes ->
                        bytesTransferredNow += txBytes
                        transmissionCount++
                    }
                    alreadySent.add(chunkIndex)
                    dao.upsertUploadCheckpoint(
                        UploadCheckpointEntity(
                            localId = localCheckpointId,
                            projectId = projectId,
                            uriString = sourceKey,
                            mediaType = mediaType,
                            filename = filename,
                            mimeType = rawMime,
                            totalBytes = totalSize,
                            uploadId = initRes.uploadId,
                            sha256 = sha256,
                            completed = false,
                            mediaId = null,
                            lastUploadedChunk = chunkIndex + 1,
                            totalChunks = totalChunks,
                            state = ProcessingPipelineState.UPLOADING.name,
                            attemptCount = attemptCount,
                            updatedAtEpochMs = System.currentTimeMillis()
                        )
                    )
                }
                chunkIndex++
                val frac = (chunkIndex.toFloat() / totalChunks.toFloat()).coerceIn(0f, 1f)
                onProgress(frac)
                onStage(ProcessingPipelineState.UPLOADING, frac)
            }
        }

        // 5. Confirm upload with lost-response recovery (maximum 3 confirmation attempts)
        dao.upsertUploadCheckpoint(
            UploadCheckpointEntity(
                localId = localCheckpointId,
                projectId = projectId,
                uriString = sourceKey,
                mediaType = mediaType,
                filename = filename,
                mimeType = rawMime,
                totalBytes = totalSize,
                uploadId = initRes.uploadId,
                sha256 = sha256,
                completed = false,
                mediaId = null,
                lastUploadedChunk = totalChunks,
                totalChunks = totalChunks,
                state = ProcessingPipelineState.CONFIRMING_UPLOAD.name,
                attemptCount = attemptCount,
                updatedAtEpochMs = System.currentTimeMillis()
            )
        )
        onStage(ProcessingPipelineState.CONFIRMING_UPLOAD, 1f)

        val completed = confirmUploadWithRecovery(projectId, initRes.uploadId, workerId)

        persistCompletedCheckpoint(
            localCheckpointId, projectId, sourceKey, mediaType, filename, rawMime,
            totalSize, initRes.uploadId, sha256, totalChunks, completed.id
        )
        UploadDiagnostics.log(
            event = "upload_confirmed",
            projectId = projectId,
            uploadSessionId = initRes.uploadId,
            workerId = workerId,
            mediaId = completed.id,
            attempt = attemptCount,
            bytesTransferred = bytesTransferredNow,
            httpStatus = 200,
            stateChange = "CONFIRMING_UPLOAD->UPLOADED",
            transmissionCount = transmissionCount
        )
        onProgress(1f)
        onStage(ProcessingPipelineState.UPLOADED, 1f)
        completed
    }

    private suspend fun uploadChunkWithRecoverableRetries(
        projectId: String,
        uploadId: String,
        chunkIndex: Int,
        filename: String,
        chunkBytes: ByteArray,
        alreadySent: MutableSet<Int>,
        workerId: String?,
        onTransmitted: (Long) -> Unit
    ) {
        var lastError: Throwable? = null
        for (attempt in 0 until MAX_CHUNK_RETRIES) {
            if (attempt > 0) {
                val statusCheck = runCatching { api.getUploadStatus(uploadId) }.getOrNull()
                if (statusCheck != null) {
                    alreadySent.addAll(statusCheck.receivedChunks)
                    if (statusCheck.status == "completed" || statusCheck.receivedChunks.contains(chunkIndex)) {
                        return
                    }
                }
            }
            try {
                val partBody = chunkBytes.toRequestBody("application/octet-stream".toMediaTypeOrNull())
                val part = MultipartBody.Part.createFormData("file", filename, partBody)
                onTransmitted(chunkBytes.size.toLong())
                val ack = api.uploadChunk(uploadId, chunkIndex, part)
                alreadySent.addAll(ack.receivedChunks)
                return
            } catch (ex: Throwable) {
                lastError = ex
                val code = (ex as? HttpException)?.code()
                UploadDiagnostics.log(
                    event = "chunk_upload_error",
                    projectId = projectId,
                    uploadSessionId = uploadId,
                    workerId = workerId,
                    attempt = attempt + 1,
                    httpStatus = code,
                    retryReason = if (ProcessingStateMachine.isPermanentFailure(ex)) null else (ex.message ?: "transient_chunk_error"),
                    failureReason = ex.message
                )
                if (ProcessingStateMachine.isPermanentFailure(ex) || attempt == MAX_CHUNK_RETRIES - 1) {
                    if (ProcessingStateMachine.isPermanentFailure(ex)) {
                        throw UploadFatalException(ProcessingStateMachine.friendlyErrorMessage(ex), ex)
                    }
                    throw ex
                }
                delay(1500L * (1 shl attempt))
            }
        }
        throw (lastError ?: IOException("Chunk $chunkIndex failed after $MAX_CHUNK_RETRIES attempts"))
    }

    private suspend fun confirmUploadWithRecovery(
        projectId: String,
        uploadId: String,
        workerId: String?
    ): SourceMediaDto {
        var lastError: Throwable? = null
        for (attempt in 0 until MAX_CHUNK_RETRIES) {
            try {
                return api.completeChunkedUpload(uploadId)
            } catch (ex: Throwable) {
                lastError = ex
                val code = (ex as? HttpException)?.code()
                // Check server upload status BEFORE retrying /complete in case the response was lost after commit
                val checked = runCatching { api.getUploadStatus(uploadId) }.getOrNull()
                if (checked?.status == "completed" && checked.media != null) {
                    UploadDiagnostics.log(
                        event = "upload_confirm_recovered",
                        projectId = projectId,
                        uploadSessionId = uploadId,
                        workerId = workerId,
                        mediaId = checked.media!!.id,
                        attempt = attempt + 1,
                        httpStatus = 200,
                        stateChange = "CONFIRMING_UPLOAD->UPLOADED"
                    )
                    return checked.media!!
                }
                UploadDiagnostics.log(
                    event = "upload_confirm_error",
                    projectId = projectId,
                    uploadSessionId = uploadId,
                    workerId = workerId,
                    attempt = attempt + 1,
                    httpStatus = code,
                    failureReason = ex.message
                )
                if (ProcessingStateMachine.isPermanentFailure(ex) || attempt == MAX_CHUNK_RETRIES - 1) {
                    if (ProcessingStateMachine.isPermanentFailure(ex)) {
                        throw UploadFatalException(ProcessingStateMachine.friendlyErrorMessage(ex), ex)
                    }
                    throw ex
                }
                delay(2000L * (1 shl attempt))
            }
        }
        throw (lastError ?: IOException("Upload confirmation failed after $MAX_CHUNK_RETRIES attempts"))
    }

    private suspend fun persistCompletedCheckpoint(
        localId: String,
        projectId: String,
        sourceKey: String,
        mediaType: String,
        filename: String,
        mimeType: String,
        totalSize: Long,
        uploadId: String,
        sha256: String,
        totalChunks: Int,
        mediaId: String
    ) {
        dao.upsertUploadCheckpoint(
            UploadCheckpointEntity(
                localId = localId,
                projectId = projectId,
                uriString = sourceKey,
                mediaType = mediaType,
                filename = filename,
                mimeType = mimeType,
                totalBytes = totalSize,
                uploadId = uploadId,
                sha256 = sha256,
                completed = true,
                mediaId = mediaId,
                lastUploadedChunk = totalChunks,
                totalChunks = totalChunks,
                state = ProcessingPipelineState.UPLOADED.name,
                attemptCount = 1,
                updatedAtEpochMs = System.currentTimeMillis()
            )
        )
    }

    companion object {
        const val MAX_CHUNK_RETRIES = 3

        internal fun ensureFilenameExtension(candidate: String, mimeType: String, mediaType: String): String {
            val clean = candidate.trim().ifBlank { "media_${System.currentTimeMillis()}" }
                .replace(Regex("[^A-Za-z0-9._-]+"), "_")
            val allowedByType = when (mediaType) {
                "image" -> setOf("png", "jpg", "jpeg", "webp")
                "audio" -> setOf("mp3", "wav", "aac", "m4a", "ogg", "flac")
                "reference_video" -> setOf("mp4", "mov", "mkv", "webm", "m4v")
                else -> setOf("mp4", "mov", "mkv", "webm", "m4v", "avi")
            }
            val existingExt = clean.substringAfterLast('.', "").lowercase()
            if (existingExt.isNotBlank() && allowedByType.contains(existingExt)) {
                return clean
            }
            val extFromMime = when (mimeType.lowercase().substringBefore(';').trim()) {
                "video/mp4" -> "mp4"
                "video/quicktime" -> "mov"
                "video/webm" -> "webm"
                "video/x-matroska" -> "mkv"
                "video/x-msvideo" -> "avi"
                "image/png" -> "png"
                "image/webp" -> "webp"
                "image/jpeg", "image/jpg" -> "jpg"
                "audio/wav", "audio/x-wav" -> "wav"
                "audio/mpeg", "audio/mp3" -> "mp3"
                "audio/aac" -> "aac"
                "audio/ogg" -> "ogg"
                "audio/flac" -> "flac"
                "audio/mp4", "audio/m4a" -> "m4a"
                else -> when (mediaType) {
                    "image" -> "jpg"
                    "audio" -> "m4a"
                    else -> "mp4"
                }
            }
            val base = if (existingExt.isBlank()) clean else clean.substringBeforeLast('.')
            return "$base.$extFromMime"
        }
    }
}
