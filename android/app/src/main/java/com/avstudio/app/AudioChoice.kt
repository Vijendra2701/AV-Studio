package com.avstudio.app

import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier

private val choices = linkedMapOf(
    "" to "Follow command",
    "original" to "Keep original voice",
    "deeper" to "Deeper voice (−3)",
    "higher" to "Higher voice (+3)",
    "mute" to "Mute all audio",
    "song" to "Replace with song"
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
                Text(choices.getValue(choice))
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
