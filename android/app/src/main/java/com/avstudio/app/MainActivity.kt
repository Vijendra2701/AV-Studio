package com.avstudio.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.core.content.ContextCompat
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.avstudio.app.features.ai_chat.AiChatScreen
import com.avstudio.app.features.authentication.AuthScreen
import com.avstudio.app.features.authentication.OnboardingScreen
import com.avstudio.app.features.authentication.SplashScreen
import com.avstudio.app.features.brand_kit.BrandKitScreen
import com.avstudio.app.features.export.ExportScreen
import com.avstudio.app.features.generation.GenerationScreen
import com.avstudio.app.features.home.HomeScreen
import com.avstudio.app.features.preview.PreviewScreen
import com.avstudio.app.features.projects.NewProjectScreen
import com.avstudio.app.features.projects.ProjectHistoryScreen
import com.avstudio.app.features.settings.SettingsScreen
import com.avstudio.app.services.JobMonitorWorker
import com.avstudio.core.ui.AvStudioTheme
import dagger.hilt.android.AndroidEntryPoint

@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    private val pendingNotifProjectId = mutableStateOf<String?>(null)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        pendingNotifProjectId.value = intent.getStringExtra(JobMonitorWorker.EXTRA_OPEN_PROJECT_ID)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        pendingNotifProjectId.value = intent?.getStringExtra(JobMonitorWorker.EXTRA_OPEN_PROJECT_ID)
        setContent {
            val vm: AppViewModel = hiltViewModel()
            val state by vm.state.collectAsState()
            val runningJobs by vm.runningJobsFromDb.collectAsState()
            val nav = rememberNavController()
            val lifecycleOwner = LocalLifecycleOwner.current
            val notifTarget by pendingNotifProjectId

            val notifPermLauncher = rememberLauncherForActivityResult(
                ActivityResultContracts.RequestPermission()
            ) { }

            LaunchedEffect(state.isLoggedIn) {
                if (state.isLoggedIn && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    val granted = ContextCompat.checkSelfPermission(
                        this@MainActivity, Manifest.permission.POST_NOTIFICATIONS
                    ) == PackageManager.PERMISSION_GRANTED
                    if (!granted) {
                        notifPermLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
                    }
                }
            }

            DisposableEffect(lifecycleOwner) {
                val obs = LifecycleEventObserver { _, event ->
                    if (event == Lifecycle.Event.ON_RESUME) {
                        vm.onAppResumed()
                    }
                }
                lifecycleOwner.lifecycle.addObserver(obs)
                onDispose { lifecycleOwner.lifecycle.removeObserver(obs) }
            }

            LaunchedEffect(notifTarget, state.isLoggedIn) {
                val pid = notifTarget
                if (!pid.isNullOrBlank() && state.isLoggedIn) {
                    pendingNotifProjectId.value = null
                    vm.openProject(pid)
                    nav.navigate("chat")
                }
            }

            AvStudioTheme(themeMode = state.themeMode) {
                NavHost(navController = nav, startDestination = "splash") {
                    composable("splash") {
                        SplashScreen(
                            isLoggedIn = state.isLoggedIn,
                            onboardingSeen = state.onboardingSeen,
                            onNavigateNext = { dest ->
                                nav.navigate(dest) {
                                    popUpTo("splash") { inclusive = true }
                                }
                            }
                        )
                    }
                    composable("onboarding") {
                        OnboardingScreen(onFinish = {
                            vm.markOnboardingComplete()
                            nav.navigate(if (state.isLoggedIn) "home" else "auth") {
                                popUpTo("onboarding") { inclusive = true }
                            }
                        })
                    }
                    composable("auth") {
                        AuthScreen(
                            state = state,
                            onLogin = { e, p ->
                                vm.login(e, p) {
                                    nav.navigate("home") { popUpTo("auth") { inclusive = true } }
                                }
                            },
                            onRegister = { e, p, n ->
                                vm.register(e, p, n) {
                                    if (vm.state.value.isLoggedIn) {
                                        nav.navigate("home") { popUpTo("auth") { inclusive = true } }
                                    }
                                }
                            },
                            onVerifyEmail = { tok -> vm.verifyEmail(tok) {} },
                            onRequestReset = { e -> vm.requestPasswordReset(e) },
                            onConfirmReset = { tok, np -> vm.confirmPasswordReset(tok, np) {} },
                            onUpdateServerUrl = { url -> vm.updateBackendUrl(url) },
                            onClearMessages = { vm.clearMessages() }
                        )
                    }
                    composable("home") {
                        HomeScreen(
                            state = state,
                            runningJobs = runningJobs,
                            onNewProject = { nav.navigate("new_project") },
                            onOpenProject = { pid ->
                                vm.openProject(pid)
                                nav.navigate("chat")
                            },
                            onOpenHistory = { nav.navigate("history") },
                            onOpenGenerator = { tab -> nav.navigate("generate/$tab") },
                            onOpenBrandKits = { nav.navigate("brand_kits") },
                            onOpenSettings = { nav.navigate("settings") },
                            onRefresh = { vm.refreshDashboard() }
                        )
                    }
                    composable("new_project") {
                        NewProjectScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onStartVoiceRecord = { vm.startVoiceRecording() },
                            onStopVoiceRecord = { vm.stopVoiceRecordingAndTranscribe() },
                            onPlayVoicePreview = { state.recordedVoiceFile?.let { vm.voiceRecorder.playPreview(it) } },
                            onUpdateVoiceDraft = { vm.setVoiceTranscriptDraft(it) },
                            onLaunchProject = { title, plat, ar, bp, items, instr, mode, count, inetOpts, audioPref, style, genYt, stabMode, qualMode ->
                                vm.createAndStartAutonomousProject(
                                    title, plat, ar, bp, items, instr, mode, count, inetOpts, audioPref, style, genYt, stabMode, qualMode
                                ) {
                                    nav.navigate("chat") { popUpTo("new_project") { inclusive = true } }
                                }
                            }
                        )
                    }
                    composable("history") {
                        ProjectHistoryScreen(
                            state = state,
                            onManage = vm::manageProjects,
                            onPreviewCleanup = vm::previewProjectsCleanup,
                            onExecuteCleanup = vm::executeProjectsCleanup,
                            onBack = { nav.popBackStack() },
                            onOpenProject = { pid ->
                                vm.openProject(pid)
                                nav.navigate("chat")
                            }
                        )
                    }
                    composable("chat") {
                        AiChatScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onSendInstruction = { text, mode, song, inetOpts, audioPref ->
                                vm.sendConversationalInstruction(text, mode, song, inetOpts, audioPref)
                            },
                            onOpenPreview = { nav.navigate("preview") },
                            onOpenExport = { nav.navigate("export") },
                            onRestoreVersion = { vid -> vm.restoreVersion(vid) },
                            onUndo = { vm.undoLastEdit() },
                            onRedo = { vm.redoLastEdit() },
                            onRestoreOriginal = { vm.restoreOriginalMedia() },
                            onDuplicateProject = { vm.duplicateActiveProject() },
                            onCancelJob = { vm.cancelActiveJob() },
                            onRetryJob = { vm.retryLastFailedInstruction() },
                            onStartVoiceRecord = { vm.startVoiceRecording() },
                            onStopVoiceRecord = { vm.stopVoiceRecordingAndTranscribe() },
                            onUpdateVoiceDraft = { vm.setVoiceTranscriptDraft(it) },
                            onStabilizationModeChange = { vm.setEnhancementModes(stabilizationMode = it) },
                            onQualityModeChange = { vm.setEnhancementModes(qualityEnhancementMode = it) },
                            onClearSelectedTimestamps = { vm.clearSelectedTimestamps() }
                        )
                    }
                    composable("preview") {
                        PreviewScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onApprove = { vid -> vm.approveVersion(vid) },
                            onRequestChanges = { nav.popBackStack() },
                            onCompareVersions = { va, vb -> vm.compareVersions(va, vb) },
                            onDeleteVersion = { vid -> vm.deleteVersion(vid) },
                            onRefreshYouTubeAssistant = { vm.fetchYouTubeAssistant() },
                            onDownloadThumbnail = { url, style -> vm.saveThumbnailToGallery(url, style) },
                            onExport = { nav.navigate("export") },
                            onUseCurrentTimestamp = { sec -> vm.captureCurrentPlaybackTimestamp(sec) },
                            onSetStartTime = { sec -> vm.setSelectedStartTimestamp(sec) },
                            onSetEndTime = { sec -> vm.setSelectedEndTimestamp(sec) },
                            onClearSelectedTime = { vm.clearSelectedTimestamps() }
                        )
                    }
                    composable(
                        "generate/{tab}",
                        arguments = listOf(navArgument("tab") { type = NavType.StringType })
                    ) { backStack ->
                        val tab = backStack.arguments?.getString("tab") ?: "image"
                        GenerationScreen(
                            initialTab = tab,
                            state = state,
                            onBack = { nav.popBackStack() },
                            onGenerate = { type, prompt, mood, ar -> vm.generateAsset(type, prompt, mood, ar) }
                        )
                    }
                    composable("brand_kits") {
                        BrandKitScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onCreateBrandKit = { req, logo -> vm.createBrandKit(req, logo) },
                            onDeleteBrandKit = { id -> vm.deleteBrandKit(id) }
                        )
                    }
                    composable("export") {
                        ExportScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onCreateExport = { vid, res, fps, fmt, qual, wm, codec, bitrate ->
                                vm.createExport(vid, res, fps, fmt, qual, wm, codec, bitrate)
                            },
                            onSaveOrShare = { exp, share, cb -> vm.saveAndShareExport(exp, share, cb) }
                        )
                    }
                    composable("settings") {
                        SettingsScreen(
                            state = state,
                            onBack = { nav.popBackStack() },
                            onSetTheme = { vm.setThemeMode(it) },
                            onSetLanguage = { vm.setLanguage(it) },
                            onUpdateBackendUrl = { vm.updateBackendUrl(it) },
                            onTogglePreference = { id, en -> vm.togglePreference(id, en) },
                            onResetPreferences = { vm.resetLearnedPreferences() },
                            onCreateVoiceProfile = { n, l, o, c -> vm.createVoiceProfile(n, l, o, c) },
                            onDeleteVoiceProfile = { vm.deleteVoiceProfile(it) },
                            onClearCache = { vm.clearLocalCache() },
                            onLogout = {
                                vm.logout {
                                    nav.navigate("auth") { popUpTo(0) { inclusive = true } }
                                }
                            },
                            onDeleteAccount = {
                                vm.deleteAccount {
                                    nav.navigate("auth") { popUpTo(0) { inclusive = true } }
                                }
                            },
                            onRefreshStorage = { vm.refreshDashboard() },
                            onPreviewStorageClean = vm::previewStorageClean,
                            onCleanStorage = vm::executeStorageClean,
                            onUpdateProfile = vm::updateUserProfile,
                            onChangePassword = vm::changePassword,
                            onLogoutAllDevices = {
                                vm.logoutAllDevices {
                                    nav.navigate("auth") { popUpTo(0) { inclusive = true } }
                                }
                            },
                            onPreviewClearAiMemory = vm::previewClearAiMemory,
                            onClearAiMemory = vm::executeClearAiMemory,
                            onPreviewDeletePersonalData = vm::previewDeletePersonalData,
                            onDeletePersonalData = vm::executeDeletePersonalData,
                            onPreviewDeleteAccount = vm::previewDeleteAccount,
                            onDeleteAccountWithPassword = { pw ->
                                vm.deleteAccountWithPassword(pw) {
                                    nav.navigate("auth") { popUpTo(0) { inclusive = true } }
                                }
                            },
                            onCheckUpdates = { vm.checkForUpdates() },
                            onDownloadUpdate = { vm.downloadUpdate() },
                            onInstallUpdate = {
                                vm.buildInstallUpdateIntent()?.let { startActivity(it) }
                            }
                        )
                    }
                }
            }
        }
    }
}
