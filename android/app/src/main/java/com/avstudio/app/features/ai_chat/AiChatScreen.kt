package com.avstudio.app.features.ai_chat

import android.Manifest
import android.content.pm.PackageManager
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.avstudio.app.*
import com.avstudio.app.data.ProcessingPipelineState
import com.avstudio.app.data.ProcessingStateMachine
import com.avstudio.core.model.ConversationMessageDto
import com.avstudio.core.model.ProcessingJobDto
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletPrimary

private fun friendlyStageLabel(stage: String): String = when (stage) {
    "queued" -> "Queued for AI editing..."
    "analyzing_media" -> "Analysing video..."
    "understanding_instructions" -> "Understanding your command..."
    "searching_internet", "checking_licences", "downloading_assets", "creating_plan", "generating_assets" -> "Applying video edits..."
    "editing_video", "self_correcting" -> "Rendering video..."
    "checking_quality" -> "Validating final video..."
    "completed" -> "Your edited video is ready."
    else -> stage.replace('_', ' ').replaceFirstChar { it.uppercase() }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class)
@Composable
fun AiChatScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onSendInstruction: (String, String, Uri?, InternetMediaOptions, String) -> Unit,
    onOpenPreview: () -> Unit,
    onOpenExport: () -> Unit,
    onRestoreVersion: (String) -> Unit,
    onUndo: () -> Unit,
    onRedo: () -> Unit,
    onRestoreOriginal: () -> Unit,
    onDuplicateProject: () -> Unit,
    onCancelJob: () -> Unit,
    onRetryJob: () -> Unit,
    onStartVoiceRecord: () -> Unit,
    onStopVoiceRecord: () -> Unit,
    onUpdateVoiceDraft: (String) -> Unit,
    onStabilizationModeChange: (String) -> Unit = {},
    onQualityModeChange: (String) -> Unit = {},
    onClearSelectedTimestamps: () -> Unit = {}
) {
    val context = LocalContext.current
    var commandText by remember { mutableStateOf("") }
    var choice by remember(state.activeProject?.id) { mutableStateOf("") }
    var song by remember(state.activeProject?.id) { mutableStateOf<Uri?>(null) }
    var internetOptions by remember(state.activeProject?.id) { mutableStateOf(InternetMediaOptions()) }

    val listState = rememberLazyListState()
    val focusRequester = remember { FocusRequester() }
    val bringCommandIntoView = remember { BringIntoViewRequester() }
    var commandFocused by remember { mutableStateOf(false) }
    val imeBottom = WindowInsets.ime.getBottom(LocalDensity.current)

    LaunchedEffect(commandFocused, imeBottom, state.conversation.size) {
        if (commandFocused || imeBottom > 0) {
            withFrameNanos { }
            bringCommandIntoView.bringIntoView()
            if (state.conversation.isNotEmpty()) {
                listState.animateScrollToItem(state.conversation.size)
            }
        }
    }

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            song = uri
            choice = "song"
        }
    }
    val hasLocalAudio = song != null || state.projectMedia.any { it.mediaType == "audio" }
    val missingSong = choice == "song" && !hasLocalAudio && !internetOptions.autoSearchInternet
    val activeVersion = state.projectVersions.firstOrNull { it.id == state.activeProject?.activeVersionId }
        ?: state.projectVersions.firstOrNull()

    LaunchedEffect(state.voiceTranscriptDraft) {
        if (state.voiceTranscriptDraft.isNotBlank()) {
            commandText = state.voiceTranscriptDraft
        }
    }

    val micPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) onStartVoiceRecord()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Column {
                        Text(state.activeProject?.title ?: "AI Editing Studio", style = MaterialTheme.typography.titleMedium)
                        Text(
                            state.activeProject?.let { "${it.targetPlatform} • ${it.aspectRatio}" } ?: "",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } },
                actions = {
                    if (activeVersion != null) {
                        IconButton(onClick = onOpenPreview) { Icon(Icons.Default.PlayCircle, "Preview") }
                        IconButton(onClick = onOpenExport) { Icon(Icons.Default.Download, "Export") }
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .consumeWindowInsets(padding)
                .navigationBarsPadding()
                .imePadding()
        ) {
            val job = state.activeJob
            val pState = state.pipelineState
            val running = pState.isUploadStage || pState.isEditingStage || job?.status == "running" || job?.status == "queued"
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                item {
                    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        if (pState.isUploadStage) {
                            UploadStageProgressCard(
                                state = pState,
                                uploadProgress = state.uploadProgress ?: 0f,
                                statusText = state.uploadStatusText
                            )
                        } else if (job != null && (job.status == "queued" || job.status == "running" || job.status == "failed")) {
                            ProcessingProgressCard(
                                job = job,
                                canRetryEditOnly = state.canRetryEditOnly || state.projectMedia.isNotEmpty(),
                                onCancel = onCancelJob,
                                onRetry = onRetryJob
                            )
                        } else if (pState == ProcessingPipelineState.FAILED) {
                            FailedPipelineCard(
                                message = state.pipelineMessage ?: state.errorBanner ?: "Processing failed",
                                canRetryEditOnly = state.canRetryEditOnly || state.projectMedia.isNotEmpty(),
                                onRetry = onRetryJob
                            )
                        }

                        if (activeVersion != null) {
                            ElevatedCard(
                                modifier = Modifier.fillMaxWidth(),
                                shape = RoundedCornerShape(16.dp)
                            ) {
                                Row(
                                    modifier = Modifier.padding(14.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.SpaceBetween
                                ) {
                                    Column(modifier = Modifier.weight(1f)) {
                                        Text(
                                            "Version ${activeVersion.versionNumber} Ready (${activeVersion.width}x${activeVersion.height})",
                                            style = MaterialTheme.typography.titleMedium
                                        )
                                        Text(
                                            if (activeVersion.originalVoicePreserved) "Original voice preserved • ${String.format("%.1fs", activeVersion.durationSeconds)}"
                                            else "Voice customized • ${String.format("%.1fs", activeVersion.durationSeconds)}",
                                            style = MaterialTheme.typography.labelMedium,
                                            color = VioletAccent
                                        )
                                    }
                                    FilledTonalButton(onClick = onOpenPreview) { Text("Preview") }
                                    Spacer(Modifier.width(6.dp))
                                    Button(onClick = onOpenExport) { Text("Export") }
                                }
                            }
                        }

                        MediaLicencesCard(licences = state.projectLicences)

                        if (state.projectVersions.size > 1) {
                            Row(
                                modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                state.projectVersions.take(5).forEach { v ->
                                    FilterChip(
                                        selected = v.id == activeVersion?.id,
                                        onClick = { onRestoreVersion(v.id) },
                                        label = { Text("v${v.versionNumber}") }
                                    )
                                }
                            }
                        }

                        if (state.projectVersions.isNotEmpty() || state.activeProject != null) {
                            Row(
                                modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                OutlinedButton(
                                    enabled = state.projectVersions.size > 1 && !running,
                                    onClick = onUndo
                                ) {
                                    Icon(Icons.Default.Undo, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text("Undo")
                                }
                                OutlinedButton(enabled = !running, onClick = onRedo) {
                                    Icon(Icons.Default.Redo, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text("Redo")
                                }
                                OutlinedButton(
                                    enabled = state.activeProject?.activeVersionId != null && !running,
                                    onClick = onRestoreOriginal
                                ) {
                                    Icon(Icons.Default.Restore, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text("Original")
                                }
                                OutlinedButton(enabled = !running && !state.isBusy, onClick = onDuplicateProject) {
                                    Icon(Icons.Default.ContentCopy, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(4.dp))
                                    Text("Duplicate")
                                }
                            }
                        }

                        state.errorBanner?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    }
                }
                items(state.conversation) { msg ->
                    ChatBubble(msg)
                }
            }

            Surface(
                tonalElevation = 3.dp,
                modifier = Modifier
                    .fillMaxWidth()
                    .bringIntoViewRequester(bringCommandIntoView)
            ) {
                Column(
                    modifier = Modifier
                        .padding(horizontal = 10.dp, vertical = 6.dp)
                        .heightIn(max = 310.dp)
                        .verticalScroll(rememberScrollState()),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    InternetMediaOptionsCard(
                        options = internetOptions,
                        onChange = { internetOptions = it },
                        defaultExpanded = false
                    )
                    VideoEnhancementControlsCard(
                        stabilizationMode = state.stabilizationMode,
                        onStabilizationChange = onStabilizationModeChange,
                        qualityMode = state.qualityEnhancementMode,
                        onQualityChange = onQualityModeChange,
                        defaultExpanded = false
                    )
                    AudioChoice(choice, { choice = it }) { picker.launch(arrayOf("audio/*")) }
                    if (state.currentPlaybackSeconds != null || state.selectedStartSeconds != null || state.selectedEndSeconds != null) {
                        val stampLabel = when {
                            state.selectedStartSeconds != null && state.selectedEndSeconds != null ->
                                "Selected range: ${formatTimestampSec(state.selectedStartSeconds)} – ${formatTimestampSec(state.selectedEndSeconds)}"
                            state.selectedStartSeconds != null ->
                                "Start timestamp: ${formatTimestampSec(state.selectedStartSeconds)}"
                            else -> "Captured playback time: ${formatTimestampSec(state.currentPlaybackSeconds)}"
                        }
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text(stampLabel, style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                            TextButton(onClick = onClearSelectedTimestamps) { Text("Clear Time") }
                        }
                    } else if (state.projectVersions.isNotEmpty()) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Text("Pause Preview at any frame to edit \"here\"", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            TextButton(onClick = onOpenPreview) { Text("Pick Timestamp") }
                        }
                    }
                    if (missingSong) {
                        Text("Attach an audio file or enable Internet search.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.labelSmall)
                    } else if (choice == "song") {
                        Text(
                            when {
                                song != null -> "New track attached"
                                hasLocalAudio -> "Using attached track"
                                else -> "AI will search verified copyright-free music online"
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = VioletAccent
                        )
                    }
                    Row(
                        modifier = Modifier.padding(bottom = 4.dp),
                        verticalAlignment = Alignment.Bottom
                    ) {
                        IconButton(onClick = {
                            if (state.isRecordingVoice) {
                                onStopVoiceRecord()
                            } else {
                                val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                                if (granted) onStartVoiceRecord() else micPermLauncher.launch(Manifest.permission.RECORD_AUDIO)
                            }
                        }) {
                            Icon(
                                if (state.isRecordingVoice) Icons.Default.StopCircle else Icons.Default.Mic,
                                contentDescription = "Voice Command",
                                tint = if (state.isRecordingVoice) MaterialTheme.colorScheme.error else VioletPrimary
                            )
                        }
                        OutlinedTextField(
                            value = commandText,
                            onValueChange = {
                                commandText = it
                                onUpdateVoiceDraft(it)
                            },
                            placeholder = { Text("Tell AI how to edit (English, Hindi, Hinglish)...") },
                            modifier = Modifier
                                .weight(1f)
                                .focusRequester(focusRequester)
                                .onFocusChanged { commandFocused = it.isFocused },
                            minLines = 1,
                            maxLines = 5
                        )
                        Spacer(Modifier.width(8.dp))
                        FilledIconButton(
                            onClick = {
                                if (commandText.isNotBlank() || choice.isNotBlank()) {
                                    val mode = if (state.recordedVoiceFile != null) "voice" else "text"
                                    val cmd = audioInstruction(
                                        commandText.ifBlank { "Apply selected audio edit" },
                                        choice
                                    )
                                    onSendInstruction(
                                        cmd,
                                        mode,
                                        if (choice == "song") song else null,
                                        internetOptions,
                                        audioPreferenceParam(choice)
                                    )
                                    choice = ""
                                    song = null
                                    onUpdateVoiceDraft("")
                                    commandText = ""
                                }
                            },
                            enabled = (commandText.isNotBlank() || choice.isNotBlank()) && !missingSong && !running && !state.isBusy
                        ) {
                            Icon(Icons.Default.Send, "Send")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun UploadStageProgressCard(
    state: ProcessingPipelineState,
    uploadProgress: Float,
    statusText: String?
) {
    val pct = (uploadProgress * 100f).toInt().coerceIn(0, 100)
    val label = statusText?.takeIf { it.isNotBlank() }
        ?: ProcessingStateMachine.formatStageText(state, uploadPercent = pct)
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = VioletPrimary.copy(alpha = 0.14f)),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Stage 1 • Video Uploading", style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                Text("$pct%", style = MaterialTheme.typography.labelSmall, color = VioletAccent)
            }
            Text(label, style = MaterialTheme.typography.titleMedium)
            if (state == ProcessingPipelineState.CONFIRMING_UPLOAD || state == ProcessingPipelineState.PREPARING) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            } else {
                LinearProgressIndicator(progress = { uploadProgress.coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

@Composable
private fun FailedPipelineCard(
    message: String,
    canRetryEditOnly: Boolean,
    onRetry: () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer.copy(alpha = 0.35f)),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                if (canRetryEditOnly) "Stage 2 • Video Editing Failed (Upload Saved)" else "Stage 1 • Upload Failed",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.error
            )
            Text(message, style = MaterialTheme.typography.bodyMedium)
            FilledTonalButton(onClick = onRetry) {
                Text(if (canRetryEditOnly) "Retry Editing" else "Retry Upload")
            }
        }
    }
}

@Composable
private fun ProcessingProgressCard(
    job: ProcessingJobDto,
    canRetryEditOnly: Boolean,
    onCancel: () -> Unit,
    onRetry: () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = VioletPrimary.copy(alpha = 0.14f)),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Stage 2 • Video Editing", style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                    Text(friendlyStageLabel(job.currentStage), style = MaterialTheme.typography.titleMedium)
                }
                if (job.status == "queued" || job.status == "running") {
                    TextButton(onClick = onCancel) { Text("Cancel") }
                } else if (job.status == "failed") {
                    FilledTonalButton(onClick = onRetry) {
                        Text(if (canRetryEditOnly) "Retry Editing" else "Retry")
                    }
                }
            }
            Text(job.stageMessage, style = MaterialTheme.typography.bodyMedium)
            val pct = job.progressPercent
            if (job.status == "failed") {
                Text(job.errorMessage ?: "Processing failed", color = MaterialTheme.colorScheme.error)
            } else if (pct != null) {
                LinearProgressIndicator(progress = { (pct / 100.0).toFloat().coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
                Text("${pct.toInt()}%", style = MaterialTheme.typography.labelSmall, color = VioletAccent)
            } else {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }
        }
    }
}

@Composable
private fun ChatBubble(msg: ConversationMessageDto) {
    val isUser = msg.role == "user"
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        Surface(
            color = if (isUser) VioletPrimary else MaterialTheme.colorScheme.surfaceVariant,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.widthIn(max = 310.dp)
        ) {
            Column(modifier = Modifier.padding(12.dp)) {
                Text(
                    msg.messageText,
                    color = if (isUser) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                    style = MaterialTheme.typography.bodyLarge
                )
            }
        }
    }
}
