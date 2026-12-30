package com.avstudio.app

import com.avstudio.app.data.*
import com.avstudio.app.data.local.*
import com.avstudio.core.model.*
import com.avstudio.core.network.AvStudioApi
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.lang.reflect.Proxy
import java.util.UUID

class ChunkedUploadAndRecoveryUnitTest {

    private class InMemoryDao : ProjectCacheDao {
        private val checkpoints = linkedMapOf<String, UploadCheckpointEntity>()
        private val jobs = linkedMapOf<String, ActiveJobEntity>()
        private val pending = linkedMapOf<String, PendingUploadJobEntity>()
        private val jobsFlow = MutableStateFlow<List<ActiveJobEntity>>(emptyList())
        private val pendingFlow = MutableStateFlow<PendingUploadJobEntity?>(null)

        override fun observeProjects(): Flow<List<CachedProjectEntity>> = MutableStateFlow(emptyList())
        override suspend fun upsertProjects(items: List<CachedProjectEntity>) {}
        override suspend fun deleteProject(id: String) {}
        override fun observeRunningJobs(): Flow<List<ActiveJobEntity>> = jobsFlow
        override suspend fun upsertJob(job: ActiveJobEntity) {
            jobs[job.jobId] = job
            jobsFlow.value = jobs.values.toList()
        }
        override suspend fun getPendingUploads(projectId: String): List<UploadCheckpointEntity> =
            checkpoints.values.filter { it.projectId == projectId && !it.completed }
        override suspend fun getCheckpointBySha(projectId: String, sha256: String, mediaType: String): UploadCheckpointEntity? =
            checkpoints.values.lastOrNull { it.projectId == projectId && it.sha256 == sha256 && it.mediaType == mediaType }
        override suspend fun getCompletedUploadsForProject(projectId: String): List<UploadCheckpointEntity> =
            checkpoints.values.filter { it.projectId == projectId && it.completed }
        override suspend fun upsertUploadCheckpoint(item: UploadCheckpointEntity) {
            checkpoints[item.localId] = item
        }
        override suspend fun deleteProjectJobs(id: String) {
            jobs.entries.removeIf { it.value.projectId == id }
        }
        override suspend fun deleteUploadCheckpoints(id: String) {
            checkpoints.entries.removeIf { it.value.projectId == id }
        }
        override suspend fun clearProjects() {}
        override suspend fun clearJobs() { jobs.clear() }
        override suspend fun clearUploadCheckpoints() { checkpoints.clear() }
        override suspend fun deletePendingUploadsForProject(id: String) { pending.entries.removeIf { it.value.projectId == id } }
        override suspend fun clearPendingUploads() { pending.clear() }
        override suspend fun upsertPendingUploadJob(job: PendingUploadJobEntity) {
            pending[job.workId] = job
            pendingFlow.value = job
        }
        override fun observePendingUploadForProject(projectId: String): Flow<PendingUploadJobEntity?> = pendingFlow
        override suspend fun getPendingUploadJob(workId: String): PendingUploadJobEntity? = pending[workId]
        override suspend fun getLatestPendingUploadForProject(projectId: String): PendingUploadJobEntity? =
            pending.values.lastOrNull { it.projectId == projectId }
        override suspend fun listActivePendingUploadJobs(): List<PendingUploadJobEntity> = pending.values.toList()
        override suspend fun updatePendingUploadStatus(workId: String, status: String, state: String, updatedAt: Long) {}
        override suspend fun updatePendingUploadDetails(
            workId: String,
            status: String,
            state: String,
            confirmedMediaIdsJson: String,
            editingJobId: String?,
            retryCount: Int,
            errorMessage: String?,
            canRetryEditOnly: Boolean,
            updatedAt: Long
        ) {}
    }

    private fun fakeReader(bytes: ByteArray, name: String): UploadMediaReader = object : UploadMediaReader {
        override fun resolveInfo(sourceKey: String, mediaType: String, explicitFilename: String?, explicitMimeType: String?): ResolvedUploadMedia {
            return ResolvedUploadMedia(
                ChunkedUploadManager.ensureFilenameExtension(explicitFilename ?: name, explicitMimeType ?: "video/mp4", mediaType),
                explicitMimeType ?: "video/mp4",
                bytes.size.toLong()
            )
        }
        override fun openStream(sourceKey: String): InputStream = ByteArrayInputStream(bytes)
    }

    private fun proxyApi(
        onInit: (InitUploadDto) -> UploadSessionDto,
        onStatus: (String) -> UploadSessionDto,
        onChunk: (String, Int) -> UploadSessionDto,
        onComplete: (String) -> SourceMediaDto,
        onListMedia: (String) -> List<SourceMediaDto> = { emptyList() }
    ): AvStudioApi {
        return Proxy.newProxyInstance(
            AvStudioApi::class.java.classLoader,
            arrayOf(AvStudioApi::class.java)
        ) { _, method, args ->
            when (method.name) {
                "initChunkedUpload" -> onInit(args!![0] as InitUploadDto)
                "getUploadStatus" -> onStatus(args!![0] as String)
                "uploadChunk" -> onChunk(args!![0] as String, (args[1] as Int))
                "completeChunkedUpload" -> onComplete(args!![0] as String)
                "listProjectMedia" -> onListMedia(args!![0] as String)
                else -> error("Unexpected API call: ${method.name}")
            }
        } as AvStudioApi
    }

    @Test
    fun `upload recovers lost confirmation and never uploads a second time`() = runBlocking {
        val payload = ByteArray(1_500_000) { (it % 127).toByte() } // 2 chunks (1MB + ~476KB)
        val dao = InMemoryDao()
        var initCalls = 0
        var chunkCalls = 0
        var completeCalls = 0
        val createdMedia = mutableListOf<SourceMediaDto>()
        val chunksReceived = mutableSetOf<Int>()
        var uploadCompletedOnServer = false

        val api = proxyApi(
            onInit = { req ->
                initCalls++
                UploadSessionDto("up-1", "active", 0L, req.totalSizeBytes, chunksReceived.sorted())
            },
            onStatus = { uid ->
                UploadSessionDto(
                    uploadId = uid,
                    status = if (uploadCompletedOnServer) "completed" else "active",
                    receivedBytes = payload.size.toLong(),
                    totalSizeBytes = payload.size.toLong(),
                    receivedChunks = chunksReceived.sorted(),
                    sourceMediaId = if (uploadCompletedOnServer) "media-1" else null,
                    media = createdMedia.firstOrNull()
                )
            },
            onChunk = { uid, idx ->
                chunkCalls++
                chunksReceived.add(idx)
                UploadSessionDto(uid, "active", payload.size.toLong(), payload.size.toLong(), chunksReceived.sorted())
            },
            onComplete = { uid ->
                completeCalls++
                // Commit on server first time, then simulate dropped HTTP response!
                val m = SourceMediaDto(
                    id = "media-1",
                    projectId = "proj-1",
                    mediaType = "video",
                    originalFilename = "sample.mp4",
                    mimeType = "video/mp4",
                    fileSizeBytes = payload.size.toLong(),
                    sha256Checksum = createdMedia.firstOrNull()?.sha256Checksum ?: "dummy"
                )
                if (createdMedia.isEmpty()) {
                    createdMedia.add(m)
                    uploadCompletedOnServer = true
                    throw IOException("Simulated dropped response after server commit")
                }
                m
            },
            onListMedia = { createdMedia }
        )

        val uploader = ChunkedUploadManager(api, dao, fakeReader(payload, "media_0_raw"))
        val statesSeen = mutableListOf<ProcessingPipelineState>()

        val firstResult = uploader.uploadMediaWithSourceKey(
            projectId = "proj-1",
            sourceKey = "file:///dummy",
            mediaType = "video",
            onStage = { st, _ -> statesSeen.add(st) }
        ) {}

        assertEquals("media-1", firstResult.id)
        // Uploaded 2 chunks ONCE; recovered from getUploadStatus without calling /complete again!
        assertEquals(1, initCalls)
        assertEquals(2, chunkCalls)
        assertEquals(1, completeCalls)
        assertTrue(statesSeen.contains(ProcessingPipelineState.UPLOADED))

        // Second invocation for same video: reuses confirmed checkpoint, ZERO server upload chunks!
        val secondResult = uploader.uploadMediaWithSourceKey(
            projectId = "proj-1",
            sourceKey = "file:///dummy",
            mediaType = "video"
        ) {}
        assertEquals("media-1", secondResult.id)
        assertEquals(1, initCalls)
        assertEquals(2, chunkCalls)
    }

    @Test
    fun `permanent HTTP 400 stops immediately without retry loop`() = runBlocking {
        val payload = ByteArray(100_000) { 1 }
        val dao = InMemoryDao()
        var chunkCalls = 0
        var completeCalls = 0
        val api = proxyApi(
            onInit = { req -> UploadSessionDto("up-bad", "active", 0L, req.totalSizeBytes, emptyList()) },
            onStatus = { uid -> UploadSessionDto(uid, "active", payload.size.toLong(), payload.size.toLong(), listOf(0)) },
            onChunk = { uid, idx ->
                chunkCalls++
                UploadSessionDto(uid, "active", payload.size.toLong(), payload.size.toLong(), listOf(idx))
            },
            onComplete = {
                completeCalls++
                throw HttpException(Response.error<String>(400, "{\"detail\":\"Invalid container\"}".toResponseBody("application/json".toMediaType())))
            }
        )
        val uploader = ChunkedUploadManager(api, dao, fakeReader(payload, "clip.mp4"))
        try {
            uploader.uploadMediaWithSourceKey("proj-bad", "file:///bad", "video") {}
            fail("Expected UploadFatalException on HTTP 400")
        } catch (ex: UploadFatalException) {
            assertTrue(ex.message!!.contains("Invalid container"))
        }
        assertEquals(1, chunkCalls)
        assertEquals(1, completeCalls) // ZERO retries on HTTP 400!
    }
}
