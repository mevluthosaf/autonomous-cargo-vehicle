package com.example.android_sensor_telemetry_app.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.rotate
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.android_sensor_telemetry_app.ui.theme.MonoValueSmall
import com.example.android_sensor_telemetry_app.ui.theme.TelemetryTheme

/**
 * Minimal flat square wireframe compass box with cardinal edge labels
 * and a sharp heading vector rotated by [azimuthDegrees].
 */
@Composable
fun CompassDial(
    azimuthDegrees: Float,
    modifier: Modifier = Modifier,
    size: Dp = 84.dp
) {
    val colors = TelemetryTheme.colors

    Box(
        modifier = modifier
            .size(size)
            .background(colors.surfaceAlt, RectangleShape)
            .border(1.dp, colors.border, RectangleShape),
        contentAlignment = Alignment.Center
    ) {
        Canvas(modifier = Modifier.size(size)) {
            val w = this.size.width
            val h = this.size.height
            val center = Offset(w / 2f, h / 2f)
            val tickLen = 4.dp.toPx()
            val strokePx = 1.dp.toPx()

            // Subtle orthogonal wireframe crosshairs
            val crossInset = 14.dp.toPx()
            drawLine(
                color = colors.border,
                start = Offset(center.x, crossInset),
                end = Offset(center.x, h - crossInset),
                strokeWidth = strokePx
            )
            drawLine(
                color = colors.border,
                start = Offset(crossInset, center.y),
                end = Offset(w - crossInset, center.y),
                strokeWidth = strokePx
            )

            // Corner diagonal ticks
            drawLine(
                color = colors.border,
                start = Offset(0f, 0f),
                end = Offset(tickLen, tickLen),
                strokeWidth = strokePx
            )
            drawLine(
                color = colors.border,
                start = Offset(w, 0f),
                end = Offset(w - tickLen, tickLen),
                strokeWidth = strokePx
            )
            drawLine(
                color = colors.border,
                start = Offset(0f, h),
                end = Offset(tickLen, h - tickLen),
                strokeWidth = strokePx
            )
            drawLine(
                color = colors.border,
                start = Offset(w, h),
                end = Offset(w - tickLen, h - tickLen),
                strokeWidth = strokePx
            )

            // Sharp heading vector pointer (0 deg = North / top)
            rotate(degrees = azimuthDegrees, pivot = center) {
                val pointerLen = this.size.minDimension * 0.28f
                val tailLen = this.size.minDimension * 0.16f
                val headHalfW = 4.dp.toPx()

                // Shaft
                drawLine(
                    color = colors.textPrimary,
                    start = Offset(center.x, center.y + tailLen),
                    end = Offset(center.x, center.y - pointerLen),
                    strokeWidth = 1.75.dp.toPx(),
                    cap = StrokeCap.Butt
                )

                // Sharp triangular arrowhead pointing toward heading
                val arrowHead = Path().apply {
                    moveTo(center.x, center.y - pointerLen - 4.dp.toPx())
                    lineTo(center.x - headHalfW, center.y - pointerLen + 4.dp.toPx())
                    lineTo(center.x + headHalfW, center.y - pointerLen + 4.dp.toPx())
                    close()
                }
                drawPath(path = arrowHead, color = colors.textPrimary)
            }

            // Sharp center pivot square
            val pivotHalf = 2.dp.toPx()
            drawRect(
                color = colors.textPrimary,
                topLeft = Offset(center.x - pivotHalf, center.y - pivotHalf),
                size = androidx.compose.ui.geometry.Size(pivotHalf * 2f, pivotHalf * 2f)
            )
        }

        CardinalLabel("N", colors.statusRed, Modifier.align(Alignment.TopCenter).padding(top = 2.dp))
        CardinalLabel("E", colors.textSecondary, Modifier.align(Alignment.CenterEnd).padding(end = 3.dp))
        CardinalLabel("S", colors.textSecondary, Modifier.align(Alignment.BottomCenter).padding(bottom = 2.dp))
        CardinalLabel("W", colors.textSecondary, Modifier.align(Alignment.CenterStart).padding(start = 3.dp))
    }
}

@Composable
private fun CardinalLabel(text: String, color: Color, modifier: Modifier) {
    Text(
        text = text,
        modifier = modifier,
        color = color,
        style = MonoValueSmall.copy(
            fontSize = 10.sp,
            lineHeight = 11.sp,
            fontWeight = FontWeight.Bold
        )
    )
}
