package com.example.autonomuscargoapp.domain.model

/**
 * Raspberry Pi 5 ile kampüs geneli (mobil veri / CGNAT uyumlu) haberleşme için MQTT ayarları.
 */
data class MqttConnectionConfig(
    val useLiveMqtt: Boolean = true,
    val brokerHost: String = DEFAULT_BROKER_HOST,
    val brokerPort: Int = DEFAULT_BROKER_PORT,
    val useTls: Boolean = false,
    val username: String = "",
    val password: String = "",
    val vehicleId: String = DEFAULT_VEHICLE_ID,
    val topicRoot: String = DEFAULT_TOPIC_ROOT
) {
    val brokerUri: String
        get() {
            val scheme = if (useTls) "ssl" else "tcp"
            return "$scheme://${brokerHost.trim()}:$brokerPort"
        }

    val topicPrefix: String
        get() = "${topicRoot.trim().trim('/')}/${vehicleId.trim().trim('/')}"

    companion object {
        const val DEFAULT_BROKER_HOST = "broker.emqx.io"
        const val DEFAULT_BROKER_PORT = 1883
        const val DEFAULT_VEHICLE_ID = "selcuk-arac-01"
        const val DEFAULT_TOPIC_ROOT = "selcuk_cargo/v1"
    }
}

enum class ConnectionState(val label: String) {
    SIMULATION("Simülasyon Modu"),
    DISCONNECTED("Bağlı Değil"),
    CONNECTING("Broker'a Bağlanıyor..."),
    CONNECTED_VEHICLE_OFFLINE("Broker Bağlı • Araç Çevrimdışı"),
    CONNECTED_VEHICLE_ONLINE("Canlı Bağlı • Araç Çevrimiçi"),
    ERROR("Bağlantı Hatası")
}

data class ConnectionStatus(
    val state: ConnectionState = ConnectionState.SIMULATION,
    val brokerLabel: String = "",
    val vehicleOnline: Boolean = false,
    val lastError: String? = null
)
