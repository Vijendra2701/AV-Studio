package com.avstudio.app.features.ai_chat

import androidx.compose.foundation.horizontalScroll
import com.avstudio.app.AudioChoice
import com.avstudio.app.audioInstruction
import android.net.Uri
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import com.avstudio.app.AppUiState
import com.avstudio.core.model.ConversationMessageDto
import com.avstudio.core.model.ProcessingJobDto
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletPrimary

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AiChatScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onSendInstruction: (String, String, Uri?) -> Unit,
    onOpenPreview: () -> Unit,
    onOpenExport: () -> Unit,
    onRestoreVersion: (String) -> Unit,
    onCancelJob: () -> Unit,
    onStartVoiceRecord: () -> Unit,
    onStopVoiceRecord: () -> Unit,
    onUpdateVoiceDraft: (String) -> Unit
) {
    val context = LocalContext.current
    var commandText by remember { mutableStateOf("") }
    var choice by remember(state.activeProject?.id) { mutableStateOf("") }
    var song by remember(state.activeProject?.id) { mutableStateOf<Uri?>(null) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            song = uri
            choice = "song"
        }
    }
    val missingSong = choice == "song" && song == null && state.projectMedia.none { it.mediaType == "audio" }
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
        Column(modifier = Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding()) {
            val job = state.activeJob
            val running = job?.status == "running" || job?.status == "queued"
            LazyColumn(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                item {
                    Column {
                        if (job != null && (job.status == "queued" || job.status == "running" || job.status == "failed")) {
                            ProcessingProgressCard(job = job, onCancel = onCancelJob)
                        }

                        if (activeVersion != null) {
                            ElevatedCard(
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 6.dp),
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

                        if (state.projectVersions.size > 1) {
                            Row(
                                modifier = Modifier.fillMaxWidth().horizontalScroll(androidx.compose.foundation.rememberScrollState()).padding(horizontal = 14.dp, vertical = 4.dp),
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

                    state.errorBanner?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    }
                }
                items(state.conversation) { msg ->
                    ChatBubble(msg)
                }
            }

            Surface(tonalElevation = 3.dp, modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(horizontal = 10.dp)) {
                    AudioChoice(choice, { choice = it }) { picker.launch(arrayOf("audio/*")) }
                    if (missingSong) Text("Attach a song before sending.", color = MaterialTheme.colorScheme.error)
                    else if (choice == "song") Text(if (song != null) "New track selected" else "Using latest attached track", style = MaterialTheme.typography.labelSmall)
                    Row(
                        modifier = Modifier.padding(bottom = 8.dp),
                        verticalAlignment = Alignment.CenterVertically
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
                            placeholder = { Text("Ask AI to revise (e.g., Make music softer)...") },
                            modifier = Modifier.weight(1f),
                            maxLines = 3
                        )
                        Spacer(Modifier.width(8.dp))
                        FilledIconButton(
                            onClick = {
                                if (commandText.isNotBlank() || choice.isNotBlank()) {
                                    val mode = if (state.recordedVoiceFile != null) "voice" else "text"
                                    onSendInstruction(audioInstruction(commandText, choice), mode, if (choice == "song") song else null)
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
private fun ProcessingProgressCard(job: ProcessingJobDto, onCancel: () -> Unit) {
    Card(
        modifier = Modifier.fillMaxWidth().padding(14.dp),
        colors = CardDefaults.cardColors(containerColor = VioletPrimary.copy(alpha = 0.14f)),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp)) {
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("AI Stage: ${job.currentStage.replace('_', ' ')}", style = MaterialTheme.typography.titleMedium)
                if (job.status == "queued" || job.status == "running") {
                    TextButton(onClick = onCancel) { Text("Cancel") }
                }
            }
            Text(job.stageMessage, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(8.dp))
            val pct = job.progressPercent
            if (job.status == "failed") {
                Text(job.errorMessage ?: "Processing failed", color = MaterialTheme.colorScheme.error)
            } else if (pct != null) {
                LinearProgressIndicator(progress = { (pct / 100.0).toFloat().coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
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
