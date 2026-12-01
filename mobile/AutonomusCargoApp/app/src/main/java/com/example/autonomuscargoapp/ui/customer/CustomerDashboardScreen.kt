package com.example.autonomuscargoapp.ui.customer

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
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
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.autonomuscargoapp.domain.model.DeliveryStatus
import com.example.autonomuscargoapp.ui.components.CampusLiveMapView

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CustomerDashboardScreen(
    viewModel: CustomerViewModel,
    onSwitchRole: () -> Unit
) {
    val state by viewModel.uiState.collectAsState()
    val mission = state.mission
    val telemetry = state.telemetry
    val sel = state.routeSelection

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
                        text = "Kargo Takip",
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
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp)
        ) {
            // 1. Minimalist Durum & ETA Kartı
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
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text(
                                text = mission.status.displayName,
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                color = Color(0xFF1F2937)
                            )
                            Text(
                                text = "${mission.startStation.name} → ${mission.endStation.name}",
                                style = MaterialTheme.typography.labelMedium,
                                color = Color(0xFF6B7280)
                            )
                        }
                        Text(
                            text = state.formattedEta,
                            style = MaterialTheme.typography.titleMedium,
                            color = Color(0xFF374151),
                            fontWeight = FontWeight.Bold
                        )
                    }

                    LinearProgressIndicator(
                        progress = { mission.progressFraction },
                        color = Color(0xFF374151),
                        trackColor = Color(0xFFE5E7EB),
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(5.dp)
                    )

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween
                    ) {
                        MinimalStepIndicator(
                            label = "Hazırlanıyor",
                            active = mission.status == DeliveryStatus.PREPARING,
                            done = mission.status.ordinal > DeliveryStatus.PREPARING.ordinal &&
                                mission.status != DeliveryStatus.EMERGENCY_STOPPED
                        )
                        MinimalStepIndicator(
                            label = "Yolda",
                            active = mission.status == DeliveryStatus.IN_TRANSIT ||
                                mission.status == DeliveryStatus.ARRIVED,
                            done = mission.status == DeliveryStatus.DELIVERED
                        )
                        MinimalStepIndicator(
                            label = "Teslim Edildi",
                            active = mission.status == DeliveryStatus.DELIVERED,
                            done = mission.status == DeliveryStatus.DELIVERED
                        )
                    }
                }
            }

            // 2. Minimalist Başlangıç (A) & Hedef (B) Durak Seçici (8 Gerçek Durak)
            Surface(
                shape = RoundedCornerShape(4.dp),
                color = Color.White,
                border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(
                    modifier = Modifier.padding(10.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        val isA = sel.activeTarget == CustomerStopTarget.START_A
                        Button(
                            onClick = { viewModel.setStopTarget(CustomerStopTarget.START_A) },
                            shape = RoundedCornerShape(4.dp),
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (isA) Color(0xFF374151) else Color(0xFFF3F4F6),
                                contentColor = if (isA) Color.White else Color(0xFF1F2937)
                            ),
                            modifier = Modifier
                                .weight(1f)
                                .height(36.dp)
                        ) {
                            Text(
                                text = "A: ${sel.selectedStart.name}",
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.Bold
                            )
                        }

                        val isB = sel.activeTarget == CustomerStopTarget.END_B
                        Button(
                            onClick = { viewModel.setStopTarget(CustomerStopTarget.END_B) },
                            shape = RoundedCornerShape(4.dp),
                            contentPadding = PaddingValues(horizontal = 8.dp, vertical = 6.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = if (isB) Color(0xFF374151) else Color(0xFFF3F4F6),
                                contentColor = if (isB) Color.White else Color(0xFF1F2937)
                            ),
                            modifier = Modifier
                                .weight(1f)
                                .height(36.dp)
                        ) {
                            Text(
                                text = "B: ${sel.selectedEnd.name}",
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.Bold
                            )
                        }

                        Button(
                            onClick = viewModel::startSelectedRouteMission,
                            enabled = sel.selectedStart.id != sel.selectedEnd.id,
                            shape = RoundedCornerShape(4.dp),
                            contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Color(0xFF1F2937),
                                contentColor = Color.White
                            ),
                            modifier = Modifier.height(36.dp)
                        ) {
                            Text(
                                text = "Başlat",
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.Bold
                            )
                        }
                    }

                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        state.stations.forEach { station ->
                            val isSelected = station.id == sel.selectedStart.id || station.id == sel.selectedEnd.id
                            OutlinedButton(
                                onClick = { viewModel.onStationSelected(station) },
                                shape = RoundedCornerShape(4.dp),
                                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 4.dp),
                                border = BorderStroke(
                                    1.dp,
                                    if (isSelected) Color(0xFF374151) else Color(0xFFD1D5DB)
                                ),
                                modifier = Modifier.height(32.dp)
                            ) {
                                Text(
                                    text = station.name,
                                    style = MaterialTheme.typography.labelSmall,
                                    color = Color(0xFF1F2937),
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Normal
                                )
                            }
                        }
                    }
                }
            }

            // 3. Canlı Harita (8 Gerçek Durak ve Aktif Rota)
            Surface(
                shape = RoundedCornerShape(4.dp),
                border = BorderStroke(1.dp, Color(0xFFD1D5DB)),
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f)
            ) {
                CampusLiveMapView(
                    vehicleLocation = telemetry.currentLocation,
                    routeWaypoints = mission.routeWaypoints,
                    campusStations = state.stations,
                    selectedStartStation = sel.selectedStart,
                    selectedEndStation = sel.selectedEnd,
                    isEmergencyStopped = telemetry.isEmergencyStopped,
                    showTechnicalOverlay = false,
                    allowMapTapSelection = true,
                    onStationSelected = viewModel::onStationSelected,
                    modifier = Modifier.fillMaxSize()
                )
            }

            // 4. Köşeli Teslim Alma Butonu
            Button(
                onClick = viewModel::onConfirmDeliveryClicked,
                enabled = state.isConfirmButtonEnabled,
                shape = RoundedCornerShape(4.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = Color(0xFF374151),
                    contentColor = Color.White,
                    disabledContainerColor = Color(0xFFE5E7EB),
                    disabledContentColor = Color(0xFF9CA3AF)
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(50.dp)
            ) {
                Text(
                    text = if (mission.status == DeliveryStatus.DELIVERED) {
                        "TESLİM ALINDI ✓"
                    } else {
                        "KARGOMU TESLİM ALDIM"
                    },
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold
                )
            }
        }
    }
}

@Composable
private fun MinimalStepIndicator(
    label: String,
    active: Boolean,
    done: Boolean
) {
    val boxColor = when {
        done || active -> Color(0xFF374151)
        else -> Color(0xFFD1D5DB)
    }
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp)
    ) {
        Box(
            modifier = Modifier
                .size(8.dp)
                .background(boxColor)
        )
        Text(
            text = label,
            style = MaterialTheme.typography.labelMedium,
            color = if (active || done) Color(0xFF1F2937) else Color(0xFF9CA3AF),
            fontWeight = if (active || done) FontWeight.Bold else FontWeight.Normal
        )
    }
}
