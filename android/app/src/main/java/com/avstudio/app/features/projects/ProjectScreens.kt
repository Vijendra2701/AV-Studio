package com.avstudio.app.features.projects

import androidx.compose.foundation.horizontalScroll
import com.avstudio.app.ALL_30_EDITING_STYLES
import com.avstudio.app.GAMING_DIRECTOR_STYLES
import com.avstudio.app.AudioChoice
import com.avstudio.app.InternetMediaOptions
import com.avstudio.app.InternetMediaOptionsCard
import com.avstudio.app.VideoEnhancementControlsCard
import com.avstudio.app.audioInstruction
import com.avstudio.app.audioPreferenceParam
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.relocation.BringIntoViewRequester
import androidx.compose.foundation.relocation.bringIntoViewRequester
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.platform.LocalDensity
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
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
import androidx.core.content.ContextCompat
import com.avstudio.app.AppUiState
import com.avstudio.app.PendingUploadItem
import com.avstudio.app.features.home.ProjectRowCard
import com.avstudio.core.ui.VioletPrimary

@OptIn(ExperimentalMaterial3Api::class, androidx.compose.foundation.ExperimentalFoundationApi::class)
@Composable
fun NewProjectScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onStartVoiceRecord: () -> Unit,
    onStopVoiceRecord: () -> Unit,
    onPlayVoicePreview: () -> Unit,
    onUpdateVoiceDraft: (String) -> Unit,
    onLaunchProject: (String, String, String, String?, List<PendingUploadItem>, String, String, Int?, InternetMediaOptions, String, String?, Boolean, String, String) -> Unit
) {
    val context = LocalContext.current
    var title by remember { mutableStateOf("") }
    var platform by remember { mutableStateOf("youtube_video") }
    var aspectRatio by remember { mutableStateOf("original") }
    var editingStyle by remember { mutableStateOf("auto_ai_director") }
    var gamingDirectorStyle by rememberSaveable { mutableStateOf("auto") }
    var generateYoutubePkg by remember { mutableStateOf(false) }
    var showAllStylesDialog by remember { mutableStateOf(false) }
    var selectedBrandId by remember { mutableStateOf<String?>(null) }
    var stabilizationMode by rememberSaveable { mutableStateOf("auto") }
    var qualityEnhancementMode by rememberSaveable { mutableStateOf("auto") }
    var youtubeLink by rememberSaveable { mutableStateOf("") }
    val youtubeId = remember(youtubeLink) {
        runCatching {
            val uri = android.net.Uri.parse(youtubeLink.trim())
            val path = uri.pathSegments
            require(uri.scheme == "https" && uri.userInfo == null && uri.port == -1)
            when (uri.host?.lowercase()) {
                "youtu.be" -> path.singleOrNull()
                "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com" ->
                    when {
                        path == listOf("watch") -> uri.getQueryParameter("v")
                        path.size == 2 && path.first() in listOf("shorts", "live", "embed") -> path.last()
                        else -> null
                    }
                else -> null
            }?.takeIf { it.matches(Regex("[a-zA-Z0-9_-]{11}")) }
        }.getOrNull()
    }
    val invalidLink = youtubeLink.isNotBlank() && youtubeId == null
    var instruction by remember { mutableStateOf("") }
    var multiClipCount by remember { mutableStateOf(1) }
    var choice by rememberSaveable { mutableStateOf("") }
    var internetOptions by remember { mutableStateOf(InternetMediaOptions()) }
    val scrollState = rememberScrollState()
    val commandFocus = remember { FocusRequester() }
    val bringCommand = remember { BringIntoViewRequester() }
    var focused by remember { mutableStateOf(false) }
    val keyboard = WindowInsets.ime.getBottom(LocalDensity.current)
    LaunchedEffect(focused, keyboard, instruction) {
        if (focused || keyboard > 0) {
            withFrameNanos { }
            bringCommand.bringIntoView()
        }
    }
    val pickedItems = remember { mutableStateListOf<PendingUploadItem>() }

    LaunchedEffect(state.voiceTranscriptDraft) {
        if (state.voiceTranscriptDraft.isNotBlank()) {
            instruction = state.voiceTranscriptDraft
        }
    }

    val mediaPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia(10)
    ) { uris ->
        uris.forEachIndexed { idx, uri ->
            val mime = context.contentResolver.getType(uri) ?: ""
            val type = if (mime.startsWith("image/")) "image" else "video"
            pickedItems.add(PendingUploadItem(uri, type, "${type.uppercase()} ${pickedItems.size + idx + 1}"))
        }
    }

    val refPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) {
            pickedItems.add(PendingUploadItem(uri, "reference_video", "Reference Video"))
        }
    }

    var replacing by remember { mutableStateOf(false) }
    val audioPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            pickedItems.removeAll { it.mediaType == "audio" }
            pickedItems.add(PendingUploadItem(uri, "audio", "Audio Track"))
            if (replacing) choice = "song"
        }
    }

    val micPermLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) onStartVoiceRecord()
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("New Autonomous Project") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding).consumeWindowInsets(padding).navigationBarsPadding().imePadding()
                .padding(16.dp)
                .verticalScroll(scrollState),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            OutlinedTextField(
                value = title,
                onValueChange = { title = it },
                label = { Text("Project Title (optional)") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )

            Text("1. Upload Media", style = MaterialTheme.typography.titleMedium)
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = { mediaPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageAndVideo)) },
                    modifier = Modifier.weight(1f)
                ) {
                    Icon(Icons.Default.VideoCall, null)
                    Spacer(Modifier.width(4.dp))
                    Text("Videos/Photos")
                }
                OutlinedButton(onClick = { replacing = false; audioPicker.launch(arrayOf("audio/*")) }, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.AudioFile, null)
                    Spacer(Modifier.width(4.dp))
                    Text("Background audio")
                }
            }
            OutlinedButton(
                onClick = { refPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly)) },
                modifier = Modifier.fillMaxWidth()
            ) {
                Icon(Icons.Default.Style, null)
                Spacer(Modifier.width(6.dp))
                Text("Upload reference video")
            }
            OutlinedTextField(
                value = youtubeLink,
                onValueChange = { youtubeLink = it.trim() },
                singleLine = true,
                isError = invalidLink,
                label = { Text("YouTube reference URL (optional)") },
                placeholder = { Text("https://youtu.be/…") },
                supportingText = {
                    Text(if (invalidLink) "Paste an HTTPS YouTube video or Shorts link."
                    else "Uses public preview colours only. Explicit colour commands take priority. Upload a clip for pacing.")
                },
                modifier = Modifier.fillMaxWidth()
            )
            if (youtubeId != null) {
                TextButton(onClick = { youtubeLink = "" }) { Text("Remove YouTube reference") }
            }

            if (pickedItems.isNotEmpty()) {
                Card(modifier = Modifier.fillMaxWidth()) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        pickedItems.forEachIndexed { idx, item ->
                            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                                Text("${item.label} (${item.mediaType})", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                                IconButton(onClick = { pickedItems.removeAt(idx) }) { Icon(Icons.Default.Delete, "Remove") }
                            }
                        }
                    }
                }
            }

            Text("2. Platform, Style & Aspect Ratio", style = MaterialTheme.typography.titleMedium)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
                listOf("9:16", "16:9", "1:1", "4:5", "21:9", "original").forEach { ar ->
                    FilterChip(
                        selected = aspectRatio == ar,
                        onClick = { aspectRatio = ar },
                        label = { Text(if (ar == "original") "Original" else ar) }
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
                listOf("instagram_reel" to "Reels", "youtube_shorts" to "Shorts", "youtube_video" to "YouTube", "product_ad" to "Product Ad").forEach { (k, v) ->
                    FilterChip(
                        selected = platform == k,
                        onClick = {
                            platform = k
                            if (k == "youtube_video") {
                                if (editingStyle == "auto_ai_director") editingStyle = "professional_youtube"
                                generateYoutubePkg = true
                            }
                        },
                        label = { Text(v) }
                    )
                }
            }

            val selectedStyleLabel = ALL_30_EDITING_STYLES.firstOrNull { it.first == editingStyle }?.second ?: editingStyle
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("AI Editing Style: $selectedStyleLabel", style = MaterialTheme.typography.labelLarge, modifier = Modifier.weight(1f))
                TextButton(onClick = { showAllStylesDialog = true }) { Text("All 30 Styles") }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
                ALL_30_EDITING_STYLES.take(10).forEach { (sid, label) ->
                    FilterChip(
                        selected = editingStyle == sid,
                        onClick = {
                            editingStyle = sid
                            if (sid == "gaming") generateYoutubePkg = true
                        },
                        label = { Text(label) }
                    )
                }
            }
            if (editingStyle == "gaming") {
                Text("AI Gaming Director Mode", style = MaterialTheme.typography.labelLarge)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
                    GAMING_DIRECTOR_STYLES.forEach { (gid, glabel) ->
                        FilterChip(
                            selected = gamingDirectorStyle == gid,
                            onClick = { gamingDirectorStyle = gid },
                            label = { Text(glabel) }
                        )
                    }
                }
            }
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Generate YouTube SEO, Chapters & Thumbnail", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                Switch(checked = generateYoutubePkg, onCheckedChange = { generateYoutubePkg = it })
            }

            if (showAllStylesDialog) {
                AlertDialog(
                    onDismissRequest = { showAllStylesDialog = false },
                    title = { Text("Choose AI Editing Style (30 Presets)") },
                    text = {
                        LazyColumn(modifier = Modifier.heightIn(max = 360.dp)) {
                            items(ALL_30_EDITING_STYLES) { (sid, label) ->
                                Row(
                                    modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    RadioButton(selected = editingStyle == sid, onClick = {
                                        editingStyle = sid
                                        showAllStylesDialog = false
                                    })
                                    Spacer(Modifier.width(6.dp))
                                    Text(label, modifier = Modifier.weight(1f))
                                }
                            }
                        }
                    },
                    confirmButton = { TextButton(onClick = { showAllStylesDialog = false }) { Text("Close") } }
                )
            }

            if (state.brandKits.isNotEmpty()) {
                Text("Brand Kit", style = MaterialTheme.typography.titleMedium)
                Row(modifier = Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = selectedBrandId == null, onClick = { selectedBrandId = null }, label = { Text("None") })
                    state.brandKits.forEach { kit ->
                        FilterChip(selected = selectedBrandId == kit.id, onClick = { selectedBrandId = kit.id }, label = { Text(kit.name) })
                    }
                }
            }

            val missingSong = choice == "song" && pickedItems.none { it.mediaType == "audio" } && !internetOptions.autoSearchInternet
            Text("3. Internet Media, Stabilisation & Quality", style = MaterialTheme.typography.titleMedium)
            InternetMediaOptionsCard(
                options = internetOptions,
                onChange = { internetOptions = it },
                defaultExpanded = true
            )
            VideoEnhancementControlsCard(
                stabilizationMode = stabilizationMode,
                onStabilizationChange = { stabilizationMode = it },
                qualityMode = qualityEnhancementMode,
                onQualityChange = { qualityEnhancementMode = it },
                defaultExpanded = false
            )
            AudioChoice(choice, { choice = it }) { replacing = true; audioPicker.launch(arrayOf("audio/*")) }
            Text(when {
                missingSong -> "Attach an audio file or enable Internet search."
                choice == "song" -> if (pickedItems.any { it.mediaType == "audio" }) "Attached song replaces original sound." else "AI will discover verified CC0 music online."
                choice == "" -> "Original voice stays unless your command changes it."
                else -> "Selected audio preference guides the autonomous edit."
            }, style = MaterialTheme.typography.bodySmall)
            Text("4. Editing Instructions (English, Hindi, or Hinglish)", style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(
                value = instruction,
                onValueChange = {
                    instruction = it
                    onUpdateVoiceDraft(it)
                },
                label = { Text("Editing command") },
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 120.dp, max = 220.dp)
                    .focusRequester(commandFocus)
                    .bringIntoViewRequester(bringCommand)
                    .onFocusChanged { focused = it.isFocused },
                maxLines = 7
            )

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilledTonalButton(onClick = {
                    if (state.isRecordingVoice) {
                        onStopVoiceRecord()
                    } else {
                        val granted = ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                        if (granted) onStartVoiceRecord() else micPermLauncher.launch(Manifest.permission.RECORD_AUDIO)
                    }
                }) {
                    Icon(if (state.isRecordingVoice) Icons.Default.Stop else Icons.Default.Mic, null)
                    Spacer(Modifier.width(6.dp))
                    Text(if (state.isRecordingVoice) "Stop Recording" else "Voice Command")
                }

                if (state.recordedVoiceFile != null && !state.isRecordingVoice) {
                    OutlinedButton(onClick = onPlayVoicePreview) {
                        Icon(Icons.Default.PlayArrow, null)
                        Text("Preview Voice")
                    }
                }
            }

            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                Text("Short Clips to Generate: $multiClipCount", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                Row {
                    IconButton(enabled = multiClipCount > 1, onClick = { if (multiClipCount > 1) multiClipCount-- }) { Icon(Icons.Default.Remove, null) }
                    IconButton(enabled = multiClipCount < 5, onClick = { if (multiClipCount < 5) multiClipCount++ }) { Icon(Icons.Default.Add, null) }
                }
            }

            if (state.uploadProgress != null) {
                LinearProgressIndicator(progress = { state.uploadProgress }, modifier = Modifier.fillMaxWidth())
                Text(state.uploadStatusText ?: "Uploading...", style = MaterialTheme.typography.labelMedium)
            }

            if (state.errorBanner != null) {
                Text(state.errorBanner, color = MaterialTheme.colorScheme.error)
            }

            var submitted by remember { mutableStateOf(false) }
            LaunchedEffect(state.isBusy, state.errorBanner) {
                if (!state.isBusy && state.errorBanner != null) {
                    submitted = false
                }
            }
            Button(
                onClick = {
                    if (!submitted && !state.isBusy) {
                        submitted = true
                        val gamingPrefix = if (editingStyle == "gaming" && gamingDirectorStyle != "auto") {
                            val lbl = GAMING_DIRECTOR_STYLES.firstOrNull { it.first == gamingDirectorStyle }?.second ?: gamingDirectorStyle
                            "Edit as $lbl gaming video. "
                        } else if (editingStyle == "gaming") {
                            "Edit as YouTube gaming video. "
                        } else ""
                        onLaunchProject(
                            title,
                            platform,
                            aspectRatio,
                            selectedBrandId,
                            pickedItems.toList(),
                            (youtubeId?.let { "AVREF:$it " } ?: "") +
                                audioInstruction(gamingPrefix + instruction.ifBlank { if (youtubeId == null) "Create a professional engaging video" else "Apply reference palette" }, choice),
                            if (state.recordedVoiceFile != null) "voice" else "text",
                            if (multiClipCount > 1) multiClipCount else null,
                            internetOptions,
                            audioPreferenceParam(choice),
                            editingStyle,
                            generateYoutubePkg,
                            stabilizationMode,
                            qualityEnhancementMode
                        )
                    }
                },
                enabled = !invalidLink && !submitted && !state.isBusy && !missingSong && pickedItems.any { it.mediaType == "video" || it.mediaType == "image" },
                modifier = Modifier.fillMaxWidth().height(54.dp),
                shape = RoundedCornerShape(14.dp),
                colors = ButtonDefaults.buttonColors(containerColor = VioletPrimary)
            ) {
                Icon(Icons.Default.AutoAwesome, null)
                Spacer(Modifier.width(8.dp))
                Text("Start Autonomous AI Editing")
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ProjectHistoryScreen(
    onManage: (List<String>, Boolean) -> Unit,
    onPreviewCleanup: (String, String, List<String>, (com.avstudio.core.model.ProjectCleanupResponseDto) -> Unit) -> Unit,
    onExecuteCleanup: (String, String, List<String>) -> Unit,
    state: AppUiState,
    onBack: () -> Unit,
    onOpenProject: (String) -> Unit
) {
    var selectedIds by remember { mutableStateOf<Set<String>>(emptySet()) }
    var filter by remember { mutableStateOf("all") }
    var pendingPreview by remember { mutableStateOf<com.avstudio.core.model.ProjectCleanupResponseDto?>(null) }
    var pendingActionLabel by remember { mutableStateOf("") }
    var menu by remember { mutableStateOf(false) }
    var projectMenu by remember { mutableStateOf<String?>(null) }

    fun formatBytesShort(bytes: Long): String = when {
        bytes >= 1024L * 1024L * 1024L -> String.format("%.2f GB", bytes / (1024.0 * 1024.0 * 1024.0))
        bytes >= 1024L * 1024L -> String.format("%.2f MB", bytes / (1024.0 * 1024.0))
        bytes >= 1024L -> String.format("%.1f KB", bytes / 1024.0)
        else -> "$bytes B"
    }

    fun requestCleanup(scope: String, action: String, ids: List<String>, label: String) {
        onPreviewCleanup(scope, action, ids) { preview ->
            pendingActionLabel = label
            pendingPreview = preview
        }
    }

    pendingPreview?.let { preview ->
        val isChat = preview.action == "clear_chats"
        AlertDialog(
            onDismissRequest = { pendingPreview = null },
            title = { Text(if (isChat) "Confirm Clear Chat History" else "Confirm $pendingActionLabel") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (preview.affectedProjects == 0) {
                        Text(
                            if (preview.skippedActiveCount > 0)
                                "No eligible projects can be modified right now (${preview.skippedActiveCount} active project(s) are currently processing and protected)."
                            else "No matching projects found for this action."
                        )
                    } else {
                        Text("Affected projects: ${preview.affectedProjects}")
                        if (!isChat) {
                            Text("Affected files: ${preview.affectedFiles}")
                            Text("Recoverable storage: ${formatBytesShort(preview.recoverableBytes)}")
                        } else {
                            Text("Uploaded media, edited renders, and versions stay safe.")
                        }
                        if (preview.skippedActiveCount > 0) {
                            Text(
                                "${preview.skippedActiveCount} active project(s) with running jobs will be skipped safely.",
                                color = MaterialTheme.colorScheme.primary
                            )
                        }
                        if (!isChat) {
                            Text("Original files in your mobile gallery will never be deleted.", style = MaterialTheme.typography.bodySmall)
                        }
                    }
                }
            },
            confirmButton = {
                if (preview.affectedProjects > 0) {
                    TextButton(onClick = {
                        onExecuteCleanup(preview.scope, preview.action, preview.projectIds)
                        if (!isChat) {
                            selectedIds = selectedIds - preview.projectIds.toSet()
                        }
                        pendingPreview = null
                    }) {
                        Text(
                            if (isChat) "Clear Chats" else "Delete (${preview.affectedProjects})",
                            color = MaterialTheme.colorScheme.error
                        )
                    }
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingPreview = null }) {
                    Text(if (preview.affectedProjects == 0) "Close" else "Cancel")
                }
            }
        )
    }

    val filtered = remember(state.projects, filter) {
        if (filter == "all") state.projects else state.projects.filter { it.status == filter }
    }
    val validSelected = remember(selectedIds, state.projects) {
        val allIds = state.projects.map { it.id }.toSet()
        selectedIds.intersect(allIds)
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Text(if (validSelected.isNotEmpty()) "${validSelected.size} Selected" else "Project History")
                },
                actions = {
                    if (filtered.isNotEmpty()) {
                        TextButton(onClick = {
                            selectedIds = if (validSelected.size == filtered.size) emptySet()
                            else filtered.map { it.id }.toSet()
                        }) {
                            Text(if (validSelected.size == filtered.size) "Unselect" else "Select All")
                        }
                    }
                    IconButton(onClick = { menu = true }, enabled = !state.isBusy && state.projects.isNotEmpty()) {
                        Icon(Icons.Default.MoreVert, "More project options")
                    }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        DropdownMenuItem(text = { Text("Clear all chat history") }, onClick = {
                            menu = false; requestCleanup("all", "clear_chats", emptyList(), "Clear All Chat History")
                        })
                        DropdownMenuItem(text = { Text("Delete all failed projects") }, onClick = {
                            menu = false; requestCleanup("failed", "delete_projects", emptyList(), "Delete All Failed Projects")
                        })
                        DropdownMenuItem(text = { Text("Delete all completed projects") }, onClick = {
                            menu = false; requestCleanup("completed", "delete_projects", emptyList(), "Delete All Completed Projects")
                        })
                        DropdownMenuItem(text = { Text("Delete all cancelled projects") }, onClick = {
                            menu = false; requestCleanup("cancelled", "delete_projects", emptyList(), "Delete All Cancelled Projects")
                        })
                        DropdownMenuItem(text = { Text("Clear complete project history", color = MaterialTheme.colorScheme.error) }, onClick = {
                            menu = false; requestCleanup("all", "delete_projects", emptyList(), "Clear Complete History")
                        })
                    }
                },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } }
            )
        }
    ) { padding ->
        Column(modifier = Modifier.fillMaxSize().padding(padding).padding(16.dp)) {
            Row(modifier = Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf(
                    "all" to "All (${state.projects.size})",
                    "processing" to "Active",
                    "completed" to "Completed",
                    "failed" to "Failed",
                    "cancelled" to "Cancelled",
                    "draft" to "Drafts"
                ).forEach { (k, lbl) ->
                    FilterChip(selected = filter == k, onClick = { filter = k }, label = { Text(lbl) })
                }
            }
            Spacer(Modifier.height(8.dp))
            Row(modifier = Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    enabled = !state.isBusy && validSelected.isNotEmpty(),
                    onClick = { requestCleanup("selected", "delete_projects", validSelected.toList(), "Delete Selected Projects") }
                ) { Text("Delete Selected (${validSelected.size})") }
                OutlinedButton(
                    enabled = !state.isBusy && state.projects.any { it.status == "failed" },
                    onClick = { requestCleanup("failed", "delete_projects", emptyList(), "Delete All Failed Projects") }
                ) { Text("Delete Failed") }
                OutlinedButton(
                    enabled = !state.isBusy && state.projects.any { it.status == "completed" },
                    onClick = { requestCleanup("completed", "delete_projects", emptyList(), "Delete All Completed Projects") }
                ) { Text("Delete Completed") }
                OutlinedButton(
                    enabled = !state.isBusy && state.projects.any { it.status == "cancelled" },
                    onClick = { requestCleanup("cancelled", "delete_projects", emptyList(), "Delete All Cancelled Projects") }
                ) { Text("Delete Cancelled") }
                OutlinedButton(
                    enabled = !state.isBusy && state.projects.isNotEmpty(),
                    onClick = { requestCleanup("all", "clear_chats", emptyList(), "Clear All Chat History") }
                ) { Text("Clear All Chats") }
                OutlinedButton(
                    enabled = !state.isBusy && state.projects.isNotEmpty(),
                    onClick = { requestCleanup("all", "delete_projects", emptyList(), "Clear Complete History") }
                ) { Text("Clear History", color = MaterialTheme.colorScheme.error) }
            }
            Spacer(Modifier.height(10.dp))
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                item {
                    if (state.isBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
                    state.errorBanner?.let { Text(it, color = MaterialTheme.colorScheme.error) }
                    state.statusBanner?.let { Text(it, color = VioletPrimary) }
                    if (filtered.isEmpty() && !state.isBusy) Text("No projects here")
                }
                items(filtered, key = { it.id }) { p ->
                    val checked = p.id in validSelected
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Checkbox(
                            checked = checked,
                            onCheckedChange = { isChecked ->
                                selectedIds = if (isChecked) selectedIds + p.id else selectedIds - p.id
                            }
                        )
                        Box(Modifier.weight(1f)) { ProjectRowCard(p) { if (!state.isBusy) onOpenProject(p.id) } }
                        IconButton(
                            onClick = { requestCleanup("selected", "clear_chats", listOf(p.id), "Clear Chat for ${p.title}") },
                            enabled = !state.isBusy
                        ) { Icon(Icons.Default.Forum, "Clear chat") }
                        IconButton(
                            onClick = { requestCleanup("selected", "delete_projects", listOf(p.id), "Delete ${p.title}") },
                            enabled = !state.isBusy
                        ) { Icon(Icons.Default.DeleteOutline, "Delete project", tint = MaterialTheme.colorScheme.error) }
                        Box {
                            IconButton(onClick = { projectMenu = p.id }, enabled = !state.isBusy) {
                                Icon(Icons.Default.MoreVert, "Manage ${p.title}")
                            }
                            DropdownMenu(expanded = projectMenu == p.id, onDismissRequest = { projectMenu = null }) {
                                DropdownMenuItem(text = { Text("Clear chat history") }, onClick = {
                                    projectMenu = null; requestCleanup("selected", "clear_chats", listOf(p.id), "Clear Chat for ${p.title}")
                                })
                                DropdownMenuItem(text = { Text("Delete project", color = MaterialTheme.colorScheme.error) }, onClick = {
                                    projectMenu = null; requestCleanup("selected", "delete_projects", listOf(p.id), "Delete ${p.title}")
                                })
                            }
                        }
                    }
                }
            }
        }
    }
}
