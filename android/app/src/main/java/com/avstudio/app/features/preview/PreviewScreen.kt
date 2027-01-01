package com.avstudio.app.features.preview

import androidx.annotation.OptIn
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.media3.common.MediaItem
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import androidx.media3.ui.PlayerView
import coil.compose.AsyncImage
import com.avstudio.app.AppUiState
import com.avstudio.app.MediaLicencesCard
import com.avstudio.app.formatTimestampSec
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletPrimary
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive

@androidx.annotation.OptIn(UnstableApi::class)
@kotlin.OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PreviewScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onApprove: (String) -> Unit,
    onRequestChanges: () -> Unit,
    onCompareVersions: (String, String) -> Unit,
    onDeleteVersion: (String) -> Unit,
    onRefreshYouTubeAssistant: () -> Unit,
    onDownloadThumbnail: (String, String) -> Unit,
    onExport: () -> Unit,
    onUseCurrentTimestamp: (Double) -> Unit = {},
    onSetStartTime: (Double) -> Unit = {},
    onSetEndTime: (Double) -> Unit = {},
    onClearSelectedTime: () -> Unit = {}
) {
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    var pendingDeleteVersionId by remember { mutableStateOf<String?>(null) }
    val activeVersion = state.projectVersions.firstOrNull { it.id == state.activeProject?.activeVersionId }
        ?: state.projectVersions.firstOrNull()
    val originalSource = state.projectMedia.firstOrNull { it.mediaType == "video" }

    var showBeforeOriginal by remember { mutableStateOf(false) }
    var isMuted by remember { mutableStateOf(false) }
    var fullscreen by remember { mutableStateOf(false) }
    var livePosSec by remember { mutableStateOf(0.0) }
    var previewingRange by remember { mutableStateOf(false) }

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

    LaunchedEffect(exoPlayer, playbackUrl, previewingRange, state.selectedStartSeconds, state.selectedEndSeconds) {
        while (isActive) {
            val posMs = exoPlayer.currentPosition.coerceAtLeast(0L)
            livePosSec = posMs / 1000.0
            val s = state.selectedStartSeconds
            val e = state.selectedEndSeconds
            if (previewingRange && s != null && e != null && e > s + 0.1 && livePosSec >= e) {
                exoPlayer.seekTo((s * 1000.0).toLong())
            }
            delay(100)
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

            ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text("Playback Position: ${formatTimestampSec(livePosSec)}", style = MaterialTheme.typography.titleSmall)
                        val selSummary = when {
                            state.selectedStartSeconds != null && state.selectedEndSeconds != null ->
                                "Range ${formatTimestampSec(state.selectedStartSeconds)}–${formatTimestampSec(state.selectedEndSeconds)}"
                            state.selectedStartSeconds != null ->
                                "Start ${formatTimestampSec(state.selectedStartSeconds)}"
                            state.currentPlaybackSeconds != null ->
                                "Captured @ ${formatTimestampSec(state.currentPlaybackSeconds)}"
                            else -> "Tap to target timestamp"
                        }
                        Text(selSummary, style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        FilledTonalButton(onClick = {
                            exoPlayer.pause()
                            val cur = exoPlayer.currentPosition.coerceAtLeast(0L) / 1000.0
                            onUseCurrentTimestamp(cur)
                        }) {
                            Icon(Icons.Default.MyLocation, null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text("Use Current Timestamp")
                        }
                        OutlinedButton(onClick = {
                            val cur = exoPlayer.currentPosition.coerceAtLeast(0L) / 1000.0
                            onSetStartTime(cur)
                        }) { Text("Set Start Time") }
                        OutlinedButton(onClick = {
                            val cur = exoPlayer.currentPosition.coerceAtLeast(0L) / 1000.0
                            onSetEndTime(cur)
                        }) { Text("Set End Time") }
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        val hasRange = state.selectedStartSeconds != null && state.selectedEndSeconds != null &&
                            state.selectedEndSeconds > state.selectedStartSeconds
                        OutlinedButton(
                            enabled = hasRange && !playbackUrl.isNullOrBlank(),
                            onClick = {
                                if (!previewingRange && state.selectedStartSeconds != null) {
                                    exoPlayer.seekTo((state.selectedStartSeconds * 1000.0).toLong())
                                    exoPlayer.play()
                                    previewingRange = true
                                } else {
                                    previewingRange = false
                                }
                            }
                        ) {
                            Icon(if (previewingRange) Icons.Default.Stop else Icons.Default.PlayArrow, null, modifier = Modifier.size(16.dp))
                            Spacer(Modifier.width(4.dp))
                            Text(if (previewingRange) "Stop Section" else "Preview Selected Section")
                        }
                        OutlinedButton(
                            enabled = state.currentPlaybackSeconds != null || state.selectedStartSeconds != null || state.selectedEndSeconds != null,
                            onClick = {
                                previewingRange = false
                                onClearSelectedTime()
                            }
                        ) { Text("Clear Selected Time") }
                        if (state.currentPlaybackSeconds != null || state.selectedStartSeconds != null) {
                            Button(onClick = {
                                exoPlayer.pause()
                                onRequestChanges()
                            }) { Text("Apply Here in Chat") }
                        }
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

                val prevVer = state.projectVersions.firstOrNull { it.id != activeVersion.id }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (prevVer != null) {
                        OutlinedButton(
                            onClick = { onCompareVersions(prevVer.id, activeVersion.id) },
                            modifier = Modifier.weight(1f)
                        ) {
                            Icon(Icons.Default.CompareArrows, null)
                            Spacer(Modifier.width(6.dp))
                            Text("Compare v${prevVer.versionNumber}")
                        }
                    }
                    OutlinedButton(
                        onClick = { pendingDeleteVersionId = activeVersion.id },
                        modifier = Modifier.weight(1f)
                    ) {
                        Icon(Icons.Default.DeleteOutline, null)
                        Spacer(Modifier.width(6.dp))
                        Text("Delete v${activeVersion.versionNumber}")
                    }
                }

                state.versionCompare?.let { cmp ->
                    ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Text("Comparison: v${cmp.versionA} → v${cmp.versionB}", style = MaterialTheme.typography.titleSmall)
                            Text("Resolution: ${cmp.resolutionA} → ${cmp.resolutionB} • ΔDuration: ${String.format("%.2f", cmp.durationDiffSeconds)}s")
                            if (cmp.operationsAdded.isNotEmpty()) {
                                Text("Added: ${cmp.operationsAdded.take(8).joinToString(", ")}", color = VioletAccent, style = MaterialTheme.typography.bodySmall)
                            }
                            if (cmp.operationsRemoved.isNotEmpty()) {
                                Text("Removed: ${cmp.operationsRemoved.take(8).joinToString(", ")}", style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }

                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Text("YouTube Content Assistant", style = MaterialTheme.typography.titleMedium)
                            TextButton(onClick = onRefreshYouTubeAssistant) { Text(if (state.youtubePackage == null) "Generate" else "Refresh") }
                        }
                        val yt = state.youtubePackage
                        if (yt == null) {
                            Text("Tap Generate for SEO titles, chapter timestamps, hashtags, description & thumbnail.", style = MaterialTheme.typography.bodySmall)
                        } else {
                            if (yt.thumbnailVariants.isNotEmpty()) {
                                Text("Generated Thumbnail Variations (Tap Save)", style = MaterialTheme.typography.labelLarge)
                                Row(
                                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                                ) {
                                    yt.thumbnailVariants.forEach { tv ->
                                        OutlinedCard(modifier = Modifier.width(210.dp), shape = RoundedCornerShape(12.dp)) {
                                            Column(modifier = Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                                AsyncImage(
                                                    model = tv.url,
                                                    contentDescription = tv.label,
                                                    modifier = Modifier.fillMaxWidth().height(115.dp),
                                                    contentScale = ContentScale.Crop
                                                )
                                                Text(tv.label, style = MaterialTheme.typography.labelMedium)
                                                OutlinedButton(
                                                    onClick = { onDownloadThumbnail(tv.url, tv.style) },
                                                    modifier = Modifier.fillMaxWidth()
                                                ) {
                                                    Icon(Icons.Default.Download, null, modifier = Modifier.size(16.dp))
                                                    Spacer(Modifier.width(4.dp))
                                                    Text("Save")
                                                }
                                            }
                                        }
                                    }
                                }
                            } else if (!yt.thumbnailUrl.isNullOrBlank()) {
                                AsyncImage(
                                    model = yt.thumbnailUrl,
                                    contentDescription = "Generated YouTube Thumbnail",
                                    modifier = Modifier.fillMaxWidth().height(160.dp),
                                    contentScale = ContentScale.Crop
                                )
                                OutlinedButton(onClick = { onDownloadThumbnail(yt.thumbnailUrl!!, "youtube") }) {
                                    Icon(Icons.Default.Download, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Text("Save Thumbnail to Gallery")
                                }
                            }
                            if (yt.titles.isNotEmpty()) {
                                Text("Suggested Titles (${yt.titles.size})", style = MaterialTheme.typography.titleSmall)
                                yt.titles.forEachIndexed { idx, t ->
                                    Text("${idx + 1}. $t", style = MaterialTheme.typography.bodySmall)
                                }
                            }
                            if (yt.seoKeywords.isNotEmpty()) {
                                Text("Keywords: ${yt.seoKeywords.joinToString(", ")}", style = MaterialTheme.typography.labelSmall)
                            }
                            if (yt.hashtags.isNotEmpty()) {
                                Text(yt.hashtags.joinToString(" "), color = VioletAccent, style = MaterialTheme.typography.labelMedium)
                            }
                            if (yt.pinnedComment.isNotBlank()) {
                                Text("Pinned Comment: ${yt.pinnedComment}", style = MaterialTheme.typography.bodySmall)
                            }
                            if (yt.description.isNotBlank()) {
                                Text(yt.description.take(260) + if (yt.description.length > 260) "..." else "", style = MaterialTheme.typography.bodySmall)
                                OutlinedButton(onClick = {
                                    clipboard.setText(AnnotatedString("${yt.titles.firstOrNull().orEmpty()}\n\n${yt.description}\n\n${yt.hashtags.joinToString(" ")}\n\nPinned Comment: ${yt.pinnedComment}"))
                                }) {
                                    Icon(Icons.Default.ContentCopy, null, modifier = Modifier.size(16.dp))
                                    Spacer(Modifier.width(6.dp))
                                    Text("Copy Title & Description")
                                }
                            }
                            if (yt.pinnedComment.isNotBlank()) {
                                Text("Pinned Comment: ${yt.pinnedComment}", style = MaterialTheme.typography.labelSmall)
                            }
                        }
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

    pendingDeleteVersionId?.let { vidToDelete ->
        AlertDialog(
            onDismissRequest = { pendingDeleteVersionId = null },
            title = { Text("Delete this rendered version?") },
            text = { Text("Only this rendered version is removed; your original uploaded media and other versions remain safe.") },
            confirmButton = {
                TextButton(onClick = {
                    onDeleteVersion(vidToDelete)
                    pendingDeleteVersionId = null
                }) { Text("Delete", color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { pendingDeleteVersionId = null }) { Text("Cancel") } }
        )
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
