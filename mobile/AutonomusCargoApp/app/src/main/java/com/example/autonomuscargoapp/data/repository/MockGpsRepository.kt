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
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Selçuk Üniversitesi kampüsündeki 8 gerçek durağı (stops) ve duraklar arası önceden hesaplanmış
 * bisiklet yolu rotalarını (routes["$startId->$endId"]) kullanan Mock GPS Repository.
 */
class MockGpsRepository(
    val mapData: SelcukCampusMapData,
    externalScope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
) : CargoVehicleRepository {

    // JSON'daki 8 gerçek durak
    override val campusStations: List<CampusStation> = mapData.stops

    // Başlangıç varsayılan görevi: KTÜN -> Gökkuşağı (veya ilk duraktan ikinci durağa)
    private val defaultStartStation: CampusStation =
        campusStations.find { it.id == "ktun" } ?: campusStations.first()

    private val defaultEndStation: CampusStation =
        campusStations.find { it.id == "ataturk_yurtlari" }
            ?: campusStations.getOrElse(1) { campusStations.last() }

    private val initialInterpolatedRoute: List<GeoPoint> = resolveAndInterpolateRoute(
        startStation = defaultStartStation,
        endStation = defaultEndStation
    )

    private val _missionState = MutableStateFlow(
        DeliveryMission(
            missionId = "SLCK-101",
            startStation = defaultStartStation,
            endStation = defaultEndStation,
            startPoint = defaultStartStation.coordinate,
            endPoint = defaultEndStation.coordinate,
            routeWaypoints = initialInterpolatedRoute,
            currentWaypointIndex = 0,
            status = DeliveryStatus.IN_TRANSIT,
            etaSeconds = initialInterpolatedRoute.size * 2,
            progressFraction = 0f
        )
    )
    override val missionState: StateFlow<DeliveryMission> = _missionState.asStateFlow()

    private val _telemetryState = MutableStateFlow(
        VehicleTelemetry(
            currentLocation = initialInterpolatedRoute.first(),
            headingDegrees = calculateBearingDegrees(
                initialInterpolatedRoute.first(),
                initialInterpolatedRoute.getOrElse(1) { initialInterpolatedRoute.first() }
            ),
            gpsSatellites = 12,
            speedKmh = 14.4f,
            leftMotorRpm = 315,
            rightMotorRpm = 316,
            pwmDutyCyclePercent = 68,
            batteryPercentage = 95,
            batteryVoltage = 12.4f,
            batteryCurrentAmps = 4.5f,
            batteryTempC = 31.8f,
            rpiCpuTempC = 54.5f,
            rpiCpuLoadPercent = 35,
            frontObstacleDistanceCm = 290,
            imuPitchDeg = 1.1f,
            imuRollDeg = -0.2f,
            cargoLidLocked = true,
            pidState = PidState.STABLE,
            crossTrackErrorCm = 0.7f,
            steeringAngleDeg = 0.5f,
            distanceRemainingMeters = calculateRemainingDistanceMeters(initialInterpolatedRoute, 0),
            errorCodes = emptyList(),
            isEmergencyStopped = false
        )
    )
    override val telemetryState: StateFlow<VehicleTelemetry> = _telemetryState.asStateFlow()

    override val connectionStatus: StateFlow<ConnectionStatus> = MutableStateFlow(
        ConnectionStatus(
            state = ConnectionState.SIMULATION,
            brokerLabel = "Yerel Simülasyon",
            vehicleOnline = true
        )
    ).asStateFlow()

    override val connectionConfig: StateFlow<MqttConnectionConfig> = MutableStateFlow(
        MqttConnectionConfig(useLiveMqtt = false)
    ).asStateFlow()

    override fun updateConnectionConfig(config: MqttConnectionConfig) {
        // Mock repository yalnızca simülasyon modunda çalışır.
    }

    init {
        externalScope.launch {
            var tickCount = 0
            while (isActive) {
                delay(2000L)
                tickCount++
                stepSimulation(tickCount)
            }
        }
    }

    private fun stepSimulation(tick: Int) {
        val currentMission = _missionState.value
        val currentTelemetry = _telemetryState.value

        if (currentTelemetry.isEmergencyStopped || currentMission.status == DeliveryStatus.EMERGENCY_STOPPED) {
            _telemetryState.update {
                it.copy(
                    speedKmh = 0f,
                    leftMotorRpm = 0,
                    rightMotorRpm = 0,
                    pwmDutyCyclePercent = 0,
                    batteryCurrentAmps = 0.4f,
                    pidState = PidState.HALTED,
                    errorCodes = listOf("ERR-999: EMERGENCY_OVERRIDE_ACTIVE", "DRV-001: PWM_OUTPUT_DISABLED"),
                    timestampMillis = System.currentTimeMillis()
                )
            }
            return
        }

        when (currentMission.status) {
            DeliveryStatus.PREPARING -> {
                _missionState.update {
                    it.copy(
                        status = DeliveryStatus.IN_TRANSIT,
                        etaSeconds = (it.routeWaypoints.size - it.currentWaypointIndex) * 2
                    )
                }
                _telemetryState.update {
                    it.copy(
                        speedKmh = 14.0f,
                        leftMotorRpm = 308,
                        rightMotorRpm = 308,
                        pwmDutyCyclePercent = 65,
                        cargoLidLocked = true,
                        pidState = PidState.STABLE,
                        errorCodes = emptyList(),
                        timestampMillis = System.currentTimeMillis()
                    )
                }
            }

            DeliveryStatus.IN_TRANSIT -> {
                val waypoints = currentMission.routeWaypoints
                val nextIndex = (currentMission.currentWaypointIndex + 1).coerceAtMost(waypoints.lastIndex)
                val prevLocation = waypoints[currentMission.currentWaypointIndex]
                val nextLocation = waypoints[nextIndex]
                val remainingSteps = waypoints.lastIndex - nextIndex
                val totalSteps = (waypoints.size - 1).coerceAtLeast(1)
                val progress = nextIndex.toFloat() / totalSteps.toFloat()

                val reachedDestination = nextIndex >= waypoints.lastIndex
                val newStatus = if (reachedDestination) DeliveryStatus.ARRIVED else DeliveryStatus.IN_TRANSIT

                val heading = calculateBearingDegrees(prevLocation, nextLocation)
                val remainingMeters = calculateRemainingDistanceMeters(waypoints, nextIndex)

                val newBatteryPct = (currentTelemetry.batteryPercentage - if (tick % 8 == 0) 1 else 0).coerceAtLeast(15)
                val newVoltage = ((10.5f + (newBatteryPct / 100f) * 2.1f) * 10f).roundToInt() / 10f
                val simulatedSpeed = if (reachedDestination) 0f else listOf(14.1f, 14.8f, 15.2f, 13.9f, 14.6f)[tick % 5]
                val simulatedPid = when {
                    reachedDestination -> PidState.IDLE
                    tick % 5 == 0 -> PidState.CORRECTING
                    else -> PidState.STABLE
                }
                val baseRpm = (simulatedSpeed * 22).roundToInt()
                val cte = if (reachedDestination) 0f else listOf(0.5f, -1.2f, 0.8f, 2.9f, -0.4f)[tick % 5]
                val steer = if (reachedDestination) 0f else listOf(0.6f, -1.8f, 1.0f, 3.6f, -0.5f)[tick % 5]
                val obstacleCm = listOf(295, 270, 310, 210, 280)[tick % 5]
                val currentAmps = if (reachedDestination) 0.5f else listOf(4.2f, 4.7f, 5.0f, 4.0f, 4.4f)[tick % 5]
                val cpuTemp = listOf(54.2f, 54.9f, 55.4f, 54.6f, 55.7f)[tick % 5]
                val cpuLoad = listOf(33, 37, 40, 35, 38)[tick % 5]

                val simulatedErrors = buildList {
                    if (newBatteryPct <= 20) add("WARN-102: LOW_LIPO_VOLTAGE (${newVoltage}V)")
                    if (simulatedPid == PidState.CORRECTING) add("INFO-204: LANE_OFFSET_CORRECTION (${cte}cm)")
                }

                _missionState.update {
                    it.copy(
                        currentWaypointIndex = nextIndex,
                        status = newStatus,
                        etaSeconds = remainingSteps * 2,
                        progressFraction = progress
                    )
                }

                _telemetryState.update {
                    it.copy(
                        currentLocation = nextLocation,
                        headingDegrees = heading,
                        gpsSatellites = 12 + (tick % 2),
                        speedKmh = simulatedSpeed,
                        leftMotorRpm = if (reachedDestination) 0 else baseRpm,
                        rightMotorRpm = if (reachedDestination) 0 else baseRpm + (if (simulatedPid == PidState.CORRECTING) 10 else 2),
                        pwmDutyCyclePercent = if (reachedDestination) 0 else (simulatedSpeed * 4.5f).roundToInt(),
                        batteryPercentage = newBatteryPct,
                        batteryVoltage = newVoltage,
                        batteryCurrentAmps = currentAmps,
                        batteryTempC = 31.8f + (tick % 4) * 0.2f,
                        rpiCpuTempC = cpuTemp,
                        rpiCpuLoadPercent = cpuLoad,
                        frontObstacleDistanceCm = obstacleCm,
                        imuPitchDeg = listOf(1.0f, 1.3f, 0.8f, 1.2f)[tick % 4],
                        imuRollDeg = listOf(-0.3f, 0.2f, -0.5f, 0.1f)[tick % 4],
                        cargoLidLocked = !reachedDestination,
                        pidState = simulatedPid,
                        crossTrackErrorCm = cte,
                        steeringAngleDeg = steer,
                        distanceRemainingMeters = remainingMeters,
                        errorCodes = simulatedErrors,
                        timestampMillis = System.currentTimeMillis()
                    )
                }
            }

            DeliveryStatus.ARRIVED, DeliveryStatus.DELIVERED -> {
                _telemetryState.update {
                    it.copy(
                        speedKmh = 0f,
                        leftMotorRpm = 0,
                        rightMotorRpm = 0,
                        pwmDutyCyclePercent = 0,
                        batteryCurrentAmps = 0.5f,
                        cargoLidLocked = currentMission.status == DeliveryStatus.DELIVERED,
                        pidState = PidState.IDLE,
                        distanceRemainingMeters = 0,
                        timestampMillis = System.currentTimeMillis()
                    )
                }
            }

            DeliveryStatus.EMERGENCY_STOPPED -> Unit
        }
    }

    override suspend fun assignMission(
        startStation: CampusStation,
        endStation: CampusStation
    ): Result<Unit> {
        if (startStation.id == endStation.id) {
            return Result.failure(IllegalArgumentException("Başlangıç (A) ve Hedef (B) durağı aynı olamaz."))
        }
        delay(200L)

        val newInterpolatedRoute = resolveAndInterpolateRoute(
            startStation = startStation,
            endStation = endStation
        )

        val startPt = startStation.coordinate.copy(label = startStation.name)
        val endPt = endStation.coordinate.copy(label = endStation.name)

        val missionNumber = (100..999).random()
        _missionState.value = DeliveryMission(
            missionId = "SLCK-$missionNumber",
            startStation = startStation,
            endStation = endStation,
            startPoint = startPt,
            endPoint = endPt,
            routeWaypoints = newInterpolatedRoute,
            currentWaypointIndex = 0,
            status = DeliveryStatus.PREPARING,
            etaSeconds = newInterpolatedRoute.size * 2,
            progressFraction = 0f
        )

        val initialLocation = newInterpolatedRoute.first()
        _telemetryState.update {
            it.copy(
                currentLocation = initialLocation,
                headingDegrees = calculateBearingDegrees(
                    initialLocation,
                    newInterpolatedRoute.getOrElse(1) { endPt }
                ),
                speedKmh = 0f,
                leftMotorRpm = 0,
                rightMotorRpm = 0,
                pwmDutyCyclePercent = 0,
                cargoLidLocked = true,
                pidState = PidState.IDLE,
                distanceRemainingMeters = calculateRemainingDistanceMeters(newInterpolatedRoute, 0),
                isEmergencyStopped = false,
                errorCodes = emptyList(),
                timestampMillis = System.currentTimeMillis()
            )
        }
        return Result.success(Unit)
    }

    override suspend fun confirmDelivery(): Result<Unit> {
        val current = _missionState.value
        if (current.status != DeliveryStatus.ARRIVED) {
            return Result.failure(IllegalStateException("Araç henüz teslimat noktasına ulaşmadı."))
        }
        delay(150L)
        _missionState.update {
            it.copy(
                status = DeliveryStatus.DELIVERED,
                etaSeconds = 0,
                progressFraction = 1f
            )
        }
        _telemetryState.update {
            it.copy(
                speedKmh = 0f,
                cargoLidLocked = true,
                pidState = PidState.IDLE,
                errorCodes = emptyList()
            )
        }
        return Result.success(Unit)
    }

    override suspend fun triggerEmergencyStop(): Result<Unit> {
        _missionState.update {
            it.copy(status = DeliveryStatus.EMERGENCY_STOPPED)
        }
        _telemetryState.update {
            it.copy(
                speedKmh = 0f,
                leftMotorRpm = 0,
                rightMotorRpm = 0,
                pwmDutyCyclePercent = 0,
                batteryCurrentAmps = 0.3f,
                pidState = PidState.HALTED,
                isEmergencyStopped = true,
                errorCodes = listOf(
                    "ERR-999: EMERGENCY_OVERRIDE_ACTIVE",
                    "DRV-001: PWM_OUTPUT_DISABLED"
                ),
                timestampMillis = System.currentTimeMillis()
            )
        }
        return Result.success(Unit)
    }

    override suspend fun resetEmergencyStop(): Result<Unit> {
        _telemetryState.update {
            it.copy(
                isEmergencyStopped = false,
                pidState = PidState.STABLE,
                errorCodes = emptyList()
            )
        }
        _missionState.update {
            val resumedStatus = if (it.currentWaypointIndex >= it.routeWaypoints.lastIndex) {
                DeliveryStatus.ARRIVED
            } else {
                DeliveryStatus.IN_TRANSIT
            }
            it.copy(status = resumedStatus)
        }
        return Result.success(Unit)
    }

    /**
     * JSON'daki routes["${startStation.id}->${endStation.id}"] rotasını bulur ve
     * bisiklet yolu segmentleri arasında pürüzsüz lineer interpolasyon uygular.
     */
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

        val interpolated = interpolatePolylineSmoothly(
            waypoints = rawRoute,
            maxStepMeters = 22.0
        )

        return interpolated.mapIndexed { idx, pt ->
            val label = when (idx) {
                0 -> startStation.name
                interpolated.lastIndex -> endStation.name
                else -> "${startStation.name} → ${endStation.name}"
            }
            pt.copy(label = label)
        }
    }

    private fun interpolatePolylineSmoothly(
        waypoints: List<GeoPoint>,
        maxStepMeters: Double
    ): List<GeoPoint> {
        if (waypoints.size < 2) return waypoints
        val result = ArrayList<GeoPoint>()
        result.add(waypoints.first())

        for (i in 0 until waypoints.lastIndex) {
            val p1 = waypoints[i]
            val p2 = waypoints[i + 1]
            val distMeters = haversineMeters(p1, p2)
            val subSteps = (distMeters / maxStepMeters).roundToInt().coerceAtLeast(1)

            for (step in 1..subSteps) {
                val t = step.toDouble() / subSteps.toDouble()
                val lat = p1.latitude + (p2.latitude - p1.latitude) * t
                val lon = p1.longitude + (p2.longitude - p1.longitude) * t
                result.add(GeoPoint(latitude = lat, longitude = lon))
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

    private fun calculateRemainingDistanceMeters(waypoints: List<GeoPoint>, fromIndex: Int): Int {
        if (fromIndex >= waypoints.lastIndex) return 0
        var sum = 0.0
        for (i in fromIndex until waypoints.lastIndex) {
            sum += haversineMeters(waypoints[i], waypoints[i + 1])
        }
        return sum.roundToInt()
    }

    private fun calculateBearingDegrees(from: GeoPoint, to: GeoPoint): Int {
        val lat1 = Math.toRadians(from.latitude)
        val lat2 = Math.toRadians(to.latitude)
        val dLon = Math.toRadians(to.longitude - from.longitude)
        val y = sin(dLon) * cos(lat2)
        val x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(dLon)
        val brng = Math.toDegrees(atan2(y, x))
        return ((brng + 360.0) % 360.0).roundToInt()
    }
}
