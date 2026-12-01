package com.example.android_sensor_telemetry_app.ui.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.android_sensor_telemetry_app.TelemetryApplication
import com.example.android_sensor_telemetry_app.data.model.DeviceHealthData
import com.example.android_sensor_telemetry_app.data.model.GpsData
import com.example.android_sensor_telemetry_app.data.model.ImuData
import com.example.android_sensor_telemetry_app.data.model.StreamingStatus
import com.example.android_sensor_telemetry_app.data.model.TelemetryConfig
import com.example.android_sensor_telemetry_app.service.TelemetryForegroundService
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

data class TelemetryUiState(
    val ipInput: String = TelemetryConfig.DEFAULT_IP,
    val portInput: String = TelemetryConfig.DEFAULT_PORT.toString(),
    val selectedFrequencyHz: Int = TelemetryConfig.DEFAULT_FREQUENCY_HZ,
    val validationError: String? = null,
    val gps: GpsData = GpsData(),
    val gpsError: String? = null,
    val imu: ImuData = ImuData(),
    val device: DeviceHealthData = DeviceHealthData(),
    val streaming: StreamingStatus = StreamingStatus(),
    val hasLocationPermission: Boolean = false,
    val hasNotificationPermission: Boolean = true,
    val isStealthMode: Boolean = false
) {
    val activeBannerError: String?
        get() = validationError ?: streaming.lastError ?: gpsError
}

class TelemetryViewModel(application: Application) : AndroidViewModel(application) {

    private val repository = (application as TelemetryApplication).repository

    private val initialConfig = repository.config.value
    private val ipInput = MutableStateFlow(initialConfig.targetIp)
    private val portInput = MutableStateFlow(initialConfig.targetPort.toString())
    private val selectedFrequencyHz = MutableStateFlow(initialConfig.frequencyHz)
    private val validationError = MutableStateFlow<String?>(null)
    private val hasLocationPermission = MutableStateFlow(repository.hasLocationPermission())
    private val hasNotificationPermission = MutableStateFlow(true)
    private val isStealthMode = MutableStateFlow(false)

    private data class FormState(
        val ipInput: String,
        val portInput: String,
        val frequencyHz: Int,
        val validationError: String?,
        val isStealthMode: Boolean
    )

    private data class PermissionState(
        val hasLocation: Boolean,
        val hasNotification: Boolean
    )

    private data class SensorBundle(
        val gps: GpsData,
        val gpsError: String?,
        val imu: ImuData,
        val device: DeviceHealthData
    )

    private val formState = combine(
        ipInput,
        portInput,
        selectedFrequencyHz,
        validationError,
        isStealthMode
    ) { ip, port, freq, error, stealth ->
        FormState(ip, port, freq, error, stealth)
    }

    private val permissionState = combine(
        hasLocationPermission,
        hasNotificationPermission
    ) { loc, notif ->
        PermissionState(loc, notif)
    }

    private val sensorBundle = combine(
        repository.gpsData,
        repository.gpsError,
        repository.imuData,
        repository.deviceHealth
    ) { gps, gpsErr, imu, device ->
        SensorBundle(gps, gpsErr, imu, device)
    }

    val uiState: StateFlow<TelemetryUiState> = combine(
        formState,
        permissionState,
        sensorBundle,
        repository.streamingStatus
    ) { form, perms, sensors, streaming ->
        TelemetryUiState(
            ipInput = form.ipInput,
            portInput = form.portInput,
            selectedFrequencyHz = form.frequencyHz,
            validationError = form.validationError,
            gps = sensors.gps,
            gpsError = sensors.gpsError,
            imu = sensors.imu,
            device = sensors.device,
            streaming = streaming,
            hasLocationPermission = perms.hasLocation,
            hasNotificationPermission = perms.hasNotification,
            isStealthMode = form.isStealthMode
        )
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000L),
        initialValue = TelemetryUiState(
            ipInput = initialConfig.targetIp,
            portInput = initialConfig.targetPort.toString(),
            selectedFrequencyHz = initialConfig.frequencyHz,
            hasLocationPermission = repository.hasLocationPermission()
        )
    )

    init {
        // Keep GPS fix freshness updated during UI preview when not actively streaming.
        viewModelScope.launch {
            while (isActive) {
                delay(2_000L)
                if (!repository.streamingStatus.value.isStreaming) {
                    repository.buildPacket()
                }
            }
        }
    }

    fun onUiForegroundChanged(isForeground: Boolean) {
        repository.setUiActive(isForeground)
    }

    fun onPermissionsUpdated(locationGranted: Boolean, notificationGranted: Boolean) {
        hasLocationPermission.value = locationGranted
        hasNotificationPermission.value = notificationGranted
        if (locationGranted && validationError.value?.contains("permission", ignoreCase = true) == true) {
            validationError.value = null
        }
        repository.onLocationPermissionChanged()
    }

    fun onIpChanged(newIp: String) {
        ipInput.value = newIp
        validationError.value = null
        persistIfValid()
    }

    fun onPortChanged(newPort: String) {
        val digitsOnly = newPort.filter { it.isDigit() }.take(5)
        portInput.value = digitsOnly
        validationError.value = null
        persistIfValid()
    }

    fun onFrequencySelected(frequencyHz: Int) {
        if (frequencyHz !in TelemetryConfig.SUPPORTED_FREQUENCIES) return
        selectedFrequencyHz.value = frequencyHz
        validationError.value = null

        val validated = TelemetryConfig.validate(ipInput.value, portInput.value, frequencyHz)
        if (validated.isSuccess) {
            repository.saveConfig(validated.getOrThrow())
        } else {
            val current = repository.config.value
            repository.saveConfig(current.copy(frequencyHz = frequencyHz))
        }
    }

    fun toggleStreaming(requestPermissions: () -> Unit) {
        if (repository.streamingStatus.value.isStreaming) {
            TelemetryForegroundService.stop(getApplication())
            return
        }

        if (!repository.hasLocationPermission()) {
            validationError.value = "Grant location permission to start GPS telemetry streaming."
            requestPermissions()
            return
        }

        val validation = TelemetryConfig.validate(
            ipInput = ipInput.value,
            portInput = portInput.value,
            frequencyHz = selectedFrequencyHz.value
        )
        validation.fold(
            onSuccess = { validConfig ->
                validationError.value = null
                repository.saveConfig(validConfig)
                TelemetryForegroundService.start(getApplication())
            },
            onFailure = { error ->
                validationError.value = error.message ?: "Invalid connection configuration."
            }
        )
    }

    fun setStealthMode(enabled: Boolean) {
        isStealthMode.value = enabled
    }

    private fun persistIfValid() {
        TelemetryConfig.validate(
            ipInput = ipInput.value,
            portInput = portInput.value,
            frequencyHz = selectedFrequencyHz.value
        ).onSuccess { validConfig ->
            repository.saveConfig(validConfig)
        }
    }
}
