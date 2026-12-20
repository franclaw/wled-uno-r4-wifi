#!/usr/bin/env python3
"""Install the RA4M1 matrix bridge sketch on the UNO R4 WiFi.

The on-board 12x8 LED matrix is wired to the RA4M1, not to the ESP32-S3 that
runs WLED.  ``arduino/uno_r4_matrix_bridge`` turns the RA4M1 into a small
display controller; this script builds and uploads it with ``arduino-cli``.

Uploading to the RA4M1 only works while the Arduino USB-bridge firmware is
running on the ESP32-S3.  If WLED is currently running, this script restores
Arduino's bridge firmware first.  It then puts WLED back on the ESP32-S3 unless
``--skip-wled`` is given.

Requirements:
  * arduino-cli on PATH (or pass --arduino-cli /path/to/arduino-cli)
  * the Arduino Renesas core:
      arduino-cli core update-index
      arduino-cli core install arduino:renesas_uno
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from uno_r4_wifi_common import PROJECT_DIR, bridge_ports

SKETCH_DIR = PROJECT_DIR / "arduino" / "uno_r4_matrix_bridge"
DEFAULT_FQBN = "arduino:renesas_uno:unor4wifi"
RESTORE_SCRIPT = PROJECT_DIR / "scripts" / "restore_arduino_firmware.py"
FLASH_SCRIPT = PROJECT_DIR / "scripts" / "flash_uno_r4_wifi.py"


def find_arduino_cli(explicit: str | None) -> str:
    candidate = explicit or os.environ.get("ARDUINO_CLI") or shutil.which("arduino-cli")
    if not candidate:
        raise SystemExit(
            "arduino-cli was not found.\n"
            "Install it from https://arduino.github.io/arduino-cli/ and run this script again, or pass\n"
            "  --arduino-cli /path/to/arduino-cli"
        )
    if not Path(candidate).is_file():
        found = shutil.which(candidate)
        if not found:
            raise SystemExit(f"arduino-cli not found: {candidate}")
        candidate = found
    return candidate


def check_renesas_core(arduino_cli: str) -> None:
    proc = subprocess.run(
        [arduino_cli, "core", "list"], text=True, capture_output=True, check=False
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0 or "arduino:renesas_uno" not in output:
        raise SystemExit(
            "The Arduino Renesas core is not installed.\n"
            "Install it with:\n"
            f"  {arduino_cli} core update-index\n"
            f"  {arduino_cli} core install arduino:renesas_uno"
        )


def wait_for_bridge(timeout: float = 15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ports = bridge_ports()
        if ports:
            return ports[0]
        time.sleep(0.25)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arduino-cli", help="path to arduino-cli (default: ARDUINO_CLI or PATH)")
    parser.add_argument("--fqbn", default=DEFAULT_FQBN, help=f"board FQBN (default: {DEFAULT_FQBN})")
    parser.add_argument("--port", help="UNO R4 WiFi bridge serial port; auto-detected when omitted")
    parser.add_argument("--erase", action="store_true", help="erase ESP32-S3 flash when reflashing WLED (fresh default config)")
    parser.add_argument("--skip-wled", action="store_true", help="leave the Arduino bridge firmware on the ESP32-S3")
    args = parser.parse_args()

    arduino_cli = find_arduino_cli(args.arduino_cli)
    check_renesas_core(arduino_cli)

    bridge = next((p for p in bridge_ports() if args.port in (None, p.device)), None)
    if bridge is None and args.port:
        raise SystemExit(f"{args.port} is not a UNO R4 WiFi bridge port (expected USB 2341:1002).")

    if bridge is None:
        print("No Arduino bridge port found. Restoring Arduino's USB-bridge firmware...")
        result = subprocess.run([sys.executable, str(RESTORE_SCRIPT), "-y"], check=False)
        if result.returncode != 0:
            return result.returncode
        bridge = wait_for_bridge()
        if bridge is None:
            raise SystemExit("The board did not come up as an Arduino bridge; cannot upload to the RA4M1.")
    print(f"Using bridge port: {bridge.describe()}")

    with tempfile.TemporaryDirectory(prefix="uno-r4-matrix-build-") as build_dir:
        print("Compiling the RA4M1 matrix bridge sketch...")
        proc = subprocess.run(
            [
                arduino_cli, "compile",
                "--fqbn", args.fqbn,
                "--output-dir", build_dir,
                str(SKETCH_DIR),
            ],
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode

        print("Uploading to the RA4M1 (the bridge resets it into its bootloader)...")
        proc = subprocess.run(
            [
                arduino_cli, "upload",
                "-p", bridge.device,
                "--fqbn", args.fqbn,
                "--input-dir", build_dir,
                str(SKETCH_DIR),
            ],
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode

    print()
    print("RA4M1 matrix bridge sketch uploaded.")

    if args.skip_wled:
        print("Leaving the Arduino bridge firmware on the ESP32-S3 (--skip-wled).")
        print("Flash WLED when you are ready with: python3 scripts/flash_uno_r4_wifi.py")
        return 0

    flash_cmd = [sys.executable, str(FLASH_SCRIPT), "-y"]
    if args.erase:
        flash_cmd.append("--erase")
    print("Flashing WLED back to the ESP32-S3...")
    result = subprocess.run(flash_cmd, check=False)
    if result.returncode != 0:
        return result.returncode
    print()
    print("Done: the RA4M1 runs the matrix bridge and the ESP32-S3 runs WLED.")
    if not args.erase:
        print("If you upgraded from a WLED build without the matrix bus and the matrix stays dark,")
        print("run this script again with --erase (or reset WLED's settings) to load the default buses.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
