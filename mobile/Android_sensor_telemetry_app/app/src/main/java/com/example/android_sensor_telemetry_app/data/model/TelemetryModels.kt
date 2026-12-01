package com.example.android_sensor_telemetry_app.data.model

import kotlin.math.roundToInt

data class Vec3(
    val x: Float = 0f,
    val y: Float = 0f,
    val z: Float = 0f
)

enum class LocationProviderType(val label: String) {
    NONE("IDLE"),
    FUSED("FUSED GPS"),
    NATIVE_GPS("NATIVE GPS")
}

data class GpsData(
    val lat: Double = 0.0,
    val lon: Double = 0.0,
    val alt: Double = 0.0,
    val speedMps: Float = 0f,
    val bearing: Float = 0f,
    val accuracyM: Float = 0f,
    val hasFix: Boolean = false,
    val timestampMs: Long = 0L,
    val providerType: LocationProviderType = LocationProviderType.NONE
) {
    val speedKmh: Float
        get() = speedMps * 3.6f
}

enum class ImuFusionMode(val label: String) {
    UNAVAILABLE("NO SENSORS"),
    ROTATION_VECTOR("ROTATION VECTOR"),
    ACCEL_MAG_FALLBACK("ACCEL + MAG")
}

data class ImuData(
    val azimuth: Float = 0f,
    val pitch: Float = 0f,
    val roll: Float = 0f,
    val accel: Vec3 = Vec3(),
    val gyro: Vec3 = Vec3(),
    val hasGyroscope: Boolean = false,
    val fusionMode: ImuFusionMode = ImuFusionMode.UNAVAILABLE
) {
    val cardinalDirection: String
        get() {
            val normalized = ((azimuth % 360f) + 360f) % 360f
            val index = ((normalized / 45f).roundToInt()) % 8
            return CARDINALS[index]
        }

    companion object {
        private val CARDINALS = arrayOf("N", "NE", "E", "SE", "S", "SW", "W", "NW")
    }
}

data class DeviceHealthData(
    val batteryPct: Int = 0,
    val tempC: Float = 0f,
    val charging: Boolean = false
) {
    val isOverheating: Boolean
        get() = tempC > OVERHEAT_THRESHOLD_C

    companion object {
        const val OVERHEAT_THRESHOLD_C = 42.0f
    }
}

data class TelemetryPacket(
    val ts: Long,
    val gps: GpsData,
    val imu: ImuData,
    val device: DeviceHealthData
)

data class TelemetryConfig(
    val targetIp: String = DEFAULT_IP,
    val targetPort: Int = DEFAULT_PORT,
    val frequencyHz: Int = DEFAULT_FREQUENCY_HZ
) {
    val intervalMs: Long
        get() = (1000L / frequencyHz.coerceIn(1, 20)).coerceAtLeast(50L)

    companion object {
        const val DEFAULT_IP = "192.168.42.100"
        const val DEFAULT_PORT = 5005
        const val DEFAULT_FREQUENCY_HZ = 10
        val SUPPORTED_FREQUENCIES = listOf(1, 5, 10, 20)

        fun validate(ipInput: String, portInput: String, frequencyHz: Int): Result<TelemetryConfig> {
            val ip = ipInput.trim()
            if (ip.isEmpty()) {
                return Result.failure(IllegalArgumentException("Target IP address cannot be empty."))
            }
            if (ip.any { it.isWhitespace() }) {
                return Result.failure(IllegalArgumentException("Target IP cannot contain spaces."))
            }
            val port = portInput.trim().toIntOrNull()
                ?: return Result.failure(IllegalArgumentException("UDP Port must be a number (1–65535)."))
            if (port !in 1..65535) {
                return Result.failure(IllegalArgumentException("UDP Port must be between 1 and 65535."))
            }
            val sanitizedFreq = if (frequencyHz in SUPPORTED_FREQUENCIES) frequencyHz else DEFAULT_FREQUENCY_HZ
            return Result.success(TelemetryConfig(targetIp = ip, targetPort = port, frequencyHz = sanitizedFreq))
        }
    }
}

data class StreamingStatus(
    val isStreaming: Boolean = false,
    val packetsSent: Long = 0L,
    val lastError: String? = null,
    val activeEndpoint: String? = null,
    val activeFrequencyHz: Int = TelemetryConfig.DEFAULT_FREQUENCY_HZ
)
