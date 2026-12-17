package com.example.autonomuscargoapp.ui.admin

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

enum class MapSelectionTarget {
    START_POINT_A,
    END_POINT_B
}

data class AdminDraftSelection(
    val selectedStartStation: CampusStation,
    val selectedEndStation: CampusStation,
    val activeTarget: MapSelectionTarget = MapSelectionTarget.START_POINT_A,
    val isSendingMission: Boolean = false,
    val statusBannerMessage: String? = null
)

data class AdminUiState(
    val telemetry: VehicleTelemetry,
    val mission: DeliveryMission,
    val campusStations: List<CampusStation>,
    val draft: AdminDraftSelection
)

class AdminViewModel(
    private val repository: CargoVehicleRepository
) : ViewModel() {

    private val draftFlow = MutableStateFlow(
        AdminDraftSelection(
            selectedStartStation = repository.missionState.value.startStation,
            selectedEndStation = repository.missionState.value.endStation
        )
    )

    val uiState: StateFlow<AdminUiState> = combine(
        repository.telemetryState,
        repository.missionState,
        draftFlow
    ) { telemetry, mission, draft ->
        AdminUiState(
            telemetry = telemetry,
            mission = mission,
            campusStations = repository.campusStations,
            draft = draft
        )
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = AdminUiState(
            telemetry = repository.telemetryState.value,
            mission = repository.missionState.value,
            campusStations = repository.campusStations,
            draft = draftFlow.value
        )
    )

    fun setSelectionTarget(target: MapSelectionTarget) {
        draftFlow.update { it.copy(activeTarget = target) }
    }

    fun onStationSelected(station: CampusStation) {
        draftFlow.update { current ->
            when (current.activeTarget) {
                MapSelectionTarget.START_POINT_A -> {
                    val nextEnd = if (current.selectedEndStation.id == station.id) {
                        repository.campusStations.firstOrNull { it.id != station.id }
                            ?: current.selectedEndStation
                    } else {
                        current.selectedEndStation
                    }
                    current.copy(
                        selectedStartStation = station,
                        selectedEndStation = nextEnd,
                        activeTarget = MapSelectionTarget.END_POINT_B,
                        statusBannerMessage = "Başlangıç (A): ${station.name} seçildi. Şimdi Hedef (B) durağını seçin."
                    )
                }

                MapSelectionTarget.END_POINT_B -> {
                    val nextStart = if (current.selectedStartStation.id == station.id) {
                        repository.campusStations.firstOrNull { it.id != station.id }
                            ?: current.selectedStartStation
                    } else {
                        current.selectedStartStation
                    }
                    current.copy(
                        selectedStartStation = nextStart,
                        selectedEndStation = station,
                        statusBannerMessage = "Rota hazır: ${nextStart.name} → ${station.name}"
                    )
                }
            }
        }
    }

    fun dispatchNewMission() {
        val currentDraft = draftFlow.value
        viewModelScope.launch {
            draftFlow.update {
                it.copy(
                    isSendingMission = true,
                    statusBannerMessage = "${it.selectedStartStation.name} → ${it.selectedEndStation.name} rotası yükleniyor..."
                )
            }
            repository.assignMission(
                startStation = currentDraft.selectedStartStation,
                endStation = currentDraft.selectedEndStation
            ).onSuccess {
                draftFlow.update {
                    it.copy(
                        isSendingMission = false,
                        statusBannerMessage = "Görev başlatıldı: ${it.selectedStartStation.name} → ${it.selectedEndStation.name}"
                    )
                }
            }.onFailure { err ->
                draftFlow.update {
                    it.copy(
                        isSendingMission = false,
                        statusBannerMessage = "Görev hatası: ${err.message}"
                    )
                }
            }
        }
    }

    fun triggerEmergencyStop() {
        viewModelScope.launch {
            repository.triggerEmergencyStop()
                .onSuccess {
                    draftFlow.update {
                        it.copy(statusBannerMessage = "ACİL DURUM (E-STOP) AKTİF! Motor sürücü kesildi.")
                    }
                }
                .onFailure { err ->
                    draftFlow.update {
                        it.copy(statusBannerMessage = "E-Stop gönderilemedi: ${err.message}")
                    }
                }
        }
    }

    fun releaseEmergencyStop() {
        viewModelScope.launch {
            repository.resetEmergencyStop()
                .onSuccess {
                    draftFlow.update {
                        it.copy(statusBannerMessage = "E-Stop kaldırıldı. Otonom sürüş devam ediyor.")
                    }
                }
                .onFailure { err ->
                    draftFlow.update {
                        it.copy(statusBannerMessage = "E-Stop sıfırlanamadı: ${err.message}")
                    }
                }
        }
    }
}
