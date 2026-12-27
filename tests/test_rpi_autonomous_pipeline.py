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
from motor_safety import (
    HARD_MAX_PWM,
    MotorConfig,
    apply_motor_safety,
    format_motor_packet,
    load_motor_config,
    save_motor_config,
)
from gamepad_controller import ControlMode, GamepadController, SPEED_TIER_NORMAL, SPEED_TIER_SLOW
from display_ui import DisplayMode, DualDisplayManager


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

    def test_tilted_phone_pitch_roll_offset_prevents_false_tilt_failsafe(self):
        # Phone mounted tilted at -15.0° pitch, -0.1° roll on flat ground.
        # Simulate a -15° real downhill ramp -> raw pitch = -30.0° (exceeds 28° without offset!)
        msg_ramp = json.dumps({
            "ts": 2001,
            "gps": {"lat": 38.01, "lon": 32.51, "has_fix": True, "accuracy_m": 3.0},
            "imu": {"azimuth": 90.0, "pitch": -30.0, "roll": -0.1},
            "device": {"battery_pct": 85, "temp_c": 32.0, "charging": True},
        }).encode("utf-8")
        # Simulate a dangerous -31° real slope -> raw pitch = -46.0°
        msg_danger = json.dumps({
            "ts": 2002,
            "gps": {"lat": 38.01, "lon": 32.51, "has_fix": True, "accuracy_m": 3.0},
            "imu": {"azimuth": 90.0, "pitch": -46.0, "roll": -0.1},
            "device": {"battery_pct": 85, "temp_c": 32.0, "charging": True},
        }).encode("utf-8")

        class FakeUdpSocket:
            def __init__(self, packets):
                self._packets = list(packets)

            def recvfrom(self, _bufsize):
                if self._packets:
                    return (self._packets.pop(0), ("192.168.42.129", 51234))
                raise socket.timeout()

            def close(self):
                pass

        import threading
        client = TelemetryClient(host="127.0.0.1", port=5005, pitch_offset_deg=-15.0, roll_offset_deg=-0.1)
        client._sock = FakeUdpSocket([msg_ramp])
        client._stop_event.clear()
        t = threading.Thread(target=client._receive_loop, daemon=True)
        t.start()
        time.sleep(0.06)
        client._stop_event.set()
        t.join(timeout=1.0)

        snap_ramp = client.get_latest()
        self.assertIsNotNone(snap_ramp)
        self.assertAlmostEqual(snap_ramp.imu.pitch, -15.0, places=1)
        self.assertAlmostEqual(snap_ramp.imu.roll, 0.0, places=1)

        # Arbiter MUST NOT false-trigger on -15° true slope
        arb = HybridDecisionArbiter()
        d_ok = arb.decide(
            ArbiterInput(
                now=10.0, road_detected=True, vision_error_px=0, vision_left_pwm=120, vision_right_pwm=120,
                yolo_emergency_stop=False, yolo_active_sign=None, yolo_speed_multiplier=1.0,
                mission_status=DeliveryStatus.IN_TRANSIT, admin_estop=False, free_drive=True,
                require_sensor=True, sensor=snap_ramp, sensor_stale=False,
                guidance=NavigationGuidance(has_active_route=False),
            )
        )
        self.assertGreater(d_ok.left_pwm, 0)

        # Now feed dangerous -46° raw (-31° true) -> MUST trigger tilt failsafe
        client._sock = FakeUdpSocket([msg_danger])
        client._stop_event.clear()
        t2 = threading.Thread(target=client._receive_loop, daemon=True)
        t2.start()
        time.sleep(0.06)
        client._stop_event.set()
        t2.join(timeout=1.0)

        snap_danger = client.get_latest()
        self.assertAlmostEqual(snap_danger.imu.pitch, -31.0, places=1)
        d_stop = arb.decide(
            ArbiterInput(
                now=11.0, road_detected=True, vision_error_px=0, vision_left_pwm=120, vision_right_pwm=120,
                yolo_emergency_stop=False, yolo_active_sign=None, yolo_speed_multiplier=1.0,
                mission_status=DeliveryStatus.IN_TRANSIT, admin_estop=False, free_drive=True,
                require_sensor=True, sensor=snap_danger, sensor_stale=False,
                guidance=NavigationGuidance(has_active_route=False),
            )
        )
        self.assertEqual((d_stop.left_pwm, d_stop.right_pwm), (0, 0))
        self.assertIn("EGIM", d_stop.action_status)

        # calibrate_level captures latest raw pitch/roll
        new_p, new_r = client.calibrate_level()
        self.assertAlmostEqual(new_p, -46.0, places=1)
        self.assertAlmostEqual(new_r, -0.1, places=1)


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


class TestMotorSafety(unittest.TestCase):
    def test_hard_pwm_cap_cannot_be_exceeded(self):
        cfg = MotorConfig(max_pwm=255)
        self.assertEqual(cfg.max_pwm, HARD_MAX_PWM)
        self.assertEqual(apply_motor_safety(255, -255, cfg), (HARD_MAX_PWM, -HARD_MAX_PWM))
        self.assertEqual(apply_motor_safety(999, -999, MotorConfig()), (HARD_MAX_PWM, -HARD_MAX_PWM))

    def test_polarity_invert_and_channel_swap(self):
        self.assertEqual(apply_motor_safety(100, 80, MotorConfig(invert_left=True)), (-100, 80))
        self.assertEqual(apply_motor_safety(100, 80, MotorConfig(invert_right=True)), (100, -80))
        self.assertEqual(apply_motor_safety(100, 80, MotorConfig(swap_left_right=True)), (80, 100))
        # Swap then invert left (physical channel A): logical (100, 80) -> swap (80, 100) -> inv_A (-80, 100)
        self.assertEqual(
            apply_motor_safety(100, 80, MotorConfig(swap_left_right=True, invert_left=True)),
            (-80, 100),
        )

    def test_format_motor_packet_and_hard_brake(self):
        self.assertEqual(format_motor_packet(250, -250, hard_brake=False), f"<{HARD_MAX_PWM},-{HARD_MAX_PWM}>\n")
        self.assertEqual(
            format_motor_packet(100, 100, hard_brake=False, manual_mode=True),
            "M<100,100>\n",
        )
        self.assertEqual(
            format_motor_packet(100, 100, hard_brake=False, manual_mode=False),
            "A<100,100>\n",
        )
        self.assertEqual(format_motor_packet(250, -250, hard_brake=True), "B<0,0>\n")

    def test_config_save_load_roundtrip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "motor_config.json")
            orig = MotorConfig(invert_left=True, invert_right=False, swap_left_right=True, max_pwm=255, gamepad_profile="playstation")
            save_motor_config(orig, path)
            loaded = load_motor_config(path)
            self.assertTrue(loaded.invert_left)
            self.assertFalse(loaded.invert_right)
            self.assertTrue(loaded.swap_left_right)
            self.assertEqual(loaded.max_pwm, HARD_MAX_PWM)
            self.assertEqual(loaded.gamepad_profile, "playstation")


class TestGamepadController(unittest.TestCase):
    def setUp(self):
        self.pad = GamepadController(profile_name="standard", initial_mode=ControlMode.MANUAL, max_pwm=HARD_MAX_PWM)
        self.pad._set_connected(True)

    def test_starts_in_manual_and_deadzone_zero(self):
        snap = self.pad.get_snapshot()
        self.assertEqual(snap.mode, ControlMode.MANUAL)
        # Uninitialized trigger init=0.0 MUST stay at 0 PWM (never half throttle!)
        self.pad.handle_axis_event(5, 0.0, is_init=True)  # RT init quirk
        self.pad.handle_axis_event(2, 0.0, is_init=True)  # LT init quirk
        self.pad.handle_axis_event(0, -0.05)              # Steering inside deadzone
        snap = self.pad.get_snapshot()
        self.assertEqual((snap.manual_left_pwm, snap.manual_right_pwm), (0, 0))

    def test_manual_arcade_drive_and_speed_tiers(self):
        # Resting triggers (-1.0 on Linux js0) -> 0 PWM
        self.pad.handle_axis_event(5, -1.0, is_init=True)  # RT released
        self.pad.handle_axis_event(2, -1.0, is_init=True)  # LT released
        self.assertEqual(
            (self.pad.get_snapshot().manual_left_pwm, self.pad.get_snapshot().manual_right_pwm),
            (0, 0),
        )

        # RT full press (+1.0) -> forward
        self.pad.handle_axis_event(5, 1.0)
        self.pad.handle_axis_event(0, 0.0)
        snap_norm = self.pad.get_snapshot()
        self.assertEqual(snap_norm.speed_tier, "NORMAL")
        self.assertEqual(snap_norm.manual_left_pwm, snap_norm.manual_right_pwm)
        self.assertGreater(snap_norm.manual_left_pwm, 0)
        self.assertLessEqual(snap_norm.manual_left_pwm, SPEED_TIER_NORMAL)

        # Release RT, press LT full (+1.0) -> reverse
        self.pad.handle_axis_event(5, -1.0)
        self.pad.handle_axis_event(2, 1.0)
        snap_rev = self.pad.get_snapshot()
        self.assertLess(snap_rev.manual_left_pwm, 0)
        self.assertEqual(snap_rev.manual_left_pwm, snap_rev.manual_right_pwm)

        # Release LT, press RT + steer right (X=+1.0 -> left > right)
        self.pad.handle_axis_event(2, -1.0)
        self.pad.handle_axis_event(5, 0.6)
        self.pad.handle_axis_event(0, 1.0)
        snap_right = self.pad.get_snapshot()
        self.assertGreater(snap_right.manual_left_pwm, snap_right.manual_right_pwm)

        # Steer left (X=-1.0 -> right > left)
        self.pad.handle_axis_event(0, -1.0)
        snap_left = self.pad.get_snapshot()
        self.assertGreater(snap_left.manual_right_pwm, snap_left.manual_left_pwm)

        # Slow tier (LB = button 4) with RT full
        self.pad.handle_axis_event(5, 1.0)
        self.pad.handle_axis_event(0, 0.0)
        self.pad.handle_button_event(4, True)
        snap_slow = self.pad.get_snapshot()
        self.assertEqual(snap_slow.speed_tier, "YAVAS")
        self.assertLessEqual(abs(snap_slow.manual_left_pwm), SPEED_TIER_SLOW)
        self.pad.handle_button_event(4, False)

        # Fast tier (RB = button 5) MUST still never exceed HARD_MAX_PWM (175)
        self.pad.handle_button_event(5, True)
        snap_fast = self.pad.get_snapshot()
        self.assertEqual(snap_fast.speed_tier, "HIZLI")
        self.assertEqual(snap_fast.manual_left_pwm, HARD_MAX_PWM)
        self.assertLess(snap_fast.manual_left_pwm, 255)

    def test_init_events_do_not_trigger_mode_changes(self):
        self.pad.handle_button_event(1, True, is_init=True)  # B (estop) init
        self.pad.handle_button_event(3, True, is_init=True)  # Y (toggle auto) init
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.MANUAL)

    def test_mode_toggle_estop_latch_and_safe_reset(self):
        # Toggle MANUAL -> AUTONOMOUS via Y (3)
        self.pad.handle_button_event(3, True)
        self.pad.handle_button_event(3, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.AUTONOMOUS)

        # Stop auto via A (0) -> MANUAL
        self.pad.handle_button_event(0, True)
        self.pad.handle_button_event(0, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.MANUAL)

        # Re-enter AUTONOMOUS via Start (7)
        self.pad.handle_button_event(7, True)
        self.pad.handle_button_event(7, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.AUTONOMOUS)

        # Emergency stop during autonomous via B (1)
        self.pad.handle_button_event(1, True)
        self.pad.handle_button_event(1, False)
        snap_estop = self.pad.get_snapshot()
        self.assertEqual(snap_estop.mode, ControlMode.ESTOP)
        self.assertEqual((snap_estop.manual_left_pwm, snap_estop.manual_right_pwm), (0, 0))

        # Latched: pressing Start (7) or Y (3) must NOT leave ESTOP
        self.pad.handle_button_event(7, True)
        self.pad.handle_button_event(7, False)
        self.pad.handle_button_event(3, True)
        self.pad.handle_button_event(3, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.ESTOP)

        # Safe clear: refuse while RT is held
        self.pad.handle_axis_event(5, 0.8)
        self.pad.handle_button_event(2, True)  # X (clear estop)
        self.pad.handle_button_event(2, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.ESTOP)

        # Release RT (-1.0) and press X -> exits ESTOP into MANUAL (never straight to AUTONOMOUS)
        self.pad.handle_axis_event(5, -1.0)
        self.pad.handle_button_event(2, True)
        self.pad.handle_button_event(2, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.MANUAL)

    def test_disconnect_triggers_estop(self):
        self.pad.handle_button_event(3, True)  # AUTONOMOUS
        self.pad.handle_button_event(3, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.AUTONOMOUS)
        self.pad.handle_disconnect()
        snap = self.pad.get_snapshot()
        self.assertFalse(snap.connected)
        self.assertEqual(snap.mode, ControlMode.ESTOP)
        self.assertEqual((snap.manual_left_pwm, snap.manual_right_pwm), (0, 0))

    def test_ui_toggle_button_works_in_all_modes_and_ignores_init(self):
        # Init events must never toggle UI
        self.pad.handle_button_event(6, True, is_init=True)
        self.pad.handle_button_event(10, True, is_init=True)
        self.assertEqual(self.pad.get_snapshot().ui_toggle_count, 0)
        # Release held init buttons so subsequent real presses are rising edges
        self.pad.handle_button_event(6, False)
        self.pad.handle_button_event(10, False)

        # MANUAL: Back/View (6)
        self.pad.handle_button_event(6, True)
        self.pad.handle_button_event(6, False)
        self.assertEqual(self.pad.get_snapshot().ui_toggle_count, 1)

        # AUTONOMOUS: R3 (10)
        self.pad.handle_button_event(3, True)
        self.pad.handle_button_event(3, False)
        self.pad.handle_button_event(10, True)
        self.pad.handle_button_event(10, False)
        self.assertEqual(self.pad.get_snapshot().ui_toggle_count, 2)

        # ESTOP: Back/View (6) still toggles UI while keeping ESTOP latched
        self.pad.handle_button_event(1, True)
        self.pad.handle_button_event(1, False)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.ESTOP)
        self.pad.handle_button_event(6, True)
        self.pad.handle_button_event(6, False)
        self.assertEqual(self.pad.get_snapshot().ui_toggle_count, 3)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.ESTOP)

    def test_sensor_sync_button_works_in_all_modes_and_ignores_init(self):
        self.pad.handle_button_event(9, True, is_init=True)
        self.assertEqual(self.pad.get_snapshot().sensor_sync_count, 0)
        self.pad.handle_button_event(9, False)

        # MANUAL: L3 (BTN 9)
        self.pad.handle_button_event(9, True)
        self.pad.handle_button_event(9, False)
        self.assertEqual(self.pad.get_snapshot().sensor_sync_count, 1)

        # ESTOP: L3 still triggers sensor sync without clearing E-Stop
        self.pad.handle_button_event(1, True)
        self.pad.handle_button_event(1, False)
        self.pad.handle_button_event(9, True)
        self.pad.handle_button_event(9, False)
        self.assertEqual(self.pad.get_snapshot().sensor_sync_count, 2)
        self.assertEqual(self.pad.get_snapshot().mode, ControlMode.ESTOP)

    def test_dpad_adjusts_max_pwm_and_scales_slow_normal_fast_proportionally(self):
        from gamepad_controller import SLOW_TIER_RATIO, NORMAL_TIER_RATIO

        # Start at default HARD_MAX_PWM (215)
        self.assertEqual(self.pad.get_snapshot().current_max_pwm, HARD_MAX_PWM)

        # D-Pad UP at ceiling must stay <= HARD_MAX_PWM (never full 255 power!)
        self.pad.handle_axis_event(7, -1.0)
        self.pad.handle_axis_event(7, 0.0)
        self.assertEqual(self.pad.get_snapshot().current_max_pwm, HARD_MAX_PWM)

        # Press D-Pad DOWN 5 times -> HARD_MAX_PWM - 50
        expected_max = HARD_MAX_PWM - 50
        for _ in range(5):
            self.pad.handle_axis_event(7, 1.0)
            self.pad.handle_axis_event(7, 0.0)
        self.assertEqual(self.pad.get_snapshot().current_max_pwm, expected_max)

        # Verify RT full throttle scales proportionally in SLOW (LB), NORMAL, and FAST (RB)
        self.pad.handle_axis_event(5, 1.0)  # RT full
        self.pad.handle_axis_event(0, 0.0)

        self.assertEqual(self.pad.get_snapshot().manual_left_pwm, int(round(expected_max * NORMAL_TIER_RATIO)))

        # SLOW (LB)
        self.pad.handle_button_event(4, True)
        slow_pwm = self.pad.get_snapshot().manual_left_pwm
        self.assertEqual(slow_pwm, int(round(expected_max * SLOW_TIER_RATIO)))
        self.pad.handle_button_event(4, False)

        # FAST (RB)
        self.pad.handle_button_event(5, True)
        fast_pwm = self.pad.get_snapshot().manual_left_pwm
        self.assertEqual(fast_pwm, expected_max)
        self.pad.handle_button_event(5, False)

        # Check ratio consistency: slow/fast matches baseline SLOW_TIER_RATIO
        self.assertAlmostEqual(slow_pwm / float(fast_pwm), SLOW_TIER_RATIO, places=2)

        # Press D-Pad UP 2 times -> expected_max + 20
        for _ in range(2):
            self.pad.handle_axis_event(7, -1.0)
            self.pad.handle_axis_event(7, 0.0)
        self.assertEqual(self.pad.get_snapshot().current_max_pwm, expected_max + 20)

    def test_back_plus_start_combo_requests_safe_quit(self):
        # Single press of Back (6) or Start (7) must NOT quit
        self.pad.handle_button_event(6, True)
        self.pad.handle_button_event(6, False)
        self.assertFalse(self.pad.get_snapshot().quit_requested)

        self.pad.handle_button_event(7, True)
        self.pad.handle_button_event(7, False)
        self.assertFalse(self.pad.get_snapshot().quit_requested)

        # Holding Back (6) + pressing Start (7) -> triggers safe ESTOP + quit_requested
        self.pad.handle_button_event(6, True)
        self.pad.handle_button_event(7, True)
        snap = self.pad.get_snapshot()
        self.assertTrue(snap.quit_requested)
        self.assertEqual(snap.mode, ControlMode.ESTOP)
        self.assertEqual((snap.manual_left_pwm, snap.manual_right_pwm), (0, 0))


class TestDualDisplayUI(unittest.TestCase):
    def _sample_telemetry(self):
        return {"cpu_temp": 52.3, "cpu_pct": 44.0, "ram_pct": 58.0}

    def test_cockpit_and_eyes_render_valid_800x480_frames(self):
        import numpy as np
        mgr = DualDisplayManager(width=800, height=480, initial_mode=DisplayMode.COCKPIT, touch_debounce_s=0.05)

        # COCKPIT without camera frame
        img_no_cam = mgr.render(
            frame=None, road_mask=None, detections=[], road_detected=False, error=0,
            left_pwm=0, right_pwm=0, u_fps=0.0, y_fps=0.0,
            action_status="MANUEL (NORMAL)", emergency_stop=False,
            telemetry=self._sample_telemetry(), last_sign="Yok", last_time="",
            arduino_connected=True, gamepad_connected=True, control_mode="MANUAL",
        )
        self.assertEqual(img_no_cam.shape, (480, 800, 3))
        self.assertEqual(img_no_cam.dtype, np.uint8)

        # COCKPIT with synthetic camera frame & detection
        fake_cam = np.full((480, 640, 3), 80, dtype=np.uint8)
        fake_mask = np.zeros((480, 640), dtype=np.uint8)
        fake_mask[240:, 200:440] = 255
        img_cam = mgr.render(
            frame=fake_cam, road_mask=fake_mask,
            detections=[{"box": (100, 60, 220, 180), "label": "stop", "conf": 0.92, "type": "DUR"}],
            road_detected=True, error=18, left_pwm=125, right_pwm=110, u_fps=14.2, y_fps=18.5,
            action_status="OTONOM: SERIT TAKIBI", emergency_stop=False,
            telemetry=self._sample_telemetry(), last_sign="stop (%92)", last_time="12:00:00",
            arduino_connected=True, gps_badge="GPS FIX +- 3.0m", heading_text="HDG 090.0d",
            mqtt_connected=True, control_mode="AUTONOMOUS", gamepad_connected=True,
        )
        self.assertEqual(img_cam.shape, (480, 800, 3))
        self.assertEqual(img_cam.dtype, np.uint8)

        # EYES across all vehicle states
        mgr.set_mode(DisplayMode.EYES)
        states = [
            ("MANUAL", "MANUEL (NORMAL)", False, 120, 120, 0.4, 0.8),
            ("MANUAL", "MANUEL (NORMAL)", False, -100, -100, 0.0, -0.7),
            ("AUTONOMOUS", "OTONOM: SERIT TAKIBI", False, 120, 110, 0.0, 0.0),
            ("AUTONOMOUS", "OTONOM: ACIL FREN (ENGEL)", False, 0, 0, 0.0, 0.0),
            ("ESTOP", "ACIL DUR (GAMEPAD)", True, 0, 0, 0.0, 0.0),
        ]
        for mode, status, estop, lp, rp, steer, thr in states:
            eye_img = mgr.render(
                frame=fake_cam, road_mask=fake_mask, detections=[], road_detected=True, error=25,
                left_pwm=lp, right_pwm=rp, u_fps=14.0, y_fps=18.0, action_status=status,
                emergency_stop=estop, telemetry=self._sample_telemetry(), last_sign="Yok",
                last_time="", arduino_connected=True, control_mode=mode,
                gamepad_connected=True, steering=steer, throttle=thr,
            )
            self.assertEqual(eye_img.shape, (480, 800, 3))
            self.assertEqual(eye_img.dtype, np.uint8)

    def test_touch_debounce_and_gamepad_toggle_sync(self):
        import cv2
        mgr = DualDisplayManager(initial_mode=DisplayMode.COCKPIT, touch_debounce_s=0.35)
        self.assertEqual(mgr.mode, DisplayMode.COCKPIT)

        # Touch tap toggles immediately
        mgr.handle_mouse_event(cv2.EVENT_LBUTTONDOWN, 400, 240, 0, None)
        self.assertEqual(mgr.mode, DisplayMode.EYES)

        # Rapid bounce within debounce window is ignored
        mgr.handle_mouse_event(cv2.EVENT_LBUTTONDOWN, 400, 240, 0, None)
        self.assertEqual(mgr.mode, DisplayMode.EYES)

        # Gamepad toggle count increment switches mode immediately
        self.assertTrue(mgr.sync_gamepad_toggle(1))
        self.assertEqual(mgr.mode, DisplayMode.COCKPIT)
        self.assertFalse(mgr.sync_gamepad_toggle(1))
        self.assertEqual(mgr.mode, DisplayMode.COCKPIT)
        self.assertTrue(mgr.sync_gamepad_toggle(2))
        self.assertEqual(mgr.mode, DisplayMode.EYES)

    def test_eyes_gaze_direction_matches_front_facing_vehicle(self):
        import numpy as np
        from display_ui import CarsEyesRenderer

        def _red_eye_centroid_x(img: np.ndarray) -> float:
            # Measure horizontal centroid of crimson irises inside the windshield ROI
            roi = img[120:390, :, :]
            b, g, r = roi[:, :, 0].astype(np.int16), roi[:, :, 1].astype(np.int16), roi[:, :, 2].astype(np.int16)
            mask = (r - g > 90) & (r - b > 90)
            xs = np.where(mask)[1]
            self.assertGreater(len(xs), 500)
            return float(np.mean(xs))

        # Neutral center
        r_center = CarsEyesRenderer()
        for _ in range(30):
            img_c = r_center.render(control_mode="MANUAL", steering=0.0, throttle=0.5, now=1.0)
        cx_center = _red_eye_centroid_x(img_c)

        # Turning RIGHT (steering = +1.0) -> front-facing screen MUST shift eyes to viewer's LEFT (< center)
        r_right = CarsEyesRenderer()
        for _ in range(30):
            img_r = r_right.render(control_mode="MANUAL", steering=1.0, throttle=0.5, now=1.0)
        cx_right = _red_eye_centroid_x(img_r)
        self.assertLess(cx_right, cx_center - 25.0)

        # Turning LEFT (steering = -1.0) -> front-facing screen MUST shift eyes to viewer's RIGHT (> center)
        r_left = CarsEyesRenderer()
        for _ in range(30):
            img_l = r_left.render(control_mode="MANUAL", steering=-1.0, throttle=0.5, now=1.0)
        cx_left = _red_eye_centroid_x(img_l)
        self.assertGreater(cx_left, cx_center + 25.0)


class TestArbiterPowerCap(unittest.TestCase):
    def test_arbiter_clamps_high_requested_max_speed(self):
        arb = HybridDecisionArbiter(base_speed=250, min_speed=45, max_speed=255)
        self.assertEqual(arb.max_speed, HARD_MAX_PWM)
        self.assertLessEqual(arb.base_speed, HARD_MAX_PWM)

        d = arb.decide(
            ArbiterInput(
                now=10.0,
                road_detected=True,
                vision_error_px=0,
                vision_left_pwm=255,
                vision_right_pwm=255,
                yolo_emergency_stop=False,
                yolo_active_sign=None,
                yolo_speed_multiplier=1.0,
                mission_status=DeliveryStatus.IN_TRANSIT,
                admin_estop=False,
                free_drive=True,
                require_sensor=False,
                sensor=None,
                sensor_stale=True,
                guidance=NavigationGuidance(has_active_route=False),
            )
        )
        self.assertLessEqual(abs(d.left_pwm), HARD_MAX_PWM)
        self.assertLessEqual(abs(d.right_pwm), HARD_MAX_PWM)


class TestOnnxModels(unittest.TestCase):
    def test_unet_onnx_detects_road_mask_on_field_test(self):
        import cv2
        import numpy as np
        import onnxruntime as ort

        onnx_path = os.path.join(ANA_DIR, "unet_fold1.onnx")
        img_path = os.path.join(PROJECT_ROOT, "assets", "field_test.png")
        self.assertTrue(os.path.exists(onnx_path))
        img = cv2.imread(img_path)
        self.assertIsNotNone(img)

        sess = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
        inp_name = sess.get_inputs()[0].name
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        arr = cv2.resize(rgb, (640, 640)).transpose(2, 0, 1).astype(np.float32) / 255.0
        raw = sess.run(None, {inp_name: np.expand_dims(arr, axis=0)})[0].squeeze()
        prob = 1.0 / (1.0 + np.exp(-np.clip(raw, -50, 50)))
        road_pct = float((prob > 0.5).mean())
        self.assertGreater(road_pct, 0.20)

    def test_yolo_onnx_runs_without_ultralytics(self):
        import cv2
        from parallel_main import SharedState, YoloDetectionThread

        yolo_path = os.path.join(PROJECT_ROOT, "ciktiDosyalari", "modeller", "yolo_trafik.onnx")
        img_path = os.path.join(
            PROJECT_ROOT,
            "ciktiDosyalari",
            "test_gorselleri",
            "perintah-pilihan-memasuki-salah-satu-jalur-64-_jpg.rf.3a3bec5990da2df016437eb6e5a4b65f_yolo.jpg",
        )
        self.assertTrue(os.path.exists(yolo_path))
        img = cv2.imread(img_path)
        self.assertIsNotNone(img)

        thread = YoloDetectionThread(SharedState(), yolo_path, conf_thresh=0.25)
        bundle = thread._load_onnx_model()
        dets = thread._predict_onnx(*bundle, img)
        self.assertIsInstance(dets, list)
        self.assertGreater(len(dets), 0)
        x1, y1, x2, y2, conf, _cid, label = dets[0]
        self.assertLess(x1, x2)
        self.assertLess(y1, y2)
        self.assertGreaterEqual(conf, 0.25)
        self.assertTrue(bool(label))


if __name__ == "__main__":
    unittest.main()
