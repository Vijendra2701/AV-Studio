package com.avstudio.app.features.settings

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
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.app.BuildConfig
import com.avstudio.core.ui.VioletAccent

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SettingsScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onSetTheme: (String) -> Unit,
    onSetLanguage: (String) -> Unit,
    onUpdateBackendUrl: (String) -> Unit,
    onTogglePreference: (String, Boolean) -> Unit,
    onResetPreferences: () -> Unit,
    onCreateVoiceProfile: (String, String, String, Boolean) -> Unit,
    onDeleteVoiceProfile: (String) -> Unit,
    onClearCache: () -> Unit,
    onLogout: () -> Unit,
    onDeleteAccount: () -> Unit,
    onCheckUpdates: () -> Unit,
    onDownloadUpdate: () -> Unit,
    onInstallUpdate: () -> Unit
) {
    var serverInput by remember(state.backendBaseUrl) { mutableStateOf(state.backendBaseUrl) }
    var voiceName by remember { mutableStateOf("") }
    var voiceOwner by remember { mutableStateOf("") }
    var voiceConsent by remember { mutableStateOf(false) }
    var showDeleteConfirm by remember { mutableStateOf(false) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Settings & Privacy") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } }
            )
        }
    ) { padding ->
        LazyColumn(
            modifier = Modifier.fillMaxSize().padding(padding).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Theme & Language", style = MaterialTheme.typography.titleMedium)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            listOf("dark", "light", "system").forEach { mode ->
                                FilterChip(selected = state.themeMode == mode, onClick = { onSetTheme(mode) }, label = { Text(mode.uppercase()) })
                            }
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            listOf("auto" to "Auto", "en" to "English", "hi" to "Hindi", "hinglish" to "Hinglish").forEach { (k, v) ->
                                FilterChip(selected = state.language == k, onClick = { onSetLanguage(k) }, label = { Text(v) })
                            }
                        }
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Backend & Hardware Capabilities", style = MaterialTheme.typography.titleMedium)
                        Text("Variant: ${if (BuildConfig.IS_LITE_VARIANT) "AV Studio Lite" else "AV Studio Standard"}", style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                        OutlinedTextField(value = serverInput, onValueChange = { serverInput = it }, label = { Text("API Base URL") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        Button(onClick = { onUpdateBackendUrl(serverInput) }) { Text("Apply & Test Server") }
                        state.capabilities?.let { caps ->
                            Text("Server: ${caps.os} • ${caps.cpuCores} CPUs • FFmpeg: ${caps.ffmpegAvailable} • GPU: ${caps.nvidiaGpuAvailable} • Max Export: ${caps.maxExportResolution}", style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                            Text("AI Memory Preferences (${state.preferences.size})", style = MaterialTheme.typography.titleMedium)
                            TextButton(onClick = onResetPreferences) { Text("Reset All") }
                        }
                        if (state.preferences.isEmpty()) {
                            Text("Approve videos to teach AV Studio your preferred pacing, colors, and caption style.", style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }

            items(state.preferences) { pref ->
                OutlinedCard(modifier = Modifier.fillMaxWidth()) {
                    Row(modifier = Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("${pref.category}: ${pref.key}", style = MaterialTheme.typography.titleMedium)
                            Text("Value: ${pref.value} (${pref.source})", style = MaterialTheme.typography.bodyMedium)
                        }
                        Switch(checked = pref.isEnabled, onCheckedChange = { onTogglePreference(pref.id, it) })
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Authorized Voice Profiles", style = MaterialTheme.typography.titleMedium)
                        OutlinedTextField(value = voiceName, onValueChange = { voiceName = it }, label = { Text("Profile Name") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        OutlinedTextField(value = voiceOwner, onValueChange = { voiceOwner = it }, label = { Text("Speaker Owner Name") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Checkbox(checked = voiceConsent, onCheckedChange = { voiceConsent = it })
                            Text("I confirm explicit speaker authorization for this voice profile.", style = MaterialTheme.typography.bodyMedium)
                        }
                        Button(
                            onClick = {
                                onCreateVoiceProfile(voiceName, state.language, voiceOwner, voiceConsent)
                                voiceName = ""
                                voiceOwner = ""
                                voiceConsent = false
                            },
                            enabled = voiceName.isNotBlank() && voiceOwner.isNotBlank() && voiceConsent
                        ) { Text("Create Voice Profile") }
                        state.voiceProfiles.forEach { vp ->
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                                Text("${vp.name} (${vp.language})")
                                IconButton(onClick = { onDeleteVoiceProfile(vp.id) }) { Icon(Icons.Default.Delete, "Delete Profile") }
                            }
                        }
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Text("Account & Storage", style = MaterialTheme.typography.titleMedium)
                        state.userProfile?.let {
                            Text("${it.displayName} (${it.email})")
                            Text("Storage used: ${it.storageUsedBytes / (1024 * 1024)} MB / ${it.storageQuotaBytes / (1024 * 1024)} MB")
                        }
                        OutlinedButton(onClick = onClearCache, modifier = Modifier.fillMaxWidth()) { Text("Clear Local Cache") }
                        OutlinedButton(onClick = onLogout, modifier = Modifier.fillMaxWidth()) { Text("Logout") }
                        Button(
                            onClick = { showDeleteConfirm = true },
                            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                            modifier = Modifier.fillMaxWidth()
                        ) { Text("Delete Account & All Data") }
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Application Updates", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "Current Version: v${BuildConfig.VERSION_NAME} (code ${BuildConfig.VERSION_CODE})",
                            style = MaterialTheme.typography.bodyMedium
                        )
                        state.installedCertPrefix?.let { fp ->
                            Text(
                                "Signing Identity: $fp...",
                                style = MaterialTheme.typography.labelSmall,
                                color = VioletAccent
                            )
                        }
                        Button(
                            onClick = onCheckUpdates,
                            enabled = state.updateDownloadProgress == null,
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Icon(Icons.Default.SystemUpdate, null)
                            Spacer(Modifier.width(6.dp))
                            Text("Check for Updates")
                        }
                        state.updateStatusMessage?.let { msg ->
                            Text(msg, style = MaterialTheme.typography.bodySmall, color = VioletAccent)
                        }
                        state.updateError?.let { err ->
                            Text(err, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                            if (state.updateInfo != null) {
                                OutlinedButton(onClick = onDownloadUpdate) { Text("Retry Download") }
                            }
                        }
                        state.updateDownloadProgress?.let { prog ->
                            LinearProgressIndicator(progress = { prog }, modifier = Modifier.fillMaxWidth())
                            Text("Downloading update: ${(prog * 100).toInt()}%", style = MaterialTheme.typography.labelSmall)
                        }
                        val upd = state.updateInfo
                        if (upd != null) {
                            Text("Latest Version: v${upd.latestVersionName} (code ${upd.latestVersionCode})", style = MaterialTheme.typography.labelLarge)
                            if (upd.releaseNotes.isNotBlank()) {
                                Text(upd.releaseNotes.take(280), style = MaterialTheme.typography.bodySmall)
                            }
                            if (state.downloadedUpdateFile != null) {
                                Button(onClick = onInstallUpdate, modifier = Modifier.fillMaxWidth()) {
                                    Icon(Icons.Default.InstallMobile, null)
                                    Spacer(Modifier.width(6.dp))
                                    Text("Install Verified Update v${upd.latestVersionName}")
                                }
                            } else if (upd.latestVersionCode > BuildConfig.VERSION_CODE && state.updateDownloadProgress == null) {
                                OutlinedButton(onClick = onDownloadUpdate, modifier = Modifier.fillMaxWidth()) {
                                    Icon(Icons.Default.Download, null)
                                    Spacer(Modifier.width(6.dp))
                                    Text("Download Update v${upd.latestVersionName}")
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (showDeleteConfirm) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
            title = { Text("Delete Account Permanently?") },
            text = { Text("All projects, media, brand kits, voice profiles, and exports will be deleted irreversibly.") },
            confirmButton = {
                Button(
                    onClick = {
                        showDeleteConfirm = false
                        onDeleteAccount()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                ) { Text("Delete Everything") }
            },
            dismissButton = { TextButton(onClick = { showDeleteConfirm = false }) { Text("Cancel") } }
        )
    }
}
