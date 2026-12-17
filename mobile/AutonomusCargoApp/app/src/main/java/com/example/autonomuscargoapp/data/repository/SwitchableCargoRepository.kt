package com.example.autonomuscargoapp.data.repository

import android.content.Context
import com.example.autonomuscargoapp.data.prefs.ConnectionPreferences
import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.ConnectionStatus
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.MqttConnectionConfig
import com.example.autonomuscargoapp.domain.model.SelcukCampusMapData
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn

/**
 * Canlı MQTT bağlantısı ile Yerel Simülasyon (Mock) modu arasında kesintisiz geçiş yapan
 * üst seviye Repository sarmalayıcısı.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class SwitchableCargoRepository(
    context: Context,
    mapData: SelcukCampusMapData,
    scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
) : CargoVehicleRepository {

    private val prefs = ConnectionPreferences(context)
    private val initialConfig = prefs.load()

    private val mockRepo = MockGpsRepository(mapData = mapData, externalScope = scope)
    private val mqttRepo = MqttCargoVehicleRepository(
        mapData = mapData,
        initialConfig = initialConfig
    )

    private val _connectionConfig = MutableStateFlow(initialConfig)
    override val connectionConfig: StateFlow<MqttConnectionConfig> = _connectionConfig.asStateFlow()

    override val campusStations: List<CampusStation> = mapData.stops

    private fun activeRepo(config: MqttConnectionConfig): CargoVehicleRepository =
        if (config.useLiveMqtt) mqttRepo else mockRepo

    override val telemetryState: StateFlow<VehicleTelemetry> = _connectionConfig
        .flatMapLatest { activeRepo(it).telemetryState }
        .stateIn(
            scope = scope,
            started = SharingStarted.Eagerly,
            initialValue = activeRepo(initialConfig).telemetryState.value
        )

    override val missionState: StateFlow<DeliveryMission> = _connectionConfig
        .flatMapLatest { activeRepo(it).missionState }
        .stateIn(
            scope = scope,
            started = SharingStarted.Eagerly,
            initialValue = activeRepo(initialConfig).missionState.value
        )

    override val connectionStatus: StateFlow<ConnectionStatus> = _connectionConfig
        .flatMapLatest { activeRepo(it).connectionStatus }
        .stateIn(
            scope = scope,
            started = SharingStarted.Eagerly,
            initialValue = activeRepo(initialConfig).connectionStatus.value
        )

    init {
        if (initialConfig.useLiveMqtt) {
            mqttRepo.start()
        }
    }

    override fun updateConnectionConfig(config: MqttConnectionConfig) {
        prefs.save(config)
        _connectionConfig.value = config
        if (config.useLiveMqtt) {
            mqttRepo.updateConnectionConfig(config)
        } else {
            mqttRepo.stop()
        }
    }

    fun shutdown() {
        mqttRepo.stop()
    }

    override suspend fun assignMission(
        startStation: CampusStation,
        endStation: CampusStation
    ): Result<Unit> = activeRepo(_connectionConfig.value).assignMission(startStation, endStation)

    override suspend fun confirmDelivery(): Result<Unit> =
        activeRepo(_connectionConfig.value).confirmDelivery()

    override suspend fun triggerEmergencyStop(): Result<Unit> =
        activeRepo(_connectionConfig.value).triggerEmergencyStop()

    override suspend fun resetEmergencyStop(): Result<Unit> =
        activeRepo(_connectionConfig.value).resetEmergencyStop()
}
