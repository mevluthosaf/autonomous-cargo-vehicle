package com.example.autonomuscargoapp.ui.customer

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.DeliveryStatus
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class CustomerStopTarget {
    START_A,
    END_B
}

data class CustomerRouteSelection(
    val selectedStart: CampusStation,
    val selectedEnd: CampusStation,
    val activeTarget: CustomerStopTarget = CustomerStopTarget.START_A
)

data class CustomerUiState(
    val mission: DeliveryMission,
    val telemetry: VehicleTelemetry,
    val stations: List<CampusStation>,
    val routeSelection: CustomerRouteSelection,
    val isConfirmButtonEnabled: Boolean,
    val formattedEta: String
)

class CustomerViewModel(
    private val repository: CargoVehicleRepository
) : ViewModel() {

    private val selectionFlow = MutableStateFlow(
        CustomerRouteSelection(
            selectedStart = repository.missionState.value.startStation,
            selectedEnd = repository.missionState.value.endStation
        )
    )

    val uiState: StateFlow<CustomerUiState> = combine(
        repository.missionState,
        repository.telemetryState,
        selectionFlow
    ) { mission, telemetry, selection ->
        val canConfirm = mission.status == DeliveryStatus.ARRIVED && !telemetry.isEmergencyStopped
        val etaText = when (mission.status) {
            DeliveryStatus.PREPARING -> "~${mission.etaSeconds} sn"
            DeliveryStatus.IN_TRANSIT -> {
                val mins = mission.etaSeconds / 60
                val secs = mission.etaSeconds % 60
                if (mins > 0) "$mins dk $secs sn" else "$secs sn"
            }
            DeliveryStatus.ARRIVED -> "Varış Noktasında"
            DeliveryStatus.DELIVERED -> "Tamamlandı"
            DeliveryStatus.EMERGENCY_STOPPED -> "Duraklatıldı"
        }

        CustomerUiState(
            mission = mission,
            telemetry = telemetry,
            stations = repository.campusStations,
            routeSelection = selection,
            isConfirmButtonEnabled = canConfirm,
            formattedEta = etaText
        )
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = CustomerUiState(
            mission = repository.missionState.value,
            telemetry = repository.telemetryState.value,
            stations = repository.campusStations,
            routeSelection = selectionFlow.value,
            isConfirmButtonEnabled = false,
            formattedEta = "..."
        )
    )

    fun setStopTarget(target: CustomerStopTarget) {
        selectionFlow.update { it.copy(activeTarget = target) }
    }

    fun onStationSelected(station: CampusStation) {
        selectionFlow.update { current ->
            when (current.activeTarget) {
                CustomerStopTarget.START_A -> {
                    val nextEnd = if (current.selectedEnd.id == station.id) {
                        repository.campusStations.firstOrNull { it.id != station.id } ?: current.selectedEnd
                    } else {
                        current.selectedEnd
                    }
                    current.copy(
                        selectedStart = station,
                        selectedEnd = nextEnd,
                        activeTarget = CustomerStopTarget.END_B
                    )
                }
                CustomerStopTarget.END_B -> {
                    val nextStart = if (current.selectedStart.id == station.id) {
                        repository.campusStations.firstOrNull { it.id != station.id } ?: current.selectedStart
                    } else {
                        current.selectedStart
                    }
                    current.copy(
                        selectedStart = nextStart,
                        selectedEnd = station
                    )
                }
            }
        }
    }

    fun startSelectedRouteMission() {
        val sel = selectionFlow.value
        if (sel.selectedStart.id == sel.selectedEnd.id) return
        viewModelScope.launch {
            repository.assignMission(
                startStation = sel.selectedStart,
                endStation = sel.selectedEnd
            )
        }
    }

    fun onConfirmDeliveryClicked() {
        viewModelScope.launch {
            repository.confirmDelivery()
        }
    }
}
