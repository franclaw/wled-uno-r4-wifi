#!/usr/bin/env python3
"""Put the UNO R4 WiFi's ESP32-S3 into ROM download mode.

This only works while the original Arduino USB-bridge firmware is running.  It
sends the same HID feature report (0xAA) as Arduino's official updater.  If the
board is already running WLED, esptool can usually reset it automatically, so
this helper is not needed.  The hardware fallback is documented in
docs/FLASHING.md.
"""

from __future__ import annotations

import argparse
import sys

from uno_r4_wifi_common import (
    download_ports,
    hid_trigger_download_mode,
    macos_usb_diagnosis,
    wait_for_download_port,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=float, default=45.0, help="seconds to wait for the ROM port")
    args = parser.parse_args()

    ports = download_ports()
    if ports:
        print(f"Already in ESP32-S3 download mode: {ports[0].describe()}")
        return 0

    ok, message = hid_trigger_download_mode()
    print(message)
    if not ok:
        print("\nHardware fallback: short J6 pin 4 (GPIO0 / DOWNLOAD) to pin 6 (GND),")
        print("plug in USB-C, then remove the jumper.")
        return 1

    port = wait_for_download_port(timeout=args.timeout)
    if port:
        print(f"Ready: {port.describe()}")
        return 0

    print("\nThe request was sent, but the 303A:1001 download port did not appear.")
    hint = macos_usb_diagnosis()
    if hint:
        print(hint)
    else:
        print("Unplug and replug the board, or use the J6 GPIO0-to-GND jumper.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
