package com.example.autonomuscargoapp.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val GreyWhiteColorScheme = lightColorScheme(
    primary = CharcoalPrimary,
    onPrimary = PureWhite,
    primaryContainer = GreySurfaceVariant,
    onPrimaryContainer = DarkText,
    secondary = SlateSecondary,
    onSecondary = PureWhite,
    secondaryContainer = GreySurfaceVariant,
    onSecondaryContainer = DarkText,
    tertiary = CharcoalPrimary,
    background = GreyBackground,
    onBackground = DarkText,
    surface = PureWhite,
    onSurface = DarkText,
    surfaceVariant = GreySurfaceVariant,
    onSurfaceVariant = MutedText,
    outline = GreyBorder
)

@Composable
fun AutonomusCargoAppTheme(
    content: @Composable () -> Unit
) {
    MaterialTheme(
        colorScheme = GreyWhiteColorScheme,
        typography = Typography,
        content = content
    )
}
