package com.avstudio.app.features.generation

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.avstudio.app.AppUiState
import com.avstudio.core.ui.VioletAccent

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun GenerationScreen(
    initialTab: String,
    state: AppUiState,
    onBack: () -> Unit,
    onGenerate: (String, String, String?, String) -> Unit
) {
    var selectedType by rememberSaveable { mutableStateOf(initialTab) }
    var prompt by rememberSaveable { mutableStateOf("") }
    var mood by rememberSaveable { mutableStateOf("cinematic") }
    var aspectRatio by rememberSaveable { mutableStateOf("9:16") }

    val context = LocalContext.current
    val focus = LocalFocusManager.current
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("AI Media Studio") },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.Default.ArrowBack, "Back") } }
            )
        }
    ) { padding ->
        LazyColumn(modifier = Modifier.fillMaxSize().padding(padding).consumeWindowInsets(padding).imePadding(),
            contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("image" to "Image", "video" to "Video", "music" to "Music", "voice" to "Voice").forEach { (k, label) ->
                    FilterChip(
                        selected = selectedType == k,
                        onClick = { selectedType = k },
                        label = { Text(label) }
                    )
                }
            }

            OutlinedTextField(
                value = prompt,
                onValueChange = { prompt = it },
                label = { Text("Describe the $selectedType to generate") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 2, maxLines = 5
            )

            if (selectedType == "music") {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    listOf("cinematic", "corporate", "ambient", "energetic", "relaxing").forEach { m ->
                        FilterChip(selected = mood == m, onClick = { mood = m }, label = { Text(m) })
                    }
                }
            } else if (selectedType in listOf("image", "video")) {
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("9:16", "16:9", "1:1").forEach { ar ->
                        FilterChip(selected = aspectRatio == ar, onClick = { aspectRatio = ar }, label = { Text(ar) })
                    }
                }
            }

            if (selectedType in listOf("image", "video")) {
                Text(if (state.isBusy) "Generating on CPU. This may take several minutes."
                    else "CPU preview • Images or 5-second low-frame-rate videos. English prompts work best.")
            }
            Button(
                onClick = { focus.clearFocus(); onGenerate(selectedType, prompt, if (selectedType == "music") mood else null, aspectRatio) },
                enabled = prompt.isNotBlank() && !state.isBusy,
                modifier = Modifier.fillMaxWidth().height(50.dp),
                shape = RoundedCornerShape(12.dp)
            ) {
                if (state.isBusy) CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                else Text("Generate $selectedType")
            }

            if (state.errorBanner != null) {
                Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.error.copy(alpha = 0.14f))) {
                    Text(state.errorBanner, modifier = Modifier.padding(12.dp), color = MaterialTheme.colorScheme.error)
                }
            }
            if (state.statusBanner != null) {
                Text(state.statusBanner, color = VioletAccent)
            }

            Text("Generated Assets", style = MaterialTheme.typography.titleMedium)
            }
            }
                items(state.generatedAssets, key = { it.id }) { asset ->
                    ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text("${asset.assetType.uppercase()} • ${asset.providerName} (${asset.modelName})", style = MaterialTheme.typography.titleMedium)
                            Text(asset.promptText, style = MaterialTheme.typography.bodyMedium)
                            Text("Status: ${asset.status} • License: ${asset.licenseTag}", style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                            asset.errorMessage?.let { errMsg ->
                                Text(errMsg, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
                            }
                            asset.assetUrl?.let { link ->
                                OutlinedButton(onClick = {
                                    val intent = android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse(link))
                                    try {
                                        context.startActivity(intent)
                                    } catch (_: android.content.ActivityNotFoundException) {
                                        android.widget.Toast.makeText(context, "No browser available", android.widget.Toast.LENGTH_LONG).show()
                                    }
                                }) { Text("Open ${asset.assetType}") }
                            }
                            if (asset.assetType == "image" && asset.assetUrl != null) {
                                AsyncImage(model = asset.assetUrl, contentDescription = null, modifier = Modifier.fillMaxWidth().height(160.dp))
                            }
                        }
                    }
                }
        }
    }
}
