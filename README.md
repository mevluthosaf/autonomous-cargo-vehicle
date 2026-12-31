# 🚚 Autonomous Cargo Delivery Vehicle

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg?logo=python)](https://www.python.org/)
[![ONNX Runtime](https://img.shields.io/badge/Inference-ONNX%20Runtime-grey.svg?logo=onnx)](https://onnxruntime.ai/)
[![YOLOv8](https://img.shields.io/badge/Object%20Detection-YOLOv8n-purple.svg)](https://github.com/ultralytics/ultralytics)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer%20Vision-green.svg?logo=opencv)](https://opencv.org/)
[![Kotlin](https://img.shields.io/badge/Mobile-Kotlin%20%7C%20Jetpack%20Compose-7F52FF.svg?logo=kotlin)](https://developer.android.com/develop/ui/compose)
[![MQTT](https://img.shields.io/badge/Telemetry-MQTT%20%7C%20UDP-orange.svg)](https://mqtt.org/)
[![Hardware](https://img.shields.io/badge/Hardware-Raspberry%20Pi%205%20%7C%20Arduino%20Uno-red.svg)](https://www.raspberrypi.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

An end-to-end **2WD autonomous cargo delivery platform** designed for campus bike paths, combining **real-time U-Net semantic path segmentation**, **YOLOv8 traffic sign & obstacle perception**, **GPS/IMU sensor fusion**, **anti-windup PID differential control**, **hardware watchdog safety**, and **dual Android companion apps** for remote fleet management and onboard sensor streaming.

<p align="center">
  <img src="assets/vehicle_road.jpg" alt="Autonomous Cargo Delivery Vehicle on Campus Bike Path" width="75%" />
</p>

---

## 📌 Table of Contents
- [Key Features & Milestones](#-key-features--milestones)
- [Mechanical Design & 3D-Printed Chassis](#-mechanical-design--3d-printed-chassis)
- [Hardware & Isolated Dual-Rail Power Architecture](#-hardware--isolated-dual-rail-power-architecture)
- [AI Perception & Multithreaded Vision Pipeline](#-ai-perception--multithreaded-vision-pipeline)
- [Hybrid Decision Arbitration, PID Control & Safety](#-hybrid-decision-arbitration-pid-control--safety)
- [Mobile Applications & Communication Protocols](#-mobile-applications--communication-protocols)
- [Repository Structure](#-repository-structure)
- [Installation & Getting Started](#-installation--getting-started)
- [Live Field Tests & Visual Results](#-live-field-tests--visual-results)
- [Roadmap (Phase 2)](#-roadmap-phase-2)
- [Project Team & Supervisor](#-project-team--supervisor)

---

## 🎯 Key Features & Milestones

* **2WD Rear-Wheel Differential Chassis (3D-Printed PLA):** Redesigned from scratch in **Fusion 360** to eliminate the lateral scrubbing, high power draw, and motor-mount constraints of the earlier 4WD prototype.
* **Isolated 12V / 5.1V Dual-Rail Power:** Powered by a 14.8V 5200 mAh 4S Li-Po battery split across two independent **XL4016** buck converters (`5.1V/5A` for Raspberry Pi 5 and `12.0V/8A` for L298N + 12V geared motors), preventing motor inrush voltage drops.
* **Parallel Edge AI Pipeline (ONNX Runtime):** Runs **U-Net (ResNet-18 encoder)** for pixel-level bike-path segmentation (~15 FPS) and **YOLOv8n** (21 traffic sign classes + dynamic obstacles, **92% mAP50**, ~10–15 FPS) concurrently via lock-protected shared memory.
* **Hybrid Arbitration & Anti-Windup PID:** Blends visual lane keeping (75%) with GPS/compass campus routing (25%), prioritizes GPS/compass on junctions and large heading errors (`>25°`), and enforces instant emergency braking on E-Stop, critical tilt (`>28°`), red light, stop sign, or close obstacles.
* **Hardware Watchdog & Ultrasonic Safety:** Arduino Uno executes hardware Timer PWM and triggers an automatic hardware lock (`LOW` on all motor pins) if serial communication drops for **1500 ms** or the front **HC-SR04** sensor detects a critical obstacle.
* **Dual Kotlin / Jetpack Compose Android Apps:**
  * **Customer & Admin Cargo App (`AutonomusCargoApp`):** Bidirectional MQTT control, 8 real campus stops (OpenStreetMap offline JSON map), A→B mission assignment, live ETA, and remote E-Stop.
  * **Onboard Sensor Telemetry App (`Robo Sensor Node`):** Streams phone GPS, IMU (compass, pitch, roll, accel, gyro), and device health at 1–20 Hz over UDP/JSON to the Raspberry Pi 5.

---

## 🛠️ Mechanical Design & 3D-Printed Chassis

The two-tier enclosure was modeled in **Fusion 360** and 3D-printed with **PLA filament (0.2 mm layer height)** to keep the center of gravity low while preserving cargo volume:

* **Lower Deck:** Rear **2× 12V 37mm 107 RPM metal-geared DC motors** (differential drive), low-friction front free-rolling support wheels, Arduino Uno R3, L298N motor driver, dual XL4016 voltage regulators, and front-mounted **HC-SR04** ultrasonic sensor.
* **Upper Deck:** Raspberry Pi 5 main compute unit, enclosed cargo bay, dedicated 4S Li-Po battery compartment, onboard sensor smartphone bay, top-front **Logitech C270** camera mount parallel to the road, and airflow/cable routing channels.

| Fusion 360 3D CAD Design | Lower-Deck 12V Motor & Wiring Layout |
| :---: | :---: |
| ![CAD Design](assets/cad_design.png) | ![Motor Wiring](assets/motor_wiring.jpg) |

---

## 🔌 Hardware & Isolated Dual-Rail Power Architecture

| Category | Component | Role / Specification |
| :--- | :--- | :--- |
| **Compute** | **Raspberry Pi 5 (8 GB LPDDR4X)** | Quad-core Arm Cortex-A76 (2.4 GHz); multithreaded vision, U-Net + YOLOv8 ONNX inference, sensor fusion, routing, MQTT, PID |
| **Embedded MCU** | **Arduino Uno R3** | 16 MHz 8-bit MCU; hardware Timer PWM generation, HC-SR04 ultrasonic reading, 1500 ms hardware Watchdog |
| **Vision Sensor** | **Logitech C270 HD Webcam** | 720p 30 FPS USB camera for real-time road & traffic sign perception |
| **Distance Sensor** | **HC-SR04 Ultrasonic Sensor** | 5V DC, 40 kHz, 2–400 cm range for immediate front obstacle detection |
| **GPS / IMU Node** | **Android Smartphone (Onboard)** | Streams fused GPS + IMU (heading, pitch, roll, accel, gyro) over UDP/JSON (1–20 Hz, Port 5005) |
| **Drive Motors** | **2× 12V 37mm Geared DC Motors** | Metal gearbox, high torque, 107 RPM nominal at 12V (rear-wheel differential drive) |
| **Motor Driver** | **L298N Dual H-Bridge** | Direction (`IN1–IN4`) and hardware PWM (`ENA`, `ENB`) control for rear drive motors |
| **Power Supply** | **Jetfire 14.8V 5200 mAh 4S Li-Po** | High-discharge main battery pack |
| **Voltage Regulation** | **2× XL4016 DC-DC Buck Converters** | Rail 1: `14.8V → 5.1V / 5A` (Raspberry Pi 5) • Rail 2: `14.8V → 12.0V / 8A` (L298N & 12V motors) |

<p align="center">
  <img src="assets/power_wiring_diagram.jpg" alt="Power Distribution and Hardware Communication Architecture" width="85%" />
</p>

---

## 🧠 AI Perception & Multithreaded Vision Pipeline

To eliminate sequential inference bottlenecks on the Raspberry Pi 5, the vision stack runs across lock-protected asynchronous threads sharing a single-frame zero-latency buffer (`SharedState`):

1. **`CameraThread`:** Continuously captures the latest frame from the Logitech C270 via V4L2 with zero-buffer lag.
2. **`UNetTrackingThread` (~15 FPS):** Runs the **U-Net (ResNet-18 Encoder)** ONNX model to produce a `640×640` binary bike-path mask and computes the horizontal path centroid ($C_x$) via OpenCV `moments`.
3. **`YoloDetectionThread` (~10–15 FPS):** Runs the **YOLOv8n** ONNX model inside a virtual safety corridor (lower 50% height, central 60% width) to avoid false braking from off-road objects, outputting speed multipliers ($\alpha \in \{0.0, 0.5, 1.0\}$).

| Model | Architecture & Training | Dataset & Preprocessing | Validation / Performance |
| :--- | :--- | :--- | :--- |
| **Road Segmentation** | **U-Net** (ResNet-18 Encoder), Dice Loss, **5-Fold Cross-Validation**, ONNX Runtime | 1,200 custom campus bike-path images (80% train / 10% val / 10% test); Auto-Orient, `640×640` Resize, Grayscale; Rotation, Brightness/Exposure, Blur & Noise augmentation | Stable real-time pixel-level segmentation at **~15 FPS** on Raspberry Pi 5 |
| **Traffic & Obstacle Detection** | **YOLOv8n**, ONNX Runtime | `640×640` augmented dataset covering **21 traffic sign classes** (stop, red/yellow/green lights, no entry, crosswalk, railway, directional & warning signs) + dynamic obstacles (pedestrians, cones, boxes, speed bumps) | **92% mAP50** on test set; **~10–15 FPS** parallel inference on Raspberry Pi 5 |

---

## 🔄 Hybrid Decision Arbitration, PID Control & Safety

```text
  [Logitech C270] ──► U-Net (Path Mask & Error e) + YOLOv8n (Signs, Lights, Obstacles)
  [Phone UDP/JSON] ─► GPS + IMU Heading Fusion (EMI-mitigated) ──► Campus Route Engine (8 Stops)
  [MQTT Cloud] ─────► Customer / Admin App (A→B Mission, Remote E-Stop, Live Telemetry)
                                             │
                                             ▼
                       ┌───────────────────────────────────────────┐
                       │     Priority Safety & Emergency Check     │
                       │ E-Stop │ Tilt > 28° │ Sensor Loss │ YOLO  │
                       └─────────────────────┬─────────────────────┘
                                             │ Safe & Active Mission
                                             ▼
                       ┌───────────────────────────────────────────┐
                       │  Hybrid Steering & Anti-Windup PID (2WD)  │
                       │  Normal: 75% U-Net PID + 25% GPS/Compass  │
                       │  Junction / Heading Error > 25°: GPS Dom. │
                       │  Scaled by YOLO Speed Multiplier (α)      │
                       └─────────────────────┬─────────────────────┘
                                             │ USB Serial (UART)
                                             ▼
                       ┌───────────────────────────────────────────┐
                       │  Arduino Uno Hardware Watchdog (1500 ms)  │
                       │  + HC-SR04 Front Ultrasonic Hard Lock     │
                       └─────────────────────┬─────────────────────┘
                                             │ Hardware PWM [50..220]
                                             ▼
                              L298N Driver ──► 2× 12V Rear DC Motors
```

### Tuned Anti-Windup PID Parameters
Calibrated via field heuristic tuning for oscillation-free tracking:
* **Proportional / Integral / Derivative Gains:** $K_p = 0.45$, $K_i = 0.01$, $K_d = 0.15$
* **Integral Anti-Windup Limit:** $L_{\text{windup}} = 50$
* **Base Cruise PWM & Hardware Range:** $V_{\text{base}} = 150$, clamped to `[50, 220]`
* **Emergency Override:** Any E-Stop, critical tilt (`>28°`), sensor dropout, red light, stop sign, or critical ultrasonic obstacle immediately commands `(0, 0)` braking and resets the PID integral term.

---

## 📱 Mobile Applications & Communication Protocols

Two native Android applications built with **Kotlin** and **Jetpack Compose** complete the remote management and onboard sensing stack:

1. **Customer & Admin Cargo Tracking App (`mobile/AutonomusCargoApp`):**
   * **Customer Panel:** Select pickup (`A`) and drop-off (`B`) stops across **8 real Selçuk University campus bike-path stops** (derived from OpenStreetMap), track live vehicle location, delivery stages (*Preparing → En Route → Arrived → Delivered*), ETA, and confirm delivery.
   * **Admin Panel:** Remote Emergency Stop (`E-Stop`), drive reset, map-based mission assignment, full live telemetry (GPS, speed, left/right motor RPM & PWM, battery, temperature, front obstacle distance, IMU angles, PID status), plus toggleable live MQTT / offline simulation mode.
2. **Onboard Sensor Telemetry App — Robo Sensor Node (`mobile/Android_sensor_telemetry_app`):**
   * Streams onboard smartphone GPS, compass/rotation vector, pitch, roll, accelerometer, gyroscope, and battery/thermal health via UDP/JSON (1–20 Hz, Port 5005) with foreground service WakeLock and power-saving Stealth/Dark mode.
   * On the Raspberry Pi 5 receiver side, compass heading is fused with GPS course while moving to suppress DC motor electromagnetic interference (EMI).

### System Communication Matrix

| Channel / Component | Protocol / Format | Payload & Function |
| :--- | :--- | :--- |
| **Campus Map Data Model** | Local JSON (`selcuk_bisiklet_yollari.json`) | Map bounds, bike-path polygons, 8 campus stops, and inter-stop route waypoints |
| **Onboard Sensor Stream** | UDP / JSON (`1–20 Hz`, Port `5005`) | GPS (lat, lon, alt, speed, bearing, accuracy), IMU (heading, pitch, roll, accel, gyro), device health |
| **Cloud Telemetry & Status** | MQTT (`QoS 0/1`, LWT, `2 Hz`) | Online status, live coordinates, motor RPM/PWM, battery, temperature, obstacle distance, PID & mission state |
| **Remote Commands & ACK** | MQTT (`QoS 1 + ACK`) | Pickup/drop-off mission dispatch, delivery confirmation, remote E-Stop, and acknowledgement |
| **Embedded Motor Control** | USB Serial (UART) | Left/right wheel PWM packets, hard-brake command, and 1500 ms hardware Watchdog supervision |

---

## 📁 Repository Structure

```text
autonomous-cargo-vehicle/
├── ana_program/                    # Raspberry Pi 5 autonomous driving stack
│   ├── parallel_main.py            # Main multithreaded controller (U-Net + YOLOv8 + PID + MQTT + UDP)
│   ├── decision_arbiter.py         # Hybrid safety & steering arbitration engine
│   ├── navigator.py                # Campus bike-path routing & ETA engine
│   ├── telemetry_receiver.py       # UDP/JSON GPS+IMU receiver & heading fusion
│   ├── mqtt_bridge.py              # Bidirectional MQTT telemetry & command bridge
│   ├── display_ui.py               # Unified onboard live monitoring dashboard
│   ├── motor_safety.py             # PWM limits, watchdog & motor safety helpers
│   ├── gamepad_controller.py       # Manual override & field-test gamepad support
│   └── data/selcuk_bisiklet_yollari.json
├── arduino/motor_and_sensors/      # Arduino Uno R3 firmware (PWM, HC-SR04, 1500 ms Watchdog)
├── scripts/flash_arduino.sh        # One-command Raspberry Pi -> Arduino Uno firmware flasher
├── goruntuIsleme/                  # U-Net 5-Fold & YOLOv8 training / offline video test scripts
├── mobile/
│   ├── AutonomusCargoApp/          # Customer & Admin Cargo Tracking Android app (Kotlin/Compose)
│   └── Android_sensor_telemetry_app/ # Robo Sensor Node UDP telemetry Android app (Kotlin/Compose)
├── OSmap/                          # OpenStreetMap campus bike-path extraction scripts
├── tests/                          # Autonomous pipeline unit & integration tests
└── assets/                         # Vehicle photos, CAD renders, diagrams & UI screenshots
```

---

## 🚀 Installation & Getting Started

### 1. Clone the Repository
```bash
git clone https://github.com/mevluthosaf/autonomous-cargo-vehicle.git
cd autonomous-cargo-vehicle
```

### 2. Install Python Dependencies
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Flash the Arduino Uno Firmware
Upload [motor_and_sensors.ino](arduino/motor_and_sensors/motor_and_sensors.ino) via the Arduino IDE or directly from the Raspberry Pi 5 using the automated script:
```bash
./scripts/flash_arduino.sh
```

### 4. Run the Multithreaded Autonomous Controller
```bash
python ana_program/parallel_main.py
```

### 5. Build & Install Mobile Companion Apps
Open `mobile/AutonomusCargoApp` (Customer/Admin app) and `mobile/Android_sensor_telemetry_app` (Robo Sensor Node) in **Android Studio** to build and deploy to Android devices.

---

## 📸 Live Field Tests & Visual Results

### Perception & Onboard Monitoring

| Real-Time U-Net Bike-Path Segmentation | YOLOv8n Traffic Sign & Light Detection |
| :---: | :---: |
| ![U-Net Segmentation](assets/segmentation_live.png) | ![YOLOv8 Detection](assets/yolo_detection.png) |

| Onboard Live Dashboard (Software View) | Vehicle Front View & Onboard Display |
| :---: | :---: |
| ![Dashboard Preview](assets/dashboard_preview.png) | ![Onboard Display](assets/vehicle_onboard_ui.jpg) |

### Mobile Companion Applications

| Admin Map & Mission Assignment | Admin Live Telemetry | Robo Sensor Node (UDP/JSON) |
| :---: | :---: | :---: |
| ![Cargo App Map](assets/mobile_cargo_map.jpg) | ![Cargo App Telemetry](assets/mobile_cargo_telemetry.jpg) | ![Sensor Node App](assets/mobile_sensor_node.jpg) |

---

## 🗺️ Roadmap (Phase 2)

1. **Comprehensive Campus Field Benchmarks:** End-to-end autonomous delivery trials across all 8 campus stops under varying lighting, shadow, and pedestrian densities to benchmark lateral tracking error, junction turn accuracy, braking distance, and battery efficiency.
2. **Dynamic Obstacle Avoidance:** Extend the arbitration layer with a local path-planning algorithm so the vehicle can safely maneuver around static or moving in-lane obstacles rather than only coming to a stop.

---

## 👥 Project Team & Supervisor

* **Developers:** Zeliha Önel & Mevlüt Hoşaf & Burak Güdücü
* **Academic Advisor:** Assoc. Prof. Dr. Ömer Kaan Baykan
* **Institution:** Konya Technical University — Department of Computer Engineering
