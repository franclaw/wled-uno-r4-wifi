#!/usr/bin/env python3
"""Restore the original Arduino USB-bridge firmware on the UNO R4 WiFi.

Two modes:

  * default - download Arduino's official updater bundle for this OS, extract
    its UNOR4-WIFI-S3-*.bin image, and flash it at 0x0.
  * --backup PATH - restore a full 8 MB dump previously written by
    scripts/flash_uno_r4_wifi.py.

The RA4M1 (Arduino sketch MCU) is never touched.  This only restores the
ESP32-S3 firmware, so Arduino IDE uploads and the Arduino WiFiS3 library work
again.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

from uno_r4_wifi_common import (
    BRIDGE_PID,
    BRIDGE_VID,
    ESP32S3_PID,
    ESP32S3_VID,
    bridge_ports,
    download_arduino_firmware,
    enter_download_mode,
    flash_image,
    serial_ports,
)


def _refuse_unrelated_port(port: str, force: bool) -> None:
    match = next((candidate for candidate in serial_ports() if candidate.device == port), None)
    if not match or match.vid is None or match.pid is None:
        return
    if (match.vid, match.pid) in ((ESP32S3_VID, ESP32S3_PID), (BRIDGE_VID, BRIDGE_PID)):
        return
    if force:
        print(f"Warning: --force-port used with unrelated USB device {match.describe()}")
        return
    raise SystemExit(f"Refusing to flash {match.describe()}; pass --force-port to override.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", type=Path, help="full 8 MB factory backup to restore")
    parser.add_argument("--firmware", type=Path, help="specific Arduino firmware .bin to restore")
    parser.add_argument("--port", help="serial port; auto-detected by USB ID when omitted")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--force-port", action="store_true")
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    temp_dir: tempfile.TemporaryDirectory[str] | None = None
    try:
        if args.backup:
            firmware = args.backup
            if not firmware.is_file():
                print(f"Backup not found: {firmware}")
                return 1
            source = f"local backup {firmware}"
        elif args.firmware:
            firmware = args.firmware
            if not firmware.is_file():
                print(f"Firmware not found: {firmware}")
                return 1
            source = str(firmware)
        else:
            temp_dir = tempfile.TemporaryDirectory(prefix="unor4wifi-restore-")
            firmware = download_arduino_firmware(Path(temp_dir.name))
            source = f"Arduino official updater ({firmware.name})"

        if args.port:
            _refuse_unrelated_port(args.port, args.force_port)

        try:
            port = enter_download_mode(args.port, timeout=args.timeout)
        except RuntimeError as exc:
            print(f"\n{exc}")
            return 1

        print()
        print(f"Restoring the Arduino USB-bridge firmware from {source}")
        print("The RA4M1 flash and any Arduino sketch on it are left untouched.")
        print()
        if not args.yes:
            answer = input("Type 'restore' to continue: ").strip().lower()
            if answer != "restore":
                print("Aborted.")
                return 1

        flash_image(port, firmware, baud=args.baud, backup=None, verify=True, timeout=args.timeout)
        print()
        print("Arduino USB-bridge firmware restored; waiting for the board to enumerate...")
        deadline = time.monotonic() + 15.0
        bridge = None
        while time.monotonic() < deadline:
            bridges = bridge_ports()
            if bridges:
                bridge = bridges[0]
                break
            time.sleep(0.25)
        if bridge is not None:
            print(f"Board is running the Arduino bridge: {bridge.describe()}")
        else:
            print("The bridge did not enumerate yet. Unplug and replug the UNO R4 WiFi,")
            print("then it should identify as 'UNO WiFi R4 CMSIS-DAP'.")
        print("It works with the Arduino IDE again.")
        return 0
    except Exception as exc:
        print(f"\nRestore failed: {exc}")
        return 1
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    sys.exit(main())
