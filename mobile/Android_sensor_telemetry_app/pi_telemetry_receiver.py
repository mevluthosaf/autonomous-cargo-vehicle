#!/usr/bin/env python3
"""
Standalone, zero-dependency UDP telemetry receiver for Raspberry Pi 5.

Listens for JSON telemetry packets streamed by the Android Robo Sensor Node app
over UDP (default port 5005) and renders a live terminal dashboard.

Library usage inside an autonomous driving script:
    from pi_telemetry_receiver import TelemetryClient

    with TelemetryClient(host="0.0.0.0", port=5005) as telemetry:
        while True:
            snap = telemetry.get_latest()
            if snap and not telemetry.is_stale(timeout_s=1.5):
                if snap.gps.has_fix:
                    print(snap.gps.lat, snap.gps.lon, snap.imu.azimuth, snap.device.temp_c)
            time.sleep(0.1)
"""

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import json
import os
import signal
import socket
import sys
import threading
import time
from typing import Callable, Deque, Dict, Optional, Tuple


OVERHEAT_THRESHOLD_C = 42.0
CARDINALS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


@dataclass(frozen=True)
class GpsTelemetry:
    lat: float
    lon: float
    alt: float
    speed_mps: float
    bearing: float
    accuracy_m: float
    has_fix: bool

    @property
    def speed_kmh(self) -> float:
        return self.speed_mps * 3.6


@dataclass(frozen=True)
class ImuTelemetry:
    azimuth: float
    pitch: float
    roll: float
    accel: Tuple[float, float, float]
    gyro: Tuple[float, float, float]

    @property
    def cardinal(self) -> str:
        normalized = self.azimuth % 360.0
        idx = int((normalized + 22.5) // 45.0) % 8
        return CARDINALS[idx]


@dataclass(frozen=True)
class DeviceTelemetry:
    battery_pct: int
    temp_c: float
    charging: bool

    @property
    def is_overheating(self) -> bool:
        return self.temp_c > OVERHEAT_THRESHOLD_C


@dataclass(frozen=True)
class TelemetrySnapshot:
    ts: int
    gps: GpsTelemetry
    imu: ImuTelemetry
    device: DeviceTelemetry
    received_monotonic: float
    sender: Tuple[str, int]


def _parse_vec3(raw: object) -> Tuple[float, float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        return (float(raw[0]), float(raw[1]), float(raw[2]))
    return (0.0, 0.0, 0.0)


def parse_telemetry_packet(
    raw_bytes: bytes,
    sender: Tuple[str, int],
    received_monotonic: Optional[float] = None,
) -> TelemetrySnapshot:
    """Parse a single UTF-8 JSON UDP datagram into a typed TelemetrySnapshot."""
    data = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Telemetry payload must be a JSON object")

    gps_raw = data.get("gps") or {}
    imu_raw = data.get("imu") or {}
    dev_raw = data.get("device") or {}

    gps = GpsTelemetry(
        lat=float(gps_raw.get("lat", 0.0)),
        lon=float(gps_raw.get("lon", 0.0)),
        alt=float(gps_raw.get("alt", 0.0)),
        speed_mps=float(gps_raw.get("speed_mps", 0.0)),
        bearing=float(gps_raw.get("bearing", 0.0)),
        accuracy_m=float(gps_raw.get("accuracy_m", 0.0)),
        has_fix=bool(gps_raw.get("has_fix", False)),
    )

    imu = ImuTelemetry(
        azimuth=float(imu_raw.get("azimuth", 0.0)),
        pitch=float(imu_raw.get("pitch", 0.0)),
        roll=float(imu_raw.get("roll", 0.0)),
        accel=_parse_vec3(imu_raw.get("accel")),
        gyro=_parse_vec3(imu_raw.get("gyro")),
    )

    device = DeviceTelemetry(
        battery_pct=int(dev_raw.get("battery_pct", 0)),
        temp_c=float(dev_raw.get("temp_c", 0.0)),
        charging=bool(dev_raw.get("charging", False)),
    )

    return TelemetrySnapshot(
        ts=int(data.get("ts", 0)),
        gps=gps,
        imu=imu,
        device=device,
        received_monotonic=received_monotonic if received_monotonic is not None else time.monotonic(),
        sender=sender,
    )


class TelemetryClient:
    """
    Thread-safe UDP telemetry listener suitable for importing into autonomous
    navigation, ROS 2 bridges, or control loops on a Raspberry Pi 5.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 5005,
        buffer_size: int = 4096,
        socket_timeout_s: float = 0.25,
        on_packet: Optional[Callable[[TelemetrySnapshot], None]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.buffer_size = buffer_size
        self.socket_timeout_s = socket_timeout_s
        self._on_packet = on_packet

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._sock: Optional[socket.socket] = None

        self._latest: Optional[TelemetrySnapshot] = None
        self._packet_count: int = 0
        self._parse_errors: int = 0
        self._recent_timestamps: Deque[float] = deque(maxlen=60)

    def start(self) -> None:
        """Bind the UDP socket and start the background receiver thread."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return

            self._stop_event.clear()
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(self.socket_timeout_s)
            sock.bind((self.host, self.port))
            self._sock = sock

            thread = threading.Thread(
                target=self._receive_loop,
                name=f"TelemetryClient-{self.port}",
                daemon=True,
            )
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        """Stop the background receiver thread and close the UDP socket."""
        self._stop_event.set()
        thread: Optional[threading.Thread]
        sock: Optional[socket.socket]
        with self._lock:
            thread = self._thread
            sock = self._sock
            self._thread = None
            self._sock = None

        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def __enter__(self) -> "TelemetryClient":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()

    def get_latest(self) -> Optional[TelemetrySnapshot]:
        """Return the most recent TelemetrySnapshot, or None if no packet received yet."""
        with self._lock:
            return self._latest

    def get_gps(self) -> Optional[GpsTelemetry]:
        snap = self.get_latest()
        return snap.gps if snap is not None else None

    def get_imu(self) -> Optional[ImuTelemetry]:
        snap = self.get_latest()
        return snap.imu if snap is not None else None

    def get_device(self) -> Optional[DeviceTelemetry]:
        snap = self.get_latest()
        return snap.device if snap is not None else None

    def is_stale(self, timeout_s: float = 2.0) -> bool:
        """Return True if no packet has arrived within timeout_s seconds."""
        with self._lock:
            if self._latest is None:
                return True
            return (time.monotonic() - self._latest.received_monotonic) > timeout_s

    def get_stats(self) -> Dict[str, object]:
        """Return thread-safe receiver statistics (packet count, rate Hz, age, errors)."""
        now = time.monotonic()
        with self._lock:
            latest = self._latest
            count = self._packet_count
            errors = self._parse_errors

            # Calculate receive rate over the last 2 seconds.
            cutoff = now - 2.0
            while self._recent_timestamps and self._recent_timestamps[0] < cutoff:
                self._recent_timestamps.popleft()
            recent_count = len(self._recent_timestamps)
            if recent_count >= 2:
                span = self._recent_timestamps[-1] - self._recent_timestamps[0]
                rate_hz = (recent_count - 1) / span if span > 0.0 else 0.0
            else:
                rate_hz = 0.0

            age_ms = (now - latest.received_monotonic) * 1000.0 if latest else None
            sender = latest.sender if latest else None

        return {
            "packets_received": count,
            "parse_errors": errors,
            "rate_hz": rate_hz,
            "age_ms": age_ms,
            "sender": sender,
        }

    def _receive_loop(self) -> None:
        while not self._stop_event.is_set():
            sock = self._sock
            if sock is None:
                break
            try:
                payload, sender = sock.recvfrom(self.buffer_size)
            except socket.timeout:
                continue
            except OSError:
                if self._stop_event.is_set():
                    break
                continue

            now = time.monotonic()
            try:
                snapshot = parse_telemetry_packet(payload, sender, received_monotonic=now)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
                with self._lock:
                    self._parse_errors += 1
                continue

            with self._lock:
                self._latest = snapshot
                self._packet_count += 1
                self._recent_timestamps.append(now)

            if self._on_packet is not None:
                try:
                    self._on_packet(snapshot)
                except Exception:
                    pass


def _enable_windows_ansi() -> None:
    if os.name == "nt":
        os.system("")


def _render_dashboard(host: str, port: int, client: TelemetryClient, stale_timeout: float) -> str:
    snap = client.get_latest()
    stats = client.get_stats()

    green = "\033[92m"
    yellow = "\033[93m"
    red = "\033[91m"
    cyan = "\033[96m"
    dim = "\033[90m"
    bold = "\033[1m"
    reset = "\033[0m"

    lines = [
        f"{bold}{cyan}===================================================================={reset}",
        f"{bold}{cyan}  RASPBERRY PI 5 • AUTONOMOUS CARGO ROBOT TELEMETRY RECEIVER (UDP){reset}",
        f"{bold}{cyan}===================================================================={reset}",
        f"  Bind Endpoint : {host}:{port}",
    ]

    if snap is None:
        lines.extend([
            f"  Link Status   : {yellow}WAITING FOR UDP PACKETS...{reset}",
            f"  Packets RX    : {stats['packets_received']}   Parse Errors: {stats['parse_errors']}",
            "",
            f"  {dim}Ensure USB Tethering is active and the Android app is streaming",
            f"  to this Raspberry Pi IP on UDP port {port}. Press Ctrl+C to quit.{reset}",
        ])
        return "\n".join(lines)

    stale = client.is_stale(stale_timeout)
    age_ms = stats["age_ms"]
    rate_hz = stats["rate_hz"]
    sender_ip, sender_port = snap.sender
    link_badge = (
        f"{red}STALE ({age_ms:.0f} ms ago){reset}"
        if stale
        else f"{green}LIVE ({rate_hz:.1f} Hz | age {age_ms:.0f} ms){reset}"
    )

    gps = snap.gps
    if not gps.has_fix:
        fix_badge = f"{red}NO FIX{reset}"
    elif gps.accuracy_m < 5.0:
        fix_badge = f"{green}FIX ±{gps.accuracy_m:.1f}m{reset}"
    elif gps.accuracy_m <= 15.0:
        fix_badge = f"{yellow}FIX ±{gps.accuracy_m:.1f}m{reset}"
    else:
        fix_badge = f"{red}POOR ±{gps.accuracy_m:.1f}m{reset}"

    imu = snap.imu
    dev = snap.device
    temp_str = (
        f"{red}{bold}{dev.temp_c:.1f} °C  [THERMAL WARNING >42°C]{reset}"
        if dev.is_overheating
        else f"{green if dev.temp_c < 38.0 else yellow}{dev.temp_c:.1f} °C{reset}"
    )
    chg_str = f"{green}CHARGING{reset}" if dev.charging else f"{dim}ON BATTERY{reset}"

    lines.extend([
        f"  Link Status   : {link_badge}",
        f"  Sensor Node   : {sender_ip}:{sender_port}   Packets RX: {stats['packets_received']} (err: {stats['parse_errors']})",
        f"  Packet TS     : {snap.ts}",
        f"{dim}--------------------------------------------------------------------{reset}",
        f"  {bold}GPS / GNSS{reset}    [{fix_badge}]",
        f"    Lat / Lon   : {gps.lat:11.6f} , {gps.lon:11.6f}",
        f"    Speed       : {gps.speed_mps:6.2f} m/s  ({gps.speed_kmh:5.1f} km/h)",
        f"    Alt / Bear  : {gps.alt:7.1f} m   |   {gps.bearing:5.1f}°",
        f"{dim}--------------------------------------------------------------------{reset}",
        f"  {bold}ORIENTATION & IMU{reset}",
        f"    Heading     : {cyan}{bold}{imu.azimuth:5.1f}° ({imu.cardinal}){reset}   Pitch: {imu.pitch:+6.1f}°   Roll: {imu.roll:+6.1f}°",
        f"    Accel (m/s²): X {imu.accel[0]:+7.3f}   Y {imu.accel[1]:+7.3f}   Z {imu.accel[2]:+7.3f}",
        f"    Gyro (rad/s): X {imu.gyro[0]:+7.3f}   Y {imu.gyro[1]:+7.3f}   Z {imu.gyro[2]:+7.3f}",
        f"{dim}--------------------------------------------------------------------{reset}",
        f"  {bold}DEVICE HEALTH{reset}",
        f"    Battery     : {dev.battery_pct:3d}%  ({chg_str})",
        f"    Temperature : {temp_str}",
        f"{dim}--------------------------------------------------------------------{reset}",
        f"  {dim}Press Ctrl+C to exit.{reset}",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="UDP Telemetry Receiver for Android Sensor Telemetry Node"
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Interface address to bind (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5005,
        help="UDP port to listen on (default: 5005)",
    )
    parser.add_argument(
        "--refresh-hz",
        type=float,
        default=10.0,
        help="Terminal UI refresh rate in Hz (default: 10.0)",
    )
    parser.add_argument(
        "--stale-timeout",
        type=float,
        default=2.0,
        help="Seconds without packets before marking link stale (default: 2.0)",
    )
    args = parser.parse_args()

    _enable_windows_ansi()
    stop_requested = threading.Event()

    def _handle_signal(_sig, _frame) -> None:
        stop_requested.set()

    signal.signal(signal.SIGINT, _handle_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _handle_signal)

    refresh_interval = 1.0 / max(1.0, args.refresh_hz)

    try:
        with TelemetryClient(host=args.host, port=args.port) as client:
            # Clear terminal once, then redraw from top-left to prevent flicker.
            sys.stdout.write("\033[2J\033[H")
            sys.stdout.flush()

            while not stop_requested.is_set():
                frame = _render_dashboard(args.host, args.port, client, args.stale_timeout)
                # Move cursor home and clear remaining lines below frame.
                sys.stdout.write("\033[H" + frame + "\033[J\n")
                sys.stdout.flush()
                stop_requested.wait(refresh_interval)
    except OSError as exc:
        print(f"Failed to bind UDP socket on {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1

    print("\nTelemetry receiver stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
