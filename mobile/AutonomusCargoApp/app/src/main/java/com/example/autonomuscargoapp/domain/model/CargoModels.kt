package com.example.autonomuscargoapp.domain.model

/**
 * Kampüs içi gerçek GPS koordinat modeli.
 */
data class GeoPoint(
    val latitude: Double,
    val longitude: Double,
    val label: String = ""
)

/**
 * Harita sınır kutusu (selcuk_bisiklet_yollari.json -> bounds).
 */
data class MapBounds(
    val minLat: Double,
    val maxLat: Double,
    val minLon: Double,
    val maxLon: Double
)

/**
 * Kampüsteki bisiklet yolu üzerindeki 8 gerçek durak (selcuk_bisiklet_yollari.json -> stops).
 */
data class CampusStation(
    val id: String,
    val name: String,
    val coordinate: GeoPoint
)

/**
 * selcuk_bisiklet_yollari.json dosyasından parse edilen kampüs harita verisi.
 * - bounds: Harita sınır koordinatları
 * - roads: Tüm bisiklet yolu çizgileri
 * - stops: 8 gerçek kampüs durağı
 * - routes: "baslangicId->hedefId" anahtarıyla eşleşen önceden hesaplanmış rotalar
 */
data class SelcukCampusMapData(
    val bounds: MapBounds,
    val roads: List<List<GeoPoint>>,
    val stops: List<CampusStation>,
    val routes: Map<String, List<GeoPoint>>
)

/**
 * Kullanıcı rolleri.
 */
enum class UserRole {
    CUSTOMER,
    ADMIN
}

/**
 * Kargonun teslimat durumu.
 */
enum class DeliveryStatus(val displayName: String) {
    PREPARING("Hazırlanıyor"),
    IN_TRANSIT("Yolda"),
    ARRIVED("Hedefe Ulaştı"),
    DELIVERED("Teslim Edildi"),
    EMERGENCY_STOPPED("Acil Durduruldu")
}

/**
 * Raspberry Pi 5 üzerindeki alt seviye PID hareket kontrolcüsünün durumu.
 */
enum class PidState(val label: String) {
    IDLE("Beklemede (Idle)"),
    STABLE("Stabil (Hat Takibinde)"),
    CORRECTING("Sapma Düzeltiliyor"),
    HALTED("Kesildi (E-Stop)")
}

/**
 * Raspberry Pi 5 ve bağlı sensörlerden okunan tüm telemetri verileri.
 */
data class VehicleTelemetry(
    val currentLocation: GeoPoint,
    val headingDegrees: Int = 0,
    val gpsSatellites: Int = 12,
    val speedKmh: Float = 0f,
    val leftMotorRpm: Int = 0,
    val rightMotorRpm: Int = 0,
    val pwmDutyCyclePercent: Int = 0,
    val batteryPercentage: Int = 94,
    val batteryVoltage: Float = 12.4f,
    val batteryCurrentAmps: Float = 4.2f,
    val batteryTempC: Float = 31.5f,
    val rpiCpuTempC: Float = 54.2f,
    val rpiCpuLoadPercent: Int = 34,
    val frontObstacleDistanceCm: Int = 240,
    val imuPitchDeg: Float = 1.2f,
    val imuRollDeg: Float = -0.4f,
    val cargoLidLocked: Boolean = true,
    val pidState: PidState = PidState.IDLE,
    val pidKp: Float = 1.20f,
    val pidKi: Float = 0.05f,
    val pidKd: Float = 0.40f,
    val crossTrackErrorCm: Float = 0.8f,
    val steeringAngleDeg: Float = 0.0f,
    val distanceRemainingMeters: Int = 0,
    val errorCodes: List<String> = emptyList(),
    val isEmergencyStopped: Boolean = false,
    val timestampMillis: Long = System.currentTimeMillis()
)

/**
 * Aktif teslimat görevi ve rota durumu.
 */
data class DeliveryMission(
    val missionId: String,
    val startStation: CampusStation,
    val endStation: CampusStation,
    val startPoint: GeoPoint,
    val endPoint: GeoPoint,
    val routeWaypoints: List<GeoPoint>,
    val currentWaypointIndex: Int,
    val status: DeliveryStatus,
    val etaSeconds: Int,
    val progressFraction: Float
)
