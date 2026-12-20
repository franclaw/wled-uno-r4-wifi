#!/usr/bin/env bash
# Build WLED for the Arduino UNO R4 WiFi's ESP32-S3 and produce a merged image.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v pio >/dev/null 2>&1; then
  echo "PlatformIO not found. Install it with:"
  echo "  python3 -m pip install --user platformio"
  exit 1
fi

if [ ! -d node_modules ]; then
  echo "Installing web UI build dependencies..."
  npm ci --no-audit --no-fund
fi

echo "Building the WLED web UI..."
npm run build

ARDUINO_CLI="${ARDUINO_CLI:-$(command -v arduino-cli || true)}"
if [ -n "$ARDUINO_CLI" ] && "$ARDUINO_CLI" core list 2>/dev/null | grep -q "arduino:renesas_uno"; then
  echo "Building the RA4M1 matrix bridge sketch..."
  MATRIX_TMP="$(mktemp -d)"
  trap 'rm -rf "$MATRIX_TMP"' EXIT
  "$ARDUINO_CLI" compile --fqbn arduino:renesas_uno:unor4wifi --output-dir "$MATRIX_TMP" arduino/uno_r4_matrix_bridge
  cp "$MATRIX_TMP/uno_r4_matrix_bridge.ino.bin" firmware/uno_r4_matrix_bridge.bin
else
  echo "Skipping the RA4M1 matrix bridge build (arduino-cli or arduino:renesas_uno core not found)."
  echo "Keeping the prebuilt firmware/uno_r4_matrix_bridge.bin."
fi

echo "Building WLED for the UNO R4 WiFi ESP32-S3..."
pio run -e uno_r4_wifi

VERSION="$(python3 -c 'import json; print(json.load(open("package.json"))["version"])')"
echo
echo "Flashable image: firmware/WLED_${VERSION}_UNO_R4_WiFi.bin"
echo "RA4M1 bridge:    firmware/uno_r4_matrix_bridge.bin"
echo "Flash WLED:      python3 scripts/flash_uno_r4_wifi.py"
echo "Install RA4M1:   python3 scripts/install_uno_r4_matrix.py"
