package com.example.android_sensor_telemetry_app

import com.example.android_sensor_telemetry_app.data.model.DeviceHealthData
import com.example.android_sensor_telemetry_app.data.model.GpsData
import com.example.android_sensor_telemetry_app.data.model.ImuData
import com.example.android_sensor_telemetry_app.data.model.TelemetryConfig
import com.example.android_sensor_telemetry_app.data.model.TelemetryPacket
import com.example.android_sensor_telemetry_app.data.model.Vec3
import com.example.android_sensor_telemetry_app.data.network.UdpTelemetrySender
import com.example.android_sensor_telemetry_app.data.serialization.TelemetryJsonSerializer
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

class TelemetryProtocolTest {

    @Test
    fun serializerProducesExactRequiredSchema() {
        val packet = TelemetryPacket(
            ts = 1732600000123L,
            gps = GpsData(
                lat = 37.8715,
                lon = 32.4846,
                alt = 1020.5,
                speedMps = 0.65f,
                bearing = 142.3f,
                accuracyM = 3.2f,
                hasFix = true
            ),
            imu = ImuData(
                azimuth = 144.8f,
                pitch = -1.2f,
                roll = 0.5f,
                accel = Vec3(0.02f, -0.05f, 9.81f),
                gyro = Vec3(0.0f, 0.01f, -0.02f),
                hasGyroscope = true
            ),
            device = DeviceHealthData(
                batteryPct = 84,
                tempC = 34.5f,
                charging = true
            )
        )

        val jsonStr = TelemetryJsonSerializer.toJsonString(packet)
        val root = JSONObject(jsonStr)

        assertEquals(setOf("ts", "gps", "imu", "device"), root.keys().asSequence().toSet())
        assertEquals(1732600000123L, root.getLong("ts"))

        val gps = root.getJSONObject("gps")
        assertEquals(
            setOf("lat", "lon", "alt", "speed_mps", "bearing", "accuracy_m", "has_fix"),
            gps.keys().asSequence().toSet()
        )
        assertEquals(37.8715, gps.getDouble("lat"), 1e-6)
        assertEquals(32.4846, gps.getDouble("lon"), 1e-6)
        assertEquals(1020.5, gps.getDouble("alt"), 1e-2)
        assertEquals(0.65, gps.getDouble("speed_mps"), 1e-2)
        assertEquals(142.3, gps.getDouble("bearing"), 1e-2)
        assertEquals(3.2, gps.getDouble("accuracy_m"), 1e-2)
        assertTrue(gps.getBoolean("has_fix"))

        val imu = root.getJSONObject("imu")
        assertEquals(setOf("azimuth", "pitch", "roll", "accel", "gyro"), imu.keys().asSequence().toSet())
        assertEquals(144.8, imu.getDouble("azimuth"), 1e-2)
        assertEquals(-1.2, imu.getDouble("pitch"), 1e-2)
        assertEquals(0.5, imu.getDouble("roll"), 1e-2)

        val accel = imu.getJSONArray("accel")
        assertEquals(3, accel.length())
        assertEquals(0.02, accel.getDouble(0), 1e-4)
        assertEquals(-0.05, accel.getDouble(1), 1e-4)
        assertEquals(9.81, accel.getDouble(2), 1e-4)

        val gyro = imu.getJSONArray("gyro")
        assertEquals(3, gyro.length())
        assertEquals(0.0, gyro.getDouble(0), 1e-4)
        assertEquals(0.01, gyro.getDouble(1), 1e-4)
        assertEquals(-0.02, gyro.getDouble(2), 1e-4)

        val device = root.getJSONObject("device")
        assertEquals(setOf("battery_pct", "temp_c", "charging"), device.keys().asSequence().toSet())
        assertEquals(84, device.getInt("battery_pct"))
        assertEquals(34.5, device.getDouble("temp_c"), 1e-1)
        assertTrue(device.getBoolean("charging"))
    }

    @Test
    fun serializerSanitizesNonFiniteNumbers() {
        val packet = TelemetryPacket(
            ts = 100L,
            gps = GpsData(lat = Double.NaN, lon = Double.POSITIVE_INFINITY, alt = Double.NEGATIVE_INFINITY),
            imu = ImuData(
                azimuth = Float.NaN,
                pitch = Float.POSITIVE_INFINITY,
                roll = Float.NEGATIVE_INFINITY,
                accel = Vec3(Float.NaN, 1f, 2f),
                gyro = Vec3(0f, Float.POSITIVE_INFINITY, 0f)
            ),
            device = DeviceHealthData(batteryPct = 150, tempC = Float.NaN, charging = false)
        )

        val root = JSONObject(TelemetryJsonSerializer.toJsonString(packet))
        assertEquals(0.0, root.getJSONObject("gps").getDouble("lat"), 1e-6)
        assertEquals(0.0, root.getJSONObject("imu").getDouble("azimuth"), 1e-6)
        assertEquals(100, root.getJSONObject("device").getInt("battery_pct"))
        assertEquals(0.0, root.getJSONObject("device").getDouble("temp_c"), 1e-6)
    }

    @Test
    fun configValidationHandlesValidAndInvalidInputs() {
        val valid = TelemetryConfig.validate("192.168.42.100", "5005", 20)
        assertTrue(valid.isSuccess)
        assertEquals(TelemetryConfig("192.168.42.100", 5005, 20), valid.getOrNull())

        assertTrue(TelemetryConfig.validate("", "5005", 10).isFailure)
        assertTrue(TelemetryConfig.validate("192.168.42.100", "0", 10).isFailure)
        assertTrue(TelemetryConfig.validate("192.168.42.100", "70000", 10).isFailure)
        assertTrue(TelemetryConfig.validate("192.168.42.100", "abc", 10).isFailure)
    }

    @Test
    fun modelDerivedMetricsAreAccurate() {
        assertFalse(DeviceHealthData(batteryPct = 80, tempC = 42.0f, charging = true).isOverheating)
        assertTrue(DeviceHealthData(batteryPct = 80, tempC = 42.1f, charging = true).isOverheating)
        assertEquals(3.6f, GpsData(speedMps = 1.0f).speedKmh, 1e-4f)
        assertEquals("N", ImuData(azimuth = 355f).cardinalDirection)
        assertEquals("SE", ImuData(azimuth = 144.8f).cardinalDirection)
    }

    @Test
    fun udpSenderDeliversPacketOverLoopback() {
        DatagramSocket(0, InetAddress.getByName("127.0.0.1")).use { receiver ->
            receiver.soTimeout = 2000
            val port = receiver.localPort
            val payload = """{"ts":1,"gps":{"has_fix":false}}"""

            UdpTelemetrySender().use { sender ->
                val result = sender.send("127.0.0.1", port, payload)
                assertTrue(result.isSuccess)
            }

            val buf = ByteArray(1024)
            val rxPacket = DatagramPacket(buf, buf.size)
            receiver.receive(rxPacket)
            val received = String(rxPacket.data, 0, rxPacket.length, Charsets.UTF_8)
            assertEquals(payload, received)
        }
    }
}
