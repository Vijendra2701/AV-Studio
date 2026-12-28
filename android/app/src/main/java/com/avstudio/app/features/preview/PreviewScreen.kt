package com.avstudio.app.features.preview

import androidx.annotation.OptIn
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import com.avstudio.app.AppUiState
import com.avstudio.app.MediaLicencesCard
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletPrimary

@androidx.annotation.OptIn(UnstableApi::class)
@kotlin.OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PreviewScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onApprove: (String) -> Unit,
    onRequestChanges: () -> Unit,
    onExport: () -> Unit
) {
    val context = LocalContext.current
    val activeVersion = state.projectVersions.firstOrNull { it.id == state.activeProject?.activeVersionId }
        ?: state.projectVersions.firstOrNull()
    val originalSource = state.projectMedia.firstOrNull { it.mediaType == "video" }

    var showBeforeOriginal by remember { mutableStateOf(false) }
    var isMuted by remember { mutableStateOf(false) }
    var fullscreen by remember { mutableStateOf(false) }

    val playbackUrl = if (showBeforeOriginal) originalSource?.signedUrl else activeVersion?.previewUrl

    val exoPlayer = remember {
        ExoPlayer.Builder(context).build().apply {
            playWhenReady = true
        }
    }

    LaunchedEffect(playbackUrl) {
        if (!playbackUrl.isNullOrBlank()) {
            exoPlayer.setMediaItem(MediaItem.fromUri(playbackUrl))
            exoPlayer.prepare()
        }
    }

    LaunchedEffect(isMuted) {
        exoPlayer.volume = if (isMuted) 0f else 1f
    }

    DisposableEffect(Unit) {
        onDispose { exoPlayer.release() }
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Final Video Preview") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } },
                actions = {
                    IconButton(onClick = { isMuted = !isMuted }) {
                        Icon(if (isMuted) Icons.Default.VolumeOff else Icons.Default.VolumeUp, "Audio")
                    }
                    IconButton(enabled = !playbackUrl.isNullOrBlank(), onClick = { fullscreen = true }) {
                        Icon(Icons.Default.Fullscreen, "Fullscreen")
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .padding(16.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            if (originalSource != null && activeVersion != null) {
                SingleChoiceSegmentedButtonRow(modifier = Modifier.fillMaxWidth()) {
                    SegmentedButton(
                        selected = !showBeforeOriginal,
                        onClick = { showBeforeOriginal = false },
                        shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2)
                    ) { Text("AI Edited (v${activeVersion.versionNumber})") }
                    SegmentedButton(
                        selected = showBeforeOriginal,
                        onClick = { showBeforeOriginal = true },
                        shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2)
                    ) { Text("Original Raw") }
                }
            }

            Surface(
                modifier = Modifier.fillMaxWidth().height(340.dp),
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceVariant
            ) {
                if (fullscreen) {
                    Spacer(Modifier.fillMaxSize())
                } else if (!playbackUrl.isNullOrBlank()) {
                    AndroidView(
                        factory = { ctx ->
                            PlayerView(ctx).apply {
                                player = exoPlayer
                                useController = true
                            }
                        },
                        modifier = Modifier.fillMaxSize()
                    )
                } else {
                    Box(contentAlignment = Alignment.Center) {
                        Text("No rendered preview available yet.")
                    }
                }
            }

            MediaLicencesCard(licences = state.projectLicences)

            if (activeVersion != null) {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Quality Assurance & Spec", style = MaterialTheme.typography.titleMedium)
                        Text("Resolution: ${activeVersion.width}x${activeVersion.height} @ ${activeVersion.fps.toInt()} FPS")
                        Text("Duration: ${String.format("%.2f", activeVersion.durationSeconds)}s")
                        Text(
                            if (activeVersion.originalVoicePreserved) "Voice Policy: Original speaker voice preserved"
                            else "Voice Policy: Custom vocal transform applied",
                            color = VioletAccent
                        )
                        Text(
                            if (activeVersion.qaPassed) "QA Status: Passed all automated checks"
                            else "QA Status: Warning flagged — review notes in chat",
                            color = if (activeVersion.qaPassed) VioletAccent else MaterialTheme.colorScheme.error
                        )
                        if (activeVersion.changeSummary.isNotBlank()) {
                            Text(activeVersion.changeSummary, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                    }
                }

                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedButton(onClick = onRequestChanges, modifier = Modifier.weight(1f)) {
                        Icon(Icons.Default.Edit, null)
                        Spacer(Modifier.width(6.dp))
                        Text("Revise")
                    }
                    Button(
                        onClick = { onApprove(activeVersion.id) },
                        modifier = Modifier.weight(1f),
                        enabled = !activeVersion.isApproved
                    ) {
                        Icon(Icons.Default.ThumbUp, null)
                        Spacer(Modifier.width(6.dp))
                        Text(if (activeVersion.isApproved) "Approved" else "Approve")
                    }
                }

                Button(
                    onClick = onExport,
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                    shape = RoundedCornerShape(14.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = VioletPrimary)
                ) {
                    Icon(Icons.Default.Download, null)
                    Spacer(Modifier.width(8.dp))
                    Text("Export & Share (up to 4K)")
                }
            }
        }
    }

    if (fullscreen && !playbackUrl.isNullOrBlank()) {
        Dialog(
            onDismissRequest = { fullscreen = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(modifier = Modifier.fillMaxSize(), color = androidx.compose.ui.graphics.Color.Black) {
                Box {
                    AndroidView(
                        factory = { ctx ->
                            PlayerView(ctx).apply {
                                player = exoPlayer
                                useController = true
                            }
                        },
                        modifier = Modifier.fillMaxSize()
                    )
                    IconButton(
                        onClick = { fullscreen = false },
                        modifier = Modifier.align(Alignment.TopEnd).padding(16.dp)
                    ) {
                        Icon(Icons.Default.FullscreenExit, "Exit Fullscreen", tint = androidx.compose.ui.graphics.Color.White)
                    }
                }
            }
        }
    }
}
