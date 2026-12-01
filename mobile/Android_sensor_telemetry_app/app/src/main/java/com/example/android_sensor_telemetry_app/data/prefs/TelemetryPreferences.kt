package com.example.android_sensor_telemetry_app.data.prefs

import android.content.Context
import android.content.SharedPreferences
import com.example.android_sensor_telemetry_app.data.model.TelemetryConfig

class TelemetryPreferences(context: Context) {

    private val prefs: SharedPreferences = context.applicationContext.getSharedPreferences(
        PREFS_NAME,
        Context.MODE_PRIVATE
    )

    fun loadConfig(): TelemetryConfig {
        val ip = prefs.getString(KEY_TARGET_IP, TelemetryConfig.DEFAULT_IP)
            ?.takeIf { it.isNotBlank() }
            ?: TelemetryConfig.DEFAULT_IP
        val port = prefs.getInt(KEY_TARGET_PORT, TelemetryConfig.DEFAULT_PORT)
            .takeIf { it in 1..65535 }
            ?: TelemetryConfig.DEFAULT_PORT
        val freq = prefs.getInt(KEY_FREQUENCY_HZ, TelemetryConfig.DEFAULT_FREQUENCY_HZ)
            .takeIf { it in TelemetryConfig.SUPPORTED_FREQUENCIES }
            ?: TelemetryConfig.DEFAULT_FREQUENCY_HZ
        return TelemetryConfig(
            targetIp = ip,
            targetPort = port,
            frequencyHz = freq
        )
    }

    fun saveConfig(config: TelemetryConfig) {
        prefs.edit()
            .putString(KEY_TARGET_IP, config.targetIp)
            .putInt(KEY_TARGET_PORT, config.targetPort)
            .putInt(KEY_FREQUENCY_HZ, config.frequencyHz)
            .apply()
    }

    fun loadDarkMode(): Boolean = prefs.getBoolean(KEY_DARK_MODE, false)

    fun saveDarkMode(isDarkMode: Boolean) {
        prefs.edit()
            .putBoolean(KEY_DARK_MODE, isDarkMode)
            .apply()
    }

    companion object {
        private const val PREFS_NAME = "robo_telemetry_prefs"
        private const val KEY_TARGET_IP = "target_ip"
        private const val KEY_TARGET_PORT = "target_port"
        private const val KEY_FREQUENCY_HZ = "frequency_hz"
        private const val KEY_DARK_MODE = "is_dark_mode"
    }
}
