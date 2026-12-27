#!/usr/bin/env bash
# ==============================================================================
# Raspberry Pi 5 -> Arduino Uno Tek Komutla Firmware Yükleme Aracı
# Kullanım:
#   ./scripts/flash_arduino.sh                 # Otomatik port (/dev/ttyUSB0 veya /dev/ttyACM0)
#   ./scripts/flash_arduino.sh /dev/ttyUSB0    # Belirli port ile
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SKETCH_DIR="${REPO_ROOT}/arduino/motor_and_sensors"
FQBN="arduino:avr:uno"

export PATH="${HOME}/.local/bin:${PATH}"

echo "================================================================"
echo " Arduino Uno Firmware Derleme ve Yükleme (Raspberry Pi -> USB)"
echo "================================================================"

# 1. arduino-cli kurulu değilse otomatik kur
if ! command -v arduino-cli >/dev/null 2>&1; then
  echo "[*] arduino-cli bulunamadı, ~/.local/bin içine kuruluyor..."
  mkdir -p "${HOME}/.local/bin"
  curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR="${HOME}/.local/bin" sh
fi

# 2. arduino:avr çekirdeği kurulu değilse kur
if ! arduino-cli core list | grep -q "arduino:avr"; then
  echo "[*] arduino:avr çekirdeği kuruluyor (tek seferlik)..."
  arduino-cli core update-index
  arduino-cli core install arduino:avr
fi

# 3. Port belirleme
PORT="${1:-}"
if [[ -z "${PORT}" ]]; then
  for candidate in /dev/ttyUSB0 /dev/ttyACM0 /dev/ttyUSB1 /dev/ttyACM1; do
    if [[ -e "${candidate}" ]]; then
      PORT="${candidate}"
      break
    fi
  done
fi

if [[ -z "${PORT}" || ! -e "${PORT}" ]]; then
  echo "[-] HATA: Arduino USB portu bulunamadı (/dev/ttyUSB* veya /dev/ttyACM*)."
  echo "    USB kablosunu kontrol edin veya portu elle verin: $0 /dev/ttyUSB0"
  exit 1
fi

# 4. parallel_main.py çalışıyorsa port meşgul olacağı için uyar
if pgrep -f "parallel_main.py" >/dev/null 2>&1; then
  echo "[-] HATA: parallel_main.py şu an çalışıyor ve seri portu kullanıyor!"
  echo "    Önce programı kapatın (Gamepad Back+Start veya Ctrl+C), sonra tekrar deneyin."
  exit 1
fi

echo "[+] Sketch : ${SKETCH_DIR}"
echo "[+] Kart   : ${FQBN}"
echo "[+] Port   : ${PORT}"

echo "[*] Derleniyor..."
arduino-cli compile --fqbn "${FQBN}" "${SKETCH_DIR}"

echo "[*] Arduino'ya yükleniyor..."
arduino-cli upload -p "${PORT}" --fqbn "${FQBN}" "${SKETCH_DIR}"

echo "================================================================"
echo "[+] BASARILI! Yeni firmware Arduino Uno'ya yüklendi."
echo "================================================================"
