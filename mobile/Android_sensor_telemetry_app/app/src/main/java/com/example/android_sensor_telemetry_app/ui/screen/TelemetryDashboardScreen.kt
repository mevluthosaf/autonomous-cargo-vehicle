package com.example.android_sensor_telemetry_app.ui.screen

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.android_sensor_telemetry_app.data.model.DeviceHealthData
import com.example.android_sensor_telemetry_app.data.model.GpsData
import com.example.android_sensor_telemetry_app.data.model.ImuData
import com.example.android_sensor_telemetry_app.data.model.ImuFusionMode
import com.example.android_sensor_telemetry_app.data.model.LocationProviderType
import com.example.android_sensor_telemetry_app.data.model.StreamingStatus
import com.example.android_sensor_telemetry_app.data.model.TelemetryConfig
import com.example.android_sensor_telemetry_app.data.model.Vec3
import com.example.android_sensor_telemetry_app.ui.components.CompassDial
import com.example.android_sensor_telemetry_app.ui.theme.Android_sensor_telemetry_appTheme
import com.example.android_sensor_telemetry_app.ui.theme.MonoValueLarge
import com.example.android_sensor_telemetry_app.ui.theme.MonoValueMedium
import com.example.android_sensor_telemetry_app.ui.theme.MonoValueSmall
import com.example.android_sensor_telemetry_app.ui.theme.TelemetryTheme
import com.example.android_sensor_telemetry_app.ui.viewmodel.TelemetryUiState
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.cos
import kotlin.math.sin

@Composable
fun TelemetryDashboardScreen(
    uiState: TelemetryUiState,
    isDarkMode: Boolean,
    onToggleTheme: () -> Unit,
    onIpChanged: (String) -> Unit,
    onPortChanged: (String) -> Unit,
    onFrequencySelected: (Int) -> Unit,
    onToggleStreaming: () -> Unit,
    onEnterStealth: () -> Unit,
    onRequestPermissions: () -> Unit,
    onOpenAppSettings: () -> Unit
) {
    val colors = TelemetryTheme.colors

    Scaffold(
        containerColor = colors.background,
        contentWindowInsets = WindowInsets(0, 0, 0, 0)
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .statusBarsPadding()
                .navigationBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(start = 12.dp, end = 12.dp, top = 8.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            DashboardHeader(
                isStreaming = uiState.streaming.isStreaming,
                frequencyHz = uiState.streaming.activeFrequencyHz,
                isDarkMode = isDarkMode,
                onToggleTheme = onToggleTheme,
                onEnterStealth = onEnterStealth
            )

            if (!uiState.hasLocationPermission || !uiState.hasNotificationPermission) {
                PermissionWarningCard(
                    hasLocation = uiState.hasLocationPermission,
                    hasNotification = uiState.hasNotificationPermission,
                    onRequestPermissions = onRequestPermissions,
                    onOpenAppSettings = onOpenAppSettings
                )
            }

            ConnectionPanelCard(
                uiState = uiState,
                onIpChanged = onIpChanged,
                onPortChanged = onPortChanged,
                onFrequencySelected = onFrequencySelected,
                onToggleStreaming = onToggleStreaming
            )

            GpsTelemetryCard(gps = uiState.gps)

            ImuTelemetryCard(imu = uiState.imu)

            DeviceHealthCard(device = uiState.device)

            Spacer(modifier = Modifier.height(4.dp))
        }
    }
}

@Composable
private fun DashboardHeader(
    isStreaming: Boolean,
    frequencyHz: Int,
    isDarkMode: Boolean,
    onToggleTheme: () -> Unit,
    onEnterStealth: () -> Unit
) {
    val colors = TelemetryTheme.colors

    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                text = "ROBO SENSOR NODE",
                style = MaterialTheme.typography.titleMedium.copy(
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.sp
                ),
                color = colors.textPrimary
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Box(
                    modifier = Modifier
                        .size(7.dp)
                        .background(
                            color = if (isStreaming) colors.statusGreen else colors.textMuted,
                            shape = RectangleShape
                        )
                )
                Text(
                    text = if (isStreaming) "UDP TX LIVE • $frequencyHz Hz" else "STANDBY • READY",
                    style = MonoValueSmall.copy(fontSize = 11.sp),
                    color = if (isStreaming) colors.statusGreen else colors.textSecondary
                )
            }
        }

        Row(
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            HeaderSquareButton(
                label = if (isDarkMode) "LIGHT" else "DARK",
                onClick = onToggleTheme,
                icon = {
                    if (isDarkMode) {
                        SunGlyph(color = colors.textPrimary)
                    } else {
                        MoonGlyph(color = colors.textPrimary, cutoutColor = colors.surface)
                    }
                }
            )
            HeaderSquareButton(
                label = "STEALTH",
                onClick = onEnterStealth,
                icon = {
                    StealthGlyph(color = colors.textPrimary)
                }
            )
        }
    }
}

@Composable
private fun HeaderSquareButton(
    label: String,
    onClick: () -> Unit,
    icon: @Composable () -> Unit
) {
    val colors = TelemetryTheme.colors

    OutlinedButton(
        onClick = onClick,
        modifier = Modifier.height(34.dp),
        shape = RectangleShape,
        border = BorderStroke(1.dp, colors.border),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = colors.surface,
            contentColor = colors.textPrimary
        ),
        elevation = null,
        contentPadding = PaddingValues(horizontal = 9.dp, vertical = 0.dp)
    ) {
        icon()
        Spacer(modifier = Modifier.width(5.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
            color = colors.textPrimary
        )
    }
}

@Composable
private fun SunGlyph(color: Color) {
    Canvas(modifier = Modifier.size(12.dp)) {
        val c = center
        val innerR = size.minDimension * 0.22f
        val rayStart = size.minDimension * 0.34f
        val rayEnd = size.minDimension * 0.48f
        drawCircle(color = color, radius = innerR, center = c, style = Stroke(width = 1.3.dp.toPx()))
        for (i in 0 until 8) {
            val rad = Math.toRadians(i * 45.0)
            drawLine(
                color = color,
                start = Offset(c.x + (rayStart * cos(rad)).toFloat(), c.y + (rayStart * sin(rad)).toFloat()),
                end = Offset(c.x + (rayEnd * cos(rad)).toFloat(), c.y + (rayEnd * sin(rad)).toFloat()),
                strokeWidth = 1.2.dp.toPx(),
                cap = StrokeCap.Butt
            )
        }
    }
}

@Composable
private fun MoonGlyph(color: Color, cutoutColor: Color) {
    Canvas(modifier = Modifier.size(12.dp)) {
        val r = size.minDimension * 0.45f
        drawCircle(color = color, radius = r, center = center)
        drawCircle(
            color = cutoutColor,
            radius = r * 0.85f,
            center = Offset(center.x + r * 0.55f, center.y - r * 0.35f)
        )
    }
}

@Composable
private fun StealthGlyph(color: Color) {
    Canvas(modifier = Modifier.size(11.dp)) {
        val stroke = 1.25.dp.toPx()
        drawRect(color = color, style = Stroke(width = stroke))
        drawLine(
            color = color,
            start = Offset(0f, size.height),
            end = Offset(size.width, 0f),
            strokeWidth = stroke
        )
    }
}

@Composable
private fun PermissionWarningCard(
    hasLocation: Boolean,
    hasNotification: Boolean,
    onRequestPermissions: () -> Unit,
    onOpenAppSettings: () -> Unit
) {
    val colors = TelemetryTheme.colors
    val missingDesc = buildList {
        if (!hasLocation) add("Fine Location (GPS & foreground service)")
        if (!hasNotification) add("Notifications (Android 13+ background status)")
    }.joinToString(" and ")

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RectangleShape,
        color = colors.statusAmberBg,
        border = BorderStroke(1.dp, colors.statusAmber),
        shadowElevation = 0.dp,
        tonalElevation = 0.dp
    ) {
        Column(
            modifier = Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Text(
                text = "PERMISSIONS REQUIRED",
                style = MaterialTheme.typography.labelSmall,
                color = colors.statusAmber
            )
            Text(
                text = "Missing: $missingDesc.",
                style = MaterialTheme.typography.bodyMedium.copy(fontSize = 13.sp),
                color = colors.textPrimary
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = onRequestPermissions,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = colors.statusAmber,
                        contentColor = Color.White
                    ),
                    shape = RectangleShape,
                    elevation = null,
                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 6.dp)
                ) {
                    Text(
                        text = "GRANT",
                        style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Bold)
                    )
                }
                OutlinedButton(
                    onClick = onOpenAppSettings,
                    border = BorderStroke(1.dp, colors.statusAmber),
                    shape = RectangleShape,
                    elevation = null,
                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 6.dp)
                ) {
                    Text(
                        text = "APP SETTINGS",
                        style = MaterialTheme.typography.labelSmall,
                        color = colors.statusAmber
                    )
                }
            }
        }
    }
}

@Composable
private fun ConnectionPanelCard(
    uiState: TelemetryUiState,
    onIpChanged: (String) -> Unit,
    onPortChanged: (String) -> Unit,
    onFrequencySelected: (Int) -> Unit,
    onToggleStreaming: () -> Unit
) {
    val colors = TelemetryTheme.colors
    val isStreaming = uiState.streaming.isStreaming
    val packetFormatter = NumberFormat.getIntegerInstance(Locale.US)

    TelemetryCard(
        title = "UDP CONNECTION",
        trailingBadge = {
            StatusBadge(
                text = if (isStreaming) "WAKELOCK ON" else "UDP / JSON",
                textColor = if (isStreaming) colors.statusGreen else colors.textSecondary,
                containerColor = if (isStreaming) colors.statusGreenBg else colors.surfaceAlt,
                borderColor = if (isStreaming) colors.statusGreen else colors.border
            )
        }
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            OutlinedTextField(
                value = uiState.ipInput,
                onValueChange = onIpChanged,
                label = { Text("Raspberry Pi IP", fontSize = 11.sp) },
                singleLine = true,
                shape = RectangleShape,
                textStyle = MonoValueSmall.copy(color = colors.textPrimary),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                modifier = Modifier.weight(1.85f),
                colors = telemetryTextFieldColors()
            )
            OutlinedTextField(
                value = uiState.portInput,
                onValueChange = onPortChanged,
                label = { Text("UDP Port", fontSize = 11.sp) },
                singleLine = true,
                shape = RectangleShape,
                textStyle = MonoValueSmall.copy(color = colors.textPrimary),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                modifier = Modifier.weight(1f),
                colors = telemetryTextFieldColors()
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Text(
            text = "STREAM FREQUENCY",
            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
            color = colors.textSecondary
        )
        Spacer(modifier = Modifier.height(6.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            TelemetryConfig.SUPPORTED_FREQUENCIES.forEach { hz ->
                val selected = uiState.selectedFrequencyHz == hz
                Surface(
                    modifier = Modifier
                        .weight(1f)
                        .clickable { onFrequencySelected(hz) },
                    shape = RectangleShape,
                    color = if (selected) colors.selectedChipBg else colors.surfaceAlt,
                    border = BorderStroke(
                        width = 1.dp,
                        color = if (selected) colors.borderStrong else colors.border
                    ),
                    shadowElevation = 0.dp,
                    tonalElevation = 0.dp
                ) {
                    Box(
                        modifier = Modifier.padding(vertical = 8.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Text(
                            text = "$hz Hz",
                            style = MonoValueSmall.copy(
                                fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium
                            ),
                            color = if (selected) colors.selectedChipText else colors.textSecondary
                        )
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(10.dp))

        Button(
            onClick = onToggleStreaming,
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp),
            shape = RectangleShape,
            elevation = null,
            colors = ButtonDefaults.buttonColors(
                containerColor = if (isStreaming) colors.statusRedButton else colors.statusGreenButton,
                contentColor = if (isStreaming) colors.statusRedOnButton else colors.statusGreenOnButton
            )
        ) {
            Text(
                text = if (isStreaming) "STOP STREAMING" else "START STREAMING",
                style = MaterialTheme.typography.titleMedium.copy(
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.sp
                )
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Surface(
            modifier = Modifier.fillMaxWidth(),
            shape = RectangleShape,
            color = colors.surfaceAlt,
            border = BorderStroke(1.dp, colors.border),
            shadowElevation = 0.dp,
            tonalElevation = 0.dp
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column {
                    Text(
                        text = "PACKETS SENT",
                        style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                        color = colors.textSecondary
                    )
                    Text(
                        text = packetFormatter.format(uiState.streaming.packetsSent),
                        style = MonoValueMedium,
                        color = if (isStreaming) colors.statusGreen else colors.textPrimary
                    )
                }
                Column(horizontalAlignment = Alignment.End) {
                    Text(
                        text = "TARGET ENDPOINT",
                        style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                        color = colors.textSecondary
                    )
                    Text(
                        text = uiState.streaming.activeEndpoint
                            ?: "${uiState.ipInput.ifBlank { "--" }}:${uiState.portInput.ifBlank { "--" }}",
                        style = MonoValueSmall,
                        color = colors.textPrimary,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }

        val bannerError = uiState.activeBannerError
        if (!bannerError.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(10.dp))
            Surface(
                modifier = Modifier.fillMaxWidth(),
                shape = RectangleShape,
                color = colors.statusRedBg,
                border = BorderStroke(1.dp, colors.statusRed),
                shadowElevation = 0.dp,
                tonalElevation = 0.dp
            ) {
                Text(
                    text = bannerError,
                    style = MonoValueSmall.copy(fontSize = 12.sp),
                    color = colors.statusRed,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp)
                )
            }
        }
    }
}

@Composable
private fun GpsTelemetryCard(gps: GpsData) {
    val colors = TelemetryTheme.colors
    val accuracyState = when {
        !gps.hasFix -> Triple("NO FIX", colors.statusRed, colors.statusRedBg)
        gps.accuracyM < 5f -> Triple(
            String.format(Locale.US, "FIX ±%.1fm", gps.accuracyM),
            colors.statusGreen,
            colors.statusGreenBg
        )
        gps.accuracyM <= 15f -> Triple(
            String.format(Locale.US, "FIX ±%.1fm", gps.accuracyM),
            colors.statusAmber,
            colors.statusAmberBg
        )
        else -> Triple(
            String.format(Locale.US, "POOR ±%.1fm", gps.accuracyM),
            colors.statusRed,
            colors.statusRedBg
        )
    }

    TelemetryCard(
        title = "GPS / LOCATION",
        trailingBadge = {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                StatusBadge(
                    text = gps.providerType.label,
                    textColor = colors.textSecondary,
                    containerColor = colors.surfaceAlt,
                    borderColor = colors.border
                )
                StatusBadge(
                    text = accuracyState.first,
                    textColor = accuracyState.second,
                    containerColor = accuracyState.third,
                    borderColor = accuracyState.second
                )
            }
        }
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            MetricTile(
                label = "LATITUDE",
                value = if (gps.hasFix) String.format(Locale.US, "%.6f", gps.lat) else "--.------",
                modifier = Modifier.weight(1f),
                valueColor = if (gps.hasFix) colors.textPrimary else colors.textMuted
            )
            MetricTile(
                label = "LONGITUDE",
                value = if (gps.hasFix) String.format(Locale.US, "%.6f", gps.lon) else "--.------",
                modifier = Modifier.weight(1f),
                valueColor = if (gps.hasFix) colors.textPrimary else colors.textMuted
            )
        }

        Spacer(modifier = Modifier.height(10.dp))
        HorizontalDivider(color = colors.border, thickness = 1.dp)
        Spacer(modifier = Modifier.height(10.dp))

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            CompactMetric(
                label = "SPEED",
                value = String.format(Locale.US, "%.2f m/s", gps.speedMps),
                subValue = String.format(Locale.US, "%.1f km/h", gps.speedKmh)
            )
            CompactMetric(
                label = "ALTITUDE",
                value = String.format(Locale.US, "%.1f m", gps.alt),
                subValue = "WGS84"
            )
            CompactMetric(
                label = "BEARING",
                value = String.format(Locale.US, "%.1f°", gps.bearing),
                subValue = "COURSE"
            )
        }
    }
}

@Composable
private fun ImuTelemetryCard(imu: ImuData) {
    val colors = TelemetryTheme.colors

    TelemetryCard(
        title = "ORIENTATION & IMU",
        trailingBadge = {
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (!imu.hasGyroscope) {
                    StatusBadge(
                        text = "NO GYRO",
                        textColor = colors.statusAmber,
                        containerColor = colors.statusAmberBg,
                        borderColor = colors.statusAmber
                    )
                }
                StatusBadge(
                    text = imu.fusionMode.label,
                    textColor = if (imu.fusionMode == ImuFusionMode.ROTATION_VECTOR) {
                        colors.textPrimary
                    } else {
                        colors.statusAmber
                    },
                    containerColor = if (imu.fusionMode == ImuFusionMode.ROTATION_VECTOR) {
                        colors.surfaceAlt
                    } else {
                        colors.statusAmberBg
                    },
                    borderColor = if (imu.fusionMode == ImuFusionMode.ROTATION_VECTOR) {
                        colors.border
                    } else {
                        colors.statusAmber
                    }
                )
            }
        }
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(IntrinsicSize.Min),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            CompassDial(azimuthDegrees = imu.azimuth, size = 88.dp)

            Column(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxHeight(),
                verticalArrangement = Arrangement.SpaceBetween
            ) {
                MetricTile(
                    label = "AZIMUTH / HEADING",
                    value = String.format(Locale.US, "%05.1f° %s", imu.azimuth, imu.cardinalDirection),
                    modifier = Modifier.fillMaxWidth(),
                    valueColor = colors.textPrimary
                )

                Spacer(modifier = Modifier.height(6.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    MetricTile(
                        label = "PITCH",
                        value = String.format(Locale.US, "%+.1f°", imu.pitch),
                        modifier = Modifier.weight(1f),
                        valueColor = colors.textPrimary
                    )
                    MetricTile(
                        label = "ROLL",
                        value = String.format(Locale.US, "%+.1f°", imu.roll),
                        modifier = Modifier.weight(1f),
                        valueColor = colors.textPrimary
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(10.dp))
        HorizontalDivider(color = colors.border, thickness = 1.dp)
        Spacer(modifier = Modifier.height(10.dp))

        VectorRow(
            label = "ACCEL (m/s²)",
            vec = imu.accel,
            valueColor = colors.textPrimary
        )
        Spacer(modifier = Modifier.height(6.dp))
        VectorRow(
            label = if (imu.hasGyroscope) "GYRO (rad/s)" else "GYRO (N/A)",
            vec = imu.gyro,
            valueColor = if (imu.hasGyroscope) colors.textPrimary else colors.textMuted
        )
    }
}

@Composable
private fun DeviceHealthCard(device: DeviceHealthData) {
    val colors = TelemetryTheme.colors
    val overheat = device.isOverheating
    val borderColor = if (overheat) colors.statusRed else colors.border
    val containerColor = if (overheat) colors.statusRedBg else colors.surface

    val batteryColor = when {
        device.batteryPct <= 15 -> colors.statusRed
        device.batteryPct <= 30 -> colors.statusAmber
        else -> colors.statusGreen
    }

    TelemetryCard(
        title = "DEVICE HEALTH",
        containerColor = containerColor,
        borderColor = borderColor,
        trailingBadge = {
            if (overheat) {
                StatusBadge(
                    text = "OVERHEAT >42°C",
                    textColor = Color.White,
                    containerColor = colors.statusRed,
                    borderColor = colors.statusRed
                )
            } else {
                StatusBadge(
                    text = if (device.charging) "CHARGING" else "ON BATTERY",
                    textColor = if (device.charging) colors.statusGreen else colors.textSecondary,
                    containerColor = if (device.charging) colors.statusGreenBg else colors.surfaceAlt,
                    borderColor = if (device.charging) colors.statusGreen else colors.border
                )
            }
        }
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(IntrinsicSize.Min),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Surface(
                modifier = Modifier
                    .weight(1.2f)
                    .fillMaxHeight(),
                shape = RectangleShape,
                color = colors.surfaceAlt,
                border = BorderStroke(1.dp, colors.border),
                shadowElevation = 0.dp,
                tonalElevation = 0.dp
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 10.dp, vertical = 9.dp),
                    verticalArrangement = Arrangement.SpaceBetween
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.Bottom
                    ) {
                        Text(
                            text = "BATTERY",
                            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                            color = colors.textSecondary
                        )
                        Text(
                            text = "${device.batteryPct}%",
                            style = MonoValueLarge,
                            color = batteryColor
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    // Flat rectangular progress bar (0.dp corners) with 1.dp border
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(8.dp)
                            .background(colors.surface, RectangleShape)
                            .border(1.dp, colors.border, RectangleShape)
                    ) {
                        Box(
                            modifier = Modifier
                                .fillMaxHeight()
                                .fillMaxWidth((device.batteryPct / 100f).coerceIn(0f, 1f))
                                .background(batteryColor, RectangleShape)
                        )
                    }
                }
            }

            Surface(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxHeight(),
                shape = RectangleShape,
                color = if (overheat) colors.statusRedBg else colors.surfaceAlt,
                border = BorderStroke(1.dp, if (overheat) colors.statusRed else colors.border),
                shadowElevation = 0.dp,
                tonalElevation = 0.dp
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 10.dp, vertical = 9.dp),
                    verticalArrangement = Arrangement.SpaceBetween,
                    horizontalAlignment = Alignment.End
                ) {
                    Text(
                        text = "THERMAL",
                        style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
                        color = if (overheat) colors.statusRed else colors.textSecondary
                    )
                    Text(
                        text = String.format(Locale.US, "%.1f °C", device.tempC),
                        style = MonoValueLarge,
                        color = when {
                            overheat -> colors.statusRed
                            device.tempC >= 38f -> colors.statusAmber
                            else -> colors.textPrimary
                        }
                    )
                }
            }
        }
    }
}

@Composable
private fun TelemetryCard(
    title: String,
    containerColor: Color = TelemetryTheme.colors.surface,
    borderColor: Color = TelemetryTheme.colors.border,
    trailingBadge: @Composable () -> Unit,
    content: @Composable () -> Unit
) {
    val colors = TelemetryTheme.colors

    Surface(
        modifier = Modifier.fillMaxWidth(),
        shape = RectangleShape,
        color = containerColor,
        border = BorderStroke(1.dp, borderColor),
        shadowElevation = 0.dp,
        tonalElevation = 0.dp
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.labelSmall,
                    color = colors.textSecondary
                )
                trailingBadge()
            }
            Spacer(modifier = Modifier.height(10.dp))
            content()
        }
    }
}

@Composable
private fun StatusBadge(
    text: String,
    textColor: Color,
    containerColor: Color,
    borderColor: Color
) {
    Surface(
        shape = RectangleShape,
        color = containerColor,
        border = BorderStroke(1.dp, borderColor),
        shadowElevation = 0.dp,
        tonalElevation = 0.dp
    ) {
        Text(
            text = text,
            style = MonoValueSmall.copy(fontSize = 10.sp, fontWeight = FontWeight.Bold),
            color = textColor,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
        )
    }
}

@Composable
private fun MetricTile(
    label: String,
    value: String,
    modifier: Modifier = Modifier,
    valueColor: Color = TelemetryTheme.colors.textPrimary
) {
    val colors = TelemetryTheme.colors

    Column(
        modifier = modifier
            .background(colors.surfaceAlt, RectangleShape)
            .border(1.dp, colors.border, RectangleShape)
            .padding(horizontal = 9.dp, vertical = 7.dp)
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
            color = colors.textSecondary
        )
        Spacer(modifier = Modifier.height(2.dp))
        Text(
            text = value,
            style = MonoValueMedium,
            color = valueColor,
            maxLines = 1
        )
    }
}

@Composable
private fun CompactMetric(
    label: String,
    value: String,
    subValue: String
) {
    val colors = TelemetryTheme.colors

    Column {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
            color = colors.textSecondary
        )
        Text(
            text = value,
            style = MonoValueMedium,
            color = colors.textPrimary
        )
        Text(
            text = subValue,
            style = MonoValueSmall.copy(fontSize = 11.sp),
            color = colors.textSecondary
        )
    }
}

@Composable
private fun VectorRow(
    label: String,
    vec: Vec3,
    valueColor: Color
) {
    val colors = TelemetryTheme.colors

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(colors.surfaceAlt, RectangleShape)
            .border(1.dp, colors.border, RectangleShape)
            .padding(horizontal = 10.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall.copy(fontSize = 10.sp),
            color = colors.textSecondary
        )
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf("X" to vec.x, "Y" to vec.y, "Z" to vec.z).forEach { (axis, v) ->
                Text(
                    text = String.format(Locale.US, "%s %+7.2f", axis, v),
                    style = MonoValueSmall.copy(fontSize = 12.sp, fontFeatureSettings = "tnum"),
                    color = valueColor,
                    textAlign = TextAlign.End,
                    maxLines = 1,
                    softWrap = false,
                    modifier = Modifier.width(74.dp)
                )
            }
        }
    }
}

@Composable
private fun telemetryTextFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = TelemetryTheme.colors.borderStrong,
    unfocusedBorderColor = TelemetryTheme.colors.border,
    focusedLabelColor = TelemetryTheme.colors.textPrimary,
    unfocusedLabelColor = TelemetryTheme.colors.textSecondary,
    cursorColor = TelemetryTheme.colors.textPrimary,
    focusedContainerColor = TelemetryTheme.colors.surfaceAlt,
    unfocusedContainerColor = TelemetryTheme.colors.surfaceAlt
)

private val PreviewSampleState = TelemetryUiState(
    ipInput = "192.168.42.100",
    portInput = "5005",
    selectedFrequencyHz = 10,
    gps = GpsData(
        lat = 37.871500,
        lon = 32.484600,
        alt = 1020.5,
        speedMps = 0.65f,
        bearing = 142.3f,
        accuracyM = 3.2f,
        hasFix = true,
        providerType = LocationProviderType.FUSED
    ),
    imu = ImuData(
        azimuth = 144.8f,
        pitch = -1.2f,
        roll = 0.5f,
        accel = Vec3(0.02f, -0.05f, 9.81f),
        gyro = Vec3(0.00f, 0.01f, -0.02f),
        hasGyroscope = true,
        fusionMode = ImuFusionMode.ROTATION_VECTOR
    ),
    device = DeviceHealthData(
        batteryPct = 84,
        tempC = 34.5f,
        charging = true
    ),
    streaming = StreamingStatus(
        isStreaming = true,
        packetsSent = 1428,
        activeEndpoint = "192.168.42.100:5005",
        activeFrequencyHz = 10
    ),
    hasLocationPermission = true,
    hasNotificationPermission = true
)

@Preview(showBackground = true, backgroundColor = 0xFFFFFFFF)
@Composable
private fun TelemetryDashboardLightPreview() {
    Android_sensor_telemetry_appTheme(darkTheme = false) {
        TelemetryDashboardScreen(
            uiState = PreviewSampleState,
            isDarkMode = false,
            onToggleTheme = {},
            onIpChanged = {},
            onPortChanged = {},
            onFrequencySelected = {},
            onToggleStreaming = {},
            onEnterStealth = {},
            onRequestPermissions = {},
            onOpenAppSettings = {}
        )
    }
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0F0F)
@Composable
private fun TelemetryDashboardDarkPreview() {
    Android_sensor_telemetry_appTheme(darkTheme = true) {
        TelemetryDashboardScreen(
            uiState = PreviewSampleState,
            isDarkMode = true,
            onToggleTheme = {},
            onIpChanged = {},
            onPortChanged = {},
            onFrequencySelected = {},
            onToggleStreaming = {},
            onEnterStealth = {},
            onRequestPermissions = {},
            onOpenAppSettings = {}
        )
    }
}
