"""
Interactive 12V Motor Direction Test & Calibration Wizard.

Tests Arduino L298N channel A (ENA=10, IN1=9, IN2=8) and channel B
(ENB=5, IN3=7, IN4=6) at low, safe PWM (<= TEST_MAX_PWM = 140), diagnoses
swapped channels or reversed polarity, prints both physical L298N wiring fixes
and saves software polarity settings to `ana_program/motor_config.json`.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from typing import Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

VENV_DIR = os.path.join(PROJECT_ROOT, ".venv")
VENV_PYTHON = os.path.join(VENV_DIR, "bin", "python")
if os.path.exists(VENV_PYTHON) and os.path.realpath(sys.prefix) != os.path.realpath(VENV_DIR):
    os.execv(VENV_PYTHON, [VENV_PYTHON] + sys.argv)

from motor_safety import (
    DEFAULT_CONFIG_PATH,
    HARD_MAX_PWM,
    TEST_MAX_PWM,
    MotorConfig,
    detect_arduino_port,
    format_motor_packet,
    load_motor_config,
    save_motor_config,
)


def _send_raw(ser, payload: str, sim: bool = False) -> None:
    if sim or ser is None:
        print(f"  [SIM -> ARDUINO] {payload.strip()}")
        return
    ser.write(payload.encode("ascii"))
    ser.flush()


def emergency_brake(ser, sim: bool = False) -> None:
    try:
        _send_raw(ser, "B<0,0>\n", sim=sim)
    except Exception as exc:
        print(f"[-] Acil fren gonderim hatasi: {exc}")


def pulse_motors(
    ser,
    left_pwm: int,
    right_pwm: int,
    duration_s: float,
    config: Optional[MotorConfig] = None,
    use_raw: bool = False,
    sim: bool = False,
) -> None:
    """
    Drive motors safely for `duration_s`, refreshing the Arduino watchdog every
    0.15s, and ALWAYS send hard brake 'B<0,0>\\n' in finally (even on Ctrl+C).
    """
    clamped_l = max(-TEST_MAX_PWM, min(TEST_MAX_PWM, int(left_pwm)))
    clamped_r = max(-TEST_MAX_PWM, min(TEST_MAX_PWM, int(right_pwm)))

    if use_raw:
        packet = f"M<{clamped_l},{clamped_r}>\n"
    else:
        cfg = config if config is not None else MotorConfig()
        packet = format_motor_packet(clamped_l, clamped_r, hard_brake=False, config=cfg, manual_mode=True)

    end_time = time.monotonic() + max(0.3, min(3.0, duration_s))
    try:
        while time.monotonic() < end_time:
            _send_raw(ser, packet, sim=sim)
            remaining = end_time - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.15, remaining))
    except KeyboardInterrupt:
        print("\n[!] Test kullanici tarafindan kesildi (ACIL FREN).")
    finally:
        emergency_brake(ser, sim=sim)


def _ask_choice(prompt: str, valid: tuple) -> str:
    while True:
        ans = input(prompt).strip().lower()
        if ans in valid:
            return ans
        print(f"  Gecersiz secim. Lutfen sunlardan birini girin: {', '.join(valid)}")


def _print_wiring_advice(new_cfg: MotorConfig) -> None:
    print("\n" + "-" * 60)
    print("FIZIKSEL L298N KABLOLAMA ONERISI (Isterseniz kablolarla duzeltin):")
    if new_cfg.swap_left_right:
        print("  - Kanal A (ENA:10, IN1:9, IN2:8 / OUT1-OUT2) ile Kanal B (ENB:5, IN3:7, IN4:6 / OUT3-OUT4)")
        print("    yer degistirmis! Sol motor kablolarini OUT1-OUT2'ye, sag motor")
        print("    kablolarini OUT3-OUT4'e alin.")
    if new_cfg.invert_left:
        print("  - SOL motor ters bagli! Sol motorun L298N cikisindaki + ve -")
        print("    iki kablosunu birbiriyle yer degistirin.")
    if new_cfg.invert_right:
        print("  - SAG motor ters bagli! Sag motorun L298N cikisindaki + ve -")
        print("    iki kablosunu birbiriyle yer degistirin.")
    if not (new_cfg.swap_left_right or new_cfg.invert_left or new_cfg.invert_right):
        print("  - Tebrikler! Fiziksel kablolama tamamen dogru.")
    print("-" * 60)


def run_calibration_wizard(
    ser,
    config: MotorConfig,
    test_pwm: int,
    duration_s: float,
    sim: bool = False,
) -> MotorConfig:
    print("\n" + "=" * 60)
    print("ADIM ADIM 12V MOTOR YON KALIBRASYON SIHIRBAZI")
    print("=" * 60)
    print(f"Test gucu: {test_pwm} PWM | Sure: {duration_s:.1f} saniye")
    print("Aracin tekerleklerinin YERDEN KESIK oldugundan emin olun!")
    input("Hazir oldugunuzda Enter'a basin (Kanal A: ENA=10, IN1=9, IN2=8 test edilecek)...")

    print(f"\n[ADIM 1/2] HAM Kanal A komutu gonderiliyor: <+{test_pwm},0>")
    pulse_motors(ser, test_pwm, 0, duration_s, use_raw=True, sim=sim)

    print("\nHangi tekerlek hangi yone dondu?")
    print("  1) SOL tekerlek ILERI dondu")
    print("  2) SOL tekerlek GERI dondu (ters)")
    print("  3) SAG tekerlek ILERI dondu (kanallar ters bagli!)")
    print("  4) SAG tekerlek GERI dondu (kanal VE yon ters!)")
    print("  5) Hicbir tekerlek donmedi")
    ch_a = _ask_choice("Seciminiz (1-5): ", ("1", "2", "3", "4", "5"))

    if ch_a == "5":
        print("\n[-] Kanal A donmedi. Kontrol listesi:")
        print("    - XL4016 #2 cikis voltaji 10.0V-11.0V mu?")
        print("    - ENA=10, IN1=9, IN2=8 kablolari saglam mi?")
        print("    - Arduino GND ile L298N GND ortak bagli mi?")
        print("    - Test PWM'ini artirmayi deneyin (orn. --pwm 140).")
        return config

    input("\nSimdi Enter'a basin (Kanal B: ENB=5, IN3=7, IN4=6 test edilecek)...")
    print(f"\n[ADIM 2/2] HAM Kanal B komutu gonderiliyor: <0,+{test_pwm}>")
    pulse_motors(ser, 0, test_pwm, duration_s, use_raw=True, sim=sim)

    ch_a_is_left = ch_a in ("1", "2")
    expected_side = "SAG" if ch_a_is_left else "SOL"
    print(f"\nSimdi ({expected_side}) tekerlek hangi yone dondu?")
    print(f"  1) {expected_side} tekerlek ILERI dondu")
    print(f"  2) {expected_side} tekerlek GERI dondu (ters)")
    print("  3) Hicbir tekerlek donmedi")
    ch_b = _ask_choice("Seciminiz (1-3): ", ("1", "2", "3"))

    if ch_b == "3":
        print("\n[-] Kanal B donmedi. L298N OUT3-OUT4 ve ENB=5, IN3=7, IN4=6 kablolarini kontrol edin.")
        return config

    swap_lr = not ch_a_is_left
    ch_a_inv = ch_a in ("2", "4")
    ch_b_inv = ch_b == "2"

    # apply_motor_safety swaps first, then applies invert_left/invert_right to the
    # physical channel A (left slot) and channel B (right slot).
    # Wait: verify! If physical A is right wheel (swap=True), after swap:
    #   slot_A receives logical_right, slot_B receives logical_left.
    # Then invert_left flips slot_A (physical A / right wheel), invert_right flips slot_B (physical B / left wheel).
    # So invert_left always corresponds to physical Kanal A, invert_right always to physical Kanal B.
    new_cfg = MotorConfig(
        invert_left=ch_a_inv,
        invert_right=ch_b_inv,
        swap_left_right=swap_lr,
        max_pwm=min(config.max_pwm, HARD_MAX_PWM),
        gamepad_profile=config.gamepad_profile,
    )

    print("\n[+] Hesaplanan kalibrasyon:")
    print(f"    swap_left_right = {new_cfg.swap_left_right}")
    print(f"    invert_left     = {new_cfg.invert_left}  (Kanal A / ENA:10, IN1:9, IN2:8)")
    print(f"    invert_right    = {new_cfg.invert_right}  (Kanal B / ENB:5, IN3:7, IN4:6)")
    print(f"    max_pwm         = {new_cfg.max_pwm} (Hard limit: {HARD_MAX_PWM})")

    _print_wiring_advice(new_cfg)

    save_ans = _ask_choice(
        f"\nYazilimsal duzeltme '{os.path.basename(DEFAULT_CONFIG_PATH)}' dosyasina kaydedilsin mi? (e/h): ",
        ("e", "h"),
    )
    if save_ans == "e":
        save_motor_config(new_cfg, DEFAULT_CONFIG_PATH)
        print(f"[+] Kaydedildi: {DEFAULT_CONFIG_PATH}")
        active_cfg = new_cfg
    else:
        active_cfg = config

    verify_ans = _ask_choice("\nDogrulama sirasi calistirilsin mi? (e/h): ", ("e", "h"))
    if verify_ans == "e":
        steps = [
            ("Sol Motor ILERI", test_pwm, 0),
            ("Sag Motor ILERI", 0, test_pwm),
            ("Her Iki Motor ILERI", test_pwm, test_pwm),
            ("Yerinde SOLA Don", -test_pwm, test_pwm),
            ("Yerinde SAGA Don", test_pwm, -test_pwm),
        ]
        for label, lp, rp in steps:
            print(f"\n  >>> TEST: {label}")
            pulse_motors(ser, lp, rp, duration_s, config=active_cfg, sim=sim)
            time.sleep(0.5)
        print("\n[+] Dogrulama sirasi tamamlandi (motorlar durduruldu).")

    return active_cfg


def main() -> None:
    parser = argparse.ArgumentParser(description="12V Motor Yonu Test ve Kalibrasyon Sihirbazi")
    parser.add_argument("--serial-port", type=str, default="", help="Arduino seri portu (bos ise otomatik)")
    parser.add_argument("--baud", type=int, default=9600, help="Baud hizi (varsayilan: 9600)")
    parser.add_argument("--pwm", type=int, default=90, help=f"Test PWM degeri (50..{TEST_MAX_PWM})")
    parser.add_argument("--duration", type=float, default=1.2, help="Her darbe suresi (saniye, 0.3..3.0)")
    parser.add_argument("--sim", action="store_true", help="Arduino olmadan simulasyon modunda calistir")
    args = parser.parse_args()

    test_pwm = max(50, min(TEST_MAX_PWM, int(args.pwm)))
    duration_s = max(0.3, min(3.0, float(args.duration)))
    port = args.serial_port or detect_arduino_port()
    config = load_motor_config(DEFAULT_CONFIG_PATH)

    print("=" * 64)
    print("OTONOM KARGO ARACI - 12V MOTOR YON TESTI & KALIBRASYON")
    print("=" * 64)
    print("[GUVENLIK UYARISI]")
    print("  1. Aracin tekerlekleri YERDEN KESIK (takoz/sehpa ustunde) olmali!")
    print("  2. XL4016 #2 cikis voltajini multimetre ile 10.0V - 11.0V ayarlayin.")
    print(f"  3. Motorlar ASLA tam gucte calismaz (Test siniri: {TEST_MAX_PWM}, Mutlak sinir: {HARD_MAX_PWM}/255).")
    print("  4. Herhangi bir anda Ctrl+C ile aninda acil fren yapabilirsiniz.")
    print("-" * 64)

    ser = None
    if not args.sim:
        import serial

        try:
            ser = serial.Serial(port=port, baudrate=args.baud, timeout=0.4)
            print(f"[+] Arduino portu acildi: {port} @ {args.baud} baud")
            print("[*] Arduino reset bekleniyor (2 sn)...")
            time.sleep(2.0)

            while ser.in_waiting > 0:
                line = ser.readline().decode("utf-8", errors="replace").strip()
                if line:
                    print(f"  [ARDUINO] {line}")

            _send_raw(ser, "?\n", sim=False)
            time.sleep(0.15)
            while ser.in_waiting > 0:
                line = ser.readline().decode("utf-8", errors="replace").strip()
                if line:
                    print(f"  [ARDUINO] {line}")
        except Exception as exc:
            print(f"[-] Arduino baglanamadi ({port}): {exc}")
            print("    Simulasyon icin '--sim' parametresini kullanabilirsiniz.")
            return
    else:
        print("[!] SIMULASYON MODU AKTIF (gercek motora komut gitmeyecek).")

    try:
        while True:
            print("\n" + "-" * 64)
            print(
                f"Mevcut Ayar: swap={config.swap_left_right} | "
                f"inv_L={config.invert_left} | inv_R={config.invert_right} | "
                f"Test PWM={test_pwm} | Sure={duration_s:.1f}s"
            )
            print("-" * 64)
            print("  [1] Yon Kalibrasyon Sihirbazi (Onerilen - Adim Adim)")
            print("  [2] Sol Motor ILERI          [3] Sol Motor GERI")
            print("  [4] Sag Motor ILERI          [5] Sag Motor GERI")
            print("  [6] Her Iki Motor ILERI      [7] Her Iki Motor GERI")
            print("  [8] Yerinde SOLA Don         [9] Yerinde SAGA Don")
            print("  [0] ACIL DUR (B<0,0>)")
            print("  [p] Test PWM Degistir (50..140)")
            print("  [r] motor_config.json Sifirla")
            print("  [q] Cikis")
            choice = input("Seciminiz: ").strip().lower()

            if choice == "1":
                config = run_calibration_wizard(ser, config, test_pwm, duration_s, sim=args.sim)
            elif choice == "2":
                print(f"[>] Sol Motor ILERI ({test_pwm} PWM)...")
                pulse_motors(ser, test_pwm, 0, duration_s, config=config, sim=args.sim)
            elif choice == "3":
                print(f"[>] Sol Motor GERI (-{test_pwm} PWM)...")
                pulse_motors(ser, -test_pwm, 0, duration_s, config=config, sim=args.sim)
            elif choice == "4":
                print(f"[>] Sag Motor ILERI ({test_pwm} PWM)...")
                pulse_motors(ser, 0, test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "5":
                print(f"[>] Sag Motor GERI (-{test_pwm} PWM)...")
                pulse_motors(ser, 0, -test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "6":
                print(f"[>] Her Iki Motor ILERI ({test_pwm} PWM)...")
                pulse_motors(ser, test_pwm, test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "7":
                print(f"[>] Her Iki Motor GERI (-{test_pwm} PWM)...")
                pulse_motors(ser, -test_pwm, -test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "8":
                print(f"[>] Yerinde SOLA Don ({-test_pwm}/{test_pwm} PWM)...")
                pulse_motors(ser, -test_pwm, test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "9":
                print(f"[>] Yerinde SAGA Don ({test_pwm}/{-test_pwm} PWM)...")
                pulse_motors(ser, test_pwm, -test_pwm, duration_s, config=config, sim=args.sim)
            elif choice == "0":
                print("[!] ACIL DUR gonderildi!")
                emergency_brake(ser, sim=args.sim)
            elif choice == "p":
                raw = input(f"Yeni Test PWM degeri (50..{TEST_MAX_PWM}): ").strip()
                try:
                    val = int(raw)
                    test_pwm = max(50, min(TEST_MAX_PWM, val))
                    print(f"[+] Test PWM guncellendi: {test_pwm}")
                except ValueError:
                    print("[-] Gecersiz sayi.")
            elif choice == "r":
                config = MotorConfig(gamepad_profile=config.gamepad_profile)
                save_motor_config(config, DEFAULT_CONFIG_PATH)
                print(f"[+] {DEFAULT_CONFIG_PATH} varsayilana sifirlandi.")
            elif choice == "q":
                break
            else:
                print("[-] Gecersiz secim.")
    except KeyboardInterrupt:
        print("\n[!] Cikis yapiliyor...")
    finally:
        emergency_brake(ser, sim=args.sim)
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass
        print("[*] Motorlar durduruldu ve seri port guvenle kapatildi.")


if __name__ == "__main__":
    main()
