package com.example.autonomuscargoapp.data.repository

import com.example.autonomuscargoapp.domain.model.CampusStation
import com.example.autonomuscargoapp.domain.model.ConnectionState
import com.example.autonomuscargoapp.domain.model.ConnectionStatus
import com.example.autonomuscargoapp.domain.model.DeliveryMission
import com.example.autonomuscargoapp.domain.model.DeliveryStatus
import com.example.autonomuscargoapp.domain.model.GeoPoint
import com.example.autonomuscargoapp.domain.model.MqttConnectionConfig
import com.example.autonomuscargoapp.domain.model.PidState
import com.example.autonomuscargoapp.domain.model.SelcukCampusMapData
import com.example.autonomuscargoapp.domain.model.VehicleTelemetry
import com.example.autonomuscargoapp.domain.repository.CargoVehicleRepository
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.eclipse.paho.client.mqttv3.IMqttDeliveryToken
import org.eclipse.paho.client.mqttv3.MqttAsyncClient
import org.eclipse.paho.client.mqttv3.MqttCallbackExtended
import org.eclipse.paho.client.mqttv3.MqttConnectOptions
import org.eclipse.paho.client.mqttv3.MqttMessage
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Raspberry Pi 5 üzerindeki `mqtt_bridge.py` ile kampüs geneli (mobil veri / Wi-Fi)
 * gerçek zamanlı haberleşen MQTT tabanlı CargoVehicleRepository uygulaması.
 */
class MqttCargoVehicleRepository(
    private val mapData: SelcukCampusMapData,
    initialConfig: MqttConnectionConfig,
    private val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
) : CargoVehicleRepository {

    override val campusStations: List<CampusStation> = mapData.stops

    private val defaultStartStation: CampusStation =
        campusStations.find { it.id == "ktun" } ?: campusStations.first()
    private val defaultEndStation: CampusStation =
        campusStations.find { it.id == "ataturk_yurtlari" }
            ?: campusStations.getOrElse(1) { campusStations.last() }

    private val _connectionConfig = MutableStateFlow(initialConfig)
    override val connectionConfig: StateFlow<MqttConnectionConfig> = _connectionConfig.asStateFlow()

    private val _connectionStatus = MutableStateFlow(
        ConnectionStatus(
            state = ConnectionState.DISCONNECTED,
            brokerLabel = "${initialConfig.brokerHost}:${initialConfig.brokerPort}"
        )
    )
    override val connectionStatus: StateFlow<ConnectionStatus> = _connectionStatus.asStateFlow()

    private val _missionState = MutableStateFlow(
        DeliveryMission(
            missionId = "BEKLENIYOR",
            startStation = defaultStartStation,
            endStation = defaultEndStation,
            startPoint = defaultStartStation.coordinate,
            endPoint = defaultEndStation.coordinate,
            routeWaypoints = resolveAndInterpolateRoute(defaultStartStation, defaultEndStation),
            currentWaypointIndex = 0,
            status = DeliveryStatus.PREPARING,
            etaSeconds = 0,
            progressFraction = 0f
        )
    )
    override val missionState: StateFlow<DeliveryMission> = _missionState.asStateFlow()

    private val _telemetryState = MutableStateFlow(
        VehicleTelemetry(
            currentLocation = defaultStartStation.coordinate,
            headingDegrees = 0,
            gpsSatellites = 0,
            speedKmh = 0f,
            leftMotorRpm = 0,
            rightMotorRpm = 0,
            pwmDutyCyclePercent = 0,
            batteryPercentage = 0,
            batteryVoltage = 0f,
            batteryCurrentAmps = 0f,
            batteryTempC = 0f,
            rpiCpuTempC = 0f,
            rpiCpuLoadPercent = 0,
            frontObstacleDistanceCm = 0,
            imuPitchDeg = 0f,
            imuRollDeg = 0f,
            cargoLidLocked = true,
            pidState = PidState.IDLE,
            crossTrackErrorCm = 0f,
            steeringAngleDeg = 0f,
            distanceRemainingMeters = 0,
            errorCodes = listOf("INFO-000: ARAC BAGLANTISI BEKLENIYOR"),
            isEmergencyStopped = false
        )
    )
    override val telemetryState: StateFlow<VehicleTelemetry> = _telemetryState.asStateFlow()

    @Volatile
    private var mqttClient: MqttAsyncClient? = null
    private var connectJob: Job? = null
    private val pendingAcks = ConcurrentHashMap<String, CompletableDeferred<Pair<Boolean, String>>>()

    fun start() {
        reconnectWithConfig(_connectionConfig.value)
    }

    fun stop() {
        connectJob?.cancel()
        connectJob = null
        closeClientQuietly()
        _connectionStatus.update {
            it.copy(
                state = ConnectionState.DISCONNECTED,
                vehicleOnline = false
            )
        }
    }

    override fun updateConnectionConfig(config: MqttConnectionConfig) {
        _connectionConfig.value = config
        if (config.useLiveMqtt) {
            reconnectWithConfig(config)
        } else {
            stop()
        }
    }

    private fun reconnectWithConfig(config: MqttConnectionConfig) {
        connectJob?.cancel()
        closeClientQuietly()

        val brokerLabel = "${config.brokerHost.trim()}:${config.brokerPort}"
        _connectionStatus.value = ConnectionStatus(
            state = ConnectionState.CONNECTING,
            brokerLabel = brokerLabel,
            vehicleOnline = false,
            lastError = null
        )

        connectJob = scope.launch {
            var retryDelayMs = 2_000L
            while (isActive) {
                try {
                    val clientId = "cargo-app-${UUID.randomUUID().toString().take(8)}"
                    val client = MqttAsyncClient(config.brokerUri, clientId, MemoryPersistence())
                    mqttClient = client

                    client.setCallback(object : MqttCallbackExtended {
                        override fun connectComplete(reconnect: Boolean, serverURI: String?) {
                            _connectionStatus.update { current ->
                                current.copy(
                                    state = if (current.vehicleOnline) {
                                        ConnectionState.CONNECTED_VEHICLE_ONLINE
                                    } else {
                                        ConnectionState.CONNECTED_VEHICLE_OFFLINE
                                    },
                                    brokerLabel = brokerLabel,
                                    lastError = null
                                )
                            }
                            subscribeTopics(client, config.topicPrefix)
                        }

                        override fun connectionLost(cause: Throwable?) {
                            _connectionStatus.update {
                                it.copy(
                                    state = ConnectionState.CONNECTING,
                                    vehicleOnline = false,
                                    lastError = cause?.localizedMessage ?: "Bağlantı koptu, yeniden bağlanılıyor..."
                                )
                            }
                        }

                        override fun messageArrived(topic: String, message: MqttMessage) {
                            handleIncomingMessage(config.topicPrefix, topic, message)
                        }

                        override fun deliveryComplete(token: IMqttDeliveryToken?) = Unit
                    })

                    val options = MqttConnectOptions().apply {
                        isCleanSession = true
                        isAutomaticReconnect = true
                        connectionTimeout = 10
                        keepAliveInterval = 20
                        if (config.username.isNotBlank()) {
                            userName = config.username.trim()
                            password = config.password.toCharArray()
                        }
                    }

                    client.connect(options).waitForCompletion(12_000L)
                    if (client.isConnected) {
                        subscribeTopics(client, config.topicPrefix)
                        // Bağlantı kurulduktan sonra Paho automaticReconnect devralır
                        return@launch
                    }
                } catch (e: Exception) {
                    closeClientQuietly()
                    _connectionStatus.value = ConnectionStatus(
                        state = ConnectionState.ERROR,
                        brokerLabel = brokerLabel,
                        vehicleOnline = false,
                        lastError = e.localizedMessage ?: "MQTT broker bağlantısı başarısız."
                    )
                }

                delay(retryDelayMs)
                retryDelayMs = (retryDelayMs * 2).coerceAtMost(15_000L)
            }
        }
    }

    private fun subscribeTopics(client: MqttAsyncClient, prefix: String) {
        runCatching {
            val topics = arrayOf(
                "$prefix/status",
                "$prefix/telemetry",
                "$prefix/mission",
                "$prefix/cmd/ack"
            )
            val qos = intArrayOf(1, 0, 1, 1)
            client.subscribe(topics, qos)
        }
    }

    private fun handleIncomingMessage(prefix: String, topic: String, message: MqttMessage) {
        val raw = runCatching { String(message.payload, Charsets.UTF_8) }.getOrNull() ?: return
        val json = runCatching { JSONObject(raw) }.getOrNull() ?: return

        when (topic) {
            "$prefix/status" -> {
                val online = json.optBoolean("online", false)
                _connectionStatus.update {
                    it.copy(
                        vehicleOnline = online,
                        state = if (online) {
                            ConnectionState.CONNECTED_VEHICLE_ONLINE
                        } else {
                            ConnectionState.CONNECTED_VEHICLE_OFFLINE
                        }
                    )
                }
            }

            "$prefix/telemetry" -> {
                parseTelemetry(json)
                if (!_connectionStatus.value.vehicleOnline) {
                    _connectionStatus.update {
                        it.copy(
                            vehicleOnline = true,
                            state = ConnectionState.CONNECTED_VEHICLE_ONLINE
                        )
                    }
                }
            }

            "$prefix/mission" -> {
                parseMission(json)
            }

            "$prefix/cmd/ack" -> {
                val cmdId = json.optString("cmd_id", "")
                if (cmdId.isNotEmpty()) {
                    val ok = json.optBoolean("ok", false)
                    val msg = json.optString("message", "")
                    pendingAcks.remove(cmdId)?.complete(ok to msg)
                }
            }
        }
    }

    private fun parseTelemetry(json: JSONObject) {
        val lat = json.optDouble("lat", _telemetryState.value.currentLocation.latitude)
        val lon = json.optDouble("lon", _telemetryState.value.currentLocation.longitude)
        val pidStateStr = json.optString("pid_state", "IDLE")
        val pidState = runCatching { PidState.valueOf(pidStateStr) }.getOrDefault(PidState.IDLE)

        val errArray = json.optJSONArray("error_codes")
        val errors = ArrayList<String>()
        if (errArray != null) {
            for (i in 0 until errArray.length()) {
                val item = errArray.optString(i, "")
                if (item.isNotEmpty()) errors.add(item)
            }
        }

        _telemetryState.value = VehicleTelemetry(
            currentLocation = GeoPoint(latitude = lat, longitude = lon, label = "Araç Konumu"),
            headingDegrees = json.optInt("heading_degrees", 0),
            gpsSatellites = json.optInt("gps_satellites", 0),
            speedKmh = json.optDouble("speed_kmh", 0.0).toFloat(),
            leftMotorRpm = json.optInt("left_motor_rpm", 0),
            rightMotorRpm = json.optInt("right_motor_rpm", 0),
            pwmDutyCyclePercent = json.optInt("pwm_duty_cycle_percent", 0),
            batteryPercentage = json.optInt("battery_percentage", 0),
            batteryVoltage = json.optDouble("battery_voltage", 0.0).toFloat(),
            batteryCurrentAmps = json.optDouble("battery_current_amps", 0.0).toFloat(),
            batteryTempC = json.optDouble("battery_temp_c", 0.0).toFloat(),
            rpiCpuTempC = json.optDouble("rpi_cpu_temp_c", 0.0).toFloat(),
            rpiCpuLoadPercent = json.optInt("rpi_cpu_load_percent", 0),
            frontObstacleDistanceCm = json.optInt("front_obstacle_distance_cm", 250),
            imuPitchDeg = json.optDouble("imu_pitch_deg", 0.0).toFloat(),
            imuRollDeg = json.optDouble("imu_roll_deg", 0.0).toFloat(),
            cargoLidLocked = json.optBoolean("cargo_lid_locked", true),
            pidState = pidState,
            pidKp = json.optDouble("pid_kp", 0.45).toFloat(),
            pidKi = json.optDouble("pid_ki", 0.01).toFloat(),
            pidKd = json.optDouble("pid_kd", 0.15).toFloat(),
            crossTrackErrorCm = json.optDouble("cross_track_error_cm", 0.0).toFloat(),
            steeringAngleDeg = json.optDouble("steering_angle_deg", 0.0).toFloat(),
            distanceRemainingMeters = json.optInt("distance_remaining_meters", 0),
            errorCodes = errors,
            isEmergencyStopped = json.optBoolean("is_emergency_stopped", false),
            timestampMillis = json.optLong("timestamp_millis", System.currentTimeMillis())
        )
    }

    private fun parseMission(json: JSONObject) {
        val current = _missionState.value
        val startId = json.optString("start_station_id", current.startStation.id)
        val endId = json.optString("end_station_id", current.endStation.id)

        val startStation = campusStations.find { it.id == startId } ?: current.startStation
        val endStation = campusStations.find { it.id == endId } ?: current.endStation

        val routeChanged = startStation.id != current.startStation.id || endStation.id != current.endStation.id
        val waypoints = if (routeChanged) {
            resolveAndInterpolateRoute(startStation, endStation)
        } else {
            current.routeWaypoints
        }

        val statusStr = json.optString("status", current.status.name)
        val status = runCatching { DeliveryStatus.valueOf(statusStr) }.getOrDefault(current.status)

        val piTotal = json.optInt("total_waypoints", waypoints.size).coerceAtLeast(1)
        val piIdx = json.optInt("current_waypoint_index", 0).coerceAtLeast(0)
        val mappedIdx = if (waypoints.size > 1) {
            ((piIdx.toFloat() / piTotal.toFloat()) * (waypoints.size - 1)).roundToInt()
                .coerceIn(0, waypoints.lastIndex)
        } else {
            0
        }

        _missionState.value = DeliveryMission(
            missionId = json.optString("mission_id", current.missionId),
            startStation = startStation,
            endStation = endStation,
            startPoint = startStation.coordinate.copy(label = startStation.name),
            endPoint = endStation.coordinate.copy(label = endStation.name),
            routeWaypoints = waypoints,
            currentWaypointIndex = mappedIdx,
            status = status,
            etaSeconds = json.optInt("eta_seconds", 0),
            progressFraction = json.optDouble("progress_fraction", 0.0).toFloat().coerceIn(0f, 1f)
        )
    }

    override suspend fun assignMission(
        startStation: CampusStation,
        endStation: CampusStation
    ): Result<Unit> {
        if (startStation.id == endStation.id) {
            return Result.failure(IllegalArgumentException("Başlangıç (A) ve Hedef (B) durağı aynı olamaz."))
        }
        val payload = JSONObject().apply {
            put("start_station_id", startStation.id)
            put("end_station_id", endStation.id)
        }
        return sendCommandAndAwaitAck("assign_mission", payload)
    }

    override suspend fun confirmDelivery(): Result<Unit> {
        return sendCommandAndAwaitAck("confirm_delivery", JSONObject())
    }

    override suspend fun triggerEmergencyStop(): Result<Unit> {
        val payload = JSONObject().apply { put("active", true) }
        return sendCommandAndAwaitAck("estop", payload)
    }

    override suspend fun resetEmergencyStop(): Result<Unit> {
        val payload = JSONObject().apply { put("active", false) }
        return sendCommandAndAwaitAck("estop", payload)
    }

    private suspend fun sendCommandAndAwaitAck(
        commandName: String,
        payload: JSONObject
    ): Result<Unit> = withContext(Dispatchers.IO) {
        val client = mqttClient
        if (client == null || !client.isConnected) {
            return@withContext Result.failure(
                IllegalStateException("MQTT broker'a bağlı değil. Bağlantı ayarlarını kontrol edin.")
            )
        }

        val cmdId = UUID.randomUUID().toString().take(12)
        payload.put("cmd_id", cmdId)
        val deferred = CompletableDeferred<Pair<Boolean, String>>()
        pendingAcks[cmdId] = deferred

        val topic = "${_connectionConfig.value.topicPrefix}/cmd/$commandName"
        try {
            val msg = MqttMessage(payload.toString().toByteArray(Charsets.UTF_8)).apply {
                qos = 1
                isRetained = false
            }
            client.publish(topic, msg).waitForCompletion(4_000L)
        } catch (e: Exception) {
            pendingAcks.remove(cmdId)
            return@withContext Result.failure(
                IllegalStateException("Komut gönderilemedi: ${e.localizedMessage ?: "Ağ hatası"}")
            )
        }

        val ack = withTimeoutOrNull(5_000L) { deferred.await() }
        pendingAcks.remove(cmdId)
        if (ack == null) {
            return@withContext Result.failure(
                IllegalStateException("Araçtan yanıt alınamadı (Zaman aşımı). Raspberry Pi çevrimiçi mi?")
            )
        }

        val (ok, message) = ack
        if (ok) {
            Result.success(Unit)
        } else {
            Result.failure(IllegalStateException(message.ifBlank { "Araç komutu reddetti." }))
        }
    }

    private fun closeClientQuietly() {
        val client = mqttClient
        mqttClient = null
        if (client != null) {
            runCatching {
                if (client.isConnected) {
                    client.disconnectForcibly(500L, 500L)
                }
            }
            runCatching { client.close() }
        }
    }

    private fun resolveAndInterpolateRoute(
        startStation: CampusStation,
        endStation: CampusStation
    ): List<GeoPoint> {
        val routeKey = "${startStation.id}->${endStation.id}"
        val reverseKey = "${endStation.id}->${startStation.id}"
        val rawRoute: List<GeoPoint> = when {
            mapData.routes.containsKey(routeKey) -> mapData.routes.getValue(routeKey)
            mapData.routes.containsKey(reverseKey) -> mapData.routes.getValue(reverseKey).reversed()
            else -> listOf(startStation.coordinate, endStation.coordinate)
        }
        return interpolatePolyline(rawRoute, maxStepMeters = 12.0)
    }

    private fun interpolatePolyline(waypoints: List<GeoPoint>, maxStepMeters: Double): List<GeoPoint> {
        if (waypoints.size < 2) return waypoints
        val result = ArrayList<GeoPoint>()
        result.add(waypoints.first())
        for (i in 0 until waypoints.lastIndex) {
            val p1 = waypoints[i]
            val p2 = waypoints[i + 1]
            val dist = haversineMeters(p1, p2)
            val steps = (dist / maxStepMeters).roundToInt().coerceAtLeast(1)
            for (step in 1..steps) {
                val t = step.toDouble() / steps.toDouble()
                result.add(
                    GeoPoint(
                        latitude = p1.latitude + (p2.latitude - p1.latitude) * t,
                        longitude = p1.longitude + (p2.longitude - p1.longitude) * t
                    )
                )
            }
        }
        return result
    }

    private fun haversineMeters(a: GeoPoint, b: GeoPoint): Double {
        val r = 6371000.0
        val dLat = Math.toRadians(b.latitude - a.latitude)
        val dLon = Math.toRadians(b.longitude - a.longitude)
        val lat1 = Math.toRadians(a.latitude)
        val lat2 = Math.toRadians(b.latitude)
        val h = sin(dLat / 2) * sin(dLat / 2) +
            cos(lat1) * cos(lat2) * sin(dLon / 2) * sin(dLon / 2)
        return 2 * r * atan2(sqrt(h), sqrt(1 - h))
    }
}
