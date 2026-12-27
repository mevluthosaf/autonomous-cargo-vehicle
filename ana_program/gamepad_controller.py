"""
Always-connected Gamepad Controller & Safety Mode State Machine.

Supports:
  - Native Linux `/dev/input/js0` joystick API (zero extra dependencies on RPi 5)
  - Optional `pygame` fallback on macOS/Windows/desktop if installed
  - Hot-plug reconnection + disconnect failsafe (latched E-Stop)
  - Safe mode transitions: MANUAL <-> AUTONOMOUS, latched ESTOP
  - Strict power ceiling enforced via `motor_safety.HARD_MAX_PWM` (175/255)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import os
import select
import struct
import sys
import threading
import time
from typing import Dict, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from motor_safety import DEFAULT_MIN_SPEED, HARD_MAX_PWM


# Linux joystick event constants (`linux/joystick.h`)
JS_EVENT_BUTTON = 0x01
JS_EVENT_AXIS = 0x02
JS_EVENT_INIT = 0x80
JS_EVENT_SIZE = 8  # struct js_event { __u32 time; __s16 value; __u8 type; __u8 number; }

# Manual speed tier caps & proportional ratios (tuned for XL4016 14.0V, max usable ceiling = 245/255)
SPEED_TIER_SLOW = 135
SPEED_TIER_NORMAL = 196
SPEED_TIER_FAST = HARD_MAX_PWM

MIN_ADJUSTABLE_MAX_PWM = 85
DPAD_PWM_STEP = 10
SLOW_TIER_RATIO = SPEED_TIER_SLOW / float(HARD_MAX_PWM)      # ~0.551
NORMAL_TIER_RATIO = SPEED_TIER_NORMAL / float(HARD_MAX_PWM)  # 0.800
FAST_TIER_RATIO = 1.0                                        # 1.000


class ControlMode:
    MANUAL = "MANUAL"
    AUTONOMOUS = "AUTONOMOUS"
    ESTOP = "ESTOP"


@dataclass(frozen=True)
class GamepadProfile:
    name: str
    axis_rt: Optional[int]
    axis_lt: Optional[int]
    btn_rt: Optional[int]
    btn_lt: Optional[int]
    axis_steer_primary: int
    axis_steer_secondary: Optional[int]
    axis_dpad_x: Optional[int]
    axis_dpad_y: Optional[int]
    btn_stop_auto: int
    btn_estop: int
    btn_clear_estop: int
    btn_toggle_auto: int
    btn_toggle_auto_alt: Optional[int]
    btn_slow: int
    btn_fast: int
    btn_toggle_ui: Optional[int] = None
    btn_toggle_ui_alt: Optional[int] = None
    btn_sync_sensor: Optional[int] = None


GAMEPAD_PROFILES: Dict[str, GamepadProfile] = {
    # Xbox / Logitech F310 & F710 (XInput mode) on Linux js0
    # RT (Axis 5) = Ileri Gaz, LT (Axis 2) = Geri Gaz, Sol Analog X (Axis 0) = Direksiyon
    "standard": GamepadProfile(
        name="standard",
        axis_rt=5,             # RT (R2) -> Ileri
        axis_lt=2,             # LT (L2) -> Geri
        btn_rt=None,
        btn_lt=None,
        axis_steer_primary=0,  # Sol Analog X -> Direksiyon
        axis_steer_secondary=3,# Sag Analog X -> Yedek Direksiyon
        axis_dpad_x=6,         # D-Pad Sol/Sag -> Yedek Direksiyon
        axis_dpad_y=7,         # D-Pad Yukari/Asagi -> Max hiz +/-10 PWM
        btn_stop_auto=0,       # A -> Otonomu durdur (Manuel)
        btn_estop=1,           # B -> ACIL DURDURMA (Kilitli E-Stop)
        btn_clear_estop=2,     # X -> E-Stop kilidini ac (Manuel)
        btn_toggle_auto=3,     # Y -> Otonom Baslat / Durdur
        btn_toggle_auto_alt=7, # Start -> Otonom Baslat / Durdur
        btn_slow=4,            # LB -> Hassas / Yavas mod (<= 95 PWM)
        btn_fast=5,            # RB -> Hizli manuel mod (<= 175 PWM)
        btn_toggle_ui=6,       # Back/View -> Ekran modu degistir (Kokpit <-> Gozler)
        btn_toggle_ui_alt=10,  # R3 (Sag analog tik) -> Ekran modu degistir
        btn_sync_sensor=9,     # L3 (Sol analog tik) -> Sensor senkron & kalibrasyon
    ),
    # PS4 / PS5 DualShock / DualSense on Linux js0
    # R2 (Axis 5) = Ileri, L2 (Axis 2) = Geri, Sol Analog X (Axis 0) = Direksiyon
    "playstation": GamepadProfile(
        name="playstation",
        axis_rt=5,             # R2 -> Ileri
        axis_lt=2,             # L2 -> Geri
        btn_rt=None,
        btn_lt=None,
        axis_steer_primary=0,  # Sol Analog X -> Direksiyon
        axis_steer_secondary=3,# Sag Analog X -> Yedek Direksiyon
        axis_dpad_x=6,         # D-Pad Sol/Sag -> Yedek Direksiyon
        axis_dpad_y=7,         # D-Pad Yukari/Asagi -> Max hiz +/-10 PWM
        btn_stop_auto=0,       # Cross -> Otonomu durdur
        btn_estop=1,           # Circle -> ACIL DURDURMA
        btn_clear_estop=3,     # Square -> E-Stop kilidini ac
        btn_toggle_auto=2,     # Triangle -> Otonom Baslat / Durdur
        btn_toggle_auto_alt=9, # Options -> Otonom Baslat / Durdur
        btn_slow=4,            # L1 -> Hassas / Yavas mod
        btn_fast=5,            # R1 -> Hizli manuel mod
        btn_toggle_ui=8,       # Share -> Ekran modu degistir (Kokpit <-> Gozler)
        btn_toggle_ui_alt=12,  # R3 -> Ekran modu degistir
        btn_sync_sensor=11,    # L3 -> Sensor senkron & kalibrasyon
    ),
    # Generic USB / Logitech DInput mode (R2/L2 dijital tus)
    "generic": GamepadProfile(
        name="generic",
        axis_rt=None,
        axis_lt=None,
        btn_rt=7,              # R2 tusu -> Ileri
        btn_lt=6,              # L2 tusu -> Geri
        axis_steer_primary=0,  # Sol Analog X -> Direksiyon
        axis_steer_secondary=2,# Sag Analog X -> Yedek Direksiyon
        axis_dpad_x=4,         # D-Pad Sol/Sag -> Yedek Direksiyon
        axis_dpad_y=5,         # D-Pad Yukari/Asagi -> Max hiz +/-10 PWM
        btn_stop_auto=1,
        btn_estop=2,
        btn_clear_estop=0,
        btn_toggle_auto=3,
        btn_toggle_auto_alt=9,
        btn_slow=4,
        btn_fast=5,
        btn_toggle_ui=8,       # Select -> Ekran modu degistir
        btn_toggle_ui_alt=11,  # R3 -> Ekran modu degistir
        btn_sync_sensor=10,    # L3 -> Sensor senkron & kalibrasyon
    ),
}


@dataclass(frozen=True)
class GamepadSnapshot:
    connected: bool
    mode: str
    estop_reason: str
    manual_left_pwm: int
    manual_right_pwm: int
    speed_tier: str
    throttle: float
    steering: float
    last_event_text: str
    device_path: str
    ui_toggle_count: int = 0
    sensor_sync_count: int = 0
    current_max_pwm: int = HARD_MAX_PWM
    quit_requested: bool = False


def _shape_axis(value: float, deadzone: float = 0.15) -> float:
    """Apply deadzone, linear rescale, and smooth exponential response curve."""
    v = max(-1.0, min(1.0, float(value)))
    mag = abs(v)
    if mag <= deadzone:
        return 0.0
    rescaled = (mag - deadzone) / max(1e-6, 1.0 - deadzone)
    shaped = 0.6 * rescaled + 0.4 * (rescaled ** 2)
    return shaped if v >= 0.0 else -shaped


def compute_manual_pwm(
    throttle: float,
    steering: float,
    speed_cap: int = SPEED_TIER_NORMAL,
    deadzone: float = 0.15,
    min_move_pwm: int = DEFAULT_MIN_SPEED,
    turn_gain: float = 1.0,
) -> Tuple[int, int]:
    """
    Differential arcade mixing with deadzone shaping and strict power ceiling.
    Positive throttle = forward, positive steering = turn right (left > right).
    """
    cap = max(min_move_pwm, min(int(speed_cap), HARD_MAX_PWM))
    t = _shape_axis(throttle, deadzone=deadzone)
    s = _shape_axis(steering, deadzone=deadzone)

    if t == 0.0 and s == 0.0:
        return (0, 0)

    raw_l = t + s * turn_gain
    raw_r = t - s * turn_gain
    peak = max(abs(raw_l), abs(raw_r))
    if peak > 1.0:
        raw_l /= peak
        raw_r /= peak

    def _scale(val: float) -> int:
        mag = abs(val)
        if mag < 0.01:
            return 0
        pwm = int(round(min_move_pwm + mag * (cap - min_move_pwm)))
        pwm = max(min_move_pwm, min(cap, pwm))
        return pwm if val > 0.0 else -pwm

    return (_scale(raw_l), _scale(raw_r))


class GamepadController:
    """Thread-safe always-connected gamepad reader and vehicle control arbiter."""

    def __init__(
        self,
        device_path: str = "/dev/input/js0",
        profile_name: str = "standard",
        initial_mode: str = ControlMode.MANUAL,
        max_pwm: int = HARD_MAX_PWM,
        deadzone: float = 0.15,
        debug_events: bool = False,
    ) -> None:
        self.device_path = device_path
        self.profile = GAMEPAD_PROFILES.get(profile_name, GAMEPAD_PROFILES["standard"])
        self.max_pwm = max(DEFAULT_MIN_SPEED, min(int(max_pwm), HARD_MAX_PWM))
        self.deadzone = float(deadzone)
        self.debug_events = debug_events

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._connected = False
        self._ever_connected = False
        self._mode = (
            initial_mode
            if initial_mode in (ControlMode.MANUAL, ControlMode.AUTONOMOUS, ControlMode.ESTOP)
            else ControlMode.MANUAL
        )
        self._estop_reason = "BASLANGIC E-STOP" if self._mode == ControlMode.ESTOP else ""
        self._last_event_text = "Gamepad bekleniyor"

        self._axes: Dict[int, float] = {}
        self._buttons: Dict[int, bool] = {}
        self._trigger_armed: set = set()
        self._ui_toggle_count: int = 0
        self._sensor_sync_count: int = 0
        self._last_dpad_y_dir: int = 0  # -1=up, 0=neutral, +1=down (edge trigger)
        self._quit_requested: bool = False

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            thread = threading.Thread(target=self._reader_loop, name="GamepadController", daemon=True)
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)

    def _trigger_value_locked(self, axis_idx: Optional[int], btn_idx: Optional[int]) -> float:
        """
        Read an analog trigger (Linux js0: -1.0 resting -> +1.0 full press) or
        digital button trigger. Guards against uninitialized 0.0 trigger reports
        on startup so the vehicle NEVER moves before RT/LT is actually pressed.
        """
        val = 0.0
        if axis_idx is not None and axis_idx in self._trigger_armed:
            raw = self._axes.get(axis_idx, -1.0)
            val = max(0.0, min(1.0, (raw + 1.0) / 2.0))
        if btn_idx is not None and self._buttons.get(btn_idx, False):
            val = 1.0
        return val

    def _effective_axes_locked(self) -> Tuple[float, float]:
        p = self.profile
        # Throttle: RT = forward (+), LT = reverse (-)
        rt_val = self._trigger_value_locked(p.axis_rt, p.btn_rt)
        lt_val = self._trigger_value_locked(p.axis_lt, p.btn_lt)
        throttle = rt_val - lt_val

        steer = self._axes.get(p.axis_steer_primary, 0.0)
        if p.axis_steer_secondary is not None and abs(steer) <= self.deadzone:
            sec = self._axes.get(p.axis_steer_secondary, 0.0)
            if abs(sec) > self.deadzone:
                steer = sec
        if p.axis_dpad_x is not None and abs(steer) <= self.deadzone:
            dpad_x = self._axes.get(p.axis_dpad_x, 0.0)
            if abs(dpad_x) > self.deadzone:
                steer = dpad_x

        return (max(-1.0, min(1.0, throttle)), max(-1.0, min(1.0, steer)))

    def _speed_tier_locked(self) -> Tuple[str, int]:
        p = self.profile
        cur_max = self.max_pwm
        if self._buttons.get(p.btn_slow, False):
            cap = max(DEFAULT_MIN_SPEED, int(round(cur_max * SLOW_TIER_RATIO)))
            return ("YAVAS", min(cap, cur_max))
        if self._buttons.get(p.btn_fast, False):
            cap = max(DEFAULT_MIN_SPEED, int(round(cur_max * FAST_TIER_RATIO)))
            return ("HIZLI", min(cap, cur_max))
        cap = max(DEFAULT_MIN_SPEED, int(round(cur_max * NORMAL_TIER_RATIO)))
        return ("NORMAL", min(cap, cur_max))

    def get_snapshot(self) -> GamepadSnapshot:
        with self._lock:
            throttle, steering = self._effective_axes_locked()
            tier_name, speed_cap = self._speed_tier_locked()

            if self._connected and self._mode == ControlMode.MANUAL:
                left_pwm, right_pwm = compute_manual_pwm(
                    throttle=throttle,
                    steering=steering,
                    speed_cap=speed_cap,
                    deadzone=self.deadzone,
                )
            else:
                left_pwm, right_pwm = (0, 0)

            return GamepadSnapshot(
                connected=self._connected,
                mode=self._mode,
                estop_reason=self._estop_reason,
                manual_left_pwm=left_pwm,
                manual_right_pwm=right_pwm,
                speed_tier=tier_name,
                throttle=throttle,
                steering=steering,
                last_event_text=self._last_event_text,
                device_path=self.device_path,
                ui_toggle_count=self._ui_toggle_count,
                sensor_sync_count=self._sensor_sync_count,
                current_max_pwm=self.max_pwm,
                quit_requested=self._quit_requested,
            )

    def handle_axis_event(self, axis_idx: int, norm_value: float, is_init: bool = False) -> None:
        val = max(-1.0, min(1.0, float(norm_value)))
        p = self.profile
        with self._lock:
            self._axes[axis_idx] = val
            if axis_idx in (p.axis_rt, p.axis_lt):
                # Some Linux drivers emit 0.0 on JS_EVENT_INIT before first press;
                # only arm on init if resting (-1.0), otherwise wait for a real event.
                if (not is_init) or val <= -0.8:
                    self._trigger_armed.add(axis_idx)

            # D-Pad Yukari (-1) / Asagi (+1): Max hizi +/-10 PWM ayarlar (yavas/normal/hizli orantili degisir)
            if p.axis_dpad_y is not None and axis_idx == p.axis_dpad_y:
                cur_dir = -1 if val < -0.5 else (1 if val > 0.5 else 0)
                if not is_init and cur_dir != 0 and self._last_dpad_y_dir == 0:
                    delta = DPAD_PWM_STEP if cur_dir == -1 else -DPAD_PWM_STEP
                    new_max = max(MIN_ADJUSTABLE_MAX_PWM, min(HARD_MAX_PWM, self.max_pwm + delta))
                    if new_max != self.max_pwm:
                        self.max_pwm = new_max
                        self._last_event_text = f"MAX HIZ: {self.max_pwm} PWM"
                self._last_dpad_y_dir = cur_dir

            if not is_init and self.debug_events:
                if axis_idx in (p.axis_rt, p.axis_lt):
                    self._last_event_text = f"TETIK AXIS {axis_idx} = {(val + 1.0) / 2.0:.2f}"
                elif abs(val) > self.deadzone:
                    self._last_event_text = f"AXIS {axis_idx} = {val:+.2f}"

    def handle_button_event(self, btn_idx: int, pressed: bool, is_init: bool = False) -> None:
        p = self.profile
        is_pressed = bool(pressed)
        with self._lock:
            prev = self._buttons.get(btn_idx, False)
            self._buttons[btn_idx] = is_pressed

            # Crucial: JS_EVENT_INIT only syncs initial state and NEVER triggers mode changes!
            if is_init:
                return

            rising_edge = is_pressed and not prev
            if not rising_edge:
                return

            if self.debug_events:
                print(f"[GAMEPAD] BTN {btn_idx} BASILDI (mode={self._mode})")

            # 0. Safe 2-button combo: Back/View + Start -> instant brake + graceful program exit
            if (
                p.btn_toggle_ui is not None
                and p.btn_toggle_auto_alt is not None
                and self._buttons.get(p.btn_toggle_ui, False)
                and self._buttons.get(p.btn_toggle_auto_alt, False)
            ):
                self._quit_requested = True
                self._mode = ControlMode.ESTOP
                self._estop_reason = "GAMEPAD CIKIS"
                self._last_event_text = "PROGRAM KAPATILIYOR (Back+Start)"
                return

            # 1. Emergency stop ALWAYS has highest priority
            if btn_idx == p.btn_estop:
                self._mode = ControlMode.ESTOP
                self._estop_reason = "GAMEPAD ACIL DUR"
                self._last_event_text = "ACIL DURDURMA AKTIF (B)"
                return

            # 1b. UI display mode toggle works in ALL modes (even during E-Stop)
            if (p.btn_toggle_ui is not None and btn_idx == p.btn_toggle_ui) or (
                p.btn_toggle_ui_alt is not None and btn_idx == p.btn_toggle_ui_alt
            ):
                self._ui_toggle_count += 1
                self._last_event_text = "EKRAN MODU DEGISTIRILDI"
                return

            # 1c. Sensor sync / level & compass calibration works in ALL modes
            if p.btn_sync_sensor is not None and btn_idx == p.btn_sync_sensor:
                self._sensor_sync_count += 1
                self._last_event_text = "SENSOR SENKRON ISTENDI (L3)"
                return

            # 2. Safe E-Stop reset -> ONLY enters MANUAL when sticks are centered
            if btn_idx == p.btn_clear_estop and self._mode == ControlMode.ESTOP:
                throttle, steering = self._effective_axes_locked()
                if abs(throttle) < self.deadzone and abs(steering) < self.deadzone:
                    self._mode = ControlMode.MANUAL
                    self._estop_reason = ""
                    self._last_event_text = "E-STOP KALDIRILDI -> MANUEL"
                else:
                    self._last_event_text = "E-STOP KİLİTLİ: CUBUGU ORTALAYIN!"
                return

            # While latched in ESTOP, ignore all autonomous/drive toggles
            if self._mode == ControlMode.ESTOP:
                self._last_event_text = f"E-STOP KILITLI (Reset: BTN {p.btn_clear_estop})"
                return

            # 3. Stop autonomous -> Manual
            if btn_idx == p.btn_stop_auto:
                if self._mode == ControlMode.AUTONOMOUS:
                    self._mode = ControlMode.MANUAL
                    self._last_event_text = "OTONOM DURDURULDU -> MANUEL"
                return

            # 4. Toggle autonomous <-> manual
            if btn_idx == p.btn_toggle_auto or (
                p.btn_toggle_auto_alt is not None and btn_idx == p.btn_toggle_auto_alt
            ):
                if self._mode == ControlMode.AUTONOMOUS:
                    self._mode = ControlMode.MANUAL
                    self._last_event_text = "OTONOM DURDURULDU -> MANUEL"
                else:
                    self._mode = ControlMode.AUTONOMOUS
                    self._last_event_text = "OTONOM SURUS BASLATILDI"

    def handle_disconnect(self) -> None:
        with self._lock:
            was_connected = self._connected
            self._connected = False
            self._axes.clear()
            self._buttons.clear()
            self._trigger_armed.clear()
            if was_connected:
                self._mode = ControlMode.ESTOP
                self._estop_reason = "GAMEPAD BAGLANTISI KOPTU"
                self._last_event_text = "GAMEPAD KOPTU -> ACIL DUR"

    def trigger_estop(self, reason: str = "ACIL DURDURMA") -> None:
        with self._lock:
            self._mode = ControlMode.ESTOP
            self._estop_reason = reason
            self._last_event_text = f"E-STOP: {reason}"

    def clear_estop(self, force: bool = False) -> Tuple[bool, str]:
        with self._lock:
            if self._mode != ControlMode.ESTOP:
                return True, "E-Stop zaten aktif degil."
            if not force:
                throttle, steering = self._effective_axes_locked()
                if abs(throttle) >= self.deadzone or abs(steering) >= self.deadzone:
                    return False, "Cubuklari merkeze alin ve tekrar deneyin."
            self._mode = ControlMode.MANUAL
            self._estop_reason = ""
            self._last_event_text = "E-STOP KALDIRILDI -> MANUEL"
            return True, "E-Stop kaldirildi. Arac MANUEL modda."

    def set_mode(self, mode: str) -> None:
        if mode not in (ControlMode.MANUAL, ControlMode.AUTONOMOUS, ControlMode.ESTOP):
            return
        with self._lock:
            self._mode = mode
            if mode == ControlMode.ESTOP and not self._estop_reason:
                self._estop_reason = "YAZILIMSAL E-STOP"
            elif mode != ControlMode.ESTOP:
                self._estop_reason = ""
            self._last_event_text = f"MOD: {mode}"

    def _set_connected(self, connected: bool) -> None:
        with self._lock:
            self._connected = connected
            if connected:
                self._ever_connected = True
                self._last_event_text = f"GAMEPAD BAGLI ({self.profile.name})"

    def _reader_loop(self) -> None:
        if os.path.exists(self.device_path):
            self._linux_js_loop()
            return

        # Optional pygame fallback on non-Linux hosts if installed
        if not sys.platform.startswith("linux"):
            if self._try_pygame_loop():
                return

        # Standard Linux hot-plug watch loop (also handles late plug-in)
        self._linux_js_loop()

    def _linux_js_loop(self) -> None:
        while not self._stop_event.is_set():
            if not os.path.exists(self.device_path):
                time.sleep(0.5)
                continue

            fd = None
            try:
                fd = os.open(self.device_path, os.O_RDONLY | os.O_NONBLOCK)
                self._set_connected(True)
                print(f"[+] Gamepad baglandi: {self.device_path} (profil: {self.profile.name})")

                while not self._stop_event.is_set():
                    ready, _, _ = select.select([fd], [], [], 0.2)
                    if not ready:
                        continue
                    raw = os.read(fd, JS_EVENT_SIZE)
                    if len(raw) < JS_EVENT_SIZE:
                        raise OSError("Gamepad device closed")

                    _ts, value, ev_type, number = struct.unpack("IhBB", raw)
                    is_init = bool(ev_type & JS_EVENT_INIT)
                    base_type = ev_type & ~JS_EVENT_INIT

                    if base_type == JS_EVENT_BUTTON:
                        self.handle_button_event(number, value != 0, is_init=is_init)
                    elif base_type == JS_EVENT_AXIS:
                        self.handle_axis_event(number, value / 32767.0, is_init=is_init)
            except OSError:
                self.handle_disconnect()
                if self._ever_connected:
                    print("[-] Gamepad baglantisi koptu! ACIL DUR aktif, yeniden baglanma bekleniyor...")
                time.sleep(0.5)
            finally:
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass

    def _try_pygame_loop(self) -> bool:
        try:
            import pygame
        except ImportError:
            return False

        try:
            pygame.init()
            pygame.joystick.init()
        except Exception:
            return False

        joy = None
        while not self._stop_event.is_set():
            try:
                pygame.event.pump()
                if pygame.joystick.get_count() == 0:
                    if joy is not None:
                        joy = None
                        self.handle_disconnect()
                    time.sleep(0.5)
                    continue

                if joy is None:
                    joy = pygame.joystick.Joystick(0)
                    joy.init()
                    self._set_connected(True)
                    print(f"[+] Gamepad (pygame) baglandi: {joy.get_name()}")

                for idx in range(joy.get_numaxes()):
                    self.handle_axis_event(idx, joy.get_axis(idx), is_init=False)
                for idx in range(joy.get_numbuttons()):
                    self.handle_button_event(idx, bool(joy.get_button(idx)), is_init=False)
                time.sleep(0.02)
            except Exception:
                joy = None
                self.handle_disconnect()
                time.sleep(0.5)
        return True


def _run_diagnostic_cli() -> None:
    parser = argparse.ArgumentParser(description="Gamepad Baglanti ve Tus Haritasi Test Araci")
    parser.add_argument("--test", action="store_true", help="Canli gamepad telemetrisini yazdir")
    parser.add_argument("--device", type=str, default="/dev/input/js0", help="Linux joystick aygit yolu")
    parser.add_argument(
        "--profile",
        type=str,
        default="standard",
        choices=list(GAMEPAD_PROFILES.keys()),
        help="Gamepad tus profili",
    )
    parser.add_argument("--max-pwm", type=int, default=HARD_MAX_PWM, help=f"Maksimum PWM (<= {HARD_MAX_PWM})")
    args = parser.parse_args()

    ctrl = GamepadController(
        device_path=args.device,
        profile_name=args.profile,
        initial_mode=ControlMode.MANUAL,
        max_pwm=args.max_pwm,
        debug_events=True,
    )
    ctrl.start()
    print("=" * 64)
    print(f"GAMEPAD TEST ARACI | Aygit: {args.device} | Profil: {args.profile}")
    print(f"Maksimum PWM siniri: {ctrl.max_pwm}/{HARD_MAX_PWM} (Tam guc kapali)")
    print("Cikis icin Ctrl+C basin.")
    print("=" * 64)
    try:
        while True:
            snap = ctrl.get_snapshot()
            print(
                f"\rBagli:{'EVET' if snap.connected else 'HAYIR':5s} | "
                f"Mod:{snap.mode:10s} | Hiz:{snap.speed_tier:6s} | "
                f"Gaz:{snap.throttle:+.2f} Yon:{snap.steering:+.2f} | "
                f"PWM(L/R):{snap.manual_left_pwm:+4d}/{snap.manual_right_pwm:+4d} | "
                f"{snap.last_event_text:<34s}",
                end="",
                flush=True,
            )
            time.sleep(0.08)
    except KeyboardInterrupt:
        print("\n[*] Test sonlandirildi.")
    finally:
        ctrl.stop()


if __name__ == "__main__":
    _run_diagnostic_cli()
