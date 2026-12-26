"""
Hybrid Safety & Motion Decision Arbiter (U-Net + YOLO + GPS + Compass).

Combines local perception (U-Net lane tracking + YOLOv8 signs/obstacles) with
global navigation (phone GPS + fused compass heading) under a strict safety
priority hierarchy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import List, Optional

from motor_safety import DEFAULT_BASE_SPEED, DEFAULT_MIN_SPEED, HARD_MAX_PWM
from navigator import DeliveryStatus, HeadingPIDController, NavigationGuidance
from telemetry_receiver import TelemetrySnapshot


@dataclass
class ArbiterInput:
    now: float
    # Vision (U-Net)
    road_detected: bool
    vision_error_px: int
    vision_left_pwm: int
    vision_right_pwm: int
    # Vision (YOLO)
    yolo_emergency_stop: bool
    yolo_active_sign: Optional[str]
    yolo_speed_multiplier: float
    # Mission & Admin
    mission_status: str
    admin_estop: bool
    free_drive: bool
    require_sensor: bool
    # Phone Sensor (GPS + Compass/IMU)
    sensor: Optional[TelemetrySnapshot]
    sensor_stale: bool
    # Navigation guidance from MissionNavigator
    guidance: NavigationGuidance


@dataclass
class ArbiterDecision:
    left_pwm: int
    right_pwm: int
    action_status: str
    pid_state: str  # IDLE, STABLE, CORRECTING, HALTED
    steering_angle_deg: float
    send_hard_brake: bool = False
    error_codes: List[str] = field(default_factory=list)


class HybridDecisionArbiter:
    """
    Priority hierarchy:
      1. Admin E-Stop -> <0,0> + hard brake 'B'
      2. Sensor Safety Failsafes (stale sensor when required, excessive pitch/roll tilt)
      3. YOLO STOP sign (3s hold) & Emergency Obstacle -> <0,0>
      4. Mission Gate (PREPARING / ARRIVED / DELIVERED -> <0,0> unless free_drive)
      5. Junction / Large Heading Correction (|heading_error| > 25 deg -> Compass+GPS dominant)
      6. Normal Hybrid Lane + Route Following (U-Net 75% + Compass/GPS 25%, YOLO speed mult)
      7. Vision Lost Short Fallback (brief low-speed GPS/Compass creep <= 2s, else safe brake)
    """

    def __init__(
        self,
        base_speed: int = DEFAULT_BASE_SPEED,
        min_speed: int = DEFAULT_MIN_SPEED,
        max_speed: int = HARD_MAX_PWM,
        max_tilt_deg: float = 28.0,
        junction_heading_thresh_deg: float = 25.0,
        vision_weight: float = 0.75,
        nav_weight: float = 0.25,
        vision_lost_grace_s: float = 2.0,
    ) -> None:
        self.max_speed = max(int(min_speed), min(int(max_speed), HARD_MAX_PWM))
        self.min_speed = min(int(min_speed), self.max_speed)
        self.base_speed = max(self.min_speed, min(int(base_speed), self.max_speed))
        self.max_tilt_deg = max_tilt_deg
        self.junction_heading_thresh_deg = junction_heading_thresh_deg
        self.vision_weight = vision_weight
        self.nav_weight = nav_weight
        self.vision_lost_grace_s = vision_lost_grace_s

        self.heading_pid = HeadingPIDController(kp=1.6, ki=0.015, kd=0.30, max_output=100.0)
        self._stop_sign_hold_until: float = 0.0
        self._last_road_seen_ts: Optional[float] = None

    def decide(self, inp: ArbiterInput) -> ArbiterDecision:
        errors: List[str] = []
        now = inp.now

        if inp.road_detected:
            self._last_road_seen_ts = now

        # Collect non-fatal warnings first
        temp_speed_cap = 1.0
        if inp.sensor is not None and not inp.sensor_stale:
            if inp.sensor.device.is_critical_overheat:
                errors.append(f"WARN-302: PHONE_CRITICAL_TEMP ({inp.sensor.device.temp_c:.1f}C)")
                temp_speed_cap = 0.65
            elif inp.sensor.device.is_overheating:
                errors.append(f"WARN-301: PHONE_OVERHEAT ({inp.sensor.device.temp_c:.1f}C)")
            if inp.sensor.device.battery_pct <= 15:
                errors.append(f"WARN-303: SENSOR_PHONE_LOW_BAT ({inp.sensor.device.battery_pct}%)")
            if not inp.sensor.gps.has_fix:
                errors.append("WARN-201: GPS_NO_FIX")
        else:
            errors.append("WARN-200: SENSOR_TELEMETRY_STALE")

        # --- PRIORITY 1: ADMIN E-STOP ---
        if inp.admin_estop or inp.mission_status == DeliveryStatus.EMERGENCY_STOPPED:
            self.heading_pid.reset()
            errors.insert(0, "ERR-999: EMERGENCY_OVERRIDE_ACTIVE")
            return ArbiterDecision(
                left_pwm=0,
                right_pwm=0,
                action_status="ACIL DURDURMA (E-STOP)",
                pid_state="HALTED",
                steering_angle_deg=0.0,
                send_hard_brake=True,
                error_codes=errors,
            )

        # --- PRIORITY 2: SENSOR & TILT SAFETY FAILSAFES ---
        if inp.sensor is not None and not inp.sensor_stale:
            if abs(inp.sensor.imu.pitch) > self.max_tilt_deg or abs(inp.sensor.imu.roll) > self.max_tilt_deg:
                self.heading_pid.reset()
                errors.insert(
                    0,
                    f"ERR-401: EXCESSIVE_TILT (P:{inp.sensor.imu.pitch:.1f}/R:{inp.sensor.imu.roll:.1f})",
                )
                return ArbiterDecision(
                    left_pwm=0,
                    right_pwm=0,
                    action_status="EGIM GUVENLIK FRENI",
                    pid_state="HALTED",
                    steering_angle_deg=0.0,
                    send_hard_brake=True,
                    error_codes=errors,
                )

        if inp.require_sensor and inp.sensor_stale and not inp.free_drive:
            self.heading_pid.reset()
            errors.insert(0, "ERR-402: SENSOR_LINK_LOST_STOP")
            return ArbiterDecision(
                left_pwm=0,
                right_pwm=0,
                action_status="SENSOR KOPTU (FREN)",
                pid_state="HALTED",
                steering_angle_deg=0.0,
                error_codes=errors,
            )

        # --- PRIORITY 3: YOLO STOP SIGN & EMERGENCY OBSTACLE ---
        if inp.yolo_active_sign and "DUR" in inp.yolo_active_sign and now > self._stop_sign_hold_until + 6.0:
            self._stop_sign_hold_until = now + 3.0

        if now < self._stop_sign_hold_until:
            self.heading_pid.reset()
            return ArbiterDecision(
                left_pwm=0,
                right_pwm=0,
                action_status=f"DUR LEVHASI ({self._stop_sign_hold_until - now:.1f}s)",
                pid_state="IDLE",
                steering_angle_deg=0.0,
                error_codes=errors,
            )

        if inp.yolo_emergency_stop:
            self.heading_pid.reset()
            errors.insert(0, f"WARN-501: OBSTACLE_DETECTED ({inp.yolo_active_sign or 'ENGEL'})")
            return ArbiterDecision(
                left_pwm=0,
                right_pwm=0,
                action_status=f"ACIL FREN ({inp.yolo_active_sign or 'ENGEL'})",
                pid_state="HALTED",
                steering_angle_deg=0.0,
                error_codes=errors,
            )

        # --- PRIORITY 4: MISSION STATE GATE ---
        if not inp.free_drive and inp.mission_status != DeliveryStatus.IN_TRANSIT:
            self.heading_pid.reset()
            status_map = {
                DeliveryStatus.PREPARING: "GOREV BEKLENIYOR",
                DeliveryStatus.ARRIVED: "HEDEFE ULASTI",
                DeliveryStatus.DELIVERED: "TESLIM EDILDI",
            }
            return ArbiterDecision(
                left_pwm=0,
                right_pwm=0,
                action_status=status_map.get(inp.mission_status, "BEKLEMEDE"),
                pid_state="IDLE",
                steering_angle_deg=0.0,
                error_codes=errors,
            )

        # Effective speed multiplier combining YOLO slow signs and thermal safety
        eff_speed_mult = min(inp.yolo_speed_multiplier, temp_speed_cap)

        # Check whether GPS + Compass guidance is currently valid
        has_valid_nav = (
            inp.guidance.has_active_route
            and inp.sensor is not None
            and not inp.sensor_stale
            and inp.sensor.gps.has_fix
        )

        # Compute nav steering correction from Compass + GPS heading error
        nav_correction = 0.0
        nav_confidence = 0.0
        if has_valid_nav and inp.sensor is not None:
            acc = inp.sensor.gps.accuracy_m
            # Scale nav authority smoothly by GPS accuracy (full trust <= 5m, lower up to 15m)
            if acc <= 5.0:
                nav_confidence = 1.0
            elif acc <= 15.0:
                nav_confidence = max(0.3, 1.0 - (acc - 5.0) / 14.0)
            else:
                nav_confidence = 0.25
            nav_correction = self.heading_pid.compute(inp.guidance.heading_error_deg)
        else:
            self.heading_pid.reset()

        # YOLO directional sign hints (SAGA_DON / SOLA_DON)
        sign_bias = 0.0
        if inp.yolo_active_sign:
            if "SAGA_DON" in inp.yolo_active_sign:
                sign_bias = 30.0
            elif "SOLA_DON" in inp.yolo_active_sign:
                sign_bias = -30.0

        # --- PRIORITY 5: JUNCTION / LARGE HEADING CORRECTION ---
        if has_valid_nav and abs(inp.guidance.heading_error_deg) >= self.junction_heading_thresh_deg:
            turn_base = int(self.base_speed * eff_speed_mult * 0.72)
            # Combine heading PID with subtle vision bias if road is visible
            vision_diff = (inp.vision_left_pwm - inp.vision_right_pwm) / 2.0 if inp.road_detected else 0.0
            combined_corr = (nav_correction * 0.80) + (vision_diff * 0.20) + sign_bias

            left_pwm = self._clamp_turn_pwm(int(turn_base + combined_corr))
            right_pwm = self._clamp_turn_pwm(int(turn_base - combined_corr))
            direction = "SAGA DONUS" if inp.guidance.heading_error_deg > 0 else "SOLA DONUS"
            return ArbiterDecision(
                left_pwm=left_pwm,
                right_pwm=right_pwm,
                action_status=f"NAV {direction} ({inp.guidance.heading_error_deg:+.0f}°)",
                pid_state="CORRECTING",
                steering_angle_deg=max(-45.0, min(45.0, inp.guidance.heading_error_deg)),
                error_codes=errors,
            )

        # --- PRIORITY 6: NORMAL HYBRID LANE + ROUTE FOLLOWING ---
        if inp.road_detected:
            vision_diff = (inp.vision_left_pwm - inp.vision_right_pwm) / 2.0
            vision_base = (inp.vision_left_pwm + inp.vision_right_pwm) / 2.0

            if has_valid_nav:
                w_nav = self.nav_weight * nav_confidence
                w_vis = 1.0 - w_nav
                fused_diff = (w_vis * vision_diff) + (w_nav * nav_correction) + sign_bias
                mode_label = "HIBRIT TAKIP"
            else:
                fused_diff = vision_diff + sign_bias
                mode_label = "SERIT TAKIBI"

            scaled_base = vision_base * eff_speed_mult
            left_pwm = self._clamp_drive_pwm(int(scaled_base + fused_diff))
            right_pwm = self._clamp_drive_pwm(int(scaled_base - fused_diff))

            if eff_speed_mult < 1.0:
                status_text = f"YAVASLA ({inp.yolo_active_sign or 'TERMAL'})"
            else:
                status_text = mode_label

            is_correcting = abs(inp.vision_error_px) > 35 or (
                has_valid_nav and abs(inp.guidance.heading_error_deg) > 12.0
            )
            steer_deg = max(-35.0, min(35.0, (fused_diff / max(1.0, self.base_speed)) * 35.0))
            return ArbiterDecision(
                left_pwm=left_pwm,
                right_pwm=right_pwm,
                action_status=status_text,
                pid_state="CORRECTING" if is_correcting else "STABLE",
                steering_angle_deg=round(steer_deg, 1),
                error_codes=errors,
            )

        # --- PRIORITY 7: VISION LOST SHORT FALLBACK (GPS + COMPASS CREEP) ---
        time_since_road = (
            (now - self._last_road_seen_ts) if self._last_road_seen_ts is not None else self.vision_lost_grace_s + 1.0
        )
        if (
            has_valid_nav
            and inp.sensor is not None
            and inp.sensor.gps.accuracy_m <= 6.5
            and time_since_road <= self.vision_lost_grace_s
        ):
            creep_base = int(self.base_speed * 0.55 * eff_speed_mult)
            left_pwm = self._clamp_turn_pwm(int(creep_base + nav_correction * 0.7))
            right_pwm = self._clamp_turn_pwm(int(creep_base - nav_correction * 0.7))
            errors.append("INFO-205: VISION_LOST_GPS_RECOVERY")
            return ArbiterDecision(
                left_pwm=left_pwm,
                right_pwm=right_pwm,
                action_status="GPS YEDEK SURUS",
                pid_state="CORRECTING",
                steering_angle_deg=max(-35.0, min(35.0, inp.guidance.heading_error_deg)),
                error_codes=errors,
            )

        errors.append("WARN-206: ROAD_MASK_LOST")
        return ArbiterDecision(
            left_pwm=0,
            right_pwm=0,
            action_status="YOL KAYIP (FREN)",
            pid_state="IDLE",
            steering_angle_deg=0.0,
            error_codes=errors,
        )

    def _clamp_drive_pwm(self, val: int) -> int:
        if val <= 0:
            return 0
        return max(self.min_speed, min(self.max_speed, val))

    def _clamp_turn_pwm(self, val: int) -> int:
        # Allow differential counter-rotation or gentle inner-wheel braking during sharp turns
        return max(-self.max_speed, min(self.max_speed, val))
