package com.example.autonomuscargoapp.data.prefs

import android.content.Context
import com.example.autonomuscargoapp.domain.model.MqttConnectionConfig

class ConnectionPreferences(context: Context) {

    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): MqttConnectionConfig {
        return MqttConnectionConfig(
            useLiveMqtt = prefs.getBoolean(KEY_USE_LIVE, true),
            brokerHost = prefs.getString(KEY_HOST, MqttConnectionConfig.DEFAULT_BROKER_HOST)
                ?: MqttConnectionConfig.DEFAULT_BROKER_HOST,
            brokerPort = prefs.getInt(KEY_PORT, MqttConnectionConfig.DEFAULT_BROKER_PORT),
            useTls = prefs.getBoolean(KEY_TLS, false),
            username = prefs.getString(KEY_USER, "") ?: "",
            password = prefs.getString(KEY_PASS, "") ?: "",
            vehicleId = prefs.getString(KEY_VEHICLE_ID, MqttConnectionConfig.DEFAULT_VEHICLE_ID)
                ?: MqttConnectionConfig.DEFAULT_VEHICLE_ID,
            topicRoot = prefs.getString(KEY_TOPIC_ROOT, MqttConnectionConfig.DEFAULT_TOPIC_ROOT)
                ?: MqttConnectionConfig.DEFAULT_TOPIC_ROOT
        )
    }

    fun save(config: MqttConnectionConfig) {
        prefs.edit()
            .putBoolean(KEY_USE_LIVE, config.useLiveMqtt)
            .putString(KEY_HOST, config.brokerHost.trim())
            .putInt(KEY_PORT, config.brokerPort)
            .putBoolean(KEY_TLS, config.useTls)
            .putString(KEY_USER, config.username.trim())
            .putString(KEY_PASS, config.password)
            .putString(KEY_VEHICLE_ID, config.vehicleId.trim())
            .putString(KEY_TOPIC_ROOT, config.topicRoot.trim())
            .apply()
    }

    companion object {
        private const val PREFS_NAME = "autonomous_cargo_mqtt_prefs"
        private const val KEY_USE_LIVE = "use_live_mqtt"
        private const val KEY_HOST = "broker_host"
        private const val KEY_PORT = "broker_port"
        private const val KEY_TLS = "use_tls"
        private const val KEY_USER = "username"
        private const val KEY_PASS = "password"
        private const val KEY_VEHICLE_ID = "vehicle_id"
        private const val KEY_TOPIC_ROOT = "topic_root"
    }
}
