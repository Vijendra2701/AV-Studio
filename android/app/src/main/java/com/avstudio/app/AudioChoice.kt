package com.avstudio.app

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoFixHigh
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.Public
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.avstudio.core.model.MediaLicenceRecordDto
import com.avstudio.core.ui.VioletAccent

data class InternetMediaOptions(
    val autoSearchInternet: Boolean = true,
    val verifiedCopyrightFreeOnly: Boolean = true,
    val autoSelectMedia: Boolean = true,
    val preserveOriginalVoice: Boolean = true,
    val autoSyncMedia: Boolean = true
)

private val choices = linkedMapOf(
    "" to "Follow command",
    "original" to "Keep original voice",
    "deeper" to "Change voice (Deeper −3)",
    "higher" to "Change voice (Higher +3)",
    "female_style" to "Change voice (Female style)",
    "male_style" to "Change voice (Male style)",
    "cartoon" to "Change voice (Cartoon)",
    "robotic" to "Change voice (Robotic)",
    "narrator_pro" to "Professional Narrator",
    "narrator_documentary" to "Documentary Narrator",
    "narrator_funny" to "Funny Narrator",
    "song" to "Replace with music",
    "add_background_music" to "Add background music",
    "mute" to "Remove original audio"
)

fun audioPreferenceParam(choice: String): String = when (choice) {
    "original" -> "keep_original"
    "deeper", "higher", "female_style", "male_style", "cartoon", "robotic",
    "narrator_pro", "narrator_documentary", "narrator_funny" -> "change_voice"
    "song" -> "replace_with_music"
    "add_background_music" -> "add_background_music"
    "mute" -> "remove_original_audio"
    else -> "follow_command"
}

val ALL_30_EDITING_STYLES: List<Pair<String, String>> = listOf(
    "auto_ai_director" to "Auto AI Director",
    "professional_youtube" to "Professional YouTube",
    "cinematic" to "Cinematic",
    "educational" to "Educational",
    "documentary" to "Documentary",
    "talking_head" to "Talking Head",
    "podcast" to "Podcast",
    "interview" to "Interview",
    "funny_meme" to "Funny & Meme",
    "gaming" to "Gaming",
    "travel_vlog" to "Travel Vlog",
    "daily_vlog" to "Daily Vlog",
    "tech_review" to "Technology Review",
    "product_review" to "Product Review",
    "product_ad" to "Product Ad",
    "luxury_ad" to "Luxury Ad",
    "corporate" to "Corporate",
    "wedding" to "Wedding",
    "motivational" to "Motivational",
    "storytelling" to "Storytelling",
    "news" to "News",
    "tutorial" to "Tutorial / Screen",
    "fitness" to "Fitness",
    "food_cooking" to "Food & Cooking",
    "fashion" to "Fashion",
    "real_estate" to "Real Estate",
    "business_finance" to "Business & Finance",
    "youtube_shorts" to "YouTube Shorts",
    "instagram_reels" to "Instagram Reels",
    "minimal_professional" to "Minimal Professional"
)

val GAMING_DIRECTOR_STYLES: List<Pair<String, String>> = listOf(
    "auto" to "Auto Detect",
    "professional_gameplay" to "Professional Gameplay",
    "funny_gaming" to "Funny Gaming",
    "cinematic_gaming" to "Cinematic Gaming",
    "competitive_gaming" to "Competitive Gaming",
    "gaming_highlights" to "Gaming Highlights",
    "horror_gaming" to "Horror Gaming",
    "gaming_walkthrough" to "Gaming Walkthrough",
    "gaming_montage" to "Gaming Montage",
    "story_based_gaming" to "Story-Based Gaming",
    "gaming_commentary" to "Gaming Commentary"
)

fun audioInstruction(text: String, choice: String): String =
    if (choice.isBlank()) text.trim()
    else text.trim().take(3400) + "\nAudio choice: " + choice

@Composable
fun AudioChoice(choice: String, onChange: (String) -> Unit, onPick: () -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) {
            TextButton(onClick = { expanded = true }) {
                Text(choices[choice] ?: "Follow command")
                Icon(Icons.Default.ArrowDropDown, "Audio options")
            }
            DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                choices.forEach { (id, label) ->
                    DropdownMenuItem(text = { Text(label) }, onClick = {
                        onChange(id)
                        expanded = false
                    })
                }
            }
        }
        TextButton(onClick = onPick) { Text("Attach song") }
    }
}

@Composable
fun InternetMediaOptionsCard(
    options: InternetMediaOptions,
    onChange: (InternetMediaOptions) -> Unit,
    defaultExpanded: Boolean = false
) {
    var expanded by remember { mutableStateOf(defaultExpanded) }
    OutlinedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
        Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Icon(Icons.Default.Public, null, tint = VioletAccent, modifier = Modifier.size(18.dp))
                    Text(
                        if (options.autoSearchInternet) "Internet Media: Auto CC0 Search ON" else "Internet Media: Local Only",
                        style = MaterialTheme.typography.labelLarge
                    )
                }
                TextButton(onClick = { expanded = !expanded }) {
                    Text(if (expanded) "Hide" else "Options")
                    Icon(if (expanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null)
                }
            }
            if (expanded) {
                OptionCheckRow("Automatically search the internet", options.autoSearchInternet) {
                    onChange(options.copy(autoSearchInternet = it))
                }
                OptionCheckRow("Use verified copyright-free assets", options.verifiedCopyrightFreeOnly) {
                    onChange(options.copy(verifiedCopyrightFreeOnly = it))
                }
                OptionCheckRow("Automatically select suitable media", options.autoSelectMedia) {
                    onChange(options.copy(autoSelectMedia = it))
                }
                OptionCheckRow("Preserve original voice", options.preserveOriginalVoice) {
                    onChange(options.copy(preserveOriginalVoice = it))
                }
                OptionCheckRow("Automatically synchronise media", options.autoSyncMedia) {
                    onChange(options.copy(autoSyncMedia = it))
                }
            }
        }
    }
}

@Composable
private fun OptionCheckRow(label: String, checked: Boolean, onCheckedChange: (Boolean) -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically
    ) {
        Checkbox(checked = checked, onCheckedChange = onCheckedChange)
        Text(label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
    }
}

@Composable
fun MediaLicencesCard(licences: List<MediaLicenceRecordDto>) {
    if (licences.isEmpty()) return
    var expanded by remember { mutableStateOf(false) }
    ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp)) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("Media Sources & Licences (${licences.size})", style = MaterialTheme.typography.titleSmall)
                TextButton(onClick = { expanded = !expanded }) {
                    Text(if (expanded) "Hide" else "View")
                }
            }
            if (expanded) {
                licences.forEach { rec ->
                    HorizontalDivider(modifier = Modifier.padding(vertical = 2.dp))
                    Text("${rec.assetName} [${rec.licenceType.uppercase()} • ${rec.verificationStatus}]", style = MaterialTheme.typography.labelMedium, color = VioletAccent)
                    Text("Source: ${rec.downloadSource} • By ${rec.creator}", style = MaterialTheme.typography.bodySmall)
                    if (rec.notes.isNotBlank()) {
                        Text(rec.notes, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

val STABILIZATION_MODES: List<Pair<String, String>> = listOf(
    "off" to "Off",
    "auto" to "Auto (Default)",
    "low" to "Low",
    "medium" to "Medium",
    "high" to "High",
    "maximum" to "Maximum"
)

val QUALITY_ENHANCEMENT_MODES: List<Pair<String, String>> = listOf(
    "off" to "Off",
    "auto" to "Auto (Default)",
    "high" to "High Quality",
    "maximum" to "Maximum Quality"
)

fun formatTimestampSec(seconds: Double?): String {
    if (seconds == null || seconds.isNaN() || seconds < 0.0) return "00:00.0"
    val mins = (seconds / 60.0).toInt()
    val rem = seconds - (mins * 60)
    return String.format("%02d:%04.1f", mins, rem)
}

@Composable
fun VideoEnhancementControlsCard(
    stabilizationMode: String,
    onStabilizationChange: (String) -> Unit,
    qualityMode: String,
    onQualityChange: (String) -> Unit,
    defaultExpanded: Boolean = false
) {
    var expanded by remember { mutableStateOf(defaultExpanded) }
    val stabLabel = STABILIZATION_MODES.firstOrNull { it.first == stabilizationMode }?.second ?: "Auto (Default)"
    val qualLabel = QUALITY_ENHANCEMENT_MODES.firstOrNull { it.first == qualityMode }?.second ?: "Auto (Default)"

    OutlinedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(12.dp)) {
        Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Row(
                    modifier = Modifier.weight(1f),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Icon(Icons.Default.AutoFixHigh, null, tint = VioletAccent, modifier = Modifier.size(18.dp))
                    Text(
                        "Stabilisation: $stabLabel • Quality: $qualLabel",
                        style = MaterialTheme.typography.labelMedium
                    )
                }
                TextButton(onClick = { expanded = !expanded }) {
                    Text(if (expanded) "Hide" else "Enhance")
                    Icon(if (expanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore, null)
                }
            }
            if (expanded) {
                Text("Video Stabilisation", style = MaterialTheme.typography.labelMedium)
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    STABILIZATION_MODES.forEach { (id, label) ->
                        FilterChip(
                            selected = stabilizationMode == id,
                            onClick = { onStabilizationChange(id) },
                            label = { Text(label) }
                        )
                    }
                }
                Text("Video Quality Enhancement", style = MaterialTheme.typography.labelMedium)
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    QUALITY_ENHANCEMENT_MODES.forEach { (id, label) ->
                        FilterChip(
                            selected = qualityMode == id,
                            onClick = { onQualityChange(id) },
                            label = { Text(label) }
                        )
                    }
                }
            }
        }
    }
}
