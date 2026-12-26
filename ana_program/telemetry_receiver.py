"""
Raspberry Pi 5 UDP Sensor Telemetry Receiver & Compass/GPS Heading Fuser.

Receives JSON telemetry packets streamed by the onboard Android phone
(`Android_sensor_telemetry_app`) over UDP (default port 5005), applies mounting
heading offset calibration, and fuses compass azimuth with GPS course-over-ground
(bearing) when moving to mitigate DC motor magnetic interference (EMI).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import math
import socket
import threading
import time
from typing import Callable, Deque, Dict, Optional, Tuple


OVERHEAT_THRESHOLD_C = 42.0
CRITICAL_OVERHEAT_C = 46.0
CARDINALS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def normalize_angle_360(deg: float) -> float:
    """Normalize an angle in degrees to [0, 360)."""
    return ((deg % 360.0) + 360.0) % 360.0


def normalize_angle_180(deg: float) -> float:
    """Normalize an angle difference in degrees to [-180, +180]."""
    wrapped = (deg + 180.0) % 360.0 - 180.0
    return 180.0 if wrapped == -180.0 else wrapped


def circular_lerp_deg(current_deg: float, target_deg: float, alpha: float) -> float:
    """Shortest-arc linear interpolation between two compass headings in degrees."""
    alpha = max(0.0, min(1.0, alpha))
    diff = normalize_angle_180(target_deg - current_deg)
    return normalize_angle_360(current_deg + alpha * diff)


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
        normalized = normalize_angle_360(self.azimuth)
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

    @property
    def is_critical_overheat(self) -> bool:
        return self.temp_c > CRITICAL_OVERHEAT_C


@dataclass(frozen=True)
class TelemetrySnapshot:
    ts: int
    gps: GpsTelemetry
    imu: ImuTelemetry
    device: DeviceTelemetry
    received_monotonic: float
    sender: Tuple[str, int]
    fused_heading_deg: float = 0.0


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
        fused_heading_deg=normalize_angle_360(imu.azimuth),
    )


class HeadingFuser:
    """
    Combines phone compass azimuth (with mounting offset calibration) and
    GPS course-over-ground bearing using circular complementary filtering.

    When stationary or moving slowly, relies on calibrated compass azimuth.
    When moving forward with good GPS accuracy, gently pulls heading toward
    GPS bearing and estimates magnetic bias caused by nearby DC motors.
    """

    def __init__(
        self,
        mounting_offset_deg: float = 0.0,
        compass_smooth_alpha: float = 0.35,
        gps_blend_alpha: float = 0.18,
        min_gps_speed_mps: float = 0.8,
        max_gps_accuracy_m: float = 10.0,
    ) -> None:
        self._lock = threading.Lock()
        self.mounting_offset_deg = normalize_angle_180(mounting_offset_deg)
        self.compass_smooth_alpha = compass_smooth_alpha
        self.gps_blend_alpha = gps_blend_alpha
        self.min_gps_speed_mps = min_gps_speed_mps
        self.max_gps_accuracy_m = max_gps_accuracy_m
        self._fused_heading: Optional[float] = None
        self._last_raw_azimuth: float = 0.0

    def set_mounting_offset(self, offset_deg: float) -> None:
        with self._lock:
            self.mounting_offset_deg = normalize_angle_180(offset_deg)

    def calibrate_to_true_heading(self, true_heading_deg: float) -> float:
        """Align current raw compass azimuth so it equals true_heading_deg."""
        with self._lock:
            self.mounting_offset_deg = normalize_angle_180(true_heading_deg - self._last_raw_azimuth)
            self._fused_heading = normalize_angle_360(true_heading_deg)
            return self.mounting_offset_deg

    def update(self, gps: GpsTelemetry, imu: ImuTelemetry) -> float:
        with self._lock:
            self._last_raw_azimuth = imu.azimuth
            calibrated_compass = normalize_angle_360(imu.azimuth + self.mounting_offset_deg)

            if self._fused_heading is None:
                self._fused_heading = calibrated_compass
            else:
                self._fused_heading = circular_lerp_deg(
                    self._fused_heading,
                    calibrated_compass,
                    self.compass_smooth_alpha,
                )

            # Blend with GPS bearing when moving reliably outdoors
            gps_bearing_reliable = (
                gps.has_fix
                and gps.speed_mps >= self.min_gps_speed_mps
                and 0.0 < gps.accuracy_m <= self.max_gps_accuracy_m
                and math.isfinite(gps.bearing)
            )
            if gps_bearing_reliable:
                self._fused_heading = circular_lerp_deg(
                    self._fused_heading,
                    normalize_angle_360(gps.bearing),
                    self.gps_blend_alpha,
                )

            return self._fused_heading


class TelemetryClient:
    """
    Thread-safe UDP telemetry listener for Raspberry Pi 5 autonomous navigation.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 5005,
        buffer_size: int = 4096,
        socket_timeout_s: float = 0.25,
        heading_offset_deg: float = 0.0,
        pitch_offset_deg: float = 0.0,
        roll_offset_deg: float = 0.0,
        on_packet: Optional[Callable[[TelemetrySnapshot], None]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.buffer_size = buffer_size
        self.socket_timeout_s = socket_timeout_s
        self._on_packet = on_packet
        self.heading_fuser = HeadingFuser(mounting_offset_deg=heading_offset_deg)
        self.pitch_offset_deg: float = float(pitch_offset_deg)
        self.roll_offset_deg: float = float(roll_offset_deg)

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._sock: Optional[socket.socket] = None

        self._latest: Optional[TelemetrySnapshot] = None
        self._last_raw_pitch: float = float(pitch_offset_deg)
        self._last_raw_roll: float = float(roll_offset_deg)
        self._packet_count: int = 0
        self._parse_errors: int = 0
        self._recent_timestamps: Deque[float] = deque(maxlen=60)

    def set_level_offset(self, pitch_offset_deg: float, roll_offset_deg: float) -> None:
        with self._lock:
            self.pitch_offset_deg = float(pitch_offset_deg)
            self.roll_offset_deg = float(roll_offset_deg)

    def calibrate_level(self) -> Tuple[float, float]:
        """Set current raw phone pitch/roll as flat-ground zero level."""
        with self._lock:
            self.pitch_offset_deg = self._last_raw_pitch
            self.roll_offset_deg = self._last_raw_roll
            return (self.pitch_offset_deg, self.roll_offset_deg)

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
        with self._lock:
            return self._latest

    def is_stale(self, timeout_s: float = 2.5) -> bool:
        with self._lock:
            if self._latest is None:
                return True
            return (time.monotonic() - self._latest.received_monotonic) > timeout_s

    def get_stats(self) -> Dict[str, object]:
        now = time.monotonic()
        with self._lock:
            latest = self._latest
            count = self._packet_count
            errors = self._parse_errors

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
                raw_snap = parse_telemetry_packet(payload, sender, received_monotonic=now)
                fused = self.heading_fuser.update(raw_snap.gps, raw_snap.imu)
                with self._lock:
                    self._last_raw_pitch = raw_snap.imu.pitch
                    self._last_raw_roll = raw_snap.imu.roll
                    p_off = self.pitch_offset_deg
                    r_off = self.roll_offset_deg

                cal_imu = ImuTelemetry(
                    azimuth=raw_snap.imu.azimuth,
                    pitch=normalize_angle_180(raw_snap.imu.pitch - p_off),
                    roll=normalize_angle_180(raw_snap.imu.roll - r_off),
                    accel=raw_snap.imu.accel,
                    gyro=raw_snap.imu.gyro,
                )
                snapshot = TelemetrySnapshot(
                    ts=raw_snap.ts,
                    gps=raw_snap.gps,
                    imu=cal_imu,
                    device=raw_snap.device,
                    received_monotonic=raw_snap.received_monotonic,
                    sender=raw_snap.sender,
                    fused_heading_deg=fused,
                )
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
