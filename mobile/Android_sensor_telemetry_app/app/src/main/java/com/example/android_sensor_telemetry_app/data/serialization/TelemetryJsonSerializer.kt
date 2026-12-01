package com.example.android_sensor_telemetry_app.data.serialization

import com.example.android_sensor_telemetry_app.data.model.TelemetryPacket
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.pow
import kotlin.math.roundToLong

object TelemetryJsonSerializer {

    fun toJsonString(packet: TelemetryPacket): String = toJsonObject(packet).toString()

    fun toJsonObject(packet: TelemetryPacket): JSONObject {
        val gps = packet.gps
        val imu = packet.imu
        val device = packet.device

        val gpsObj = JSONObject().apply {
            put("lat", sanitizeDouble(gps.lat))
            put("lon", sanitizeDouble(gps.lon))
            put("alt", roundDouble(gps.alt, 2))
            put("speed_mps", roundFloat(gps.speedMps, 2))
            put("bearing", roundFloat(gps.bearing, 2))
            put("accuracy_m", roundFloat(gps.accuracyM, 2))
            put("has_fix", gps.hasFix)
        }

        val accelArr = JSONArray().apply {
            put(roundFloat(imu.accel.x, 4))
            put(roundFloat(imu.accel.y, 4))
            put(roundFloat(imu.accel.z, 4))
        }

        val gyroArr = JSONArray().apply {
            put(roundFloat(imu.gyro.x, 4))
            put(roundFloat(imu.gyro.y, 4))
            put(roundFloat(imu.gyro.z, 4))
        }

        val imuObj = JSONObject().apply {
            put("azimuth", roundFloat(imu.azimuth, 2))
            put("pitch", roundFloat(imu.pitch, 2))
            put("roll", roundFloat(imu.roll, 2))
            put("accel", accelArr)
            put("gyro", gyroArr)
        }

        val deviceObj = JSONObject().apply {
            put("battery_pct", device.batteryPct.coerceIn(0, 100))
            put("temp_c", roundFloat(device.tempC, 1))
            put("charging", device.charging)
        }

        return JSONObject().apply {
            put("ts", packet.ts)
            put("gps", gpsObj)
            put("imu", imuObj)
            put("device", deviceObj)
        }
    }

    private fun sanitizeDouble(value: Double): Double =
        if (value.isFinite()) value else 0.0

    private fun roundDouble(value: Double, decimals: Int): Double {
        if (!value.isFinite()) return 0.0
        val factor = 10.0.pow(decimals)
        val rounded = (value * factor).roundToLong() / factor
        return if (rounded == -0.0) 0.0 else rounded
    }

    private fun roundFloat(value: Float, decimals: Int): Double =
        roundDouble(value.toDouble(), decimals)
}
