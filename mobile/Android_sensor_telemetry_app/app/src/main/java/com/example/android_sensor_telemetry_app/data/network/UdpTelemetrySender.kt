package com.example.android_sensor_telemetry_app.data.network

import java.io.Closeable
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

class UdpTelemetrySender : Closeable {

    private var socket: DatagramSocket? = null
    private var cachedHost: String? = null
    private var cachedAddress: InetAddress? = null

    fun send(targetIp: String, targetPort: Int, jsonPayload: String): Result<Unit> {
        return try {
            val activeSocket = socket?.takeUnless { it.isClosed } ?: DatagramSocket().also {
                socket = it
            }
            val address = resolveAddress(targetIp)
            val bytes = jsonPayload.toByteArray(Charsets.UTF_8)
            val packet = DatagramPacket(bytes, bytes.size, address, targetPort)
            activeSocket.send(packet)
            Result.success(Unit)
        } catch (e: Exception) {
            // Invalidate cached address if resolution or send failed so future retries recover cleanly.
            if (e is java.net.UnknownHostException) {
                cachedHost = null
                cachedAddress = null
            }
            Result.failure(e)
        }
    }

    private fun resolveAddress(host: String): InetAddress {
        val current = cachedAddress
        if (current != null && cachedHost == host) {
            return current
        }
        val resolved = InetAddress.getByName(host)
        cachedHost = host
        cachedAddress = resolved
        return resolved
    }

    override fun close() {
        cachedHost = null
        cachedAddress = null
        runCatching { socket?.close() }
        socket = null
    }
}
