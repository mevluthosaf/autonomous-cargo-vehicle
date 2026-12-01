package com.example.android_sensor_telemetry_app.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.unit.dp

val LocalTelemetryColors = staticCompositionLocalOf { LightTelemetryColors }

private val ZeroCornerShape = RoundedCornerShape(0.dp)

private val SharpShapes = Shapes(
    extraSmall = ZeroCornerShape,
    small = ZeroCornerShape,
    medium = ZeroCornerShape,
    large = ZeroCornerShape,
    extraLarge = ZeroCornerShape
)

private val TelemetryLightColorScheme = lightColorScheme(
    primary = LightTelemetryColors.accent,
    onPrimary = LightTelemetryColors.background,
    primaryContainer = LightTelemetryColors.surfaceAlt,
    onPrimaryContainer = LightTelemetryColors.textPrimary,
    secondary = LightTelemetryColors.statusGreen,
    onSecondary = LightTelemetryColors.statusGreenOnButton,
    tertiary = LightTelemetryColors.statusAmber,
    onTertiary = LightTelemetryColors.background,
    error = LightTelemetryColors.statusRed,
    onError = LightTelemetryColors.statusRedOnButton,
    errorContainer = LightTelemetryColors.statusRedBg,
    onErrorContainer = LightTelemetryColors.statusRed,
    background = LightTelemetryColors.background,
    onBackground = LightTelemetryColors.textPrimary,
    surface = LightTelemetryColors.surface,
    onSurface = LightTelemetryColors.textPrimary,
    surfaceVariant = LightTelemetryColors.surfaceAlt,
    onSurfaceVariant = LightTelemetryColors.textSecondary,
    outline = LightTelemetryColors.border
)

private val TelemetryDarkColorScheme = darkColorScheme(
    primary = DarkTelemetryColors.accent,
    onPrimary = DarkTelemetryColors.background,
    primaryContainer = DarkTelemetryColors.surfaceAlt,
    onPrimaryContainer = DarkTelemetryColors.textPrimary,
    secondary = DarkTelemetryColors.statusGreen,
    onSecondary = DarkTelemetryColors.statusGreenOnButton,
    tertiary = DarkTelemetryColors.statusAmber,
    onTertiary = DarkTelemetryColors.background,
    error = DarkTelemetryColors.statusRed,
    onError = DarkTelemetryColors.statusRedOnButton,
    errorContainer = DarkTelemetryColors.statusRedBg,
    onErrorContainer = DarkTelemetryColors.statusRed,
    background = DarkTelemetryColors.background,
    onBackground = DarkTelemetryColors.textPrimary,
    surface = DarkTelemetryColors.surface,
    onSurface = DarkTelemetryColors.textPrimary,
    surfaceVariant = DarkTelemetryColors.surfaceAlt,
    onSurfaceVariant = DarkTelemetryColors.textSecondary,
    outline = DarkTelemetryColors.border
)

object TelemetryTheme {
    val colors: TelemetryColors
        @Composable
        get() = LocalTelemetryColors.current
}

@Composable
fun Android_sensor_telemetry_appTheme(
    darkTheme: Boolean = false,
    content: @Composable () -> Unit
) {
    val palette = if (darkTheme) DarkTelemetryColors else LightTelemetryColors
    val colorScheme = if (darkTheme) TelemetryDarkColorScheme else TelemetryLightColorScheme

    CompositionLocalProvider(LocalTelemetryColors provides palette) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = Typography,
            shapes = SharpShapes,
            content = content
        )
    }
}
