package com.example.autonomuscargoapp.ui.admin

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import com.example.autonomuscargoapp.ui.components.CampusLiveMapView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AdminDashboardScreen(
    viewModel: AdminViewModel,
    onSwitchRole: () -> Unit
) {
    val state by viewModel.uiState.collectAsState()
    val telemetry = state.telemetry
    val mission = state.mission
    val draft = state.draft

    Scaffold(
        containerColor = Color(0xFFF3F4F6),
        topBar = {
            TopAppBar(
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = Color.White,
                    titleContentColor = Color(0xFF1F2937)
                ),
                title = {
                    Text(
                        text = "Admin • Telemetri & Kontrol",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold
                    )
                },
                actions = {
                    OutlinedButton(
                        onClick = onSwitchRole,
                        shape = RoundedCornerShape(4.dp),
                        border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                        modifier = Modifier.padding(end = 12.dp)
                    ) {
                        Text("Geri", color = Color(0xFF374151))
                    }
                }
            )
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 16.dp, vertical = 12.dp)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            // 1. KÖŞELİ ACİL DURUM (E-STOP) BUTONU
            Button(
                onClick = if (telemetry.isEmergencyStopped) {
                    viewModel::releaseEmergencyStop
                } else {
                    viewModel::triggerEmergencyStop
                },
                colors = ButtonDefaults.buttonColors(
                    containerColor = if (telemetry.isEmergencyStopped) Color(0xFF991B1B) else Color(0xFFDC2626),
                    contentColor = Color.White
                ),
                shape = RoundedCornerShape(4.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(52.dp)
            ) {
                Text(
                    text = if (telemetry.isEmergencyStopped) {
                        "E-STOP AKTİF — SÜRÜŞÜ BAŞLAT (RESET)"
                    } else {
                        "ACİL DURDURMA (E-STOP)"
                    },
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold
                )
            }

            // 2. YÖNETİM HARİTASI (8 Gerçek Durak ve Aktif Rota)
            Surface(
                shape = RoundedCornerShape(4.dp),
                border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(280.dp)
            ) {
                CampusLiveMapView(
                    vehicleLocation = telemetry.currentLocation,
                    routeWaypoints = mission.routeWaypoints,
                    campusStations = state.campusStations,
                    selectedStartStation = draft.selectedStartStation,
                    selectedEndStation = draft.selectedEndStation,
                    isEmergencyStopped = telemetry.isEmergencyStopped,
                    showTechnicalOverlay = true,
                    allowMapTapSelection = true,
                    onStationSelected = viewModel::onStationSelected,
                    modifier = Modifier.fillMaxSize()
                )
            }

            // 3. GÖREV ATAMA MODÜLÜ (8 Gerçek Durak Seçimi: Başlangıç A -> Hedef B)
            MissionAssignmentCard(
                draft = draft,
                stations = state.campusStations,
                onSelectTargetMode = viewModel::setSelectionTarget,
                onStationSelect = viewModel::onStationSelected,
                onDispatchMission = viewModel::dispatchNewMission
            )

            // 4. TÜM OKUNAN VERİLER TABLOSU
            FullTelemetryReadoutCard(
                telemetry = telemetry,
                mission = mission
            )

            Spacer(modifier = Modifier.height(12.dp))
        }
    }
}

@Composable
private fun FullTelemetryReadoutCard(
    telemetry: VehicleTelemetry,
    mission: DeliveryMission
) {
    val timeFormat = SimpleDateFormat("HH:mm:ss", Locale.getDefault())
    val lastUpdateText = timeFormat.format(Date(telemetry.timestampMillis))

    Surface(
        shape = RoundedCornerShape(4.dp),
        color = Color.White,
        border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Text(
                    text = "OKUNAN TÜM ARAÇ & SENSÖR VERİLERİ",
                    style = MaterialTheme.typography.labelLarge,
                    color = Color(0xFF1F2937),
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = lastUpdateText,
                    style = MaterialTheme.typography.labelSmall,
                    fontFamily = FontFamily.Monospace,
                    color = Color(0xFF6B7280)
                )
            }

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("1. GPS & ROTA VERİLERİ")
            TelemetryGridRow(
                leftLabel = "Enlem (Latitude)",
                leftValue = String.format(Locale.US, "%.6f° N", telemetry.currentLocation.latitude),
                rightLabel = "Boylam (Longitude)",
                rightValue = String.format(Locale.US, "%.6f° E", telemetry.currentLocation.longitude)
            )
            TelemetryGridRow(
                leftLabel = "Yön Açısı (Heading)",
                leftValue = "${telemetry.headingDegrees}°",
                rightLabel = "GPS Uydu Sayısı",
                rightValue = "${telemetry.gpsSatellites} Uydu"
            )
            TelemetryGridRow(
                leftLabel = "Görev / Durum",
                leftValue = "${mission.missionId} (${mission.status.displayName})",
                rightLabel = "Waypoint / Kalan Yol",
                rightValue = "${mission.currentWaypointIndex}/${mission.routeWaypoints.lastIndex} (${telemetry.distanceRemainingMeters} m)"
            )
            TelemetryGridRow(
                leftLabel = "Rota (A → B)",
                leftValue = "${mission.startStation.name} → ${mission.endStation.name}",
                rightLabel = "Tahmini Varış (ETA)",
                rightValue = "${mission.etaSeconds} sn"
            )

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("2. HIZ & MOTOR SÜRÜCÜ VERİLERİ")
            TelemetryGridRow(
                leftLabel = "Anlık Hız",
                leftValue = "${telemetry.speedKmh} km/s",
                rightLabel = "PWM Görev Çevrimi",
                rightValue = "%${telemetry.pwmDutyCyclePercent}"
            )
            TelemetryGridRow(
                leftLabel = "Sol Motor Hızı",
                leftValue = "${telemetry.leftMotorRpm} RPM",
                rightLabel = "Sağ Motor Hızı",
                rightValue = "${telemetry.rightMotorRpm} RPM"
            )

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("3. 12V 3S Li-Po BATARYA & GÜÇ (BMS)")
            TelemetryGridRow(
                leftLabel = "Batarya Doluluk",
                leftValue = "%${telemetry.batteryPercentage}",
                rightLabel = "Batarya Voltajı",
                rightValue = "${telemetry.batteryVoltage} V"
            )
            TelemetryGridRow(
                leftLabel = "Çekilen Akım",
                leftValue = "${telemetry.batteryCurrentAmps} A",
                rightLabel = "Batarya Sıcaklığı",
                rightValue = "${telemetry.batteryTempC} °C"
            )

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("4. PID KONTROLCÜ & ŞERİT TAKİBİ")
            TelemetryGridRow(
                leftLabel = "PID Durumu",
                leftValue = telemetry.pidState.label,
                rightLabel = "Katsayılar (Kp/Ki/Kd)",
                rightValue = "${telemetry.pidKp} / ${telemetry.pidKi} / ${telemetry.pidKd}"
            )
            TelemetryGridRow(
                leftLabel = "Yanal Sapma (CTE)",
                leftValue = "${telemetry.crossTrackErrorCm} cm",
                rightLabel = "Direksiyon Açısı",
                rightValue = "${telemetry.steeringAngleDeg}°"
            )

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("5. RASPBERRY PI 5 & ÇEVRE SENSÖRLERİ")
            TelemetryGridRow(
                leftLabel = "RPi 5 CPU Sıcaklık",
                leftValue = "${telemetry.rpiCpuTempC} °C",
                rightLabel = "RPi 5 CPU Yükü",
                rightValue = "%${telemetry.rpiCpuLoadPercent}"
            )
            TelemetryGridRow(
                leftLabel = "Ön Engel Mesafesi",
                leftValue = "${telemetry.frontObstacleDistanceCm} cm",
                rightLabel = "IMU Eğim (Pitch / Roll)",
                rightValue = "${telemetry.imuPitchDeg}° / ${telemetry.imuRollDeg}°"
            )
            TelemetryGridRow(
                leftLabel = "Kargo Kapağı Kilidi",
                leftValue = if (telemetry.cargoLidLocked) "Kilitli" else "Açık",
                rightLabel = "E-Stop Durumu",
                rightValue = if (telemetry.isEmergencyStopped) "AKTİF" else "Pasif"
            )

            HorizontalDivider(color = Color(0xFFE5E7EB))

            TelemetryGroupHeader("6. ANLIK HATA KODLARI")
            if (telemetry.errorCodes.isEmpty()) {
                Surface(
                    color = Color(0xFFF3F4F6),
                    shape = RoundedCornerShape(4.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = "NO_FAULT (0x00) — Aktif hata kodu yok.",
                        style = MaterialTheme.typography.bodySmall,
                        fontFamily = FontFamily.Monospace,
                        color = Color(0xFF374151),
                        modifier = Modifier.padding(8.dp)
                    )
                }
            } else {
                telemetry.errorCodes.forEach { code ->
                    Surface(
                        color = Color(0xFFFEE2E2),
                        shape = RoundedCornerShape(4.dp),
                        border = BorderStroke(1.dp, Color(0xFFFCA5A5)),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(
                            text = code,
                            style = MaterialTheme.typography.bodySmall,
                            fontFamily = FontFamily.Monospace,
                            color = Color(0xFF991B1B),
                            modifier = Modifier.padding(8.dp)
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun TelemetryGroupHeader(title: String) {
    Text(
        text = title,
        style = MaterialTheme.typography.labelSmall,
        color = Color(0xFF4B5563),
        fontWeight = FontWeight.Bold
    )
}

@Composable
private fun TelemetryGridRow(
    leftLabel: String,
    leftValue: String,
    rightLabel: String,
    rightValue: String
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        Surface(
            color = Color(0xFFF3F4F6),
            shape = RoundedCornerShape(4.dp),
            border = BorderStroke(1.dp, Color(0xFFE5E7EB)),
            modifier = Modifier.weight(1f)
        ) {
            Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 7.dp)) {
                Text(
                    text = leftLabel,
                    style = MaterialTheme.typography.labelSmall,
                    color = Color(0xFF6B7280)
                )
                Text(
                    text = leftValue,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF1F2937)
                )
            }
        }

        Surface(
            color = Color(0xFFF3F4F6),
            shape = RoundedCornerShape(4.dp),
            border = BorderStroke(1.dp, Color(0xFFE5E7EB)),
            modifier = Modifier.weight(1f)
        ) {
            Column(modifier = Modifier.padding(horizontal = 10.dp, vertical = 7.dp)) {
                Text(
                    text = rightLabel,
                    style = MaterialTheme.typography.labelSmall,
                    color = Color(0xFF6B7280)
                )
                Text(
                    text = rightValue,
                    style = MaterialTheme.typography.bodySmall,
                    fontFamily = FontFamily.Monospace,
                    fontWeight = FontWeight.Bold,
                    color = Color(0xFF1F2937)
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MissionAssignmentCard(
    draft: AdminDraftSelection,
    stations: List<CampusStation>,
    onSelectTargetMode: (MapSelectionTarget) -> Unit,
    onStationSelect: (CampusStation) -> Unit,
    onDispatchMission: () -> Unit
) {
    Surface(
        shape = RoundedCornerShape(4.dp),
        color = Color.White,
        border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            Text(
                text = "GÖREV ATAMA (8 GERÇEK KAMPÜS DURAĞI)",
                style = MaterialTheme.typography.labelLarge,
                color = Color(0xFF1F2937),
                fontWeight = FontWeight.Bold
            )

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                val isStartSelected = draft.activeTarget == MapSelectionTarget.START_POINT_A
                Button(
                    onClick = { onSelectTargetMode(MapSelectionTarget.START_POINT_A) },
                    shape = RoundedCornerShape(4.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = if (isStartSelected) Color(0xFF374151) else Color(0xFFF3F4F6),
                        contentColor = if (isStartSelected) Color.White else Color(0xFF1F2937)
                    ),
                    modifier = Modifier.weight(1f)
                ) {
                    Text(
                        text = "A: ${draft.selectedStartStation.name}",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold
                    )
                }

                val isEndSelected = draft.activeTarget == MapSelectionTarget.END_POINT_B
                Button(
                    onClick = { onSelectTargetMode(MapSelectionTarget.END_POINT_B) },
                    shape = RoundedCornerShape(4.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = if (isEndSelected) Color(0xFF374151) else Color(0xFFF3F4F6),
                        contentColor = if (isEndSelected) Color.White else Color(0xFF1F2937)
                    ),
                    modifier = Modifier.weight(1f)
                ) {
                    Text(
                        text = "B: ${draft.selectedEndStation.name}",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold
                    )
                }
            }

            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                stations.forEach { station ->
                    val isStart = station.id == draft.selectedStartStation.id
                    val isEnd = station.id == draft.selectedEndStation.id
                    OutlinedButton(
                        onClick = { onStationSelect(station) },
                        shape = RoundedCornerShape(4.dp),
                        border = BorderStroke(
                            width = if (isStart || isEnd) 1.5.dp else 1.dp,
                            color = when {
                                isStart -> Color(0xFF16A34A)
                                isEnd -> Color(0xFFD97706)
                                else -> Color(0xFFD1D5DB)
                            }
                        )
                    ) {
                        val prefix = when {
                            isStart -> "[A] "
                            isEnd -> "[B] "
                            else -> ""
                        }
                        Text(
                            text = "$prefix${station.name}",
                            style = MaterialTheme.typography.labelSmall,
                            color = Color(0xFF1F2937),
                            fontWeight = if (isStart || isEnd) FontWeight.Bold else FontWeight.Normal
                        )
                    }
                }
            }

            draft.statusBannerMessage?.let { msg ->
                Surface(
                    color = Color(0xFFF3F4F6),
                    shape = RoundedCornerShape(4.dp),
                    border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(
                        text = msg,
                        style = MaterialTheme.typography.bodySmall,
                        color = Color(0xFF374151),
                        modifier = Modifier.padding(10.dp)
                    )
                }
            }

            Button(
                onClick = onDispatchMission,
                enabled = !draft.isSendingMission &&
                    draft.selectedStartStation.id != draft.selectedEndStation.id,
                shape = RoundedCornerShape(4.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = Color(0xFF374151),
                    contentColor = Color.White
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp)
            ) {
                Text(
                    text = if (draft.isSendingMission) {
                        "ROTA YÜKLENİYOR..."
                    } else {
                        "ROTAYI BAŞLAT (${draft.selectedStartStation.name} → ${draft.selectedEndStation.name})"
                    },
                    style = MaterialTheme.typography.labelLarge,
                    fontWeight = FontWeight.Bold
                )
            }
        }
    }
}
