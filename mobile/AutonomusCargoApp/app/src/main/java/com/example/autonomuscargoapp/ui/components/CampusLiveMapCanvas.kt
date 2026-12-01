package com.example.autonomuscargoapp.ui.components

import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.calculateCentroid
import androidx.compose.foundation.gestures.calculatePan
import androidx.compose.foundation.gestures.calculateZoom
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.pointer.positionChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.autonomuscargoapp.data.map.SelcukCampusMapLoader
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.GeoPoint
import com.example.autonomuscargoapp.domain.model.MapBounds
import java.util.Locale
import kotlin.math.hypot
import kotlin.math.min

/**
 * Harita koordinatlarını en-boy oranını (aspect ratio) koruyarak ve kullanıcının
 * sürükleme (panOffset) + yakınlaştırma (zoomScale) dönüşümlerini uygulayarak
 * Canvas koordinatlarına dönüştüren projeksiyon sınıfı.
 */
private class InteractiveMapProjector(
    private val bounds: MapBounds,
    private val canvasWidth: Float,
    private val canvasHeight: Float,
    private val zoomScale: Float,
    private val panOffset: Offset,
    topPaddingPx: Float = 36f,
    bottomPaddingPx: Float = 68f,
    sidePaddingPx: Float = 36f
) {
    private val latSpan = (bounds.maxLat - bounds.minLat).coerceAtLeast(1e-7)
    private val lonSpan = (bounds.maxLon - bounds.minLon).coerceAtLeast(1e-7)

    private val availW = (canvasWidth - sidePaddingPx * 2f).coerceAtLeast(1f)
    private val availH = (canvasHeight - topPaddingPx - bottomPaddingPx).coerceAtLeast(1f)

    private val baseScale: Double = min(availW / lonSpan, availH / latSpan)

    private val drawnW = (lonSpan * baseScale).toFloat()
    private val drawnH = (latSpan * baseScale).toFloat()

    private val baseOffsetX = sidePaddingPx + (availW - drawnW) / 2f
    private val baseOffsetY = topPaddingPx + (availH - drawnH) / 2f

    private val centerX = canvasWidth / 2f
    private val centerY = canvasHeight / 2f

    fun project(lat: Double, lon: Double): Offset {
        val baseX = baseOffsetX + ((lon - bounds.minLon) * baseScale).toFloat()
        val baseY = baseOffsetY + ((bounds.maxLat - lat) * baseScale).toFloat()

        // Merkez etrafında yakınlaştırma (zoomScale) ve kaydırma (panOffset) uygula
        val transformedX = (baseX - centerX) * zoomScale + centerX + panOffset.x
        val transformedY = (baseY - centerY) * zoomScale + centerY + panOffset.y
        return Offset(transformedX, transformedY)
    }

    fun project(point: GeoPoint): Offset = project(point.latitude, point.longitude)
}

/**
 * Hareket ettirilebilir (Sürükleme / Pan + Yakınlaştırma / Zoom) Selçuk Üniversitesi
 * Kampüs Bisiklet Yolları Harita Bileşeni.
 */
@Composable
fun CampusLiveMapView(
    vehicleLocation: GeoPoint,
    routeWaypoints: List<GeoPoint>,
    campusStations: List<CampusStation>,
    selectedStartStation: CampusStation,
    selectedEndStation: CampusStation,
    isEmergencyStopped: Boolean,
    modifier: Modifier = Modifier,
    showTechnicalOverlay: Boolean = false,
    allowMapTapSelection: Boolean = true,
    onStationSelected: ((CampusStation) -> Unit)? = null
) {
    val context = LocalContext.current
    val campusMapData = remember(context) {
        SelcukCampusMapLoader.load(context)
    }

    // Harita yakınlaştırma (Zoom) ve kaydırma (Pan) state'leri
    var zoomScale by remember { mutableFloatStateOf(1f) }
    var panOffset by remember { mutableStateOf(Offset.Zero) }

    val infiniteTransition = rememberInfiniteTransition(label = "vehiclePulse")
    val pulseRadius by infiniteTransition.animateFloat(
        initialValue = 14f,
        targetValue = 32f,
        animationSpec = infiniteRepeatable(
            animation = tween(1100, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "pulseRadius"
    )

    val labelTextPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textSize = 23f
            typeface = Typeface.create(Typeface.DEFAULT, Typeface.BOLD)
        }
    }
    val labelBgPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
        }
    }
    val labelBorderPaint = remember {
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeWidth = 2f
        }
    }

    Box(
        modifier = modifier
            .clip(RoundedCornerShape(4.dp))
            .background(Color(0xFFE5E7EB))
    ) {
        Canvas(
            modifier = Modifier
                .fillMaxSize()
                .pointerInput(allowMapTapSelection, campusStations, campusMapData) {
                    // Tek parmakla sürükleme (Pan), iki parmakla yakınlaştırma (Pinch-to-Zoom)
                    // ve kısa dokunuşla (Tap) durak seçimi
                    awaitEachGesture {
                        val down = awaitFirstDown(requireUnconsumed = false)
                        val downPosition = down.position
                        var totalMoveDistance = 0f

                        do {
                            val event = awaitPointerEvent()
                            val zoomChange = event.calculateZoom()
                            val panChange = event.calculatePan()

                            if (zoomChange != 1f || panChange != Offset.Zero) {
                                totalMoveDistance += panChange.getDistance() + kotlin.math.abs(zoomChange - 1f) * 200f

                                val oldZoom = zoomScale
                                val newZoom = (oldZoom * zoomChange).coerceIn(0.75f, 6.0f)
                                val effectiveZoomFactor = newZoom / oldZoom

                                val centroid = event.calculateCentroid(useCurrent = false)
                                val canvasCenter = Offset(size.width / 2f, size.height / 2f)

                                zoomScale = newZoom
                                panOffset = if (centroid != Offset.Unspecified && zoomChange != 1f) {
                                    (panOffset + (canvasCenter - centroid) * (effectiveZoomFactor - 1f)) + panChange
                                } else {
                                    panOffset + panChange
                                }

                                // Ebeveyn ScrollView'un harita sürüklemesini kesmesini engellemek için tüket
                                event.changes.forEach { change ->
                                    if (change.positionChanged()) {
                                        change.consume()
                                    }
                                }
                            }
                        } while (event.changes.any { it.pressed })

                        // Eğer kullanıcı sürüklemediyse (kısa dokunuş / Tap ise) en yakın durağı seç
                        if (allowMapTapSelection && onStationSelected != null && totalMoveDistance < 22f) {
                            val projector = InteractiveMapProjector(
                                bounds = campusMapData.bounds,
                                canvasWidth = size.width.toFloat(),
                                canvasHeight = size.height.toFloat(),
                                zoomScale = zoomScale,
                                panOffset = panOffset
                            )
                            val nearestStation = campusStations.minByOrNull { station ->
                                val pt = projector.project(station.coordinate)
                                hypot(
                                    (pt.x - downPosition.x).toDouble(),
                                    (pt.y - downPosition.y).toDouble()
                                )
                            }
                            if (nearestStation != null) {
                                val stOffset = projector.project(nearestStation.coordinate)
                                val distPx = hypot(
                                    (stOffset.x - downPosition.x).toDouble(),
                                    (stOffset.y - downPosition.y).toDouble()
                                )
                                if (distPx <= 95.0) {
                                    onStationSelected(nearestStation)
                                }
                            }
                        }
                    }
                }
        ) {
            val w = size.width
            val h = size.height
            val projector = InteractiveMapProjector(
                bounds = campusMapData.bounds,
                canvasWidth = w,
                canvasHeight = h,
                zoomScale = zoomScale,
                panOffset = panOffset
            )

            // 1. Harita ile birlikte kayan ve ölçeklenen arka plan ızgarası
            val gridStep = (64f * zoomScale).coerceIn(32f, 160f)
            val startGx = ((panOffset.x % gridStep) + gridStep) % gridStep
            val startGy = ((panOffset.y % gridStep) + gridStep) % gridStep

            var gx = startGx
            while (gx < w) {
                drawLine(
                    color = Color(0xFFD1D5DB),
                    start = Offset(gx, 0f),
                    end = Offset(gx, h),
                    strokeWidth = 1f
                )
                gx += gridStep
            }
            var gy = startGy
            while (gy < h) {
                drawLine(
                    color = Color(0xFFD1D5DB),
                    start = Offset(0f, gy),
                    end = Offset(w, gy),
                    strokeWidth = 1f
                )
                gy += gridStep
            }

            // 2. JSON'daki tüm kampüs bisiklet yolları (roads)
            val roadStrokeWidth = (3.5f * zoomScale.coerceIn(0.9f, 2.2f))
            campusMapData.roads.forEach { roadSegment ->
                if (roadSegment.size >= 2) {
                    val roadPath = Path().apply {
                        val first = projector.project(roadSegment.first())
                        moveTo(first.x, first.y)
                        for (i in 1 until roadSegment.size) {
                            val pt = projector.project(roadSegment[i])
                            lineTo(pt.x, pt.y)
                        }
                    }
                    drawPath(
                        path = roadPath,
                        color = Color(0xFF94A3B8),
                        style = Stroke(
                            width = roadStrokeWidth,
                            cap = StrokeCap.Round,
                            join = StrokeJoin.Round
                        )
                    )
                }
            }

            // 3. Seçili Aktif Rota (routes["$startId->$endId"])
            val activeStrokeWidth = (8.5f * zoomScale.coerceIn(0.9f, 2.0f))
            if (routeWaypoints.size >= 2) {
                val routePath = Path().apply {
                    val first = projector.project(routeWaypoints.first())
                    moveTo(first.x, first.y)
                    for (i in 1 until routeWaypoints.size) {
                        val pt = projector.project(routeWaypoints[i])
                        lineTo(pt.x, pt.y)
                    }
                }
                drawPath(
                    path = routePath,
                    color = if (isEmergencyStopped) Color(0xFFDC2626) else Color(0xFF0284C7),
                    style = Stroke(
                        width = activeStrokeWidth,
                        cap = StrokeCap.Round,
                        join = StrokeJoin.Round
                    )
                )
            }

            // 4. 8 Gerçek Durak İşaretçileri (Pin) + Okunaklı Etiket İsimleri
            campusStations.forEach { station ->
                val center = projector.project(station.coordinate)
                val isStart = station.id == selectedStartStation.id
                val isEnd = station.id == selectedEndStation.id

                val pinColor = when {
                    isStart -> Color(0xFF16A34A) // Başlangıç (A) - Yeşil
                    isEnd -> Color(0xFFD97706)   // Hedef (B) - Turuncu
                    else -> Color(0xFF475569)    // Diğer duraklar - Koyu Gri
                }
                val pinRadius = if (isStart || isEnd) 13f else 8.5f

                drawCircle(color = Color.White, radius = pinRadius + 3f, center = center)
                drawCircle(color = pinColor, radius = pinRadius, center = center)
                drawCircle(color = Color.White, radius = if (isStart || isEnd) 4.5f else 3f, center = center)

                val displayLabel = when {
                    isStart -> "[A] ${station.name}"
                    isEnd -> "[B] ${station.name}"
                    else -> station.name
                }

                val placeOnLeft = station.id == "kayalar_cami" ||
                    station.id == "ataturk_yurtlari" ||
                    station.id == "saglik_bil"

                val textWidth = labelTextPaint.measureText(displayLabel)
                val padH = 9f
                val padV = 5f
                val boxHeight = 28f

                val boxLeft = if (placeOnLeft) {
                    center.x - pinRadius - 10f - textWidth - padH * 2
                } else {
                    center.x + pinRadius + 8f
                }
                val boxTop = center.y - boxHeight / 2f
                val rect = RectF(boxLeft, boxTop, boxLeft + textWidth + padH * 2, boxTop + boxHeight)

                drawContext.canvas.nativeCanvas.apply {
                    labelBgPaint.color = when {
                        isStart -> android.graphics.Color.parseColor("#DCFCE7")
                        isEnd -> android.graphics.Color.parseColor("#FEF3C7")
                        else -> android.graphics.Color.parseColor("#EBFFFFFF")
                    }
                    labelBorderPaint.color = when {
                        isStart -> android.graphics.Color.parseColor("#16A34A")
                        isEnd -> android.graphics.Color.parseColor("#D97706")
                        else -> android.graphics.Color.parseColor("#CBD5E1")
                    }
                    labelTextPaint.color = when {
                        isStart -> android.graphics.Color.parseColor("#14532D")
                        isEnd -> android.graphics.Color.parseColor("#78350F")
                        else -> android.graphics.Color.parseColor("#1E293B")
                    }

                    drawRoundRect(rect, 4f, 4f, labelBgPaint)
                    drawRoundRect(rect, 4f, 4f, labelBorderPaint)
                    drawText(
                        displayLabel,
                        boxLeft + padH,
                        boxTop + boxHeight - padV - 3f,
                        labelTextPaint
                    )
                }
            }

            // 5. Kargo Aracının Anlık GPS Konumu
            val vehicleOffset = projector.project(vehicleLocation)
            val markerColor = if (isEmergencyStopped) Color(0xFFDC2626) else Color(0xFF111827)

            drawCircle(
                color = markerColor.copy(alpha = 0.25f),
                radius = pulseRadius,
                center = vehicleOffset
            )
            drawCircle(color = Color.White, radius = 13.5f, center = vehicleOffset)
            drawCircle(color = markerColor, radius = 9.5f, center = vehicleOffset)
        }

        // Sol Üst: Teknik GPS Koordinat Şeridi (Admin)
        if (showTechnicalOverlay) {
            Surface(
                color = Color.White,
                shape = RoundedCornerShape(4.dp),
                border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                modifier = Modifier
                    .align(Alignment.TopStart)
                    .padding(8.dp)
            ) {
                Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp)) {
                    Text(
                        text = String.format(
                            Locale.US,
                            "LAT: %.6f  LON: %.6f",
                            vehicleLocation.latitude,
                            vehicleLocation.longitude
                        ),
                        style = MaterialTheme.typography.labelSmall,
                        fontFamily = FontFamily.Monospace,
                        color = Color(0xFF1F2937)
                    )
                }
            }
        }

        // Sağ Üst: Yakınlaştırma (+ / -) ve Harita Konumunu Sıfırlama Kontrolleri
        Column(
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(8.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
            horizontalAlignment = Alignment.End
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                MapControlButton(
                    label = "+",
                    onClick = { zoomScale = (zoomScale * 1.25f).coerceAtMost(6.0f) }
                )
                MapControlButton(
                    label = "-",
                    onClick = { zoomScale = (zoomScale / 1.25f).coerceAtLeast(0.75f) }
                )
                if (zoomScale != 1f || panOffset != Offset.Zero) {
                    MapControlButton(
                        label = "Sıfırla",
                        isWide = true,
                        onClick = {
                            zoomScale = 1f
                            panOffset = Offset.Zero
                        }
                    )
                }
            }
        }

        // Alt Lejant Şeridi
        Surface(
            color = Color.White,
            shape = RoundedCornerShape(4.dp),
            border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .padding(8.dp)
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                LegendBadge(color = Color(0xFF16A34A), text = "A: ${selectedStartStation.name}")
                LegendBadge(color = Color(0xFF111827), text = "Araç")
                LegendBadge(color = Color(0xFFD97706), text = "B: ${selectedEndStation.name}")
            }
        }
    }
}

@Composable
private fun MapControlButton(
    label: String,
    isWide: Boolean = false,
    onClick: () -> Unit
) {
    OutlinedButton(
        onClick = onClick,
        shape = RoundedCornerShape(4.dp),
        border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
        colors = ButtonDefaults.outlinedButtonColors(
            containerColor = Color.White,
            contentColor = Color(0xFF1F2937)
        ),
        contentPadding = PaddingValues(horizontal = if (isWide) 8.dp else 0.dp, vertical = 0.dp),
        modifier = if (isWide) {
            Modifier.height(30.dp)
        } else {
            Modifier
                .width(30.dp)
                .height(30.dp)
        }
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.Bold
        )
    }
}

@Composable
private fun LegendBadge(color: Color, text: String) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Canvas(modifier = Modifier.padding(end = 5.dp)) {
            drawCircle(color = color, radius = 4.dp.toPx())
        }
        Text(
            text = text,
            style = MaterialTheme.typography.labelSmall,
            color = Color(0xFF374151)
        )
    }
}
