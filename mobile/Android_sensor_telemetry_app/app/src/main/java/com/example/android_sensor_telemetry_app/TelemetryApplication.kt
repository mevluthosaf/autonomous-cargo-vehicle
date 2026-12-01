package com.example.android_sensor_telemetry_app

import android.app.Application
import com.example.android_sensor_telemetry_app.data.repository.TelemetryRepository

class TelemetryApplication : Application() {

    val repository: TelemetryRepository by lazy {
        TelemetryRepository(this)
    }
}
