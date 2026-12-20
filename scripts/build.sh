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

echo "Building WLED for the UNO R4 WiFi ESP32-S3..."
pio run -e uno_r4_wifi

VERSION="$(python3 -c 'import json; print(json.load(open("package.json"))["version"])')"
echo
echo "Flashable image: firmware/WLED_${VERSION}_UNO_R4_WiFi.bin"
echo "Flash it with:   python3 scripts/flash_uno_r4_wifi.py"
