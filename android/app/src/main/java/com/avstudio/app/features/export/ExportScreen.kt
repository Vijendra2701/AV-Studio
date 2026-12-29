package com.avstudio.app.features.export

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.core.ui.VioletAccent

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ExportScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onCreateExport: (String, String, Int, String, String, Boolean, String, Int?) -> Unit,
    onSaveOrShare: (com.avstudio.core.model.ExportDto, Boolean, (android.content.Intent) -> Unit) -> Unit
) {
    val context = LocalContext.current
    val activeVersion = state.projectVersions.firstOrNull { it.id == state.activeProject?.activeVersionId }
        ?: state.projectVersions.firstOrNull()

    var resolution by remember { mutableStateOf("1080p") }
    var fps by remember { mutableStateOf(30) }
    var format by remember { mutableStateOf("mp4") }
    var quality by remember { mutableStateOf("high") }
    var codec by remember { mutableStateOf("h264") }
    var customBitrateKbps by remember { mutableStateOf<Int?>(null) }
    var watermark by remember { mutableStateOf(false) } // Never forced

    val estBitrateKbps = customBitrateKbps ?: when (resolution) {
        "480p" -> 1800
        "720p" -> 4000
        "1080p" -> 8000
        "1440p" -> 16000
        else -> 32000
    }
    val estMb = ((estBitrateKbps / 8.0) * (activeVersion?.durationSeconds ?: 15.0)) / 1024.0

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Export & Share") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } }
            )
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Resolution (up to 4K)", style = MaterialTheme.typography.titleMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            listOf("480p", "720p", "1080p", "1440p", "4k").forEach { res ->
                                FilterChip(selected = resolution == res, onClick = { resolution = res }, label = { Text(res.uppercase()) })
                            }
                        }

                        Text("Frame Rate", style = MaterialTheme.typography.titleMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                            listOf(0, 24, 25, 30, 50, 60).forEach { f ->
                                FilterChip(
                                    selected = fps == f,
                                    onClick = { fps = f },
                                    label = { Text(if (f == 0) "Original" else "$f") }
                                )
                            }
                        }

                        Text("Format", style = MaterialTheme.typography.titleMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            listOf("mp4", "mov", "webm", "mkv").forEach { fmt ->
                                FilterChip(selected = format == fmt, onClick = { format = fmt }, label = { Text(fmt.uppercase()) })
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            listOf("gif", "mp3", "wav", "aac").forEach { fmt ->
                                FilterChip(selected = format == fmt, onClick = { format = fmt }, label = { Text(fmt.uppercase()) })
                            }
                        }

                        if (format in setOf("mp4", "mov", "mkv")) {
                            Text("Video Codec", style = MaterialTheme.typography.titleMedium)
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                FilterChip(selected = codec == "h264", onClick = { codec = "h264" }, label = { Text("H.264") })
                                FilterChip(selected = codec == "h265", onClick = { codec = "h265" }, label = { Text("H.265 / HEVC") })
                            }
                            Text("Target Bitrate", style = MaterialTheme.typography.titleMedium)
                            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                                listOf<Pair<Int?, String>>(null to "Auto", 4000 to "4 Mbps", 8000 to "8 Mbps", 16000 to "16 Mbps", 32000 to "32 Mbps").forEach { (kbps, lbl) ->
                                    FilterChip(selected = customBitrateKbps == kbps, onClick = { customBitrateKbps = kbps }, label = { Text(lbl) })
                                }
                            }
                        }

                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                            Text("Include Brand Watermark (Optional)")
                            Switch(checked = watermark, onCheckedChange = { watermark = it })
                        }

                        Text("Estimated Size: ~${String.format("%.1f", estMb)} MB", style = MaterialTheme.typography.labelMedium, color = VioletAccent)

                        Button(
                            onClick = {
                                if (activeVersion != null) {
                                    onCreateExport(activeVersion.id, resolution, fps, format, quality, watermark, codec, customBitrateKbps)
                                }
                            },
                            enabled = activeVersion != null && !state.isBusy,
                            modifier = Modifier.fillMaxWidth().height(50.dp)
                        ) {
                            Icon(Icons.Default.MovieCreation, null)
                            Spacer(Modifier.width(8.dp))
                            Text("Render Export")
                        }
                    }
                }
            }

            if (state.statusBanner != null) {
                item { Text(state.statusBanner, color = VioletAccent) }
            }

            item { Text("Completed & Queued Exports", style = MaterialTheme.typography.titleMedium) }
            items(state.exports) { ex ->
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                    Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(
                            "${ex.resolutionLabel.uppercase()} ${ex.outputFormat.uppercase()} (${ex.width}x${ex.height} @ ${if (ex.fps <= 0.0) "Orig" else "${ex.fps.toInt()}"} FPS)",
                            style = MaterialTheme.typography.titleMedium
                        )
                        Text("Status: ${ex.status} • Size: ${ex.fileSizeBytes / 1024} KB", style = MaterialTheme.typography.bodyMedium)
                        if (ex.status == "completed" && ex.downloadUrl != null) {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                OutlinedButton(onClick = {
                                    onSaveOrShare(ex, false) {}
                                }, modifier = Modifier.weight(1f)) {
                                    Icon(Icons.Default.SaveAlt, null)
                                    Spacer(Modifier.width(4.dp))
                                    Text("Save Gallery")
                                }
                                Button(onClick = {
                                    onSaveOrShare(ex, true) { intent ->
                                        context.startActivity(android.content.Intent.createChooser(intent, "Share Video"))
                                    }
                                }, modifier = Modifier.weight(1f)) {
                                    Icon(Icons.Default.Share, null)
                                    Spacer(Modifier.width(4.dp))
                                    Text("Share")
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
