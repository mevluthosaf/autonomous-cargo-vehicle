"""
Campus Route & Waypoint Navigation Engine for Raspberry Pi 5.

Loads `selcuk_bisiklet_yollari.json` (shared with `AutonomusCargoApp`), manages
active delivery missions, computes Pure Pursuit lookahead bearings, signed
heading errors, cross-track errors, remaining distances, ETAs, and arrival state.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
import random
import threading
import time
from typing import Dict, List, Optional, Tuple

from telemetry_receiver import normalize_angle_180, normalize_angle_360


EARTH_RADIUS_M = 6371000.0


class DeliveryStatus:
    PREPARING = "PREPARING"
    IN_TRANSIT = "IN_TRANSIT"
    ARRIVED = "ARRIVED"
    DELIVERED = "DELIVERED"
    EMERGENCY_STOPPED = "EMERGENCY_STOPPED"


@dataclass(frozen=True)
class GeoPoint:
    lat: float
    lon: float
    label: str = ""


@dataclass(frozen=True)
class CampusStation:
    id: str
    name: str
    lat: float
    lon: float

    @property
    def point(self) -> GeoPoint:
        return GeoPoint(lat=self.lat, lon=self.lon, label=self.name)


@dataclass
class NavigationGuidance:
    has_active_route: bool = False
    target_bearing_deg: float = 0.0
    heading_error_deg: float = 0.0
    distance_to_next_wp_m: float = 0.0
    distance_remaining_m: int = 0
    cross_track_error_m: float = 0.0
    progress_fraction: float = 0.0
    eta_seconds: int = 0
    current_waypoint_index: int = 0
    total_waypoints: int = 0
    maneuver_hint: str = "IDLE"  # IDLE, STRAIGHT, SLIGHT_RIGHT, TURN_RIGHT, SLIGHT_LEFT, TURN_LEFT, ARRIVED
    arrived: bool = False


def haversine_meters(a: GeoPoint, b: GeoPoint) -> float:
    d_lat = math.radians(b.lat - a.lat)
    d_lon = math.radians(b.lon - a.lon)
    lat1 = math.radians(a.lat)
    lat2 = math.radians(b.lat)
    h = (
        math.sin(d_lat / 2.0) ** 2
        + math.cos(lat1) * math.cos(lat2) * (math.sin(d_lon / 2.0) ** 2)
    )
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(h), math.sqrt(max(0.0, 1.0 - h)))


def bearing_degrees(src: GeoPoint, dst: GeoPoint) -> float:
    lat1 = math.radians(src.lat)
    lat2 = math.radians(dst.lat)
    d_lon = math.radians(dst.lon - src.lon)
    y = math.sin(d_lon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lon)
    return normalize_angle_360(math.degrees(math.atan2(y, x)))


def cross_track_error_meters(pos: GeoPoint, seg_start: GeoPoint, seg_end: GeoPoint) -> float:
    """
    Signed perpendicular distance in meters from `pos` to the line segment
    `seg_start -> seg_end`. Positive means vehicle is to the RIGHT of path.
    """
    dist_start_pos = haversine_meters(seg_start, pos)
    if dist_start_pos < 0.05:
        return 0.0
    brng_path = math.radians(bearing_degrees(seg_start, seg_end))
    brng_pos = math.radians(bearing_degrees(seg_start, pos))
    ang_dist = dist_start_pos / EARTH_RADIUS_M
    xte = math.asin(max(-1.0, min(1.0, math.sin(ang_dist) * math.sin(brng_pos - brng_path))))
    return xte * EARTH_RADIUS_M


def interpolate_polyline(waypoints: List[GeoPoint], max_step_m: float = 8.0) -> List[GeoPoint]:
    if len(waypoints) < 2:
        return list(waypoints)
    result: List[GeoPoint] = [waypoints[0]]
    for i in range(len(waypoints) - 1):
        p1 = waypoints[i]
        p2 = waypoints[i + 1]
        dist = haversine_meters(p1, p2)
        steps = max(1, int(round(dist / max_step_m)))
        for s in range(1, steps + 1):
            t = s / float(steps)
            result.append(
                GeoPoint(
                    lat=p1.lat + (p2.lat - p1.lat) * t,
                    lon=p1.lon + (p2.lon - p1.lon) * t,
                )
            )
    return result


class CampusMap:
    """Loads Selcuk University bike-path stations and precomputed routes."""

    def __init__(self, json_path: str) -> None:
        if not os.path.exists(json_path):
            raise FileNotFoundError(f"Campus map JSON not found: {json_path}")

        with open(json_path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        self.stations: Dict[str, CampusStation] = {}
        self.station_list: List[CampusStation] = []
        for s in raw.get("stops", []):
            st = CampusStation(
                id=str(s["id"]),
                name=str(s["name"]),
                lat=float(s["lat"]),
                lon=float(s["lon"]),
            )
            self.stations[st.id] = st
            self.station_list.append(st)

        self.routes: Dict[str, List[GeoPoint]] = {}
        for key, pts in (raw.get("routes") or {}).items():
            parsed: List[GeoPoint] = []
            for p in pts:
                pt = GeoPoint(lat=float(p["lat"]), lon=float(p["lon"]))
                if not parsed or abs(parsed[-1].lat - pt.lat) > 1e-7 or abs(parsed[-1].lon - pt.lon) > 1e-7:
                    parsed.append(pt)
            if len(parsed) >= 2:
                self.routes[key] = parsed

    def resolve_route(self, start_id: str, end_id: str, max_step_m: float = 8.0) -> List[GeoPoint]:
        if start_id not in self.stations or end_id not in self.stations:
            raise ValueError(f"Unknown station ID(s): {start_id} -> {end_id}")
        key = f"{start_id}->{end_id}"
        rev_key = f"{end_id}->{start_id}"
        if key in self.routes:
            raw_pts = self.routes[key]
        elif rev_key in self.routes:
            raw_pts = list(reversed(self.routes[rev_key]))
        else:
            raw_pts = [self.stations[start_id].point, self.stations[end_id].point]
        return interpolate_polyline(raw_pts, max_step_m=max_step_m)


class HeadingPIDController:
    """
    Converts signed heading error in degrees (-180..+180) into differential
    steering PWM offset (positive = turn right, negative = turn left).
    """

    def __init__(
        self,
        kp: float = 1.8,
        ki: float = 0.02,
        kd: float = 0.35,
        max_output: float = 110.0,
        windup_limit: float = 40.0,
    ) -> None:
        self.kp = kp
        self.ki = ki
        self.kd = kd
        self.max_output = max_output
        self.windup_limit = windup_limit
        self._integral = 0.0
        self._prev_error = 0.0
        self._last_time: Optional[float] = None

    def compute(self, heading_error_deg: float) -> float:
        now = time.monotonic()
        dt = 0.1 if self._last_time is None else max(0.02, min(0.5, now - self._last_time))
        self._last_time = now

        p = self.kp * heading_error_deg
        self._integral = max(
            -self.windup_limit,
            min(self.windup_limit, self._integral + heading_error_deg * dt),
        )
        i = self.ki * self._integral
        d = self.kd * ((heading_error_deg - self._prev_error) / dt)
        self._prev_error = heading_error_deg

        out = p + i + d
        return max(-self.max_output, min(self.max_output, out))

    def reset(self) -> None:
        self._integral = 0.0
        self._prev_error = 0.0
        self._last_time = None


class MissionNavigator:
    """
    Thread-safe mission state machine + GPS/Compass Pure Pursuit navigator.
    """

    def __init__(
        self,
        campus_map: CampusMap,
        waypoint_reach_radius_m: float = 4.5,
        arrival_radius_m: float = 5.0,
        lookahead_m: float = 8.0,
        nominal_speed_mps: float = 1.8,
    ) -> None:
        self.campus_map = campus_map
        self.waypoint_reach_radius_m = waypoint_reach_radius_m
        self.arrival_radius_m = arrival_radius_m
        self.lookahead_m = lookahead_m
        self.nominal_speed_mps = nominal_speed_mps
        self.heading_pid = HeadingPIDController()

        self._lock = threading.Lock()
        self.mission_id: str = "IDLE-000"
        self.start_station: CampusStation = campus_map.stations.get("ktun") or campus_map.station_list[0]
        self.end_station: CampusStation = (
            campus_map.stations.get("ataturk_yurtlari")
            or campus_map.station_list[min(1, len(campus_map.station_list) - 1)]
        )
        self.waypoints: List[GeoPoint] = campus_map.resolve_route(self.start_station.id, self.end_station.id)
        self.current_wp_idx: int = 0
        self.status: str = DeliveryStatus.PREPARING
        self.pre_estop_status: str = DeliveryStatus.PREPARING
        self.cargo_lid_locked: bool = True
        self.guidance: NavigationGuidance = NavigationGuidance(
            has_active_route=False,
            distance_remaining_m=self._remaining_distance_locked(0),
            total_waypoints=len(self.waypoints),
            eta_seconds=int(self._remaining_distance_locked(0) / max(0.5, self.nominal_speed_mps)),
        )

    def assign_mission(self, start_station_id: str, end_station_id: str) -> Tuple[bool, str]:
        if start_station_id == end_station_id:
            return False, "Baslangic (A) ve Hedef (B) duragi ayni olamaz."
        if start_station_id not in self.campus_map.stations:
            return False, f"Bilinmeyen baslangic duragi: {start_station_id}"
        if end_station_id not in self.campus_map.stations:
            return False, f"Bilinmeyen hedef duragi: {end_station_id}"

        route = self.campus_map.resolve_route(start_station_id, end_station_id, max_step_m=8.0)
        with self._lock:
            self.mission_id = f"SLCK-{random.randint(100, 999)}"
            self.start_station = self.campus_map.stations[start_station_id]
            self.end_station = self.campus_map.stations[end_station_id]
            self.waypoints = route
            self.current_wp_idx = 0
            self.status = DeliveryStatus.IN_TRANSIT
            self.pre_estop_status = DeliveryStatus.IN_TRANSIT
            self.cargo_lid_locked = True
            self.heading_pid.reset()

            rem = self._remaining_distance_locked(0)
            self.guidance = NavigationGuidance(
                has_active_route=True,
                distance_remaining_m=rem,
                current_waypoint_index=0,
                total_waypoints=len(route),
                eta_seconds=int(rem / max(0.5, self.nominal_speed_mps)),
                maneuver_hint="STRAIGHT",
            )
            return True, f"Gorev baslatildi ({self.mission_id}): {self.start_station.name} -> {self.end_station.name}"

    def confirm_delivery(self) -> Tuple[bool, str]:
        with self._lock:
            if self.status != DeliveryStatus.ARRIVED:
                return False, "Arac henuz hedef teslimat noktasina ulasmadi."
            self.status = DeliveryStatus.DELIVERED
            self.cargo_lid_locked = True
            self.guidance.progress_fraction = 1.0
            self.guidance.eta_seconds = 0
            self.guidance.distance_remaining_m = 0
            self.guidance.maneuver_hint = "IDLE"
            self.heading_pid.reset()
            return True, f"Teslimat onaylandi ({self.mission_id})."

    def set_emergency_stop(self, active: bool) -> Tuple[bool, str]:
        with self._lock:
            if active:
                if self.status != DeliveryStatus.EMERGENCY_STOPPED:
                    self.pre_estop_status = self.status
                self.status = DeliveryStatus.EMERGENCY_STOPPED
                self.heading_pid.reset()
                return True, "ACIL DURUM (E-STOP) AKTIF."
            else:
                if self.status == DeliveryStatus.EMERGENCY_STOPPED:
                    if self.current_wp_idx >= len(self.waypoints) - 1:
                        self.status = DeliveryStatus.ARRIVED
                    else:
                        self.status = self.pre_estop_status
                self.heading_pid.reset()
                return True, f"E-Stop kaldirildi. Durum: {self.status}"

    def update(
        self,
        lat: float,
        lon: float,
        fused_heading_deg: float,
        speed_mps: float,
        has_gps_fix: bool,
        accuracy_m: float,
    ) -> NavigationGuidance:
        """
        Advance route state using current GPS position & fused compass heading.
        Returns updated NavigationGuidance snapshot.
        """
        with self._lock:
            if self.status != DeliveryStatus.IN_TRANSIT or not self.waypoints:
                self.guidance.has_active_route = False
                return NavigationGuidance(**self.guidance.__dict__)

            if not has_gps_fix:
                # Keep last known route metrics, mark no active GPS guidance update
                self.guidance.has_active_route = False
                return NavigationGuidance(**self.guidance.__dict__)

            pos = GeoPoint(lat=lat, lon=lon)
            last_idx = len(self.waypoints) - 1

            # Snap forward if vehicle has already passed upcoming waypoints within a local window
            search_end = min(last_idx, self.current_wp_idx + 8)
            closest_idx = self.current_wp_idx
            closest_dist = haversine_meters(pos, self.waypoints[closest_idx])
            for idx in range(self.current_wp_idx + 1, search_end + 1):
                d = haversine_meters(pos, self.waypoints[idx])
                if d < closest_dist:
                    closest_dist = d
                    closest_idx = idx
            if closest_idx > self.current_wp_idx and closest_dist < max(12.0, accuracy_m * 1.5):
                self.current_wp_idx = closest_idx

            # Advance waypoint when inside reach radius
            reach_r = max(self.waypoint_reach_radius_m, min(8.0, accuracy_m * 0.75))
            while self.current_wp_idx < last_idx:
                d_wp = haversine_meters(pos, self.waypoints[self.current_wp_idx])
                if d_wp <= reach_r:
                    self.current_wp_idx += 1
                else:
                    break

            # Check arrival at destination station
            dist_to_end = haversine_meters(pos, self.waypoints[last_idx])
            if self.current_wp_idx >= last_idx and dist_to_end <= max(self.arrival_radius_m, min(8.0, accuracy_m)):
                self.status = DeliveryStatus.ARRIVED
                self.cargo_lid_locked = False
                self.heading_pid.reset()
                self.guidance = NavigationGuidance(
                    has_active_route=False,
                    target_bearing_deg=fused_heading_deg,
                    heading_error_deg=0.0,
                    distance_to_next_wp_m=0.0,
                    distance_remaining_m=0,
                    cross_track_error_m=0.0,
                    progress_fraction=1.0,
                    eta_seconds=0,
                    current_waypoint_index=last_idx,
                    total_waypoints=len(self.waypoints),
                    maneuver_hint="ARRIVED",
                    arrived=True,
                )
                return NavigationGuidance(**self.guidance.__dict__)

            # Pure Pursuit lookahead point selection
            lookahead_pt = self._select_lookahead_point_locked(pos)
            target_brng = bearing_degrees(pos, lookahead_pt)
            heading_err = normalize_angle_180(target_brng - fused_heading_deg)

            # Signed cross-track error relative to current route segment
            seg_a_idx = max(0, self.current_wp_idx - 1)
            seg_b_idx = min(last_idx, seg_a_idx + 1)
            cte_m = cross_track_error_meters(pos, self.waypoints[seg_a_idx], self.waypoints[seg_b_idx])

            dist_next = haversine_meters(pos, self.waypoints[self.current_wp_idx])
            rem_m = int(round(dist_next + self._remaining_distance_locked(self.current_wp_idx)))
            total_steps = max(1, last_idx)
            progress = max(0.0, min(1.0, self.current_wp_idx / float(total_steps)))
            eff_speed = max(0.8, speed_mps) if speed_mps > 0.3 else self.nominal_speed_mps
            eta_s = int(round(rem_m / eff_speed))

            abs_err = abs(heading_err)
            if abs_err <= 10.0:
                hint = "STRAIGHT"
            elif heading_err > 28.0:
                hint = "TURN_RIGHT"
            elif heading_err > 10.0:
                hint = "SLIGHT_RIGHT"
            elif heading_err < -28.0:
                hint = "TURN_LEFT"
            else:
                hint = "SLIGHT_LEFT"

            self.guidance = NavigationGuidance(
                has_active_route=True,
                target_bearing_deg=target_brng,
                heading_error_deg=heading_err,
                distance_to_next_wp_m=dist_next,
                distance_remaining_m=rem_m,
                cross_track_error_m=cte_m,
                progress_fraction=progress,
                eta_seconds=eta_s,
                current_waypoint_index=self.current_wp_idx,
                total_waypoints=len(self.waypoints),
                maneuver_hint=hint,
                arrived=False,
            )
            return NavigationGuidance(**self.guidance.__dict__)

    def get_mission_payload(self) -> Dict[str, object]:
        """Serialize active mission in the exact schema expected by AutonomusCargoApp."""
        with self._lock:
            return {
                "mission_id": self.mission_id,
                "start_station_id": self.start_station.id,
                "start_station_name": self.start_station.name,
                "end_station_id": self.end_station.id,
                "end_station_name": self.end_station.name,
                "current_waypoint_index": self.current_wp_idx,
                "total_waypoints": len(self.waypoints),
                "status": self.status,
                "eta_seconds": self.guidance.eta_seconds,
                "progress_fraction": round(self.guidance.progress_fraction, 3),
                "distance_remaining_meters": self.guidance.distance_remaining_m,
                "maneuver_hint": self.guidance.maneuver_hint,
                "cargo_lid_locked": self.cargo_lid_locked,
            }

    def get_status(self) -> str:
        with self._lock:
            return self.status

    def _select_lookahead_point_locked(self, pos: GeoPoint) -> GeoPoint:
        last_idx = len(self.waypoints) - 1
        for idx in range(self.current_wp_idx, last_idx + 1):
            if haversine_meters(pos, self.waypoints[idx]) >= self.lookahead_m:
                return self.waypoints[idx]
        return self.waypoints[last_idx]

    def _remaining_distance_locked(self, from_idx: int) -> int:
        if from_idx >= len(self.waypoints) - 1:
            return 0
        total = 0.0
        for i in range(from_idx, len(self.waypoints) - 1):
            total += haversine_meters(self.waypoints[i], self.waypoints[i + 1])
        return int(round(total))
