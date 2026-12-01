package com.example.android_sensor_telemetry_app.service

import android.annotation.SuppressLint
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.example.android_sensor_telemetry_app.MainActivity
import com.example.android_sensor_telemetry_app.R
import com.example.android_sensor_telemetry_app.TelemetryApplication
import com.example.android_sensor_telemetry_app.data.model.StreamingStatus
import com.example.android_sensor_telemetry_app.data.network.UdpTelemetrySender
import com.example.android_sensor_telemetry_app.data.repository.TelemetryRepository
import com.example.android_sensor_telemetry_app.data.serialization.TelemetryJsonSerializer
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

class TelemetryForegroundService : Service() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val udpSender = UdpTelemetrySender()

    private lateinit var repository: TelemetryRepository
    private lateinit var notificationManager: NotificationManager

    private var wakeLock: PowerManager.WakeLock? = null
    private var streamingJob: Job? = null

    override fun onCreate() {
        super.onCreate()
        repository = (application as TelemetryApplication).repository
        notificationManager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        ensureNotificationChannel()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopStreamingAndSelf()
                return START_NOT_STICKY
            }

            ACTION_START, null -> {
                startStreaming()
                return START_STICKY
            }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        stopStreamingInternal()
        serviceScope.cancel()
        super.onDestroy()
    }

    private fun startStreaming() {
        if (!repository.hasLocationPermission()) {
            repository.updateStreamingStatus(
                StreamingStatus(
                    isStreaming = false,
                    packetsSent = repository.streamingStatus.value.packetsSent,
                    lastError = "Location permission is required before starting telemetry streaming.",
                    activeEndpoint = null,
                    activeFrequencyHz = repository.config.value.frequencyHz
                )
            )
            stopSelf()
            return
        }

        val initialConfig = repository.config.value
        val endpoint = "${initialConfig.targetIp}:${initialConfig.targetPort}"
        val initialNotification = buildNotification(
            endpoint = endpoint,
            frequencyHz = initialConfig.frequencyHz,
            packetsSent = 0L,
            errorText = null
        )

        try {
            val foregroundType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION
            } else {
                0
            }
            ServiceCompat.startForeground(
                this,
                NOTIFICATION_ID,
                initialNotification,
                foregroundType
            )
        } catch (se: SecurityException) {
            Log.e(TAG, "Unable to enter foreground location service state.", se)
            repository.updateStreamingStatus(
                StreamingStatus(
                    isStreaming = false,
                    packetsSent = 0L,
                    lastError = "Foreground location permission denied by OS: ${se.localizedMessage ?: "SecurityException"}",
                    activeEndpoint = null,
                    activeFrequencyHz = initialConfig.frequencyHz
                )
            )
            stopSelf()
            return
        }

        if (streamingJob?.isActive == true) {
            return
        }

        acquireWakeLock()
        repository.setServiceActive(true)

        streamingJob = serviceScope.launch {
            var packetsSent = 0L
            var lastNotificationUpdateMs = SystemClock.elapsedRealtime()
            var lastNotifiedError: String? = null
            var lastNotifiedEndpoint = endpoint
            var lastNotifiedFreq = initialConfig.frequencyHz

            repository.updateStreamingStatus(
                StreamingStatus(
                    isStreaming = true,
                    packetsSent = 0L,
                    lastError = null,
                    activeEndpoint = endpoint,
                    activeFrequencyHz = initialConfig.frequencyHz
                )
            )

            var nextTickElapsedMs = SystemClock.elapsedRealtime()

            while (isActive) {
                val cfg = repository.config.value
                val currentEndpoint = "${cfg.targetIp}:${cfg.targetPort}"
                val intervalMs = cfg.intervalMs

                val packet = repository.buildPacket(System.currentTimeMillis())
                val payload = TelemetryJsonSerializer.toJsonString(packet)
                val sendResult = udpSender.send(cfg.targetIp, cfg.targetPort, payload)

                val errorText: String? = if (sendResult.isSuccess) {
                    packetsSent++
                    null
                } else {
                    val cause = sendResult.exceptionOrNull()
                    "UDP TX error: ${cause?.localizedMessage ?: cause?.javaClass?.simpleName ?: "send failed"}"
                }

                repository.updateStreamingStatus(
                    StreamingStatus(
                        isStreaming = true,
                        packetsSent = packetsSent,
                        lastError = errorText,
                        activeEndpoint = currentEndpoint,
                        activeFrequencyHz = cfg.frequencyHz
                    )
                )

                val nowElapsedMs = SystemClock.elapsedRealtime()
                val shouldRefreshNotification =
                    (nowElapsedMs - lastNotificationUpdateMs >= NOTIFICATION_UPDATE_INTERVAL_MS) ||
                        errorText != lastNotifiedError ||
                        currentEndpoint != lastNotifiedEndpoint ||
                        cfg.frequencyHz != lastNotifiedFreq

                if (shouldRefreshNotification) {
                    lastNotificationUpdateMs = nowElapsedMs
                    lastNotifiedError = errorText
                    lastNotifiedEndpoint = currentEndpoint
                    lastNotifiedFreq = cfg.frequencyHz
                    notificationManager.notify(
                        NOTIFICATION_ID,
                        buildNotification(
                            endpoint = currentEndpoint,
                            frequencyHz = cfg.frequencyHz,
                            packetsSent = packetsSent,
                            errorText = errorText
                        )
                    )
                }

                nextTickElapsedMs += intervalMs
                val sleepMs = nextTickElapsedMs - SystemClock.elapsedRealtime()
                if (sleepMs > 0L) {
                    delay(sleepMs)
                } else {
                    // Resync schedule if device briefly stalled to avoid burst catch-up.
                    nextTickElapsedMs = SystemClock.elapsedRealtime()
                }
            }
        }
    }

    private fun stopStreamingAndSelf() {
        stopStreamingInternal()
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun stopStreamingInternal() {
        streamingJob?.cancel()
        streamingJob = null
        udpSender.close()
        releaseWakeLock()
        repository.setServiceActive(false)

        val previous = repository.streamingStatus.value
        repository.updateStreamingStatus(
            previous.copy(
                isStreaming = false,
                activeEndpoint = null
            )
        )
    }

    @SuppressLint("WakelockTimeout")
    private fun acquireWakeLock() {
        if (wakeLock?.isHeld == true) return
        val powerManager = getSystemService(Context.POWER_SERVICE) as PowerManager
        wakeLock = powerManager.newWakeLock(
            PowerManager.PARTIAL_WAKE_LOCK,
            WAKE_LOCK_TAG
        ).apply {
            setReferenceCounted(false)
            acquire()
        }
    }

    private fun releaseWakeLock() {
        runCatching {
            if (wakeLock?.isHeld == true) {
                wakeLock?.release()
            }
        }
        wakeLock = null
    }

    private fun ensureNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                getString(R.string.notification_channel_name),
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = getString(R.string.notification_channel_desc)
                setShowBadge(false)
            }
            notificationManager.createNotificationChannel(channel)
        }
    }

    private fun buildNotification(
        endpoint: String,
        frequencyHz: Int,
        packetsSent: Long,
        errorText: String?
    ): Notification {
        val openAppIntent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val contentPendingIntent = PendingIntent.getActivity(
            this,
            0,
            openAppIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val stopIntent = Intent(this, TelemetryForegroundService::class.java).apply {
            action = ACTION_STOP
        }
        val stopPendingIntent = PendingIntent.getService(
            this,
            1,
            stopIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val title = if (errorText == null) {
            "Telemetry LIVE • $endpoint ($frequencyHz Hz)"
        } else {
            "Telemetry TX Warning • $endpoint"
        }

        val text = if (errorText == null) {
            "Packets sent: $packetsSent • WakeLock active"
        } else {
            "Packets: $packetsSent • $errorText"
        }

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_telemetry)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(contentPendingIntent)
            .addAction(0, "Stop", stopPendingIntent)
            .build()
    }

    companion object {
        private const val TAG = "TelemetryService"
        private const val CHANNEL_ID = "robo_telemetry_channel"
        private const val NOTIFICATION_ID = 5005
        private const val WAKE_LOCK_TAG = "RoboTelemetry::StreamingWakeLock"
        private const val NOTIFICATION_UPDATE_INTERVAL_MS = 1000L

        const val ACTION_START = "com.example.android_sensor_telemetry_app.action.START_TELEMETRY"
        const val ACTION_STOP = "com.example.android_sensor_telemetry_app.action.STOP_TELEMETRY"

        fun start(context: Context) {
            val intent = Intent(context, TelemetryForegroundService::class.java).apply {
                action = ACTION_START
            }
            ContextCompat.startForegroundService(context, intent)
        }

        fun stop(context: Context) {
            val intent = Intent(context, TelemetryForegroundService::class.java)
            context.stopService(intent)
        }
    }
}
