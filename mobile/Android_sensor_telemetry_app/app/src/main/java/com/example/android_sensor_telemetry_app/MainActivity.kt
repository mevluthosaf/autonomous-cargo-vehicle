package com.example.android_sensor_telemetry_app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalView
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.example.android_sensor_telemetry_app.data.prefs.TelemetryPreferences
import com.example.android_sensor_telemetry_app.ui.screen.StealthBlackoutOverlay
import com.example.android_sensor_telemetry_app.ui.screen.TelemetryDashboardScreen
import com.example.android_sensor_telemetry_app.ui.theme.Android_sensor_telemetry_appTheme
import com.example.android_sensor_telemetry_app.ui.viewmodel.TelemetryViewModel

class MainActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val telemetryPrefs = TelemetryPreferences(applicationContext)
        val initialDarkMode = telemetryPrefs.loadDarkMode()

        enableEdgeToEdge(
            statusBarStyle = if (initialDarkMode) {
                SystemBarStyle.dark(Color.TRANSPARENT)
            } else {
                SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
            },
            navigationBarStyle = if (initialDarkMode) {
                SystemBarStyle.dark(Color.TRANSPARENT)
            } else {
                SystemBarStyle.light(Color.TRANSPARENT, Color.TRANSPARENT)
            }
        )

        setContent {
            var isDarkMode by remember { mutableStateOf(initialDarkMode) }
            val view = LocalView.current

            Android_sensor_telemetry_appTheme(darkTheme = isDarkMode) {
                val viewModel: TelemetryViewModel = viewModel()
                val uiState by viewModel.uiState.collectAsStateWithLifecycle()
                val lifecycleOwner = LocalLifecycleOwner.current

                SideEffect {
                    val controller = WindowCompat.getInsetsController(window, view)
                    val lightSystemBars = !isDarkMode && !uiState.isStealthMode
                    controller.isAppearanceLightStatusBars = lightSystemBars
                    controller.isAppearanceLightNavigationBars = lightSystemBars
                }

                val permissionLauncher = rememberLauncherForActivityResult(
                    contract = ActivityResultContracts.RequestMultiplePermissions()
                ) {
                    viewModel.onPermissionsUpdated(
                        locationGranted = hasLocationPermission(),
                        notificationGranted = hasNotificationPermission()
                    )
                }

                val requestRequiredPermissions = {
                    permissionLauncher.launch(requiredPermissions())
                }

                // Track Activity start/stop so live dashboard sensors run while visible
                // and yield cleanly to TelemetryForegroundService when backgrounded.
                DisposableEffect(lifecycleOwner) {
                    val observer = LifecycleEventObserver { _, event ->
                        when (event) {
                            Lifecycle.Event.ON_START -> {
                                viewModel.onPermissionsUpdated(
                                    locationGranted = hasLocationPermission(),
                                    notificationGranted = hasNotificationPermission()
                                )
                                viewModel.onUiForegroundChanged(true)
                            }

                            Lifecycle.Event.ON_STOP -> {
                                viewModel.onUiForegroundChanged(false)
                            }

                            else -> Unit
                        }
                    }
                    lifecycleOwner.lifecycle.addObserver(observer)
                    onDispose {
                        lifecycleOwner.lifecycle.removeObserver(observer)
                        viewModel.onUiForegroundChanged(false)
                    }
                }

                LaunchedEffect(Unit) {
                    val missingLocation = !hasLocationPermission()
                    val missingNotif = !hasNotificationPermission()
                    viewModel.onPermissionsUpdated(
                        locationGranted = !missingLocation,
                        notificationGranted = !missingNotif
                    )
                    if (missingLocation || missingNotif) {
                        requestRequiredPermissions()
                    }
                }

                BackHandler(enabled = uiState.isStealthMode) {
                    viewModel.setStealthMode(false)
                }

                Box(modifier = Modifier.fillMaxSize()) {
                    TelemetryDashboardScreen(
                        uiState = uiState,
                        isDarkMode = isDarkMode,
                        onToggleTheme = {
                            val next = !isDarkMode
                            isDarkMode = next
                            telemetryPrefs.saveDarkMode(next)
                        },
                        onIpChanged = viewModel::onIpChanged,
                        onPortChanged = viewModel::onPortChanged,
                        onFrequencySelected = viewModel::onFrequencySelected,
                        onToggleStreaming = {
                            viewModel.toggleStreaming(requestPermissions = requestRequiredPermissions)
                        },
                        onEnterStealth = { viewModel.setStealthMode(true) },
                        onRequestPermissions = requestRequiredPermissions,
                        onOpenAppSettings = ::openAppSettings
                    )

                    if (uiState.isStealthMode) {
                        StealthBlackoutOverlay(
                            isStreaming = uiState.streaming.isStreaming,
                            packetsSent = uiState.streaming.packetsSent,
                            onExitStealth = { viewModel.setStealthMode(false) }
                        )
                    }
                }
            }
        }
    }

    private fun requiredPermissions(): Array<String> = buildList {
        add(Manifest.permission.ACCESS_FINE_LOCATION)
        add(Manifest.permission.ACCESS_COARSE_LOCATION)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            add(Manifest.permission.POST_NOTIFICATIONS)
        }
    }.toTypedArray()

    private fun hasLocationPermission(): Boolean {
        val fine = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        val coarse = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.ACCESS_COARSE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        return fine || coarse
    }

    private fun hasNotificationPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return true
        return ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.POST_NOTIFICATIONS
        ) == PackageManager.PERMISSION_GRANTED
    }

    private fun openAppSettings() {
        val intent = Intent(
            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
            Uri.fromParts("package", packageName, null)
        )
        startActivity(intent)
    }
}
