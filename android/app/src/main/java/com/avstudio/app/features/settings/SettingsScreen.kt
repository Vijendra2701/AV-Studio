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
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.app.BuildConfig
import com.avstudio.core.model.MemoryClearResponseDto
import com.avstudio.core.model.StorageCleanResponseDto
import com.avstudio.core.model.WipeUserResultDto
import com.avstudio.core.ui.VioletAccent

private fun formatStorageSize(bytes: Long): String = when {
    bytes >= 1024L * 1024L * 1024L -> String.format("%.2f GB", bytes / (1024.0 * 1024.0 * 1024.0))
    bytes >= 1024L * 1024L -> String.format("%.2f MB", bytes / (1024.0 * 1024.0))
    bytes >= 1024L -> String.format("%.1f KB", bytes / 1024.0)
    else -> "$bytes B"
}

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
    onInstallUpdate: () -> Unit,
    onRefreshStorage: () -> Unit = {},
    onPreviewStorageClean: (String, (StorageCleanResponseDto) -> Unit) -> Unit = { _, _ -> },
    onCleanStorage: (String) -> Unit = {},
    onUpdateProfile: (String, String) -> Unit = { _, _ -> },
    onChangePassword: (String, String, () -> Unit) -> Unit = { _, _, _ -> },
    onLogoutAllDevices: () -> Unit = {},
    onPreviewClearAiMemory: ((MemoryClearResponseDto) -> Unit) -> Unit = {},
    onClearAiMemory: () -> Unit = {},
    onPreviewDeletePersonalData: ((WipeUserResultDto) -> Unit) -> Unit = {},
    onDeletePersonalData: () -> Unit = {},
    onPreviewDeleteAccount: ((WipeUserResultDto) -> Unit) -> Unit = {},
    onDeleteAccountWithPassword: (String) -> Unit = {}
) {
    var serverInput by remember(state.backendBaseUrl) { mutableStateOf(state.backendBaseUrl) }
    var voiceName by remember { mutableStateOf("") }
    var voiceOwner by remember { mutableStateOf("") }
    var voiceConsent by remember { mutableStateOf(false) }

    var pendingStorageClean by remember { mutableStateOf<Pair<String, StorageCleanResponseDto>?>(null) }
    var showEditProfileDialog by remember { mutableStateOf(false) }
    var showChangePasswordDialog by remember { mutableStateOf(false) }
    var showLogoutAllConfirm by remember { mutableStateOf(false) }
    var showResetPrefsConfirm by remember { mutableStateOf(false) }
    var pendingMemoryClear by remember { mutableStateOf<MemoryClearResponseDto?>(null) }
    var pendingPersonalWipe by remember { mutableStateOf<WipeUserResultDto?>(null) }
    var pendingAccountDelete by remember { mutableStateOf<WipeUserResultDto?>(null) }
    var deleteAccountPassword by remember { mutableStateOf("") }

    LaunchedEffect(Unit) {
        onRefreshStorage()
    }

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
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Button(onClick = { onUpdateBackendUrl(serverInput) }) { Text("Apply & Test Server") }
                            OutlinedButton(onClick = {
                                serverInput = BuildConfig.DEFAULT_API_BASE_URL
                                onUpdateBackendUrl(BuildConfig.DEFAULT_API_BASE_URL)
                            }) { Text("Reset Default") }
                        }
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
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text("Storage Management", style = MaterialTheme.typography.titleMedium)
                            TextButton(onClick = onRefreshStorage, enabled = !state.isBusy) { Text("Refresh") }
                        }
                        val sum = state.storageSummary
                        val quota = sum?.totalQuotaBytes ?: state.userProfile?.storageQuotaBytes ?: (300L * 1024L * 1024L)
                        val used = sum?.usedBytes ?: state.userProfile?.storageUsedBytes ?: 0L
                        val remaining = (quota - used).coerceAtLeast(0L)
                        val frac = (used.toFloat() / quota.coerceAtLeast(1L).toFloat()).coerceIn(0f, 1f)
                        Text("Used: ${formatStorageSize(used)} • Remaining: ${formatStorageSize(remaining)} • Total: ${formatStorageSize(quota)}", style = MaterialTheme.typography.bodyMedium)
                        LinearProgressIndicator(progress = { frac }, modifier = Modifier.fillMaxWidth())
                        if ((sum?.activeJobsCount ?: 0) > 0) {
                            Text("${sum?.activeJobsCount} active task(s) running — active files are protected.", style = MaterialTheme.typography.labelSmall, color = VioletAccent)
                        }
                        Text("Gallery originals on your mobile device are never deleted.", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        sum?.categories?.forEach { cat ->
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                                Text("${cat.label} (${cat.fileCount})", style = MaterialTheme.typography.bodySmall)
                                Text(formatStorageSize(cat.bytes), style = MaterialTheme.typography.labelSmall)
                            }
                        }
                        HorizontalDivider()
                        val storageActions = listOf(
                            "uploaded_videos" to "Delete Uploaded Videos",
                            "uploaded_images" to "Delete Uploaded Images",
                            "uploaded_audio" to "Delete Uploaded Audio",
                            "ai_generated_media" to "Delete AI-Generated Media",
                            "edited_videos" to "Delete Edited Videos",
                            "failed_project_files" to "Delete Failed Project Files",
                            "temporary_files" to "Delete Temporary Files",
                            "cache" to "Clear Cache",
                            "unused_storage" to "Clear Unused Storage"
                        )
                        storageActions.chunked(2).forEach { pair ->
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                pair.forEach { (key, label) ->
                                    OutlinedButton(
                                        onClick = { onPreviewStorageClean(key) { preview -> pendingStorageClean = label to preview } },
                                        enabled = !state.isBusy,
                                        modifier = Modifier.weight(1f)
                                    ) { Text(label, style = MaterialTheme.typography.labelSmall) }
                                }
                                if (pair.size == 1) Spacer(Modifier.weight(1f))
                            }
                        }
                        Button(
                            onClick = { onPreviewStorageClean("all_storage") { preview -> pendingStorageClean = "Clear All Application Storage" to preview } },
                            enabled = !state.isBusy,
                            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                            modifier = Modifier.fillMaxWidth()
                        ) { Text("Clear All Application Storage") }
                    }
                }
            }

            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
                    Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("Account Management", style = MaterialTheme.typography.titleMedium)
                        state.userProfile?.let {
                            Text("${it.displayName} (${it.email}) • Lang: ${it.preferredLanguage.uppercase()}", style = MaterialTheme.typography.bodyMedium)
                        }
                        state.statusBanner?.let { Text(it, color = VioletAccent, style = MaterialTheme.typography.bodySmall) }
                        state.errorBanner?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { showEditProfileDialog = true }, enabled = !state.isBusy, modifier = Modifier.weight(1f)) {
                                Text("Edit Profile")
                            }
                            OutlinedButton(onClick = { showChangePasswordDialog = true }, enabled = !state.isBusy, modifier = Modifier.weight(1f)) {
                                Text("Change Password")
                            }
                        }
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = onLogout, enabled = !state.isBusy, modifier = Modifier.weight(1f)) {
                                Text("Logout")
                            }
                            OutlinedButton(onClick = { showLogoutAllConfirm = true }, enabled = !state.isBusy, modifier = Modifier.weight(1f)) {
                                Text("Logout All Devices")
                            }
                        }
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { showResetPrefsConfirm = true }, enabled = !state.isBusy, modifier = Modifier.weight(1f)) {
                                Text("Reset Preferences")
                            }
                            OutlinedButton(
                                onClick = { onPreviewClearAiMemory { res -> pendingMemoryClear = res } },
                                enabled = !state.isBusy,
                                modifier = Modifier.weight(1f)
                            ) { Text("Clear AI Memory") }
                        }
                        OutlinedButton(
                            onClick = { onPreviewDeletePersonalData { res -> pendingPersonalWipe = res } },
                            enabled = !state.isBusy,
                            modifier = Modifier.fillMaxWidth()
                        ) { Text("Delete All Personal Data (Keep Account)") }
                        Button(
                            onClick = {
                                deleteAccountPassword = ""
                                onPreviewDeleteAccount { res -> pendingAccountDelete = res }
                            },
                            enabled = !state.isBusy,
                            colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                            modifier = Modifier.fillMaxWidth()
                        ) { Text("Permanently Delete Account & All Data") }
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

    pendingStorageClean?.let { (label, preview) ->
        AlertDialog(
            onDismissRequest = { pendingStorageClean = null },
            title = { Text("Confirm $label") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Affected files: ${preview.affectedFiles}")
                    Text("Affected projects: ${preview.affectedProjects}")
                    Text("Recoverable storage: ${formatStorageSize(preview.recoverableBytes)}")
                    if (preview.skippedActiveCount > 0) {
                        Text("${preview.skippedActiveCount} active file(s) in running jobs will stay protected.", color = VioletAccent)
                    }
                    Text("Your mobile gallery files will remain completely untouched.", style = MaterialTheme.typography.bodySmall)
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        val cat = preview.category
                        pendingStorageClean = null
                        onCleanStorage(cat)
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                ) { Text("Delete") }
            },
            dismissButton = { TextButton(onClick = { pendingStorageClean = null }) { Text("Cancel") } }
        )
    }

    if (showEditProfileDialog) {
        var nameInput by remember { mutableStateOf(state.userProfile?.displayName ?: "") }
        var langInput by remember { mutableStateOf(state.userProfile?.preferredLanguage ?: state.language) }
        AlertDialog(
            onDismissRequest = { showEditProfileDialog = false },
            title = { Text("Edit Profile") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(value = nameInput, onValueChange = { nameInput = it }, label = { Text("Display Name") }, singleLine = true)
                    Text("Preferred Language", style = MaterialTheme.typography.labelMedium)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("auto", "en", "hi", "hinglish").forEach { l ->
                            FilterChip(selected = langInput == l, onClick = { langInput = l }, label = { Text(l.uppercase()) })
                        }
                    }
                }
            },
            confirmButton = {
                Button(
                    enabled = nameInput.trim().length >= 2,
                    onClick = {
                        showEditProfileDialog = false
                        onUpdateProfile(nameInput.trim(), langInput)
                    }
                ) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { showEditProfileDialog = false }) { Text("Cancel") } }
        )
    }

    if (showChangePasswordDialog) {
        var currentPw by remember { mutableStateOf("") }
        var newPw by remember { mutableStateOf("") }
        var confirmPw by remember { mutableStateOf("") }
        AlertDialog(
            onDismissRequest = { showChangePasswordDialog = false },
            title = { Text("Change Password") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(
                        value = currentPw, onValueChange = { currentPw = it },
                        label = { Text("Current Password") }, singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                    OutlinedTextField(
                        value = newPw, onValueChange = { newPw = it },
                        label = { Text("New Password (min 8 chars)") }, singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                    OutlinedTextField(
                        value = confirmPw, onValueChange = { confirmPw = it },
                        label = { Text("Confirm New Password") }, singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                    if (confirmPw.isNotEmpty() && newPw != confirmPw) {
                        Text("Passwords do not match.", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.labelSmall)
                    }
                }
            },
            confirmButton = {
                Button(
                    enabled = currentPw.isNotBlank() && newPw.length >= 8 && newPw == confirmPw,
                    onClick = {
                        onChangePassword(currentPw, newPw) { showChangePasswordDialog = false }
                    }
                ) { Text("Update Password") }
            },
            dismissButton = { TextButton(onClick = { showChangePasswordDialog = false }) { Text("Cancel") } }
        )
    }

    if (showLogoutAllConfirm) {
        AlertDialog(
            onDismissRequest = { showLogoutAllConfirm = false },
            title = { Text("Logout From All Devices?") },
            text = { Text("This revokes every active sign-in session across all phones and browsers.") },
            confirmButton = {
                Button(onClick = {
                    showLogoutAllConfirm = false
                    onLogoutAllDevices()
                }) { Text("Logout All") }
            },
            dismissButton = { TextButton(onClick = { showLogoutAllConfirm = false }) { Text("Cancel") } }
        )
    }

    if (showResetPrefsConfirm) {
        AlertDialog(
            onDismissRequest = { showResetPrefsConfirm = false },
            title = { Text("Reset Editing Preferences?") },
            text = { Text("Reset ${state.preferences.size} saved editing preference(s) back to defaults?") },
            confirmButton = {
                Button(onClick = {
                    showResetPrefsConfirm = false
                    onResetPreferences()
                }) { Text("Reset Preferences") }
            },
            dismissButton = { TextButton(onClick = { showResetPrefsConfirm = false }) { Text("Cancel") } }
        )
    }

    pendingMemoryClear?.let { preview ->
        AlertDialog(
            onDismissRequest = { pendingMemoryClear = null },
            title = { Text("Clear AI Memory?") },
            text = { Text("Deletes ${preview.affectedRecords} learned AI memory preferences, feedback signals, and reference styles. Projects and media stay untouched.") },
            confirmButton = {
                Button(
                    onClick = {
                        pendingMemoryClear = null
                        onClearAiMemory()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                ) { Text("Clear Memory") }
            },
            dismissButton = { TextButton(onClick = { pendingMemoryClear = null }) { Text("Cancel") } }
        )
    }

    pendingPersonalWipe?.let { preview ->
        AlertDialog(
            onDismissRequest = { pendingPersonalWipe = null },
            title = { Text("Delete All Personal Data?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("Affected projects: ${preview.affectedProjects}")
                    Text("Affected files: ${preview.affectedFiles}")
                    Text("Recoverable storage: ${formatStorageSize(preview.recoverableBytes)}")
                    if (preview.activeJobsCount > 0) {
                        Text("${preview.activeJobsCount} active job(s) running. Cancel or wait before wiping.", color = MaterialTheme.colorScheme.error)
                    }
                    Text("Your account login stays active; all projects, uploads, generated assets, AI memory, brand kits, and voice profiles will be deleted.")
                }
            },
            confirmButton = {
                Button(
                    enabled = preview.activeJobsCount == 0,
                    onClick = {
                        pendingPersonalWipe = null
                        onDeletePersonalData()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                ) { Text("Delete Personal Data") }
            },
            dismissButton = { TextButton(onClick = { pendingPersonalWipe = null }) { Text("Cancel") } }
        )
    }

    pendingAccountDelete?.let { preview ->
        AlertDialog(
            onDismissRequest = { pendingAccountDelete = null },
            title = { Text("Permanently Delete Account?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Affected projects: ${preview.affectedProjects} • Files: ${preview.affectedFiles} • Storage: ${formatStorageSize(preview.recoverableBytes)}")
                    if (preview.activeJobsCount > 0) {
                        Text("${preview.activeJobsCount} active job(s) running — wait or cancel before deleting.", color = MaterialTheme.colorScheme.error)
                    }
                    Text("Enter your password to confirm irreversible account deletion:")
                    OutlinedTextField(
                        value = deleteAccountPassword,
                        onValueChange = { deleteAccountPassword = it },
                        label = { Text("Current Password") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation()
                    )
                }
            },
            confirmButton = {
                Button(
                    enabled = preview.activeJobsCount == 0 && deleteAccountPassword.isNotBlank(),
                    onClick = {
                        val pw = deleteAccountPassword
                        pendingAccountDelete = null
                        onDeleteAccountWithPassword(pw)
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                ) { Text("Delete Everything") }
            },
            dismissButton = { TextButton(onClick = { pendingAccountDelete = null }) { Text("Cancel") } }
        )
    }
}
