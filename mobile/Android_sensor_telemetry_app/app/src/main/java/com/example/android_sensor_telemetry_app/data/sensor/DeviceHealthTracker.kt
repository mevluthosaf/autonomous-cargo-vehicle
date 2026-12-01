package com.example.android_sensor_telemetry_app.data.sensor

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import androidx.core.content.ContextCompat
import com.example.android_sensor_telemetry_app.data.model.DeviceHealthData
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlin.math.roundToInt

class DeviceHealthTracker(context: Context) {

    private val appContext = context.applicationContext

    private val _deviceHealth = MutableStateFlow(DeviceHealthData())
    val deviceHealth: StateFlow<DeviceHealthData> = _deviceHealth.asStateFlow()

    private val lock = Any()
    private var isRegistered = false

    private val batteryReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent != null) {
                parseBatteryIntent(intent)
            }
        }
    }

    fun start() {
        synchronized(lock) {
            if (isRegistered) return
            val filter = IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            val stickyIntent = ContextCompat.registerReceiver(
                appContext,
                batteryReceiver,
                filter,
                ContextCompat.RECEIVER_NOT_EXPORTED
            )
            isRegistered = true
            stickyIntent?.let { parseBatteryIntent(it) }
        }
    }

    fun stop() {
        synchronized(lock) {
            if (!isRegistered) return
            isRegistered = false
            runCatching { appContext.unregisterReceiver(batteryReceiver) }
        }
    }

    private fun parseBatteryIntent(intent: Intent) {
        val level = intent.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
        val scale = intent.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
        val batteryPct = if (level >= 0 && scale > 0) {
            ((level * 100f) / scale.toFloat()).roundToInt().coerceIn(0, 100)
        } else {
            _deviceHealth.value.batteryPct
        }

        // Android reports battery temperature in tenths of a degree Celsius.
        val tempTenths = intent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0)
        val tempC = tempTenths / 10f

        val status = intent.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
        val isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
            status == BatteryManager.BATTERY_STATUS_FULL

        _deviceHealth.value = DeviceHealthData(
            batteryPct = batteryPct,
            tempC = tempC,
            charging = isCharging
        )
    }
}
