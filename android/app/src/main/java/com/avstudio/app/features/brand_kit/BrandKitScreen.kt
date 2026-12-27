package com.avstudio.app.features.brand_kit

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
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
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.core.model.BrandProfileRequestDto

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BrandKitScreen(
    state: AppUiState,
    onBack: () -> Unit,
    onCreateBrandKit: (BrandProfileRequestDto, Uri?) -> Unit,
    onDeleteBrandKit: (String) -> Unit
) {
    var name by remember { mutableStateOf("") }
    var tagline by remember { mutableStateOf("") }
    var website by remember { mutableStateOf("") }
    var primaryColor by remember { mutableStateOf("#7C3AED") }
    var accentColor by remember { mutableStateOf("#A78BFA") }
    var watermarkEnabled by remember { mutableStateOf(false) }
    var logoUri by remember { mutableStateOf<Uri?>(null) }

    val logoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        logoUri = uri
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Brand Kits") },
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
                        Text("Create Brand Profile", style = MaterialTheme.typography.titleMedium)
                        OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Brand Name") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        OutlinedTextField(value = tagline, onValueChange = { tagline = it }, label = { Text("Tagline / CTA") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        OutlinedTextField(value = website, onValueChange = { website = it }, label = { Text("Website") }, modifier = Modifier.fillMaxWidth(), singleLine = true)
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedTextField(value = primaryColor, onValueChange = { primaryColor = it }, label = { Text("Primary Hex") }, modifier = Modifier.weight(1f), singleLine = true)
                            OutlinedTextField(value = accentColor, onValueChange = { accentColor = it }, label = { Text("Accent Hex") }, modifier = Modifier.weight(1f), singleLine = true)
                        }
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween, modifier = Modifier.fillMaxWidth()) {
                            Text("Optional Brand Logo Watermark")
                            Switch(checked = watermarkEnabled, onCheckedChange = { watermarkEnabled = it })
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            OutlinedButton(
                                onClick = { logoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                                modifier = Modifier.weight(1f)
                            ) {
                                Icon(Icons.Default.Image, null)
                                Spacer(Modifier.width(6.dp))
                                Text(if (logoUri != null) "Logo Selected" else "Pick Logo")
                            }
                            Button(
                                onClick = {
                                    if (name.isNotBlank()) {
                                        onCreateBrandKit(
                                            BrandProfileRequestDto(
                                                name = name,
                                                tagline = tagline.ifBlank { null },
                                                website = website.ifBlank { null },
                                                primaryColor = primaryColor,
                                                accentColor = accentColor,
                                                watermarkEnabled = watermarkEnabled
                                            ),
                                            logoUri
                                        )
                                        name = ""
                                        tagline = ""
                                        website = ""
                                        logoUri = null
                                    }
                                },
                                modifier = Modifier.weight(1f),
                                enabled = name.isNotBlank()
                            ) { Text("Save Kit") }
                        }
                    }
                }
            }

            items(state.brandKits) { kit ->
                ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
                    Row(modifier = Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(kit.name, style = MaterialTheme.typography.titleMedium)
                            kit.tagline?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodyMedium) }
                            Text("Colors: ${kit.primaryColor} / ${kit.accentColor} • Font: ${kit.fontFamily}", style = MaterialTheme.typography.labelMedium)
                        }
                        IconButton(onClick = { onDeleteBrandKit(kit.id) }) { Icon(Icons.Default.Delete, "Delete") }
                    }
                }
            }
        }
    }
}
