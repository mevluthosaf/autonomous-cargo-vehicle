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
        max_pwm: int = HARD_MAX_PWM,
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
        eff_max_pwm = max(1, min(int(max_pwm), HARD_MAX_PWM))
        _draw_rounded_rect(self.canvas, cx1, 64, cx2, 186, self.C_CARD, radius=10, thickness=-1)
        _draw_rounded_rect(self.canvas, cx1, 64, cx2, 186, self.C_CARD_BORDER, radius=10, thickness=1)
        cv2.putText(self.canvas, "MOTOR PWM", (cx1 + 14, 92), font, 0.62, self.C_CYAN, 2, cv2.LINE_AA)
        cv2.putText(self.canvas, f"MAX {eff_max_pwm}", (cx2 - 102, 92), font, 0.56, self.C_MUTED, 2, cv2.LINE_AA)

        # Left motor bar (ice-cyan forward, amber reverse)
        l_col = self.C_AMBER if left_pwm < 0 else (self.C_CYAN if left_pwm > 0 else self.C_MUTED)
        cv2.putText(self.canvas, f"SOL {left_pwm:+4d}", (cx1 + 14, 130), font, 0.64, self.C_WHITE, 2, cv2.LINE_AA)
        self._draw_bar(cx1 + 142, 111, 156, 22, abs(left_pwm) / float(eff_max_pwm), l_col)

        # Right motor bar (ice-cyan forward, amber reverse)
        r_col = self.C_AMBER if right_pwm < 0 else (self.C_CYAN if right_pwm > 0 else self.C_MUTED)
        cv2.putText(self.canvas, f"SAG {right_pwm:+4d}", (cx1 + 14, 169), font, 0.64, self.C_WHITE, 2, cv2.LINE_AA)
        self._draw_bar(cx1 + 142, 150, 156, 22, abs(right_pwm) / float(eff_max_pwm), r_col)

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
# MODE 2: REALISTIC PIXAR-3D "CARS" WINDSHIELD EYES (CRIMSON RED, 800x480)
# =============================================================================
class CarsEyesRenderer:
    """
    Realistic 3D-shaded crimson-red Pixar 'Cars'-style front windshield eyes.

    Heavy shaders (fibrous procedural irises, dual spherical 3D sclera shading,
    feathered glass reflections, obsidian+white chassis frame) are precomputed
    once at startup so 25 FPS rendering stays ultra-fast on Raspberry Pi 5.

    Front-facing gaze convention:
      - Turning RIGHT (steering > 0 / road_error_px > 0) shifts eyes to
        viewer's LEFT (vehicle's physical RIGHT).
      - Turning LEFT  (steering < 0 / road_error_px < 0) shifts eyes to
        viewer's RIGHT (vehicle's physical LEFT).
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

        # Precompute static windshield frame, 3D sclera, and realistic red iris sprites
        self._bg_template, self._glass_mask, self._glass_poly = self._build_windshield_template()
        self._sclera_template = self._build_sclera_template()
        self._refl_overlay = self._build_glass_reflection()

        self._iris_size = 188
        self._iris_crimson = self._build_iris_sprite(
            size=self._iris_size,
            deep_bgr=(14, 16, 108),
            mid_bgr=(24, 30, 195),
            bright_bgr=(58, 72, 250),
            caustic_bgr=(72, 95, 255),
            pupil_scale=1.0,
        )
        self._iris_amber_red = self._build_iris_sprite(
            size=self._iris_size,
            deep_bgr=(12, 24, 128),
            mid_bgr=(22, 68, 222),
            bright_bgr=(48, 128, 255),
            caustic_bgr=(85, 175, 255),
            pupil_scale=0.90,
        )
        self._iris_alert_red = self._build_iris_sprite(
            size=self._iris_size,
            deep_bgr=(18, 12, 145),
            mid_bgr=(32, 26, 238),
            bright_bgr=(78, 86, 255),
            caustic_bgr=(118, 132, 255),
            pupil_scale=0.82,
        )

    def _build_windshield_template(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        w, h = self.width, self.height
        bg = np.zeros((h, w, 3), dtype=np.uint8)

        # Stealth obsidian metallic black chassis body (matches all-black vehicle!)
        for y in range(h):
            t = y / float(h)
            b = int(9 + 19 * (1.0 - t))
            g = int(10 + 17 * (1.0 - t))
            r = int(12 + 16 * (1.0 - t))
            bg[y, :] = (b, g, r)

        # Pearl-white top cargo lid trim strip (matches white top lid!)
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
        cv2.polylines(bg, [poly], True, (10, 12, 16), 22, cv2.LINE_AA)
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

    def _build_sclera_template(self) -> np.ndarray:
        """
        Precompute realistic 3D dual-eyeball sclera shading with soft spherical
        dome lighting, subtle organic nose-bridge recess, and inner rim occlusion.
        """
        w, h = self.width, self.height
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

        # Dual spherical dome highlight centers slightly upper-left (3D studio light)
        d1 = np.sqrt(((xx - (w * 0.31)) / 215.0) ** 2 + ((yy - (h * 0.44)) / 185.0) ** 2)
        d2 = np.sqrt(((xx - (w * 0.69)) / 215.0) ** 2 + ((yy - (h * 0.44)) / 185.0) ** 2)
        dome = np.minimum(d1, d2)
        shade = 1.0 - 0.24 * np.clip(dome ** 1.65, 0.0, 1.35)

        # Soft vertical curvature shading
        v_norm = np.clip((yy - 50.0) / float(max(1, h - 100)), 0.0, 1.0)
        shade *= 1.0 - 0.14 * (v_norm ** 1.8)

        # Subtle organic center bridge recess separating the two eyes
        bridge_dist = np.abs(xx - (w * 0.5)) / 42.0
        bridge_shadow = np.exp(-(bridge_dist ** 2) * 1.45) * 0.22
        shade -= bridge_shadow

        # Inner windshield perimeter ambient occlusion
        dist_from_mask = cv2.distanceTransform(self._glass_mask, cv2.DIST_L2, 5)
        ao = np.clip(dist_from_mask / 48.0, 0.0, 1.0)
        shade *= 0.72 + 0.28 * (ao ** 0.75)

        shade = np.clip(shade, 0.45, 1.0)

        # Slightly cool-ivory realistic sclera tint (BGR)
        sclera = np.zeros((h, w, 3), dtype=np.uint8)
        sclera[:, :, 0] = np.clip(shade * 250.0, 0, 255).astype(np.uint8)
        sclera[:, :, 1] = np.clip(shade * 246.0, 0, 255).astype(np.uint8)
        sclera[:, :, 2] = np.clip(shade * 244.0, 0, 255).astype(np.uint8)

        # Delicate center crease line softly blurred for realism
        crease = np.zeros((h, w), dtype=np.uint8)
        cv2.line(crease, (w // 2, 58), (w // 2, h - 68), 32, 3, cv2.LINE_AA)
        crease = cv2.GaussianBlur(crease, (9, 9), 0)
        sclera = cv2.subtract(sclera, np.dstack([crease, crease, crease]))

        return sclera

    def _build_glass_reflection(self) -> np.ndarray:
        """Precompute soft feathered diagonal windshield glass sheen."""
        w, h = self.width, self.height
        refl = np.zeros((h, w, 3), dtype=np.uint8)
        poly1 = np.array([[105, 36], [195, 36], [80, h - 42], [-10, h - 42]], dtype=np.int32)
        poly2 = np.array([[215, 36], [242, 36], [128, h - 42], [100, h - 42]], dtype=np.int32)
        cv2.fillPoly(refl, [poly1], (255, 255, 255), lineType=cv2.LINE_AA)
        cv2.fillPoly(refl, [poly2], (200, 210, 220), lineType=cv2.LINE_AA)
        refl = cv2.GaussianBlur(refl, (17, 17), 0)
        return refl

    def _build_iris_sprite(
        self,
        size: int,
        deep_bgr: Tuple[int, int, int],
        mid_bgr: Tuple[int, int, int],
        bright_bgr: Tuple[int, int, int],
        caustic_bgr: Tuple[int, int, int],
        pupil_scale: float = 1.0,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """
        Procedurally synthesize a photorealistic fibrous crimson iris sprite
        in polar coordinates with limbal ring, stroma fibers, collarette,
        lower caustic glow, velvet pupil, and curved corneal reflections.
        """
        half = size / 2.0
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
        # Slightly vertically oval automotive Pixar iris shape
        nx = (xx - half) / (half * 0.88)
        ny = (yy - half) / (half * 0.96)
        r = np.sqrt(nx * nx + ny * ny)
        theta = np.arctan2(ny, nx)

        # Multi-frequency radial stroma fibers for organic realism
        fibers_a = 0.5 + 0.5 * np.sin(theta * 19.0 + r * 3.8 + 0.6 * np.sin(theta * 7.0))
        fibers_b = 0.5 + 0.5 * np.cos(theta * 41.0 - r * 5.2 + 0.5 * np.cos(theta * 13.0))
        fibers_c = 0.5 + 0.5 * np.sin(theta * 73.0 + r * 9.0)
        fiber_tex = 0.48 * fibers_a + 0.34 * fibers_b + 0.18 * fibers_c

        # Organic wavy collarette ring around r ≈ 0.54
        collarette_r = 0.53 + 0.025 * np.sin(theta * 11.0) + 0.015 * np.cos(theta * 23.0)
        collarette = np.exp(-((r - collarette_r) / 0.075) ** 2)

        # Base radial color blend: mid -> bright stroma -> dark limbal edge
        deep = np.array(deep_bgr, dtype=np.float32)
        mid = np.array(mid_bgr, dtype=np.float32)
        bright = np.array(bright_bgr, dtype=np.float32)
        caustic = np.array(caustic_bgr, dtype=np.float32)

        iris_rgb = np.zeros((size, size, 3), dtype=np.float32)
        for c in range(3):
            col = mid[c] + (bright[c] - mid[c]) * (fiber_tex * 0.82 + collarette * 0.38)
            # Subtle inner dark crypt ring near pupil edge
            pupil_shadow = np.exp(-((r - (0.37 * pupil_scale)) / 0.09) ** 2) * 0.32
            col *= 1.0 - pupil_shadow
            # Lower hemisphere luminous caustic refraction (opposite top light!)
            lower_mask = np.clip((ny - 0.05) / 0.78, 0.0, 1.0)
            caustic_band = lower_mask * np.exp(-((r - 0.62) / 0.24) ** 2)
            col = col * (1.0 - 0.55 * caustic_band) + caustic[c] * (0.55 * caustic_band)
            # Dark feathered limbal outer border (r in 0.80..1.0)
            limbal = np.clip((r - 0.76) / 0.21, 0.0, 1.0) ** 1.4
            col = col * (1.0 - limbal) + deep[c] * limbal
            iris_rgb[:, :, c] = col

        # Slight top inner shadow inside the cornea for 3D depth
        top_shade = 1.0 - 0.38 * np.clip((-ny - 0.15) / 0.85, 0.0, 1.0)
        iris_rgb *= top_shade[:, :, np.newaxis]

        # Crisp deep velvet pupil with subtle anti-aliased edge
        pr = 0.38 * pupil_scale
        pupil_alpha = np.clip((pr + 0.025 - r) / 0.035, 0.0, 1.0)
        pupil_col = np.array([6.0, 6.0, 10.0], dtype=np.float32)
        iris_rgb = iris_rgb * (1.0 - pupil_alpha[:, :, np.newaxis]) + pupil_col * pupil_alpha[:, :, np.newaxis]

        # Soft outer circular sprite alpha fading smoothly into sclera
        alpha = np.clip((1.015 - r) / 0.055, 0.0, 1.0)

        # Convert to uint8 and paint glossy curved corneal catchlights
        sprite = np.clip(iris_rgb, 0, 255).astype(np.uint8)
        cx, cy = int(half), int(half)

        # Main upper-left studio window specular reflection + small crisp companion glint
        glint = np.zeros((size, size, 3), dtype=np.uint8)
        cv2.ellipse(glint, (cx - 28, cy - 30), (19, 13), -32, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(glint, (cx - 2, cy - 44), 5, (248, 248, 255), -1, cv2.LINE_AA)
        # Small warm lower-right corneal bounce highlight
        cv2.circle(glint, (cx + 26, cy + 22), 7, (255, 246, 246), -1, cv2.LINE_AA)
        cv2.circle(glint, (cx + 38, cy + 10), 3, (250, 235, 235), -1, cv2.LINE_AA)
        # Slight soft bloom around specular reflections
        glint_blur = cv2.GaussianBlur(glint, (11, 11), 0)
        sprite = cv2.add(sprite, cv2.addWeighted(glint, 0.92, glint_blur, 0.35, 0))

        # Keep highlights strictly inside the circular eye boundary
        alpha_3 = alpha[:, :, np.newaxis]
        return sprite, alpha_3.astype(np.float32)

    def _blit_iris(self, dst: np.ndarray, sprite: np.ndarray, alpha_3: np.ndarray, cx: int, cy: int) -> None:
        """Fast ROI alpha-blend of precomputed iris sprite onto sclera."""
        sh, sw = sprite.shape[:2]
        dh, dw = dst.shape[:2]
        x1 = cx - sw // 2
        y1 = cy - sh // 2
        x2 = x1 + sw
        y2 = y1 + sh

        # Clip to frame bounds
        sx1 = max(0, -x1)
        sy1 = max(0, -y1)
        sx2 = sw - max(0, x2 - dw)
        sy2 = sh - max(0, y2 - dh)
        dx1 = max(0, x1)
        dy1 = max(0, y1)
        dx2 = min(dw, x2)
        dy2 = min(dh, y2)

        if dx2 <= dx1 or dy2 <= dy1:
            return

        roi = dst[dy1:dy2, dx1:dx2].astype(np.float32)
        src = sprite[sy1:sy2, sx1:sx2].astype(np.float32)
        a = alpha_3[sy1:sy2, sx1:sx2]
        dst[dy1:dy2, dx1:dx2] = np.clip(roi * (1.0 - a) + src * a, 0, 255).astype(np.uint8)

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

        # 1. Determine target mood, gaze, and crimson iris sprite from vehicle state
        is_estop = emergency_stop or control_mode == "ESTOP" or "ACIL DUR" in action_status
        is_obstacle = (not is_estop) and (
            "ENGEL" in action_status or "DUR LEVHASI" in action_status or "ACIL FREN" in action_status
        )
        is_reversing = (left_pwm < -10 and right_pwm < -10) or throttle < -0.2
        is_moving = abs(left_pwm) > 10 or abs(right_pwm) > 10

        iris_sprite, iris_alpha = self._iris_crimson

        if is_estop:
            target_x, target_y = 0.0, 0.05
            target_lid_top = 0.30
            target_lid_bot = 0.14
            target_brow = 0.88  # Sharp intense V-brow
            target_pupil = 0.82
            iris_sprite, iris_alpha = self._iris_alert_red
            pill_text = "ACIL DUR"
            pill_color = (60, 60, 245)
        elif is_obstacle:
            target_x, target_y = 0.0, 0.10
            target_lid_top = 0.05
            target_lid_bot = 0.05
            target_brow = -0.52  # Wide startled brow
            target_pupil = 0.88
            iris_sprite, iris_alpha = self._iris_amber_red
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
            target_brow = 0.32     # Focused sporty look
            target_pupil = 1.0
            iris_sprite, iris_alpha = self._iris_crimson
            pill_text = "OTONOM"
            pill_color = (160, 235, 95)
        else:
            if is_moving or abs(steering) > 0.15 or abs(throttle) > 0.15:
                target_x = max(-1.0, min(1.0, steering))
                if abs(target_x) < 0.08 and (left_pwm != right_pwm):
                    target_x = max(-1.0, min(1.0, (left_pwm - right_pwm) / float(max(1, HARD_MAX_PWM))))
                target_y = 0.24 if is_reversing else (-0.12 * max(0.0, throttle))
                target_lid_top = 0.26 if is_reversing else 0.12
                target_lid_bot = 0.16 if is_reversing else 0.10
                target_brow = 0.24 if is_reversing else 0.10
            else:
                if t_now >= self._next_idle_ts:
                    self._idle_target_x = random.uniform(-0.55, 0.55)
                    self._idle_target_y = random.uniform(-0.18, 0.18)
                    self._next_idle_ts = t_now + random.uniform(2.0, 4.2)
                target_x = self._idle_target_x
                target_y = self._idle_target_y
                target_lid_top = 0.14
                target_lid_bot = 0.10
                target_brow = 0.12
            target_pupil = 1.0
            if is_reversing:
                iris_sprite, iris_alpha = self._iris_amber_red
                pill_text = "GERI"
                pill_color = (30, 180, 255)
            else:
                iris_sprite, iris_alpha = self._iris_crimson
                pill_text = "MANUEL"
                pill_color = (245, 248, 252)

        # 2. Smooth exponential interpolation
        self._gaze_x += (target_x - self._gaze_x) * 0.24
        self._gaze_y += (target_y - self._gaze_y) * 0.22
        self._lid_top += (target_lid_top - self._lid_top) * 0.18
        self._lid_bot += (target_lid_bot - self._lid_bot) * 0.18
        self._brow_angle += (target_brow - self._brow_angle) * 0.18
        self._pupil_scale += (target_pupil - self._pupil_scale) * 0.20

        blink = 0.0 if is_estop else self._compute_blink(t_now)

        # 3. Start from precomputed 3D-shaded dual-eyeball sclera
        glass = self._sclera_template.copy()

        # 4. Composite realistic procedural crimson irises (MIRRORED for front-facing screen!)
        # Vehicle RIGHT (gaze_x > 0) -> screen LEFT (gaze_dx < 0)
        # Vehicle LEFT  (gaze_x < 0) -> screen RIGHT (gaze_dx > 0)
        gaze_dx = -int(round(self._gaze_x * 70))
        gaze_dy = int(round(self._gaze_y * 36))

        eye_centers = [
            (w // 2 - 148 + gaze_dx, 246 + gaze_dy),
            (w // 2 + 148 + gaze_dx, 246 + gaze_dy),
        ]

        # Subtle pulsing red radiance around irises on sclera BEFORE blitting (keeps pupils jet-black & glints pure white!)
        if is_estop:
            pulse = 0.5 + 0.5 * math.sin(t_now * 7.0)
            aura = np.zeros_like(glass)
            for cx, cy in eye_centers:
                cv2.circle(aura, (cx, cy), 98, (28, 32, int(85 + 75 * pulse)), -1, cv2.LINE_AA)
            aura = cv2.GaussianBlur(aura, (41, 41), 0)
            glass = cv2.subtract(glass, np.dstack([aura[:, :, 2] // 2, aura[:, :, 2] // 2, np.zeros((h, w), dtype=np.uint8)]))
            glass = cv2.add(glass, aura)

        for cx, cy in eye_centers:
            # Soft ambient shadow beneath iris rim for physical depth on sclera
            shadow_mask = np.zeros((h, w), dtype=np.uint8)
            cv2.ellipse(shadow_mask, (cx, cy + 4), (82, 88), 0, 0, 360, 42, -1, cv2.LINE_AA)
            shadow_mask = cv2.GaussianBlur(shadow_mask, (17, 17), 0)
            glass = cv2.subtract(glass, np.dstack([shadow_mask, shadow_mask, shadow_mask]))

            # Alpha-blend realistic crimson iris sprite
            self._blit_iris(glass, iris_sprite, iris_alpha, cx, cy)

        # 5. Smooth organic 41-point upper & lower eyelids + DYNAMIC cast shadow
        eff_top = max(self._lid_top, blink * 0.96)
        eff_bot = max(self._lid_bot, blink * 0.25)

        xs = np.linspace(0, w, 41)
        norm_x = (xs - (w / 2.0)) / (w / 2.0)  # -1 .. +1
        top_base_y = 66.0 + eff_top * 288.0
        brow_dip = self._brow_angle * 62.0
        # Smooth organic brow arch dipping smoothly toward the bridge
        arch = np.cos(norm_x * math.pi * 0.5)
        upper_ys = top_base_y + brow_dip * (arch ** 1.35) - 18.0 * (norm_x ** 2)
        top_curve = np.column_stack([xs, upper_ys]).astype(np.int32)
        top_lid_poly = np.vstack([[[0, 0], [w, 0]], top_curve[::-1]]).astype(np.int32)

        # Dynamic translucent cast shadow directly underneath the upper eyelid curve
        shadow_band = np.zeros((h, w), dtype=np.uint8)
        cv2.polylines(shadow_band, [top_curve + np.array([0, 14])], False, 96, 30, cv2.LINE_AA)
        shadow_band = cv2.GaussianBlur(shadow_band, (27, 27), 0)
        glass = cv2.subtract(glass, np.dstack([shadow_band, shadow_band, shadow_band]))

        # Fill stealth obsidian carbon-black upper eyelid
        lid_color = (17, 20, 26)
        lid_edge = (7, 9, 13)
        lid_highlight = (165, 175, 192)
        cv2.fillPoly(glass, [top_lid_poly], lid_color, lineType=cv2.LINE_AA)
        # Subtle satin sheen inside upper eyelid
        cv2.polylines(glass, [top_curve - np.array([0, 9])], False, (52, 58, 68), 6, cv2.LINE_AA)
        cv2.polylines(glass, [top_curve], False, lid_edge, 6, cv2.LINE_AA)
        cv2.polylines(glass, [top_curve - np.array([0, 6])], False, lid_highlight, 2, cv2.LINE_AA)

        # Smooth cosine lower eyelid arc
        bot_base_y = (h - 62.0) - eff_bot * 135.0
        bot_ys = bot_base_y + 10.0 * (norm_x ** 2) - 6.0 * np.cos(norm_x * math.pi)
        bot_curve = np.column_stack([xs, bot_ys]).astype(np.int32)
        bot_lid_poly = np.vstack([[[0, h], [w, h]], bot_curve[::-1]]).astype(np.int32)
        cv2.fillPoly(glass, [bot_lid_poly], lid_color, lineType=cv2.LINE_AA)
        cv2.polylines(glass, [bot_curve], False, lid_edge, 5, cv2.LINE_AA)

        # Soft feathered windshield glass reflection sheen
        glass = cv2.addWeighted(glass, 1.0, self._refl_overlay, 0.08, 0)

        # 6. Composite glass inside the automotive windshield template
        np.copyto(self.canvas, self._bg_template)
        mask_bool = self._glass_mask > 0
        self.canvas[mask_bool] = glass[mask_bool]

        # Re-draw crisp inner windshield rim over seam
        cv2.polylines(self.canvas, [self._glass_poly], True, (18, 20, 24), 5, cv2.LINE_AA)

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
        max_pwm: int = HARD_MAX_PWM,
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
            max_pwm=max_pwm,
        )
