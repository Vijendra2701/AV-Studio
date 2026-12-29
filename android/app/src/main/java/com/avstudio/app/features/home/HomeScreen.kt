package com.avstudio.app.features.home

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.app.BuildConfig
import com.avstudio.app.data.local.ActiveJobEntity
import com.avstudio.core.model.ProjectDto
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletPrimary

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    state: AppUiState,
    runningJobs: List<ActiveJobEntity>,
    onNewProject: () -> Unit,
    onOpenProject: (String) -> Unit,
    onOpenHistory: () -> Unit,
    onOpenGenerator: (String) -> Unit,
    onOpenBrandKits: () -> Unit,
    onOpenSettings: () -> Unit,
    onRefresh: () -> Unit
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        androidx.compose.foundation.Image(androidx.compose.ui.res.painterResource(com.avstudio.app.R.drawable.av_icon), null, Modifier.size(36.dp))
                        Spacer(Modifier.width(8.dp))
                        Column {
                            Text("AV Studio", style = MaterialTheme.typography.titleMedium)
                            Text(
                                if (BuildConfig.IS_LITE_VARIANT) "Lite Edition • Cloud Autonomous" else "Standard • Hybrid AI",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                },
                actions = {
                    IconButton(onClick = onRefresh) { Icon(Icons.Default.Refresh, "Refresh") }
                    IconButton(onClick = onOpenSettings) { Icon(Icons.Default.Settings, "Settings") }
                }
            )
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp)
        ) {
            item {
                Spacer(Modifier.height(4.dp))
                Card(
                    colors = CardDefaults.cardColors(containerColor = VioletPrimary.copy(alpha = 0.16f)),
                    shape = RoundedCornerShape(20.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(20.dp)) {
                        Text("Create New AI Edit", style = MaterialTheme.typography.headlineMedium)
                        Spacer(Modifier.height(6.dp))
                        Text(
                            "Upload videos, photos, audio, or a reference video — tell AV Studio what you want in text or voice.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        Spacer(Modifier.height(14.dp))
                        Button(onClick = onNewProject, shape = RoundedCornerShape(12.dp)) {
                            Icon(Icons.Default.AddCircleOutline, null)
                            Spacer(Modifier.width(8.dp))
                            Text("New AI Project")
                        }
                    }
                }
            }

            if (runningJobs.isNotEmpty()) {
                item {
                    val active = runningJobs.first()
                    ElevatedCard(
                        modifier = Modifier.fillMaxWidth().clickable { onOpenProject(active.projectId) },
                        shape = RoundedCornerShape(16.dp)
                    ) {
                        Column(modifier = Modifier.padding(16.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                                Spacer(Modifier.width(10.dp))
                                Text(
                                    if (active.jobType == "upload") "Stage 1 • Uploading Video" else "Stage 2 • Editing Video",
                                    style = MaterialTheme.typography.titleMedium,
                                    color = VioletAccent
                                )
                            }
                            Spacer(Modifier.height(6.dp))
                            Text(active.message, style = MaterialTheme.typography.bodyMedium)
                            active.progressPercent?.let { pct ->
                                Spacer(Modifier.height(6.dp))
                                LinearProgressIndicator(progress = { (pct / 100.0).toFloat().coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
                            }
                        }
                    }
                }
            }

            item {
                Text("AI Creative Tools", style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(10.dp))
                LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    item { StudioToolCard(Icons.Default.Image, "AI Image") { onOpenGenerator("image") } }
                    item { StudioToolCard(Icons.Default.Videocam, "AI Video") { onOpenGenerator("video") } }
                    item { StudioToolCard(Icons.Default.MusicNote, "AI Music") { onOpenGenerator("music") } }
                    item { StudioToolCard(Icons.Default.RecordVoiceOver, "AI Voice") { onOpenGenerator("voice") } }
                    item { StudioToolCard(Icons.Default.Palette, "Brand Kits") { onOpenBrandKits() } }
                    item { StudioToolCard(Icons.Default.History, "History") { onOpenHistory() } }
                }
            }

            item {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text("Recent Projects", style = MaterialTheme.typography.titleMedium)
                    TextButton(onClick = onOpenHistory) { Text("View All") }
                }
            }

            if (state.projects.isEmpty()) {
                item {
                    OutlinedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                        Column(modifier = Modifier.padding(24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                            Icon(Icons.Default.VideoLibrary, null, tint = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.size(36.dp))
                            Spacer(Modifier.height(8.dp))
                            Text("No projects yet. Tap 'New AI Project' to start.", style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            } else {
                items(state.projects.take(6)) { project ->
                    ProjectRowCard(project) { onOpenProject(project.id) }
                }
            }

            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}

@Composable
private fun StudioToolCard(icon: ImageVector, label: String, onClick: () -> Unit) {
    ElevatedCard(
        modifier = Modifier.width(106.dp).clickable(onClick = onClick),
        shape = RoundedCornerShape(14.dp)
    ) {
        Column(modifier = Modifier.padding(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(icon, contentDescription = label, tint = VioletPrimary)
            Spacer(Modifier.height(6.dp))
            Text(label, style = MaterialTheme.typography.labelMedium)
        }
    }
}

@Composable
fun ProjectRowCard(project: ProjectDto, onClick: () -> Unit) {
    ElevatedCard(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
        shape = RoundedCornerShape(14.dp)
    ) {
        Row(modifier = Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Default.Movie, null, tint = VioletAccent, modifier = Modifier.size(32.dp))
            Spacer(Modifier.width(12.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(project.title, style = MaterialTheme.typography.titleMedium)
                Text("${project.targetPlatform} • ${project.aspectRatio}", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            AssistChip(onClick = onClick, label = { Text(project.status) })
        }
    }
}
