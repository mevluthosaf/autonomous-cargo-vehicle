package com.example.android_sensor_telemetry_app.data.sensor

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.HandlerThread
import android.os.SystemClock
import android.util.Log
import androidx.core.content.ContextCompat
import com.example.android_sensor_telemetry_app.data.model.GpsData
import com.example.android_sensor_telemetry_app.data.model.LocationProviderType
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.android.gms.location.FusedLocationProviderClient
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class LocationTracker(private val context: Context) {

    private val appContext = context.applicationContext
    private val locationManager = appContext.getSystemService(Context.LOCATION_SERVICE) as LocationManager

    private val _gpsData = MutableStateFlow(GpsData())
    val gpsData: StateFlow<GpsData> = _gpsData.asStateFlow()

    private val _errorMessage = MutableStateFlow<String?>(null)
    val errorMessage: StateFlow<String?> = _errorMessage.asStateFlow()

    private val lock = Any()
    private var isStarted = false
    private var locationThread: HandlerThread? = null
    private var fusedClient: FusedLocationProviderClient? = null
    private var fusedCallback: LocationCallback? = null
    private var nativeListener: LocationListener? = null

    @Volatile
    private var lastFixElapsedMs: Long = 0L

    fun hasLocationPermission(): Boolean {
        val fine = ContextCompat.checkSelfPermission(
            appContext,
            Manifest.permission.ACCESS_FINE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        val coarse = ContextCompat.checkSelfPermission(
            appContext,
            Manifest.permission.ACCESS_COARSE_LOCATION
        ) == PackageManager.PERMISSION_GRANTED
        return fine || coarse
    }

    fun start() {
        synchronized(lock) {
            if (isStarted) return
            if (!hasLocationPermission()) {
                _gpsData.value = _gpsData.value.copy(
                    hasFix = false,
                    providerType = LocationProviderType.NONE
                )
                return
            }

            isStarted = true
            _errorMessage.value = null
            val thread = HandlerThread("TelemetryLocationThread").apply { start() }
            locationThread = thread

            if (isPlayServicesAvailable()) {
                startFusedLocation(thread)
            } else {
                Log.i(TAG, "Google Play Services unavailable; using native LocationManager.GPS_PROVIDER.")
                startNativeGpsFallback(thread)
            }
        }
    }

    fun stop() {
        synchronized(lock) {
            if (!isStarted) return
            isStarted = false

            fusedCallback?.let { callback ->
                runCatching { fusedClient?.removeLocationUpdates(callback) }
            }
            fusedCallback = null
            fusedClient = null

            nativeListener?.let { listener ->
                runCatching { locationManager.removeUpdates(listener) }
            }
            nativeListener = null

            locationThread?.quitSafely()
            locationThread = null

            lastFixElapsedMs = 0L
            _gpsData.value = _gpsData.value.copy(
                hasFix = false,
                providerType = LocationProviderType.NONE
            )
        }
    }

    fun refreshFixFreshness(maxAgeMs: Long = FIX_STALE_TIMEOUT_MS) {
        val lastElapsed = lastFixElapsedMs
        val current = _gpsData.value
        if (current.hasFix && (lastElapsed == 0L || (SystemClock.elapsedRealtime() - lastElapsed) > maxAgeMs)) {
            _gpsData.value = current.copy(hasFix = false)
        }
    }

    private fun isPlayServicesAvailable(): Boolean {
        return try {
            val status = GoogleApiAvailability.getInstance()
                .isGooglePlayServicesAvailable(appContext)
            status == ConnectionResult.SUCCESS
        } catch (t: Throwable) {
            Log.w(TAG, "Play Services availability check failed, falling back to native GPS.", t)
            false
        }
    }

    @SuppressLint("MissingPermission")
    private fun startFusedLocation(thread: HandlerThread) {
        try {
            val client = LocationServices.getFusedLocationProviderClient(appContext)
            val request = LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, UPDATE_INTERVAL_MS)
                .setMinUpdateIntervalMillis(MIN_UPDATE_INTERVAL_MS)
                .setMaxUpdateDelayMillis(MAX_UPDATE_DELAY_MS)
                .setWaitForAccurateLocation(false)
                .build()

            val callback = object : LocationCallback() {
                override fun onLocationResult(result: LocationResult) {
                    val location = result.lastLocation ?: return
                    publishLocation(location, LocationProviderType.FUSED)
                }
            }

            fusedClient = client
            fusedCallback = callback
            _gpsData.value = _gpsData.value.copy(providerType = LocationProviderType.FUSED)

            client.requestLocationUpdates(request, callback, thread.looper)
                .addOnFailureListener { error ->
                    Log.w(TAG, "Fused location request failed; switching to native GPS fallback.", error)
                    synchronized(lock) {
                        if (!isStarted) return@addOnFailureListener
                        fusedCallback?.let { cb -> runCatching { client.removeLocationUpdates(cb) } }
                        fusedCallback = null
                        fusedClient = null
                        locationThread?.let { activeThread ->
                            startNativeGpsFallback(activeThread)
                        }
                    }
                }
        } catch (se: SecurityException) {
            Log.e(TAG, "Missing location permission for FusedLocationProviderClient.", se)
            _errorMessage.value = "Location permission denied."
            stop()
        } catch (t: Throwable) {
            Log.w(TAG, "FusedLocationProviderClient init failed; switching to native GPS fallback.", t)
            startNativeGpsFallback(thread)
        }
    }

    @SuppressLint("MissingPermission")
    private fun startNativeGpsFallback(thread: HandlerThread) {
        try {
            val hasGpsProvider = locationManager.allProviders.contains(LocationManager.GPS_PROVIDER)
            if (!hasGpsProvider) {
                _errorMessage.value = "Device does not expose a GPS hardware provider."
                _gpsData.value = _gpsData.value.copy(
                    hasFix = false,
                    providerType = LocationProviderType.NONE
                )
                return
            }

            val listener = object : LocationListener {
                override fun onLocationChanged(location: Location) {
                    publishLocation(location, LocationProviderType.NATIVE_GPS)
                }

                @Deprecated("Deprecated in Java")
                override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) {
                    // Explicitly implemented for Android 7–9 (API 24–28) compatibility.
                }

                override fun onProviderEnabled(provider: String) {
                    if (provider == LocationManager.GPS_PROVIDER) {
                        _errorMessage.value = null
                    }
                }

                override fun onProviderDisabled(provider: String) {
                    if (provider == LocationManager.GPS_PROVIDER) {
                        lastFixElapsedMs = 0L
                        _gpsData.value = _gpsData.value.copy(hasFix = false)
                        _errorMessage.value = "GPS is disabled in Android system settings."
                    }
                }
            }

            nativeListener = listener
            _gpsData.value = _gpsData.value.copy(providerType = LocationProviderType.NATIVE_GPS)

            if (!locationManager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
                _errorMessage.value = "GPS is disabled in Android system settings."
            }

            locationManager.requestLocationUpdates(
                LocationManager.GPS_PROVIDER,
                UPDATE_INTERVAL_MS,
                0f,
                listener,
                thread.looper
            )
        } catch (se: SecurityException) {
            Log.e(TAG, "Missing location permission for LocationManager.", se)
            _errorMessage.value = "Location permission denied."
            stop()
        } catch (t: Throwable) {
            Log.e(TAG, "Failed to start native GPS provider.", t)
            _errorMessage.value = "GPS startup error: ${t.localizedMessage ?: "unknown"}"
        }
    }

    private fun publishLocation(location: Location, providerType: LocationProviderType) {
        lastFixElapsedMs = SystemClock.elapsedRealtime()
        _errorMessage.value = null
        val accuracy = if (location.hasAccuracy()) location.accuracy else Float.MAX_VALUE
        val hasValidFix = location.latitude.isFinite() &&
            location.longitude.isFinite() &&
            !(location.latitude == 0.0 && location.longitude == 0.0 && !location.hasAccuracy())

        _gpsData.value = GpsData(
            lat = location.latitude,
            lon = location.longitude,
            alt = if (location.hasAltitude()) location.altitude else 0.0,
            speedMps = if (location.hasSpeed()) location.speed.coerceAtLeast(0f) else 0f,
            bearing = if (location.hasBearing()) ((location.bearing % 360f) + 360f) % 360f else 0f,
            accuracyM = if (accuracy.isFinite() && accuracy < Float.MAX_VALUE) accuracy else 0f,
            hasFix = hasValidFix,
            timestampMs = if (location.time > 0L) location.time else System.currentTimeMillis(),
            providerType = providerType
        )
    }

    companion object {
        private const val TAG = "LocationTracker"
        private const val UPDATE_INTERVAL_MS = 500L
        private const val MIN_UPDATE_INTERVAL_MS = 500L
        private const val MAX_UPDATE_DELAY_MS = 1000L
        const val FIX_STALE_TIMEOUT_MS = 10_000L
    }
}
