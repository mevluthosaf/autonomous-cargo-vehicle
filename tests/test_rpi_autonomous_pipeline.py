"""
Automated tests for Raspberry Pi 5 sensor receiver, campus GPS/compass navigator,
hybrid U-Net + YOLO + GPS + Compass decision arbiter, and MQTT command bridge.
"""

import json
import os
import socket
import sys
import time
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANA_DIR = os.path.join(PROJECT_ROOT, "ana_program")
if ANA_DIR not in sys.path:
    sys.path.insert(0, ANA_DIR)

from telemetry_receiver import (
    DeviceTelemetry,
    GpsTelemetry,
    HeadingFuser,
    ImuTelemetry,
    TelemetryClient,
    TelemetrySnapshot,
    normalize_angle_180,
    parse_telemetry_packet,
)
from navigator import CampusMap, DeliveryStatus, MissionNavigator, NavigationGuidance
from decision_arbiter import ArbiterInput, HybridDecisionArbiter
from mqtt_bridge import MqttBridge, MqttConfig


MAP_JSON = os.path.join(ANA_DIR, "data", "selcuk_bisiklet_yollari.json")


def _make_snapshot(
    lat=38.0088009,
    lon=32.5196023,
    has_fix=True,
    accuracy_m=3.0,
    speed_mps=1.5,
    azimuth=90.0,
    fused_heading=90.0,
    pitch=1.0,
    roll=0.5,
    battery_pct=85,
    temp_c=33.0,
) -> TelemetrySnapshot:
    return TelemetrySnapshot(
        ts=int(time.time() * 1000),
        gps=GpsTelemetry(
            lat=lat,
            lon=lon,
            alt=1020.0,
            speed_mps=speed_mps,
            bearing=fused_heading,
            accuracy_m=accuracy_m,
            has_fix=has_fix,
        ),
        imu=ImuTelemetry(
            azimuth=azimuth,
            pitch=pitch,
            roll=roll,
            accel=(0.0, 0.0, 9.8),
            gyro=(0.0, 0.0, 0.0),
        ),
        device=DeviceTelemetry(
            battery_pct=battery_pct,
            temp_c=temp_c,
            charging=True,
        ),
        received_monotonic=time.monotonic(),
        sender=("127.0.0.1", 50000),
        fused_heading_deg=fused_heading,
    )


class TestTelemetryReceiver(unittest.TestCase):
    def test_parse_android_json_and_heading_wraparound_fusion(self):
        payload = json.dumps({
            "ts": 1700000000123,
            "gps": {
                "lat": 38.0123,
                "lon": 32.5145,
                "alt": 1030.5,
                "speed_mps": 2.0,
                "bearing": 4.0,
                "accuracy_m": 3.5,
                "has_fix": True,
            },
            "imu": {
                "azimuth": 356.0,
                "pitch": 1.2,
                "roll": -0.8,
                "accel": [0.1, 0.2, 9.81],
                "gyro": [0.01, -0.02, 0.03],
            },
            "device": {
                "battery_pct": 88,
                "temp_c": 35.4,
                "charging": True,
            },
        }).encode("utf-8")

        snap = parse_telemetry_packet(payload, ("192.168.42.129", 41234))
        self.assertTrue(snap.gps.has_fix)
        self.assertAlmostEqual(snap.gps.speed_kmh, 7.2, places=2)
        self.assertEqual(snap.device.battery_pct, 88)

        # Heading fuser must blend across 356° <-> 4° via North (0°), NOT 180°!
        fuser = HeadingFuser(mounting_offset_deg=0.0)
        fused = fuser.update(snap.gps, snap.imu)
        err_from_north = abs(normalize_angle_180(fused - 0.0))
        self.assertLess(err_from_north, 5.0)

        # Calibration sets mounting offset so current azimuth aligns to true heading
        offset = fuser.calibrate_to_true_heading(90.0)
        self.assertAlmostEqual(offset, 94.0, places=1)

    def test_udp_receive_loop_updates_snapshot_and_stats(self):
        msg = json.dumps({
            "ts": 1001,
            "gps": {"lat": 38.01, "lon": 32.51, "has_fix": True, "accuracy_m": 2.5},
            "imu": {"azimuth": 45.0, "pitch": 0.0, "roll": 0.0},
            "device": {"battery_pct": 90, "temp_c": 30.0, "charging": True},
        }).encode("utf-8")

        class FakeUdpSocket:
            def __init__(self):
                self._sent = False

            def recvfrom(self, _bufsize):
                if not self._sent:
                    self._sent = True
                    return (msg, ("192.168.42.129", 51234))
                raise socket.timeout()

            def close(self):
                pass

        client = TelemetryClient(host="127.0.0.1", port=5005)
        client._sock = FakeUdpSocket()
        client._stop_event.clear()

        import threading
        t = threading.Thread(target=client._receive_loop, daemon=True)
        t.start()
        time.sleep(0.08)
        client._stop_event.set()
        t.join(timeout=1.0)

        snap = client.get_latest()
        self.assertIsNotNone(snap)
        self.assertFalse(client.is_stale(timeout_s=2.0))
        self.assertAlmostEqual(snap.gps.lat, 38.01, places=4)
        self.assertAlmostEqual(snap.fused_heading_deg, 45.0, places=1)
        self.assertEqual(client.get_stats()["packets_received"], 1)


class TestMissionNavigator(unittest.TestCase):
    def setUp(self):
        self.campus_map = CampusMap(MAP_JSON)
        self.nav = MissionNavigator(self.campus_map)

    def test_loads_8_stops_and_56_routes(self):
        self.assertEqual(len(self.campus_map.stations), 8)
        self.assertEqual(len(self.campus_map.routes), 56)

    def test_mission_lifecycle_and_arrival(self):
        ok, _ = self.nav.assign_mission("ktun", "ktun")
        self.assertFalse(ok)

        ok, _ = self.nav.assign_mission("ktun", "gokkusagi")
        self.assertTrue(ok)
        self.assertEqual(self.nav.get_status(), DeliveryStatus.IN_TRANSIT)

        # Simulate starting at waypoint 0 facing away from route
        wp0 = self.nav.waypoints[0]
        g1 = self.nav.update(wp0.lat, wp0.lon, fused_heading_deg=0.0, speed_mps=1.5, has_gps_fix=True, accuracy_m=3.0)
        self.assertTrue(g1.has_active_route)
        self.assertGreater(g1.distance_remaining_m, 100)

        # Walk to destination station -> should trigger ARRIVED and unlock cargo lid
        dest = self.nav.waypoints[-1]
        self.nav.current_wp_idx = len(self.nav.waypoints) - 2
        g_end = self.nav.update(dest.lat, dest.lon, fused_heading_deg=0.0, speed_mps=0.5, has_gps_fix=True, accuracy_m=3.0)
        self.assertTrue(g_end.arrived)
        self.assertEqual(self.nav.get_status(), DeliveryStatus.ARRIVED)
        self.assertFalse(self.nav.cargo_lid_locked)

        # Confirm delivery
        ok, _ = self.nav.confirm_delivery()
        self.assertTrue(ok)
        self.assertEqual(self.nav.get_status(), DeliveryStatus.DELIVERED)
        self.assertTrue(self.nav.cargo_lid_locked)

    def test_estop_preserves_and_restores_status(self):
        self.nav.assign_mission("ktun", "bosna")
        self.nav.set_emergency_stop(True)
        self.assertEqual(self.nav.get_status(), DeliveryStatus.EMERGENCY_STOPPED)
        self.nav.set_emergency_stop(False)
        self.assertEqual(self.nav.get_status(), DeliveryStatus.IN_TRANSIT)


class TestHybridDecisionArbiter(unittest.TestCase):
    def setUp(self):
        self.arbiter = HybridDecisionArbiter(base_speed=150, min_speed=50, max_speed=220)

    def _base_input(self, **overrides) -> ArbiterInput:
        defaults = dict(
            now=100.0,
            road_detected=True,
            vision_error_px=0,
            vision_left_pwm=150,
            vision_right_pwm=150,
            yolo_emergency_stop=False,
            yolo_active_sign=None,
            yolo_speed_multiplier=1.0,
            mission_status=DeliveryStatus.IN_TRANSIT,
            admin_estop=False,
            free_drive=False,
            require_sensor=True,
            sensor=_make_snapshot(),
            sensor_stale=False,
            guidance=NavigationGuidance(
                has_active_route=True,
                target_bearing_deg=90.0,
                heading_error_deg=0.0,
                distance_remaining_m=200,
            ),
        )
        defaults.update(overrides)
        return ArbiterInput(**defaults)

    def test_admin_estop_overrides_everything(self):
        d = self.arbiter.decide(self._base_input(admin_estop=True))
        self.assertEqual((d.left_pwm, d.right_pwm), (0, 0))
        self.assertTrue(d.send_hard_brake)
        self.assertEqual(d.pid_state, "HALTED")

    def test_excessive_tilt_triggers_failsafe(self):
        d = self.arbiter.decide(self._base_input(sensor=_make_snapshot(roll=35.0)))
        self.assertEqual((d.left_pwm, d.right_pwm), (0, 0))
        self.assertTrue(d.send_hard_brake)
        self.assertIn("EGIM", d.action_status)

    def test_stale_sensor_stops_vehicle_when_required(self):
        d = self.arbiter.decide(self._base_input(sensor=None, sensor_stale=True, require_sensor=True))
        self.assertEqual((d.left_pwm, d.right_pwm), (0, 0))
        self.assertIn("SENSOR KOPTU", d.action_status)

    def test_yolo_obstacle_and_stop_sign(self):
        d_obs = self.arbiter.decide(self._base_input(yolo_emergency_stop=True, yolo_active_sign="ENGEL (person)"))
        self.assertEqual((d_obs.left_pwm, d_obs.right_pwm), (0, 0))

        d_dur = self.arbiter.decide(self._base_input(now=110.0, yolo_active_sign="DUR (stop)"))
        self.assertEqual((d_dur.left_pwm, d_dur.right_pwm), (0, 0))
        self.assertIn("DUR LEVHASI", d_dur.action_status)

    def test_mission_gate_stops_when_arrived_or_preparing(self):
        d = self.arbiter.decide(self._base_input(mission_status=DeliveryStatus.ARRIVED))
        self.assertEqual((d.left_pwm, d.right_pwm), (0, 0))
        self.assertIn("HEDEFE ULASTI", d.action_status)

    def test_junction_heading_error_turns_right_and_left(self):
        # Need to turn +45° right -> left motor MUST be faster than right motor
        d_right = self.arbiter.decide(self._base_input(
            guidance=NavigationGuidance(has_active_route=True, heading_error_deg=45.0, distance_remaining_m=100)
        ))
        self.assertGreater(d_right.left_pwm, d_right.right_pwm)
        self.assertIn("SAGA DONUS", d_right.action_status)

        # Need to turn -45° left -> right motor MUST be faster than left motor
        d_left = self.arbiter.decide(self._base_input(
            now=100.2,
            guidance=NavigationGuidance(has_active_route=True, heading_error_deg=-45.0, distance_remaining_m=100)
        ))
        self.assertGreater(d_left.right_pwm, d_left.left_pwm)
        self.assertIn("SOLA DONUS", d_left.action_status)

    def test_hybrid_fusion_blends_vision_and_compass(self):
        # Vision centered (150/150) + slight right heading error (+15°) -> slight right bias
        d = self.arbiter.decide(self._base_input(
            guidance=NavigationGuidance(has_active_route=True, heading_error_deg=15.0, distance_remaining_m=150)
        ))
        self.assertEqual(d.action_status, "HIBRIT TAKIP")
        self.assertGreater(d.left_pwm, d.right_pwm)

    def test_vision_lost_grace_then_brake(self):
        # First see road at t=100.0
        self.arbiter.decide(self._base_input(now=100.0, road_detected=True))
        # Lose road at t=100.5 -> brief GPS recovery creep
        d_recover = self.arbiter.decide(self._base_input(now=100.5, road_detected=False))
        self.assertEqual(d_recover.action_status, "GPS YEDEK SURUS")
        self.assertGreater(d_recover.left_pwm, 0)
        # Still lost at t=103.5 (>2s grace) -> brake!
        d_brake = self.arbiter.decide(self._base_input(now=103.5, road_detected=False))
        self.assertEqual((d_brake.left_pwm, d_brake.right_pwm), (0, 0))
        self.assertIn("YOL KAYIP", d_brake.action_status)


class TestMqttBridgeRouting(unittest.TestCase):
    def test_command_dispatch_and_ack(self):
        published = []

        class FakeClient:
            def publish(self, topic, payload, qos=0, retain=False):
                published.append((topic, json.loads(payload), qos, retain))

        class FakeMsg:
            def __init__(self, topic, data):
                self.topic = topic
                self.payload = json.dumps(data).encode("utf-8")

        events = []
        bridge = MqttBridge(
            config=MqttConfig(vehicle_id="test-01"),
            on_assign_mission=lambda s, e: (events.append(("assign", s, e)) or True, "ok"),
            on_confirm_delivery=lambda: (events.append(("confirm",)) or True, "confirmed"),
            on_estop=lambda a: (events.append(("estop", a)) or True, "stopped"),
        )
        bridge._client = FakeClient()

        prefix = bridge.config.prefix
        bridge._on_message(None, None, FakeMsg(f"{prefix}/cmd/assign_mission", {
            "start_station_id": "ktun",
            "end_station_id": "bosna",
            "cmd_id": "c1",
        }))
        bridge._on_message(None, None, FakeMsg(f"{prefix}/cmd/estop", {"active": True, "cmd_id": "c2"}))
        bridge._on_message(None, None, FakeMsg(f"{prefix}/cmd/confirm_delivery", {"cmd_id": "c3"}))

        self.assertEqual(events, [("assign", "ktun", "bosna"), ("estop", True), ("confirm",)])
        self.assertEqual(len(published), 3)
        self.assertEqual(published[0][0], f"{prefix}/cmd/ack")
        self.assertEqual(published[0][1]["cmd_id"], "c1")
        self.assertTrue(published[0][1]["ok"])


if __name__ == "__main__":
    unittest.main()
