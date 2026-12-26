"""
Centralized motor safety ceiling, polarity calibration, and serial packet helpers.

Single source of truth shared by:
  - ana_program/parallel_main.py
  - ana_program/main.py
  - ana_program/decision_arbiter.py
  - ana_program/gamepad_controller.py
  - ana_program/motor_direction_test.py
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import glob
import json
import os
from typing import Optional, Tuple


# Absolute software PWM ceiling (~84.3% of 255 — safe system max for 12V motors on XL4016 11V + L298N).
# Matches MAX_SAFE_PWM in Arduino firmware so motors NEVER reach full 255 / 12V power.
HARD_MAX_PWM = 215
TEST_MAX_PWM = 140
DEFAULT_BASE_SPEED = 145
DEFAULT_MIN_SPEED = 45

DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "motor_config.json",
)


@dataclass
class MotorConfig:
    invert_left: bool = False
    invert_right: bool = False
    swap_left_right: bool = False
    max_pwm: int = HARD_MAX_PWM
    gamepad_profile: str = "standard"
    pitch_offset_deg: float = 0.0
    roll_offset_deg: float = 0.0

    def __post_init__(self) -> None:
        self.invert_left = bool(self.invert_left)
        self.invert_right = bool(self.invert_right)
        self.swap_left_right = bool(self.swap_left_right)
        self.max_pwm = max(DEFAULT_MIN_SPEED, min(int(self.max_pwm), HARD_MAX_PWM))
        if not isinstance(self.gamepad_profile, str) or not self.gamepad_profile.strip():
            self.gamepad_profile = "standard"
        else:
            self.gamepad_profile = self.gamepad_profile.strip()
        self.pitch_offset_deg = max(-60.0, min(60.0, float(self.pitch_offset_deg)))
        self.roll_offset_deg = max(-60.0, min(60.0, float(self.roll_offset_deg)))


def load_motor_config(path: str = DEFAULT_CONFIG_PATH) -> MotorConfig:
    """Load motor polarity/safety config from JSON, falling back to safe defaults."""
    if not os.path.exists(path):
        return MotorConfig()
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return MotorConfig()
        return MotorConfig(
            invert_left=bool(raw.get("invert_left", False)),
            invert_right=bool(raw.get("invert_right", False)),
            swap_left_right=bool(raw.get("swap_left_right", False)),
            max_pwm=int(raw.get("max_pwm", HARD_MAX_PWM)),
            gamepad_profile=str(raw.get("gamepad_profile", "standard")),
            pitch_offset_deg=float(raw.get("pitch_offset_deg", 0.0)),
            roll_offset_deg=float(raw.get("roll_offset_deg", 0.0)),
        )
    except Exception:
        return MotorConfig()


def save_motor_config(config: MotorConfig, path: str = DEFAULT_CONFIG_PATH) -> None:
    """Persist motor config JSON with strict safety clamping."""
    safe_cfg = MotorConfig(
        invert_left=config.invert_left,
        invert_right=config.invert_right,
        swap_left_right=config.swap_left_right,
        max_pwm=config.max_pwm,
        gamepad_profile=config.gamepad_profile,
        pitch_offset_deg=config.pitch_offset_deg,
        roll_offset_deg=config.roll_offset_deg,
    )
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(asdict(safe_cfg), f, indent=2, ensure_ascii=False)
        f.write("\n")


def apply_motor_safety(
    left_pwm: int,
    right_pwm: int,
    config: Optional[MotorConfig] = None,
) -> Tuple[int, int]:
    """
    Apply channel swap, polarity inversion, and strict PWM ceiling ONCE
    right before sending values over serial to the Arduino.
    """
    cfg = config if config is not None else MotorConfig()
    left = int(left_pwm)
    right = int(right_pwm)

    if cfg.swap_left_right:
        left, right = right, left
    if cfg.invert_left:
        left = -left
    if cfg.invert_right:
        right = -right

    cap = min(int(cfg.max_pwm), HARD_MAX_PWM)
    left = max(-cap, min(cap, left))
    right = max(-cap, min(cap, right))
    return (left, right)


def format_motor_packet(
    left_pwm: int,
    right_pwm: int,
    hard_brake: bool = False,
    config: Optional[MotorConfig] = None,
    manual_mode: Optional[bool] = None,
) -> str:
    """
    Format a safe Arduino serial command packet.
    When `manual_mode` is True, prefixes 'M' (Arduino disables HC-SR04 auto-stop).
    When `manual_mode` is False, prefixes 'A' (Arduino enables HC-SR04 auto-stop).
    """
    if hard_brake:
        return "B<0,0>\n"
    safe_l, safe_r = apply_motor_safety(left_pwm, right_pwm, config=config)
    prefix = "" if manual_mode is None else ("M" if manual_mode else "A")
    return f"{prefix}<{safe_l},{safe_r}>\n"


def detect_arduino_port(preferred: str = "/dev/ttyUSB0") -> str:
    """Return preferred serial port if present, else first detected Arduino USB port."""
    if preferred and os.path.exists(preferred):
        return preferred
    patterns = (
        "/dev/ttyUSB*",
        "/dev/ttyACM*",
        "/dev/cu.usbserial*",
        "/dev/cu.usbmodem*",
    )
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    return preferred
