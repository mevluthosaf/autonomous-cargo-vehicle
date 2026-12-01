package com.example.android_sensor_telemetry_app.data.repository

import android.content.Context
import com.example.android_sensor_telemetry_app.data.model.DeviceHealthData
import com.example.android_sensor_telemetry_app.data.model.GpsData
import com.example.android_sensor_telemetry_app.data.model.ImuData
import com.example.android_sensor_telemetry_app.data.model.StreamingStatus
import com.example.android_sensor_telemetry_app.data.model.TelemetryConfig
import com.example.android_sensor_telemetry_app.data.model.TelemetryPacket
import com.example.android_sensor_telemetry_app.data.prefs.TelemetryPreferences
import com.example.android_sensor_telemetry_app.data.sensor.DeviceHealthTracker
import com.example.android_sensor_telemetry_app.data.sensor.ImuTracker
import com.example.android_sensor_telemetry_app.data.sensor.LocationTracker
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class TelemetryRepository(context: Context) {

    private val appContext = context.applicationContext
    private val preferences = TelemetryPreferences(appContext)
    private val locationTracker = LocationTracker(appContext)
    private val imuTracker = ImuTracker(appContext)
    private val deviceHealthTracker = DeviceHealthTracker(appContext)

    private val _config = MutableStateFlow(preferences.loadConfig())
    val config: StateFlow<TelemetryConfig> = _config.asStateFlow()

    val gpsData: StateFlow<GpsData> = locationTracker.gpsData
    val gpsError: StateFlow<String?> = locationTracker.errorMessage
    val imuData: StateFlow<ImuData> = imuTracker.imuData
    val deviceHealth: StateFlow<DeviceHealthData> = deviceHealthTracker.deviceHealth

    private val _streamingStatus = MutableStateFlow(
        StreamingStatus(activeFrequencyHz = _config.value.frequencyHz)
    )
    val streamingStatus: StateFlow<StreamingStatus> = _streamingStatus.asStateFlow()

    private val lifecycleLock = Any()
    private var uiActive = false
    private var serviceActive = false

    fun hasLocationPermission(): Boolean = locationTracker.hasLocationPermission()

    fun saveConfig(newConfig: TelemetryConfig) {
        _config.value = newConfig
        preferences.saveConfig(newConfig)
    }

    fun setUiActive(active: Boolean) {
        synchronized(lifecycleLock) {
            uiActive = active
            syncSensorsLocked()
        }
    }

    fun setServiceActive(active: Boolean) {
        synchronized(lifecycleLock) {
            serviceActive = active
            syncSensorsLocked()
        }
    }

    fun onLocationPermissionChanged() {
        synchronized(lifecycleLock) {
            if (uiActive || serviceActive) {
                if (locationTracker.hasLocationPermission()) {
                    locationTracker.start()
                } else {
                    locationTracker.stop()
                }
            }
        }
    }

    fun updateStreamingStatus(status: StreamingStatus) {
        _streamingStatus.value = status
    }

    fun buildPacket(timestampMs: Long = System.currentTimeMillis()): TelemetryPacket {
        locationTracker.refreshFixFreshness()
        return TelemetryPacket(
            ts = timestampMs,
            gps = locationTracker.gpsData.value,
            imu = imuTracker.currentSnapshot(),
            device = deviceHealthTracker.deviceHealth.value
        )
    }

    private fun syncSensorsLocked() {
        val shouldRun = uiActive || serviceActive
        if (shouldRun) {
            imuTracker.start()
            deviceHealthTracker.start()
            if (locationTracker.hasLocationPermission()) {
                locationTracker.start()
            }
        } else {
            locationTracker.stop()
            imuTracker.stop()
            deviceHealthTracker.stop()
        }
    }
}
