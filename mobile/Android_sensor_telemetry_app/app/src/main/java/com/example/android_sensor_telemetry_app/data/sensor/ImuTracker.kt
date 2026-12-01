package com.example.android_sensor_telemetry_app.data.sensor

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import com.example.android_sensor_telemetry_app.data.model.ImuData
import com.example.android_sensor_telemetry_app.data.model.ImuFusionMode
import com.example.android_sensor_telemetry_app.data.model.Vec3
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

class ImuTracker(context: Context) {

    private val sensorManager =
        context.applicationContext.getSystemService(Context.SENSOR_SERVICE) as SensorManager

    private val _imuData = MutableStateFlow(ImuData())
    val imuData: StateFlow<ImuData> = _imuData.asStateFlow()

    @Volatile
    private var latestSnapshot: ImuData = ImuData()

    private val lock = Any()
    private var isStarted = false
    private var sensorThread: HandlerThread? = null

    private var hasHardwareGyroscope = false
    private var fusionMode = ImuFusionMode.UNAVAILABLE

    // Pre-allocated buffers (used exclusively on sensorThread) to prevent GC churn on older devices.
    private val rotationMatrix = FloatArray(9)
    private val inclinationMatrix = FloatArray(9)
    private val orientationRadians = FloatArray(3)
    private val rotationVector4 = FloatArray(4)

    private val filteredAccel = FloatArray(3)
    private val filteredMag = FloatArray(3)
    private var hasAccelSample = false
    private var hasMagSample = false

    private var rawAx = 0f
    private var rawAy = 0f
    private var rawAz = 0f
    private var rawGx = 0f
    private var rawGy = 0f
    private var rawGz = 0f
    private var azimuthDeg = 0f
    private var pitchDeg = 0f
    private var rollDeg = 0f
    private var lastUiEmitElapsedMs = 0L

    private val sensorListener = object : SensorEventListener {
        override fun onSensorChanged(event: SensorEvent) {
            when (event.sensor.type) {
                Sensor.TYPE_ROTATION_VECTOR -> {
                    if (fusionMode == ImuFusionMode.ROTATION_VECTOR) {
                        val values = if (event.values.size > 4) {
                            System.arraycopy(event.values, 0, rotationVector4, 0, 4)
                            rotationVector4
                        } else {
                            event.values
                        }
                        SensorManager.getRotationMatrixFromVector(rotationMatrix, values)
                        SensorManager.getOrientation(rotationMatrix, orientationRadians)
                        updateOrientationDegrees(orientationRadians)
                    }
                }

                Sensor.TYPE_ACCELEROMETER -> {
                    rawAx = event.values[0]
                    rawAy = event.values[1]
                    rawAz = event.values[2]

                    if (fusionMode == ImuFusionMode.ACCEL_MAG_FALLBACK) {
                        if (!hasAccelSample) {
                            filteredAccel[0] = rawAx
                            filteredAccel[1] = rawAy
                            filteredAccel[2] = rawAz
                            hasAccelSample = true
                        } else {
                            filteredAccel[0] += LOW_PASS_ALPHA * (rawAx - filteredAccel[0])
                            filteredAccel[1] += LOW_PASS_ALPHA * (rawAy - filteredAccel[1])
                            filteredAccel[2] += LOW_PASS_ALPHA * (rawAz - filteredAccel[2])
                        }
                        computeFallbackOrientationIfReady()
                    }
                }

                Sensor.TYPE_MAGNETIC_FIELD -> {
                    val mx = event.values[0]
                    val my = event.values[1]
                    val mz = event.values[2]

                    if (fusionMode == ImuFusionMode.ACCEL_MAG_FALLBACK) {
                        if (!hasMagSample) {
                            filteredMag[0] = mx
                            filteredMag[1] = my
                            filteredMag[2] = mz
                            hasMagSample = true
                        } else {
                            filteredMag[0] += LOW_PASS_ALPHA * (mx - filteredMag[0])
                            filteredMag[1] += LOW_PASS_ALPHA * (my - filteredMag[1])
                            filteredMag[2] += LOW_PASS_ALPHA * (mz - filteredMag[2])
                        }
                        computeFallbackOrientationIfReady()
                    }
                }

                Sensor.TYPE_GYROSCOPE -> {
                    rawGx = event.values[0]
                    rawGy = event.values[1]
                    rawGz = event.values[2]
                }
            }

            val snapshot = ImuData(
                azimuth = azimuthDeg,
                pitch = pitchDeg,
                roll = rollDeg,
                accel = Vec3(rawAx, rawAy, rawAz),
                gyro = if (hasHardwareGyroscope) Vec3(rawGx, rawGy, rawGz) else Vec3(),
                hasGyroscope = hasHardwareGyroscope,
                fusionMode = fusionMode
            )
            latestSnapshot = snapshot

            val nowElapsed = SystemClock.elapsedRealtime()
            if (nowElapsed - lastUiEmitElapsedMs >= UI_EMIT_INTERVAL_MS) {
                lastUiEmitElapsedMs = nowElapsed
                _imuData.value = snapshot
            }
        }

        override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) {
            // No-op
        }
    }

    fun currentSnapshot(): ImuData = latestSnapshot

    fun start() {
        synchronized(lock) {
            if (isStarted) return
            isStarted = true

            val gyroSensor = sensorManager.getDefaultSensor(Sensor.TYPE_GYROSCOPE)
            val rotationVectorSensor = sensorManager.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR)
            val accelSensor = sensorManager.getDefaultSensor(Sensor.TYPE_ACCELEROMETER)
            val magSensor = sensorManager.getDefaultSensor(Sensor.TYPE_MAGNETIC_FIELD)

            hasHardwareGyroscope = gyroSensor != null
            hasAccelSample = false
            hasMagSample = false
            lastUiEmitElapsedMs = 0L

            // Prefer TYPE_ROTATION_VECTOR when a hardware gyroscope is present;
            // automatically fall back to ACCEL + MAG rotation matrix when lacking a gyroscope.
            fusionMode = when {
                hasHardwareGyroscope && rotationVectorSensor != null -> ImuFusionMode.ROTATION_VECTOR
                accelSensor != null && magSensor != null -> ImuFusionMode.ACCEL_MAG_FALLBACK
                rotationVectorSensor != null -> ImuFusionMode.ROTATION_VECTOR
                else -> ImuFusionMode.UNAVAILABLE
            }

            val initial = ImuData(
                hasGyroscope = hasHardwareGyroscope,
                fusionMode = fusionMode
            )
            latestSnapshot = initial
            _imuData.value = initial

            val thread = HandlerThread("TelemetryImuThread").apply { start() }
            sensorThread = thread
            val handler = Handler(thread.looper)

            when (fusionMode) {
                ImuFusionMode.ROTATION_VECTOR -> {
                    rotationVectorSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                    accelSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                    gyroSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                }

                ImuFusionMode.ACCEL_MAG_FALLBACK -> {
                    accelSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                    magSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                    gyroSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                }

                ImuFusionMode.UNAVAILABLE -> {
                    accelSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                    gyroSensor?.let {
                        sensorManager.registerListener(sensorListener, it, SensorManager.SENSOR_DELAY_GAME, handler)
                    }
                }
            }
        }
    }

    fun stop() {
        synchronized(lock) {
            if (!isStarted) return
            isStarted = false
            sensorManager.unregisterListener(sensorListener)
            sensorThread?.quitSafely()
            sensorThread = null
        }
    }

    private fun computeFallbackOrientationIfReady() {
        if (!hasAccelSample || !hasMagSample) return
        val success = SensorManager.getRotationMatrix(
            rotationMatrix,
            inclinationMatrix,
            filteredAccel,
            filteredMag
        )
        if (success) {
            SensorManager.getOrientation(rotationMatrix, orientationRadians)
            updateOrientationDegrees(orientationRadians)
        }
    }

    private fun updateOrientationDegrees(radians: FloatArray) {
        val rawAzimuth = Math.toDegrees(radians[0].toDouble())
        azimuthDeg = (((rawAzimuth % 360.0) + 360.0) % 360.0).toFloat()
        pitchDeg = Math.toDegrees(radians[1].toDouble()).toFloat()
        rollDeg = Math.toDegrees(radians[2].toDouble()).toFloat()
    }

    companion object {
        private const val LOW_PASS_ALPHA = 0.2f
        private const val UI_EMIT_INTERVAL_MS = 40L
    }
}
