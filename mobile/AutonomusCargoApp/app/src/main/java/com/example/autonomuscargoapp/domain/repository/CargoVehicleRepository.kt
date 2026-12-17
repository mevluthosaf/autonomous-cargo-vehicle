package com.example.autonomuscargoapp.domain.repository

import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.ConnectionStatus
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.MqttConnectionConfig
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import kotlinx.coroutines.flow.StateFlow

/**
 * Clean Architecture Domain katmanı Repository sözleşmesi.
 */
interface CargoVehicleRepository {
    val telemetryState: StateFlow<VehicleTelemetry>
    val missionState: StateFlow<DeliveryMission>
    val connectionStatus: StateFlow<ConnectionStatus>
    val connectionConfig: StateFlow<MqttConnectionConfig>
    val campusStations: List<CampusStation>

    fun updateConnectionConfig(config: MqttConnectionConfig)

    /**
     * Başlangıç (A) ve Hedef (B) duraklarına göre routes["$startId->$endId"] rotasını yükler
     * ve simülasyonu bu rota üzerinde başlatır.
     */
    suspend fun assignMission(startStation: CampusStation, endStation: CampusStation): Result<Unit>

    /**
     * Müşteri tarafından araç hedefe ulaştığında "Kargomu Teslim Aldım" onayını işler.
     */
    suspend fun confirmDelivery(): Result<Unit>

    /**
     * Yönetici tarafından gönderilen Acil Durdurma (E-Stop) sinyali.
     */
    suspend fun triggerEmergencyStop(): Result<Unit>

    /**
     * Acil durdurma sonrası sistemi güvenli şekilde yeniden devreye alır.
     */
    suspend fun resetEmergencyStop(): Result<Unit>
}
