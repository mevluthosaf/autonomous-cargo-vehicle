package com.example.android_sensor_telemetry_app.ui.theme

import androidx.compose.runtime.Immutable
import androidx.compose.ui.graphics.Color

@Immutable
data class TelemetryColors(
    val background: Color,
    val surface: Color,
    val surfaceAlt: Color,
    val border: Color,
    val borderStrong: Color,
    val textPrimary: Color,
    val textSecondary: Color,
    val textMuted: Color,
    val accent: Color,
    val selectedChipBg: Color,
    val selectedChipText: Color,
    val statusGreen: Color,
    val statusGreenBg: Color,
    val statusGreenButton: Color,
    val statusGreenOnButton: Color,
    val statusAmber: Color,
    val statusAmberBg: Color,
    val statusRed: Color,
    val statusRedBg: Color,
    val statusRedButton: Color,
    val statusRedOnButton: Color
)

val LightTelemetryColors = TelemetryColors(
    background = Color(0xFFFFFFFF),
    surface = Color(0xFFFFFFFF),
    surfaceAlt = Color(0xFFFAFAFA),
    border = Color(0xFFD0D0D0),
    borderStrong = Color(0xFF111111),
    textPrimary = Color(0xFF111111),
    textSecondary = Color(0xFF555555),
    textMuted = Color(0xFF666666),
    accent = Color(0xFF111111),
    selectedChipBg = Color(0xFF111111),
    selectedChipText = Color(0xFFFFFFFF),
    statusGreen = Color(0xFF15803D),
    statusGreenBg = Color(0xFFF2FBF5),
    statusGreenButton = Color(0xFF15803D),
    statusGreenOnButton = Color(0xFFFFFFFF),
    statusAmber = Color(0xFFB45309),
    statusAmberBg = Color(0xFFFFFBEB),
    statusRed = Color(0xFFDC2626),
    statusRedBg = Color(0xFFFEF2F2),
    statusRedButton = Color(0xFFDC2626),
    statusRedOnButton = Color(0xFFFFFFFF)
)

val DarkTelemetryColors = TelemetryColors(
    background = Color(0xFF0F0F0F),
    surface = Color(0xFF161616),
    surfaceAlt = Color(0xFF1C1C1C),
    border = Color(0xFF333333),
    borderStrong = Color(0xFFF5F5F5),
    textPrimary = Color(0xFFF5F5F5),
    textSecondary = Color(0xFF9E9E9E),
    textMuted = Color(0xFF8A8A8A),
    accent = Color(0xFFF5F5F5),
    selectedChipBg = Color(0xFFF5F5F5),
    selectedChipText = Color(0xFF0F0F0F),
    statusGreen = Color(0xFF22C55E),
    statusGreenBg = Color(0xFF112217),
    statusGreenButton = Color(0xFF16A34A),
    statusGreenOnButton = Color(0xFFFFFFFF),
    statusAmber = Color(0xFFF59E0B),
    statusAmberBg = Color(0xFF261C0A),
    statusRed = Color(0xFFEF4444),
    statusRedBg = Color(0xFF2A1214),
    statusRedButton = Color(0xFFDC2626),
    statusRedOnButton = Color(0xFFFFFFFF)
)
