package com.avstudio.app.features.authentication

import androidx.compose.foundation.background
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
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.avstudio.app.AppUiState
import com.avstudio.core.ui.VioletAccent
import com.avstudio.core.ui.VioletDeep
import com.avstudio.core.ui.VioletPrimary
import kotlinx.coroutines.delay

@Composable
fun SplashScreen(
    isLoggedIn: Boolean,
    onboardingSeen: Boolean,
    onNavigateNext: (String) -> Unit
) {
    LaunchedEffect(Unit) {
        delay(900)
        val dest = when {
            !onboardingSeen -> "onboarding"
            isLoggedIn -> "home"
            else -> "auth"
        }
        onNavigateNext(dest)
    }
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Brush.verticalGradient(listOf(MaterialTheme.colorScheme.background, VioletDeep.copy(alpha = 0.25f)))),
        contentAlignment = Alignment.Center
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Surface(
                shape = RoundedCornerShape(24.dp),
                color = VioletPrimary,
                modifier = Modifier.size(84.dp)
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(Icons.Default.AutoAwesome, contentDescription = null, tint = MaterialTheme.colorScheme.onPrimary, modifier = Modifier.size(44.dp))
                }
            }
            Spacer(Modifier.height(18.dp))
            Text("AV Studio", style = MaterialTheme.typography.headlineLarge)
            Text("Autonomous AI Video Editor", style = MaterialTheme.typography.bodyMedium, color = VioletAccent)
            Spacer(Modifier.height(24.dp))
            CircularProgressIndicator(modifier = Modifier.size(28.dp), strokeWidth = 2.5.dp)
        }
    }
}

@Composable
fun OnboardingScreen(onFinish: () -> Unit) {
    val items = listOf(
        Triple(Icons.Default.MovieFilter, "Autonomous AI Editing", "Upload raw clips and describe what you want in English, Hindi, or Hinglish. No manual timelines needed."),
        Triple(Icons.Default.RecordVoiceOver, "Original Voice Preserved", "Your voice, accent, pitch, and timing stay untouched unless you explicitly ask to modify or enhance them."),
        Triple(Icons.Default.AutoFixHigh, "Smart Creative Direction", "Automatic scene cuts, safe-area subtitles, color grading, transitions, and music ducking."),
        Triple(Icons.Default.CloudDone, "Private & Online Processing", "Heavy rendering and AI orchestration run securely on your configured server with resumable transfers.")
    )
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(24.dp)
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.SpaceBetween
    ) {
        Column {
            Spacer(Modifier.height(24.dp))
            Text("Welcome to AV Studio", style = MaterialTheme.typography.headlineLarge)
            Spacer(Modifier.height(6.dp))
            Text("Your personal autonomous AI video editor.", style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(24.dp))
            items.forEach { (icon, title, desc) ->
                OnboardingRow(icon, title, desc)
                Spacer(Modifier.height(14.dp))
            }
        }
        Button(
            onClick = onFinish,
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp),
            shape = RoundedCornerShape(14.dp)
        ) {
            Text("Continue to Studio", style = MaterialTheme.typography.titleMedium)
        }
    }
}

@Composable
private fun OnboardingRow(icon: ImageVector, title: String, desc: String) {
    ElevatedCard(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
        Row(modifier = Modifier.padding(16.dp), verticalAlignment = Alignment.Top) {
            Icon(icon, contentDescription = null, tint = VioletPrimary, modifier = Modifier.size(28.dp))
            Spacer(Modifier.width(14.dp))
            Column {
                Text(title, style = MaterialTheme.typography.titleMedium)
                Spacer(Modifier.height(4.dp))
                Text(desc, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
fun AuthScreen(
    state: AppUiState,
    onLogin: (String, String) -> Unit,
    onRegister: (String, String, String) -> Unit,
    onVerifyEmail: (String) -> Unit,
    onRequestReset: (String) -> Unit,
    onConfirmReset: (String, String) -> Unit,
    onUpdateServerUrl: (String) -> Unit,
    onClearMessages: () -> Unit
) {
    var mode by remember { mutableStateOf("login") } // login | register | verify | reset
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var displayName by remember { mutableStateOf("") }
    var tokenInput by remember { mutableStateOf("") }
    var showServerDialog by remember { mutableStateOf(false) }

    LaunchedEffect(state.devAuthTokenHint) {
        if (!state.devAuthTokenHint.isNullOrBlank()) {
            tokenInput = state.devAuthTokenHint
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(24.dp)
            .verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.Center
    ) {
        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("AV Studio", style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
            TextButton(onClick = { showServerDialog = true }) {
                Icon(Icons.Default.Dns, contentDescription = null, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(6.dp))
                Text("Server")
            }
        }
        Text("Backend: ${state.backendBaseUrl}", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.height(20.dp))

        if (state.errorBanner != null) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.error.copy(alpha = 0.15f))) {
                Row(modifier = Modifier.fillMaxWidth().padding(12.dp), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text(state.errorBanner, color = MaterialTheme.colorScheme.error, modifier = Modifier.weight(1f))
                    IconButton(onClick = onClearMessages) { Icon(Icons.Default.Close, null) }
                }
            }
            Spacer(Modifier.height(12.dp))
        }
        if (state.statusBanner != null) {
            Card(colors = CardDefaults.cardColors(containerColor = VioletPrimary.copy(alpha = 0.15f))) {
                Text(state.statusBanner, modifier = Modifier.padding(12.dp), color = VioletAccent)
            }
            Spacer(Modifier.height(12.dp))
        }

        SingleChoiceSegmentedButtonRow(modifier = Modifier.fillMaxWidth()) {
            listOf("login" to "Sign In", "register" to "Sign Up", "reset" to "Reset").forEachIndexed { idx, (key, label) ->
                SegmentedButton(
                    selected = mode == key,
                    onClick = { mode = key },
                    shape = SegmentedButtonDefaults.itemShape(index = idx, count = 3)
                ) { Text(label) }
            }
        }
        Spacer(Modifier.height(18.dp))

        if (mode == "register") {
            OutlinedTextField(
                value = displayName,
                onValueChange = { displayName = it },
                label = { Text("Full Name") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            Spacer(Modifier.height(12.dp))
        }

        if (mode != "verify") {
            OutlinedTextField(
                value = email,
                onValueChange = { email = it },
                label = { Text("Email Address") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            Spacer(Modifier.height(12.dp))
        }

        if (mode == "login" || mode == "register" || mode == "reset") {
            OutlinedTextField(
                value = password,
                onValueChange = { password = it },
                label = { Text(if (mode == "reset") "New Password (min 8 chars)" else "Password") },
                visualTransformation = PasswordVisualTransformation(),
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            Spacer(Modifier.height(12.dp))
        }

        if (mode == "verify" || mode == "reset") {
            OutlinedTextField(
                value = tokenInput,
                onValueChange = { tokenInput = it },
                label = { Text("Verification / Reset Token") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true
            )
            Spacer(Modifier.height(12.dp))
        }

        Button(
            onClick = {
                when (mode) {
                    "login" -> onLogin(email, password)
                    "register" -> onRegister(email, password, displayName)
                    "verify" -> onVerifyEmail(tokenInput)
                    "reset" -> if (tokenInput.isBlank()) onRequestReset(email) else onConfirmReset(tokenInput, password)
                }
            },
            enabled = !state.isBusy,
            modifier = Modifier.fillMaxWidth().height(52.dp),
            shape = RoundedCornerShape(14.dp)
        ) {
            if (state.isBusy) {
                CircularProgressIndicator(modifier = Modifier.size(22.dp), strokeWidth = 2.dp, color = MaterialTheme.colorScheme.onPrimary)
            } else {
                Text(
                    when (mode) {
                        "login" -> "Sign In"
                        "register" -> "Create Account"
                        "verify" -> "Verify Email"
                        else -> if (tokenInput.isBlank()) "Send Reset Token" else "Confirm New Password"
                    }
                )
            }
        }

        if (mode == "login") {
            TextButton(onClick = { mode = "verify" }, modifier = Modifier.align(Alignment.End)) {
                Text("Have an email verification token?")
            }
        }
    }

    if (showServerDialog) {
        var urlDraft by remember { mutableStateOf(state.backendBaseUrl) }
        AlertDialog(
            onDismissRequest = { showServerDialog = false },
            title = { Text("Configure Backend Server") },
            text = {
                Column {
                    Text("Enter your cloud HTTPS backend URL (e.g. https://vijendra2701-av-studio.hf.space/).", style = MaterialTheme.typography.bodyMedium)
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(value = urlDraft, onValueChange = { urlDraft = it }, singleLine = true, modifier = Modifier.fillMaxWidth())
                }
            },
            confirmButton = {
                Button(onClick = {
                    onUpdateServerUrl(urlDraft)
                    showServerDialog = false
                }) { Text("Save") }
            },
            dismissButton = { TextButton(onClick = { showServerDialog = false }) { Text("Cancel") } }
        )
    }
}
