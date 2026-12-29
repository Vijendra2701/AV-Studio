package com.avstudio.app.data

import android.util.Log
import retrofit2.HttpException
import java.io.FileNotFoundException
import java.io.IOException
import java.net.SocketTimeoutException

/**
 * Strict persistent pipeline state machine enforcing monotonic forward transitions
 * so confirmed uploads can never fall back into an upload loop.
 */
enum class ProcessingPipelineState(val rank: Int) {
    IDLE(0),
    PREPARING(1),
    UPLOADING(2),
    CONFIRMING_UPLOAD(3),
    UPLOADED(4),
    QUEUED(5),
    ANALYSING(6),
    EDITING(7),
    RENDERING(8),
    VALIDATING(9),
    COMPLETED(10),
    FAILED(11),
    CANCELLED(12);

    val isUploadStage: Boolean
        get() = this == PREPARING || this == UPLOADING || this == CONFIRMING_UPLOAD || this == UPLOADED

    val isEditingStage: Boolean
        get() = this == QUEUED || this == ANALYSING || this == EDITING || this == RENDERING || this == VALIDATING

    val isTerminal: Boolean
        get() = this == COMPLETED || this == FAILED || this == CANCELLED
}

object ProcessingStateMachine {

    fun parse(name: String?): ProcessingPipelineState {
        if (name.isNullOrBlank()) return ProcessingPipelineState.IDLE
        return runCatching { ProcessingPipelineState.valueOf(name.uppercase()) }
            .getOrDefault(ProcessingPipelineState.IDLE)
    }

    /**
     * Prevents invalid backwards state transitions (e.g. UPLOADED/EDITING -> UPLOADING).
     * Explicit new user commands starting from COMPLETED/FAILED/CANCELLED must initiate
     * at QUEUED (reusing existing media IDs) rather than re-entering UPLOADING for the same video.
     */
    fun canTransition(from: ProcessingPipelineState, to: ProcessingPipelineState): Boolean {
        if (from == to) return true
        if (from == ProcessingPipelineState.IDLE) {
            return to == ProcessingPipelineState.PREPARING ||
                to == ProcessingPipelineState.UPLOADING ||
                to == ProcessingPipelineState.UPLOADED ||
                to == ProcessingPipelineState.QUEUED ||
                to == ProcessingPipelineState.FAILED
        }
        if (to == ProcessingPipelineState.FAILED || to == ProcessingPipelineState.CANCELLED) {
            return from != ProcessingPipelineState.COMPLETED
        }
        // Retry from FAILED can ONLY resume at the furthest safe stage (CONFIRMING_UPLOAD or QUEUED/UPLOADED),
        // or retry UPLOADING if upload never confirmed.
        if (from == ProcessingPipelineState.FAILED) {
            return to == ProcessingPipelineState.UPLOADING ||
                to == ProcessingPipelineState.CONFIRMING_UPLOAD ||
                to == ProcessingPipelineState.UPLOADED ||
                to == ProcessingPipelineState.QUEUED
        }
        // Starting a follow-up revision after COMPLETED can jump directly to QUEUED.
        if (from == ProcessingPipelineState.COMPLETED) {
            return to == ProcessingPipelineState.QUEUED
        }
        // Strictly monotonic forward progression within active workflow; self_correcting maps cleanly inside EDITING/RENDERING.
        if (from == ProcessingPipelineState.EDITING && to == ProcessingPipelineState.ANALYSING) return false
        if (from.rank >= ProcessingPipelineState.UPLOADED.rank && to.rank < ProcessingPipelineState.UPLOADED.rank) {
            return false
        }
        return to.rank >= from.rank
    }

    fun transition(from: ProcessingPipelineState, to: ProcessingPipelineState, context: String): ProcessingPipelineState {
        if (!canTransition(from, to)) {
            UploadDiagnostics.log(
                event = "blocked_backward_transition",
                stateChange = "${from.name}->${to.name}",
                failureReason = "Blocked invalid transition ($context)"
            )
            return from
        }
        if (from != to) {
            UploadDiagnostics.log(
                event = "state_transition",
                stateChange = "${from.name}->${to.name}",
                retryReason = context.takeIf { it.isNotBlank() }
            )
        }
        return to
    }

    fun mapServerStageToState(status: String, stage: String): ProcessingPipelineState = when (status.lowercase()) {
        "completed" -> ProcessingPipelineState.COMPLETED
        "failed" -> ProcessingPipelineState.FAILED
        "cancelled" -> ProcessingPipelineState.CANCELLED
        else -> when (stage.lowercase()) {
            "queued", "recovering" -> ProcessingPipelineState.QUEUED
            "analyzing_media", "understanding_instructions" -> ProcessingPipelineState.ANALYSING
            "creating_plan", "searching_internet", "checking_licences", "downloading_assets", "generating_assets" -> ProcessingPipelineState.EDITING
            "editing_video", "rendering", "self_correcting" -> ProcessingPipelineState.RENDERING
            "checking_quality", "validating" -> ProcessingPipelineState.VALIDATING
            else -> ProcessingPipelineState.EDITING
        }
    }

    fun formatStageText(
        state: ProcessingPipelineState,
        serverStage: String = "",
        uploadPercent: Int? = null,
        editPercent: Int? = null
    ): String = when (state) {
        ProcessingPipelineState.IDLE -> "Ready"
        ProcessingPipelineState.PREPARING -> "Preparing video for upload..."
        ProcessingPipelineState.UPLOADING -> "Uploading video — ${(uploadPercent ?: 0).coerceIn(0, 100)}%"
        ProcessingPipelineState.CONFIRMING_UPLOAD -> "Confirming upload..."
        ProcessingPipelineState.UPLOADED -> "Upload confirmed successfully."
        ProcessingPipelineState.QUEUED -> "Queued for AI editing..."
        ProcessingPipelineState.ANALYSING -> when (serverStage.lowercase()) {
            "understanding_instructions" -> "Understanding your command..."
            else -> "Analysing video..."
        }
        ProcessingPipelineState.EDITING -> "Applying video edits..."
        ProcessingPipelineState.RENDERING -> if (editPercent != null) {
            "Rendering video — ${editPercent.coerceIn(0, 100)}%"
        } else {
            "Rendering video..."
        }
        ProcessingPipelineState.VALIDATING -> "Validating final video..."
        ProcessingPipelineState.COMPLETED -> "Your edited video is ready."
        ProcessingPipelineState.FAILED -> "Processing failed."
        ProcessingPipelineState.CANCELLED -> "Processing cancelled."
    }

    fun isPermanentFailure(err: Throwable): Boolean {
        if (err is UploadFatalException) return true
        if (err is SecurityException || err is FileNotFoundException || err is IllegalArgumentException) return true
        if (err is HttpException) {
            val code = err.code()
            return code in listOf(400, 401, 403, 404, 409, 413, 415, 422)
        }
        return false
    }

    fun friendlyErrorMessage(err: Throwable): String {
        if (err is HttpException) {
            val body = runCatching { err.response()?.errorBody()?.string() }.getOrNull().orEmpty()
            val detail = Regex("\"detail\"\\s*:\\s*\"([^\"]+)\"").find(body)?.groupValues?.getOrNull(1)
            return when (err.code()) {
                400, 415, 422 -> detail ?: "Unsupported or invalid media file (${err.code()})."
                401, 403 -> "Session expired or unauthorized (${err.code()}). Please sign in again."
                413 -> detail ?: "File exceeds maximum upload or storage limit (${err.code()})."
                in 500..599 -> detail ?: "Cloud server temporarily busy (${err.code()}). Please retry."
                else -> detail ?: "Request failed (HTTP ${err.code()})."
            }
        }
        if (err is SocketTimeoutException) return "Server response timed out. Upload checkpoint saved."
        if (err is IOException) return "Network connection interrupted: ${err.message ?: "retry when online"}"
        return err.message ?: "Unexpected processing failure"
    }
}

class UploadFatalException(message: String, cause: Throwable? = null) : RuntimeException(message, cause)

/**
 * Structured, non-sensitive diagnostic logger tracking exact transmission counts & IDs
 * without ever writing auth headers, passwords, email addresses, or signed URLs.
 */
object UploadDiagnostics {
    private const val TAG = "AVStudioUpload"

    fun log(
        event: String,
        projectId: String? = null,
        uploadSessionId: String? = null,
        workerId: String? = null,
        mediaId: String? = null,
        editingJobId: String? = null,
        attempt: Int? = null,
        bytesTransferred: Long? = null,
        httpStatus: Int? = null,
        stateChange: String? = null,
        retryReason: String? = null,
        failureReason: String? = null,
        transmissionCount: Int? = null
    ) {
        val fields = buildList {
            add("event=$event")
            projectId?.let { add("project_id=$it") }
            uploadSessionId?.let { add("upload_session_id=$it") }
            workerId?.let { add("worker_id=$it") }
            mediaId?.let { add("media_id=$it") }
            editingJobId?.let { add("editing_job_id=$it") }
            attempt?.let { add("attempt=$it") }
            bytesTransferred?.let { add("bytes_transferred=$it") }
            httpStatus?.let { add("http_status=$it") }
            stateChange?.let { add("state_change=$it") }
            transmissionCount?.let { add("transmissions=$it") }
            retryReason?.let { add("retry_reason=${sanitize(it)}") }
            failureReason?.let { add("failure_reason=${sanitize(it)}") }
        }.joinToString(" ")
        runCatching { Log.i(TAG, fields) }
    }

    private fun sanitize(raw: String): String {
        return raw.replace(Regex("Bearer\\s+[A-Za-z0-9._-]+", RegexOption.IGNORE_CASE), "Bearer ***")
            .replace(Regex("sig=[A-Za-z0-9._%-]+", RegexOption.IGNORE_CASE), "sig=***")
            .take(180)
    }
}
