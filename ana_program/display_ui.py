"""
Dual-Mode 5-Inch (800x480) Touchscreen Display UI for Raspberry Pi 5.

Mode 1 — COCKPIT (High-Contrast 5-Inch Telemetry Dashboard):
  - Redesigned specifically for small 5-inch outdoor front-mounted screens.
  - Large bold fonts (scale 0.56–0.85, thickness 2), crisp metric cards,
    thick signed PWM bars, and large touch-friendly affordances.

Mode 2 — EYES (Pixar "Cars"-Inspired Expressive Windshield Eyes):
  - Full-screen animated automotive windshield with expressive eyes that
    track steering / road centroid, blink naturally, and change mood for
    MANUAL, AUTONOMOUS, OBSTACLE/STOP, REVERSE, and ESTOP states.

Mode switching:
  - Tap anywhere on the 5-inch touchscreen (debounced), OR
  - Press the Gamepad UI Toggle button (Xbox Back/View or R3), OR
  - Press 'm' / Space on keyboard.
"""

from __future__ import annotations

import datetime
import math
import random
import threading
import time
from typing import List, Optional, Tuple

import cv2
import numpy as np

from motor_safety import HARD_MAX_PWM


class DisplayMode:
    COCKPIT = "COCKPIT"
    EYES = "EYES"


def _draw_rounded_rect(
    img: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    color: Tuple[int, int, int],
    radius: int = 12,
    thickness: int = -1,
) -> None:
    """Draw a clean rounded rectangle on an OpenCV BGR image."""
    r = max(1, min(radius, (x2 - x1) // 2, (y2 - y1) // 2))
    if thickness < 0:
        cv2.rectangle(img, (x1 + r, y1), (x2 - r, y2), color, -1)
        cv2.rectangle(img, (x1, y1 + r), (x2, y2 - r), color, -1)
        cv2.circle(img, (x1 + r, y1 + r), r, color, -1, cv2.LINE_AA)
        cv2.circle(img, (x2 - r, y1 + r), r, color, -1, cv2.LINE_AA)
        cv2.circle(img, (x1 + r, y2 - r), r, color, -1, cv2.LINE_AA)
        cv2.circle(img, (x2 - r, y2 - r), r, color, -1, cv2.LINE_AA)
    else:
        cv2.line(img, (x1 + r, y1), (x2 - r, y1), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1 + r, y2), (x2 - r, y2), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x1, y1 + r), (x1, y2 - r), color, thickness, cv2.LINE_AA)
        cv2.line(img, (x2, y1 + r), (x2, y2 - r), color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x1 + r, y1 + r), (r, r), 180, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x2 - r, y1 + r), (r, r), 270, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x1 + r, y2 - r), (r, r), 90, 0, 90, color, thickness, cv2.LINE_AA)
        cv2.ellipse(img, (x2 - r, y2 - r), (r, r), 0, 0, 90, color, thickness, cv2.LINE_AA)


def _draw_centered_text(
    img: np.ndarray,
    text: str,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    font: int,
    scale: float,
    color: Tuple[int, int, int],
    thickness: int = 2,
) -> None:
    """Draw text centered horizontally and vertically inside (x1, y1, x2, y2)."""
    (tw, th), _ = cv2.getTextSize(text, font, scale, thickness)
    tx = x1 + max(4, (x2 - x1 - tw) // 2)
    ty = y1 + (y2 - y1 + th) // 2
    cv2.putText(img, text, (tx, ty), font, scale, color, thickness, cv2.LINE_AA)


# =============================================================================
# MODE 1: HIGH-READABILITY 5-INCH (800x480) TELEMETRY COCKPIT
# =============================================================================
class Dashboard5Inch:
    """
    Outdoor-readable, high-contrast 800x480 cockpit UI for 5-inch touchscreens.
    All primary values use large bold fonts (scale >= 0.56, thickness 2) so text
    remains sharp and legible from outside the vehicle.
    """

    def __init__(self, width: int = 800, height: int = 480) -> None:
        self.width = width
        self.height = height
        self.canvas = np.zeros((height, width, 3), dtype=np.uint8)

        # Sleek Black Body + White Lid + Ice-Cyan EV Color Palette (BGR)
        self.C_BG = (8, 10, 14)            # Deep obsidian black (blends with chassis)
        self.C_CARD = (20, 23, 29)         # Dark glass card
        self.C_CARD_BORDER = (68, 76, 88)  # Brushed silver-gray
        self.C_BAR_BG = (38, 42, 50)
        self.C_MUTED = (178, 186, 198)     # Cool silver
        self.C_WHITE = (248, 250, 252)     # Pearl white (matches white cargo lid)
        self.C_BLACK = (12, 14, 18)
        self.C_CYAN = (245, 210, 65)       # Electric ice-cyan primary accent
        self.C_MINT = (160, 235, 95)       # Refined mint-emerald (OK / autonomous)
        self.C_AMBER = (30, 180, 255)      # Warm amber (reverse / caution / signs)
        self.C_RED = (60, 60, 245)         # Signal crimson (E-Stop / danger only)

    def _draw_bar(self, x: int, y: int, w: int, h: int, frac: float, color: Tuple[int, int, int]) -> None:
        _draw_rounded_rect(self.canvas, x, y, x + w, y + h, self.C_BAR_BG, radius=6, thickness=-1)
        clamped = max(0.0, min(1.0, frac))
        fill_w = int(round(w * clamped))
        if fill_w >= 10:
            _draw_rounded_rect(self.canvas, x, y, x + fill_w, y + h, color, radius=6, thickness=-1)
        elif fill_w > 0:
            cv2.rectangle(self.canvas, (x, y), (x + fill_w, y + h), color, -1)
        _draw_rounded_rect(self.canvas, x, y, x + w, y + h, self.C_CARD_BORDER, radius=6, thickness=1)

    def render(
        self,
        frame: Optional[np.ndarray],
        road_mask: Optional[np.ndarray],
        detections: List[dict],
        road_detected: bool,
        error: int,
        left_pwm: int,
        right_pwm: int,
        u_fps: float,
        y_fps: float,
        action_status: str,
        emergency_stop: bool,
        telemetry: dict,
        last_sign: str,
        last_time: str,
        arduino_connected: bool,
        gps_badge: str = "GPS: YOK",
        heading_text: str = "--",
        mqtt_connected: bool = False,
        mission_summary: str = "Gorev Yok",
        control_mode: str = "MANUAL",
        gamepad_connected: bool = False,
    ) -> np.ndarray:
        self.canvas[:] = self.C_BG
        font = cv2.FONT_HERSHEY_SIMPLEX

        # ==================== 1. TOP BANNER (y: 6..56) ====================
        is_estop = emergency_stop or control_mode == "ESTOP" or "ACIL DUR" in action_status
        if is_estop:
            mode_color = self.C_RED
            mode_title = "ACIL DUR"
            mode_text_col = self.C_WHITE
        elif control_mode == "MANUAL":
            mode_color = self.C_WHITE
            mode_title = "MANUEL"
            mode_text_col = self.C_BLACK
        elif "FREN" in action_status or "DUR" in action_status:
            mode_color = self.C_RED
            mode_title = "OTONOM"
            mode_text_col = self.C_WHITE
        elif "YAVAS" in action_status:
            mode_color = self.C_AMBER
            mode_title = "OTONOM"
            mode_text_col = self.C_BLACK
        else:
            mode_color = self.C_MINT
            mode_title = "OTONOM"
            mode_text_col = self.C_BLACK

        # Left bold mode pill (8..178)
        _draw_rounded_rect(self.canvas, 8, 6, 178, 56, mode_color, radius=10, thickness=-1)
        _draw_centered_text(self.canvas, mode_title, 8, 6, 178, 56, font, 0.80, mode_text_col, 2)

        # Center action banner (186..628)
        _draw_rounded_rect(self.canvas, 186, 6, 628, 56, self.C_CARD, radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, 186, 6, 628, 56, mode_color, radius=10, thickness=2)
        clean_action = (
            action_status.replace("OTONOM: ", "")
            .replace("MANUEL (", "")
            .replace(")", "")
            .strip()
        )
        if control_mode == "MANUAL" and clean_action in ("NORMAL", "YAVAS", "HIZLI"):
            clean_action = f"{clean_action} HIZ"
        clean_action = clean_action[:24]
        _draw_centered_text(self.canvas, clean_action, 194, 6, 620, 56, font, 0.72, self.C_WHITE, 2)

        # Right big touch button (636..792) — monochrome obsidian + pearl-white rim
        _draw_rounded_rect(self.canvas, 636, 6, 792, 56, (32, 37, 46), radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, 636, 6, 792, 56, self.C_WHITE, radius=10, thickness=2)
        _draw_centered_text(self.canvas, "GOZLER", 636, 6, 792, 56, font, 0.74, self.C_WHITE, 2)

        # ==================== 2. LEFT: CAMERA + AI OVERLAY (464x348) ====================
        cam_x, cam_y, cam_w, cam_h = 8, 64, 464, 348
        cv2.rectangle(self.canvas, (cam_x - 1, cam_y - 1), (cam_x + cam_w + 1, cam_y + cam_h + 1), self.C_CARD_BORDER, 2)

        if frame is not None:
            vis_cam = cv2.resize(frame, (cam_w, cam_h))
            orig_h, orig_w = frame.shape[:2]
            scale_x = cam_w / float(orig_w)
            scale_y = cam_h / float(orig_h)

            if road_mask is not None:
                mask_scaled = cv2.resize(road_mask, (cam_w, cam_h), interpolation=cv2.INTER_NEAREST)
                green_overlay = np.zeros_like(vis_cam)
                green_overlay[:, :] = [40, 225, 110]
                masked_green = cv2.bitwise_and(green_overlay, green_overlay, mask=mask_scaled)
                vis_cam = cv2.addWeighted(vis_cam, 1.0, masked_green, 0.34, 0)

            # Danger corridor
            cv2.rectangle(
                vis_cam,
                (int(cam_w * 0.20), int(cam_h * 0.50)),
                (int(cam_w * 0.80), cam_h - 4),
                self.C_AMBER,
                2,
                cv2.LINE_AA,
            )

            # YOLO detections (readable large labels)
            for det in detections:
                bx1, by1, bx2, by2 = det["box"]
                sx1 = int(bx1 * scale_x)
                sy1 = int(by1 * scale_y)
                sx2 = int(bx2 * scale_x)
                sy2 = int(by2 * scale_y)
                if det["type"] in ("DUR", "ENGEL"):
                    b_color = self.C_RED
                    t_color = self.C_WHITE
                elif det["type"] == "YAVASLA":
                    b_color = self.C_AMBER
                    t_color = self.C_BLACK
                else:
                    b_color = self.C_CYAN
                    t_color = self.C_BLACK

                cv2.rectangle(vis_cam, (sx1, sy1), (sx2, sy2), b_color, 3)
                tag = f"{det['label']} %{int(det['conf'] * 100)}"
                (tw, th), _ = cv2.getTextSize(tag, font, 0.58, 2)
                tag_y1 = max(0, sy1 - th - 10)
                cv2.rectangle(vis_cam, (sx1, tag_y1), (min(cam_w, sx1 + tw + 10), tag_y1 + th + 10), b_color, -1)
                cv2.putText(vis_cam, tag, (sx1 + 5, tag_y1 + th + 4), font, 0.58, t_color, 2, cv2.LINE_AA)

            # Road centroid vector (crisp white + ice-cyan)
            if road_detected:
                target_cx = max(12, min(cam_w - 12, int(cam_w // 2 + error * scale_x)))
                cv2.line(vis_cam, (cam_w // 2, cam_h - 12), (target_cx, cam_h // 2), self.C_WHITE, 3, cv2.LINE_AA)
                cv2.circle(vis_cam, (target_cx, cam_h // 2), 8, self.C_CYAN, -1, cv2.LINE_AA)
                cv2.circle(vis_cam, (target_cx, cam_h // 2), 8, self.C_BLACK, 1, cv2.LINE_AA)
                cv2.circle(vis_cam, (cam_w // 2, cam_h - 12), 6, self.C_WHITE, -1, cv2.LINE_AA)

            self.canvas[cam_y : cam_y + cam_h, cam_x : cam_x + cam_w] = vis_cam
        else:
            cv2.rectangle(self.canvas, (cam_x, cam_y), (cam_x + cam_w, cam_y + cam_h), (16, 19, 24), -1)
            _draw_centered_text(
                self.canvas, "KAMERA BEKLENIYOR", cam_x, cam_y + 110, cam_x + cam_w, cam_y + 185, font, 0.85, self.C_WHITE, 2
            )
            _draw_centered_text(
                self.canvas, "Manuel surus aktif", cam_x, cam_y + 180, cam_x + cam_w, cam_y + 235, font, 0.66, self.C_MUTED, 2
            )

        # ==================== 3. RIGHT: 3 BIG METRIC CARDS (312x348) ====================
        cx1, cx2 = 480, 792

        # --- CARD A: MOTOR PWM (y: 64..186) ---
        _draw_rounded_rect(self.canvas, cx1, 64, cx2, 186, self.C_CARD, radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, cx1, 64, cx2, 186, self.C_CARD_BORDER, radius=10, thickness=1)
        cv2.putText(self.canvas, "MOTOR PWM", (cx1 + 14, 92), font, 0.62, self.C_CYAN, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, f"MAX {HARD_MAX_PWM}", (cx2 - 102, 92), font, 0.56, self.C_MUTED, 2, cv2.LINE_AA)

        # Left motor bar (ice-cyan forward, amber reverse)
        l_col = self.C_AMBER if left_pwm < 0 else (self.C_CYAN if left_pwm > 0 else self.C_MUTED)
        cv2.putText(self.canvas, f"SOL {left_pwm:+4d}", (cx1 + 14, 130), font, 0.64, self.C_WHITE, 2, cv2.LINE_AA)
        self._draw_bar(cx1 + 142, 111, 156, 22, abs(left_pwm) / float(HARD_MAX_PWM), l_col)

        # Right motor bar (ice-cyan forward, amber reverse)
        r_col = self.C_AMBER if right_pwm < 0 else (self.C_CYAN if right_pwm > 0 else self.C_MUTED)
        cv2.putText(self.canvas, f"SAG {right_pwm:+4d}", (cx1 + 14, 169), font, 0.64, self.C_WHITE, 2, cv2.LINE_AA)
        self._draw_bar(cx1 + 142, 150, 156, 22, abs(right_pwm) / float(HARD_MAX_PWM), r_col)

        # --- CARD B: YAPAY ZEKA (y: 194..304) ---
        _draw_rounded_rect(self.canvas, cx1, 194, cx2, 304, self.C_CARD, radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, cx1, 194, cx2, 304, self.C_CARD_BORDER, radius=10, thickness=1)
        cv2.putText(self.canvas, f"UNET {u_fps:4.1f}", (cx1 + 14, 225), font, 0.58, self.C_MINT, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, f"YOLO {y_fps:4.1f}", (cx1 + 166, 225), font, 0.58, self.C_CYAN, 2, cv2.LINE_AA)

        err_str = f"YOL: {error:+4d} px" if road_detected else "YOL: YOK"
        err_col = self.C_MINT if (road_detected and abs(error) <= 30) else (self.C_AMBER if road_detected else self.C_RED)
        cv2.putText(self.canvas, err_str, (cx1 + 14, 261), font, 0.64, err_col, 2, cv2.LINE_AA)

        has_sign = bool(last_sign and last_sign != "Yok")
        sign_txt = f"LEVHA: {last_sign[:16]}" if has_sign else "LEVHA: YOK"
        cv2.putText(self.canvas, sign_txt, (cx1 + 14, 293), font, 0.56, self.C_AMBER if has_sign else self.C_MUTED, 2, cv2.LINE_AA)

        # --- CARD C: SISTEM & GPS (y: 312..412) ---
        _draw_rounded_rect(self.canvas, cx1, 312, cx2, 412, self.C_CARD, radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, cx1, 312, cx2, 412, self.C_CARD_BORDER, radius=10, thickness=1)

        temp_val = float(telemetry.get("cpu_temp", 0.0))
        cpu_val = float(telemetry.get("cpu_pct", 0.0))
        ram_pct = float(telemetry.get("ram_pct", 0.0))
        t_col = self.C_WHITE if temp_val < 60.0 else (self.C_AMBER if temp_val < 72.0 else self.C_RED)

        cv2.putText(self.canvas, f"CPU {temp_val:.0f}C", (cx1 + 14, 347), font, 0.60, t_col, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, f"%{cpu_val:.0f}", (cx1 + 132, 347), font, 0.58, self.C_MUTED, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, f"RAM %{ram_pct:.0f}", (cx1 + 196, 347), font, 0.58, self.C_WHITE, 2, cv2.LINE_AA)

        gps_ok = "FIX" in gps_badge
        gps_short = "GPS FIX" if gps_ok else "GPS YOK"
        gps_col = self.C_MINT if gps_ok else self.C_MUTED
        cv2.putText(self.canvas, gps_short, (cx1 + 14, 388), font, 0.58, gps_col, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, "|", (cx1 + 122, 388), font, 0.58, self.C_CARD_BORDER, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, heading_text[:10], (cx1 + 140, 388), font, 0.58, self.C_CYAN, 2, cv2.LINE_AA)

        # ==================== 4. BOTTOM STATUS PILL BAR (y: 420..474) ====================
        pills = [
            (8, 198, "ARD: BAGLI" if arduino_connected else "ARD: SIM", self.C_MINT if arduino_connected else self.C_AMBER),
            (206, 396, "PAD: BAGLI" if gamepad_connected else "PAD: YOK", self.C_CYAN if gamepad_connected else self.C_MUTED),
            (404, 594, "MQTT: ON" if mqtt_connected else "MQTT: OFF", self.C_MINT if mqtt_connected else self.C_MUTED),
            (602, 792, datetime.datetime.now().strftime("%H:%M:%S"), self.C_WHITE),
        ]
        for x1, x2, label, col in pills:
            _draw_rounded_rect(self.canvas, x1, 420, x2, 474, self.C_CARD, radius=10, thickness=-1)
            _draw_rounded_rect(self.canvas, x1, 420, x2, 474, col if col != self.C_MUTED else self.C_CARD_BORDER, radius=10, thickness=2)
            _draw_centered_text(self.canvas, label, x1, 420, x2, 474, font, 0.62, col, 2)

        return self.canvas


# =============================================================================
# MODE 2: PIXAR "CARS"-INSPIRED ANIMATED WINDSHIELD EYES (800x480)
# =============================================================================
class CarsEyesRenderer:
    """
    Expressive Pixar 'Cars'-style front windshield eyes for the 5-inch screen.
    Reacts live to steering, acceleration, reverse, autonomous road error,
    obstacles, and E-Stop with smooth 25 FPS gaze and natural blinking.
    """

    def __init__(self, width: int = 800, height: int = 480) -> None:
        self.width = width
        self.height = height
        self.canvas = np.zeros((height, width, 3), dtype=np.uint8)

        # Smooth animated state
        self._gaze_x: float = 0.0
        self._gaze_y: float = 0.0
        self._lid_top: float = 0.14   # 0.0 = wide open, 1.0 = closed
        self._lid_bot: float = 0.08
        self._brow_angle: float = 0.0 # >0 = determined/angry V, <0 = surprised
        self._pupil_scale: float = 1.0

        # Natural blink timer (3.0–5.5s interval)
        now = time.monotonic()
        self._next_blink_ts: float = now + random.uniform(3.0, 5.5)
        self._blink_start_ts: Optional[float] = None
        self._blink_duration: float = 0.20

        # Subtle idle glance timer
        self._idle_target_x: float = 0.0
        self._idle_target_y: float = 0.0
        self._next_idle_ts: float = now + 2.0

        # Precompute static windshield frame & white glass mask for fast RPi compositing
        self._bg_template, self._glass_mask, self._glass_poly = self._build_windshield_template()

    def _build_windshield_template(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        w, h = self.width, self.height
        bg = np.zeros((h, w, 3), dtype=np.uint8)

        # Stealth obsidian metallic black chassis body (matches all-black vehicle!)
        for y in range(h):
            t = y / float(h)
            b = int(10 + 18 * (1.0 - t))
            g = int(11 + 16 * (1.0 - t))
            r = int(13 + 15 * (1.0 - t))
            bg[y, :] = (b, g, r)

        # Subtle pearl-white top cargo lid trim strip (matches white top lid!)
        lid_trim = np.array(
            [
                [0, 0],
                [w, 0],
                [w, 18],
                [w // 2, 11],
                [0, 18],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(bg, [lid_trim], (244, 247, 250), lineType=cv2.LINE_AA)
        cv2.line(bg, (0, 18), (w // 2, 11), (150, 160, 174), 2, cv2.LINE_AA)
        cv2.line(bg, (w // 2, 11), (w, 18), (150, 160, 174), 2, cv2.LINE_AA)

        # Soft brushed-metallic sheen under the white lid edge
        sheen = np.zeros_like(bg)
        cv2.ellipse(sheen, (w // 2, 24), (int(w * 0.45), 14), 0, 0, 360, (120, 130, 145), -1, cv2.LINE_AA)
        sheen = cv2.GaussianBlur(sheen, (21, 21), 0)
        bg = cv2.addWeighted(bg, 1.0, sheen, 0.35, 0)

        # Classic trapezoidal curved windshield polygon
        poly = np.array(
            [
                [95, 58],
                [w // 2, 42],
                [w - 95, 58],
                [w - 36, h - 68],
                [w // 2, h - 52],
                [36, h - 68],
            ],
            dtype=np.int32,
        )

        # Dark rubber windshield gasket + crisp brushed silver-white outer pinstripe
        cv2.fillPoly(bg, [poly], (18, 20, 24), lineType=cv2.LINE_AA)
        cv2.polylines(bg, [poly], True, (12, 14, 18), 20, cv2.LINE_AA)
        cv2.polylines(bg, [poly], True, (175, 184, 198), 3, cv2.LINE_AA)

        # Inner glossy white sclera windshield mask
        inner_poly = np.array(
            [
                [104, 68],
                [w // 2, 54],
                [w - 104, 68],
                [w - 48, h - 78],
                [w // 2, h - 64],
                [48, h - 78],
            ],
            dtype=np.int32,
        )
        glass_mask = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(glass_mask, [inner_poly], 255, lineType=cv2.LINE_AA)

        return bg, glass_mask, inner_poly

    def _compute_blink(self, now: float) -> float:
        if self._blink_start_ts is None:
            if now >= self._next_blink_ts:
                self._blink_start_ts = now
            else:
                return 0.0

        elapsed = now - self._blink_start_ts
        if elapsed >= self._blink_duration:
            self._blink_start_ts = None
            self._next_blink_ts = now + random.uniform(3.0, 5.5)
            return 0.0

        # Smooth sine close-and-open bell curve
        phase = elapsed / self._blink_duration
        return math.sin(math.pi * phase)

    def render(
        self,
        control_mode: str = "MANUAL",
        action_status: str = "",
        emergency_stop: bool = False,
        left_pwm: int = 0,
        right_pwm: int = 0,
        steering: float = 0.0,
        throttle: float = 0.0,
        road_error_px: int = 0,
        road_detected: bool = False,
        now: Optional[float] = None,
    ) -> np.ndarray:
        t_now = time.monotonic() if now is None else now
        w, h = self.width, self.height

        # 1. Determine target mood, gaze, and iris palette from live vehicle state
        is_estop = emergency_stop or control_mode == "ESTOP" or "ACIL DUR" in action_status
        is_obstacle = (not is_estop) and (
            "ENGEL" in action_status or "DUR LEVHASI" in action_status or "ACIL FREN" in action_status
        )
        is_reversing = (left_pwm < -10 and right_pwm < -10) or throttle < -0.2
        is_moving = abs(left_pwm) > 10 or abs(right_pwm) > 10

        if is_estop:
            target_x, target_y = 0.0, 0.05
            target_lid_top = 0.30
            target_lid_bot = 0.14
            target_brow = 0.85  # Strong angled serious/alert brows
            target_pupil = 0.82
            pulse = 0.5 + 0.5 * math.sin(t_now * 7.0)
            iris_outer = (25, 30, int(185 + 60 * pulse))
            iris_inner = (75, 125, 255)
            iris_ring_glow = (150, 200, 255)
            pill_text = "ACIL DUR"
            pill_color = (60, 60, 245)
        elif is_obstacle:
            target_x, target_y = 0.0, 0.12
            target_lid_top = 0.04
            target_lid_bot = 0.04
            target_brow = -0.55  # Raised startled brows
            target_pupil = 0.78
            iris_outer = (20, 130, 235)
            iris_inner = (80, 210, 255)
            iris_ring_glow = (175, 238, 255)
            pill_text = "ENGEL / DUR"
            pill_color = (30, 180, 255)
        elif control_mode == "AUTONOMOUS":
            if road_detected:
                target_x = max(-1.0, min(1.0, road_error_px / 140.0))
                target_y = -0.05 if is_moving else 0.05
            else:
                target_x = 0.45 * math.sin(t_now * 1.4)
                target_y = 0.08
            target_lid_top = 0.18
            target_lid_bot = 0.12  # Confident slight smile squint
            target_brow = 0.28     # Focused sporty look
            target_pupil = 1.0
            iris_outer = (210, 130, 20)   # Electric ice-cyan / storm blue (BGR)
            iris_inner = (255, 225, 100)  # Bright luminous cyan (BGR)
            iris_ring_glow = (255, 250, 225)
            pill_text = "OTONOM"
            pill_color = (160, 235, 95)
        else:
            if is_moving or abs(steering) > 0.15 or abs(throttle) > 0.15:
                target_x = max(-1.0, min(1.0, steering))
                if abs(target_x) < 0.08 and (left_pwm != right_pwm):
                    target_x = max(-1.0, min(1.0, (left_pwm - right_pwm) / float(max(1, HARD_MAX_PWM))))
                target_y = 0.25 if is_reversing else (-0.12 * max(0.0, throttle))
                target_lid_top = 0.26 if is_reversing else 0.10
                target_lid_bot = 0.16 if is_reversing else 0.10
                target_brow = 0.22 if is_reversing else -0.05
            else:
                if t_now >= self._next_idle_ts:
                    self._idle_target_x = random.uniform(-0.55, 0.55)
                    self._idle_target_y = random.uniform(-0.18, 0.18)
                    self._next_idle_ts = t_now + random.uniform(2.0, 4.2)
                target_x = self._idle_target_x
                target_y = self._idle_target_y
                target_lid_top = 0.12
                target_lid_bot = 0.10
                target_brow = -0.05
            target_pupil = 1.05
            if is_reversing:
                iris_outer = (25, 130, 220)   # Warm amber accent while reversing
                iris_inner = (85, 210, 255)
                iris_ring_glow = (180, 235, 255)
                pill_text = "GERI"
                pill_color = (30, 180, 255)
            else:
                iris_outer = (195, 155, 75)   # Crisp glacier silver-blue
                iris_inner = (252, 235, 175)
                iris_ring_glow = (255, 252, 245)
                pill_text = "MANUEL"
                pill_color = (245, 248, 252)

        # 2. Smooth exponential interpolation
        alpha = 0.22
        self._gaze_x += (target_x - self._gaze_x) * alpha
        self._gaze_y += (target_y - self._gaze_y) * alpha
        self._lid_top += (target_lid_top - self._lid_top) * 0.18
        self._lid_bot += (target_lid_bot - self._lid_bot) * 0.18
        self._brow_angle += (target_brow - self._brow_angle) * 0.18
        self._pupil_scale += (target_pupil - self._pupil_scale) * 0.20

        blink = 0.0 if is_estop else self._compute_blink(t_now)

        # 3. Compose windshield sclera (white glass with soft vertical gradient)
        glass = np.zeros((h, w, 3), dtype=np.uint8)
        for y in range(40, h - 40):
            t = (y - 40) / float(max(1, h - 80))
            v = int(252 - 26 * (t ** 1.4))
            glass[y, :] = (min(255, v + 3), v, max(0, v - 4))

        # Soft blended center shadow separating left & right eyes (Pixar Cars style)
        bridge = np.zeros_like(glass)
        cv2.ellipse(bridge, (w // 2, 240), (30, 185), 0, 0, 360, (35, 38, 42), -1, cv2.LINE_AA)
        bridge = cv2.GaussianBlur(bridge, (31, 31), 0)
        glass = cv2.subtract(glass, bridge)
        cv2.line(glass, (w // 2, 65), (w // 2, h - 75), (205, 202, 200), 2, cv2.LINE_AA)

        # 4. Draw Left & Right Expressive Irises + Pupils + Dual Specular Catchlights
        gaze_dx = int(round(self._gaze_x * 68))
        gaze_dy = int(round(self._gaze_y * 38))
        eye_centers = [
            (w // 2 - 150 + gaze_dx, 245 + gaze_dy),
            (w // 2 + 150 + gaze_dx, 245 + gaze_dy),
        ]

        iris_rx, iris_ry = 76, 84
        pupil_r = int(round(36 * self._pupil_scale))

        for cx, cy in eye_centers:
            # Soft ambient shadow around iris
            cv2.ellipse(glass, (cx, cy), (iris_rx + 5, iris_ry + 5), 0, 0, 360, (175, 175, 180), -1, cv2.LINE_AA)
            # Dark limbal outer ring
            cv2.ellipse(glass, (cx, cy), (iris_rx, iris_ry), 0, 0, 360, (40, 32, 22), -1, cv2.LINE_AA)
            # Primary colored iris
            cv2.ellipse(glass, (cx, cy), (iris_rx - 6, iris_ry - 6), 0, 0, 360, iris_outer, -1, cv2.LINE_AA)
            # Inner bright luminous iris glow
            cv2.ellipse(glass, (cx, cy + 10), (iris_rx - 20, iris_ry - 22), 0, 0, 360, iris_inner, -1, cv2.LINE_AA)
            # Subtle radial iris highlight arc (color-matched to iris mood)
            cv2.ellipse(glass, (cx, cy), (iris_rx - 14, iris_ry - 14), 0, 20, 160, iris_ring_glow, 3, cv2.LINE_AA)
            # Crisp deep black pupil
            cv2.circle(glass, (cx, cy), pupil_r, (12, 12, 16), -1, cv2.LINE_AA)
            # Dual glossy white Pixar specular catchlights
            cv2.ellipse(glass, (cx - 24, cy - 26), (17, 13), -25, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(glass, (cx + 22, cy + 20), 7, (250, 250, 255), -1, cv2.LINE_AA)

        # 5. Expressive Upper & Lower Eyelids (stealth obsidian black + brushed silver rim)
        eff_top = max(self._lid_top, blink * 0.96)
        eff_bot = max(self._lid_bot, blink * 0.25)

        lid_color = (18, 21, 27)
        lid_edge = (8, 10, 14)
        lid_highlight = (170, 180, 195)

        top_base_y = int(68 + eff_top * 285)
        brow_dip = int(self._brow_angle * 58)
        top_lid_poly = np.array(
            [
                [0, 0],
                [w, 0],
                [w, top_base_y - brow_dip // 2],
                [w - 110, top_base_y - brow_dip // 3],
                [w // 2, top_base_y + brow_dip],
                [110, top_base_y - brow_dip // 3],
                [0, top_base_y - brow_dip // 2],
            ],
            dtype=np.int32,
        )
        cv2.fillPoly(glass, [top_lid_poly], lid_color, lineType=cv2.LINE_AA)
        lid_curve = np.array(
            [
                [20, top_base_y - brow_dip // 2],
                [110, top_base_y - brow_dip // 3],
                [w // 2, top_base_y + brow_dip],
                [w - 110, top_base_y - brow_dip // 3],
                [w - 20, top_base_y - brow_dip // 2],
            ],
            dtype=np.int32,
        )
        cv2.polylines(glass, [lid_curve], False, lid_edge, 7, cv2.LINE_AA)
        cv2.polylines(glass, [lid_curve - np.array([0, 8])], False, lid_highlight, 2, cv2.LINE_AA)

        bot_base_y = int((h - 62) - eff_bot * 135)
        xs = np.linspace(0, w, 41)
        # Smooth cosine cheek arc (no sharp polygon corners)
        norm_x = (xs - (w / 2.0)) / (w / 2.0)
        ys = bot_base_y + 10.0 * (norm_x ** 2) - 6.0 * np.cos(norm_x * math.pi)
        bot_curve = np.column_stack([xs, ys]).astype(np.int32)
        bot_lid_poly = np.vstack([[[0, h], [w, h]], bot_curve[::-1]]).astype(np.int32)
        cv2.fillPoly(glass, [bot_lid_poly], lid_color, lineType=cv2.LINE_AA)
        cv2.polylines(glass, [bot_curve], False, lid_edge, 5, cv2.LINE_AA)

        # Soft diagonal glossy windshield reflection streak
        refl = np.zeros_like(glass)
        refl_poly = np.array([[110, 40], [205, 40], [85, h - 50], [0, h - 50]], dtype=np.int32)
        cv2.fillPoly(refl, [refl_poly], (255, 255, 255), lineType=cv2.LINE_AA)
        glass = cv2.addWeighted(glass, 1.0, refl, 0.08, 0)

        # 6. Composite glass inside the automotive windshield template
        np.copyto(self.canvas, self._bg_template)
        mask_bool = self._glass_mask > 0
        self.canvas[mask_bool] = glass[mask_bool]

        # Re-draw crisp inner windshield rim over seam
        cv2.polylines(self.canvas, [self._glass_poly], True, (22, 22, 26), 5, cv2.LINE_AA)

        # 7. Clean bottom bezel state pill + subtle right-corner touch hint
        font = cv2.FONT_HERSHEY_SIMPLEX
        _draw_rounded_rect(self.canvas, 290, h - 48, 510, h - 10, (14, 17, 22), radius=12, thickness=-1)
        _draw_rounded_rect(self.canvas, 290, h - 48, 510, h - 10, pill_color, radius=12, thickness=2)
        _draw_centered_text(self.canvas, pill_text, 290, h - 48, 510, h - 10, font, 0.68, pill_color, 2)

        cv2.putText(self.canvas, "DOKUN: KOKPIT", (w - 178, h - 22), font, 0.52, (170, 178, 190), 1, cv2.LINE_AA)

        return self.canvas


# =============================================================================
# DUAL DISPLAY MANAGER (TOUCH + GAMEPAD + KEYBOARD MODE SWITCHER)
# =============================================================================
class DualDisplayManager:
    """
    Coordinates switching between Mode 1 (COCKPIT) and Mode 2 (EYES) via:
      - 5-inch touchscreen tap (OpenCV mouse callback with debounce)
      - Gamepad button (synced via `ui_toggle_count`)
      - Keyboard ('m' or Space)
    """

    def __init__(
        self,
        width: int = 800,
        height: int = 480,
        initial_mode: str = DisplayMode.COCKPIT,
        touch_debounce_s: float = 0.35,
    ) -> None:
        self.dashboard = Dashboard5Inch(width=width, height=height)
        self.eyes = CarsEyesRenderer(width=width, height=height)
        self.touch_debounce_s = touch_debounce_s

        self._lock = threading.Lock()
        self._mode = DisplayMode.EYES if str(initial_mode).upper() == DisplayMode.EYES else DisplayMode.COCKPIT
        self._last_toggle_ts: float = 0.0
        self._last_pad_toggle_count: int = 0

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    def set_mode(self, mode: str) -> None:
        norm = DisplayMode.EYES if str(mode).upper() == DisplayMode.EYES else DisplayMode.COCKPIT
        with self._lock:
            self._mode = norm

    def toggle_mode(self, source: str = "manual", enforce_debounce: bool = False) -> str:
        now = time.monotonic()
        with self._lock:
            if enforce_debounce and (now - self._last_toggle_ts) < self.touch_debounce_s:
                return self._mode
            self._last_toggle_ts = now
            self._mode = DisplayMode.EYES if self._mode == DisplayMode.COCKPIT else DisplayMode.COCKPIT
            new_mode = self._mode
        print(f"[EKRAN] Arayuz degistirildi ({source}) -> {new_mode}")
        return new_mode

    def sync_gamepad_toggle(self, ui_toggle_count: int) -> bool:
        """Check if gamepad UI toggle button was pressed since last frame."""
        toggled = False
        with self._lock:
            if ui_toggle_count > self._last_pad_toggle_count:
                self._last_pad_toggle_count = ui_toggle_count
                toggled = True
        if toggled:
            self.toggle_mode(source="gamepad", enforce_debounce=False)
        return toggled

    def handle_mouse_event(self, event: int, _x: int, _y: int, _flags: int, _param: object = None) -> None:
        """OpenCV mouse/touch callback: a finger tap triggers EVENT_LBUTTONDOWN."""
        if event == cv2.EVENT_LBUTTONDOWN:
            self.toggle_mode(source="dokunmatik", enforce_debounce=True)

    def render(
        self,
        frame: Optional[np.ndarray],
        road_mask: Optional[np.ndarray],
        detections: List[dict],
        road_detected: bool,
        error: int,
        left_pwm: int,
        right_pwm: int,
        u_fps: float,
        y_fps: float,
        action_status: str,
        emergency_stop: bool,
        telemetry: dict,
        last_sign: str,
        last_time: str,
        arduino_connected: bool,
        gps_badge: str = "GPS: YOK",
        heading_text: str = "--",
        mqtt_connected: bool = False,
        mission_summary: str = "Gorev Yok",
        control_mode: str = "MANUAL",
        gamepad_connected: bool = False,
        steering: float = 0.0,
        throttle: float = 0.0,
    ) -> np.ndarray:
        if self.mode == DisplayMode.EYES:
            return self.eyes.render(
                control_mode=control_mode,
                action_status=action_status,
                emergency_stop=emergency_stop,
                left_pwm=left_pwm,
                right_pwm=right_pwm,
                steering=steering,
                throttle=throttle,
                road_error_px=error,
                road_detected=road_detected,
            )

        return self.dashboard.render(
            frame=frame,
            road_mask=road_mask,
            detections=detections,
            road_detected=road_detected,
            error=error,
            left_pwm=left_pwm,
            right_pwm=right_pwm,
            u_fps=u_fps,
            y_fps=y_fps,
            action_status=action_status,
            emergency_stop=emergency_stop,
            telemetry=telemetry,
            last_sign=last_sign,
            last_time=last_time,
            arduino_connected=arduino_connected,
            gps_badge=gps_badge,
            heading_text=heading_text,
            mqtt_connected=mqtt_connected,
            mission_summary=mission_summary,
            control_mode=control_mode,
            gamepad_connected=gamepad_connected,
        )
