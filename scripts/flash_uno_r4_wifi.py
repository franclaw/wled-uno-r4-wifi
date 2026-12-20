#!/usr/bin/env python3
"""Flash WLED to the Arduino UNO R4 WiFi's ESP32-S3.

Safety rules:
  * Auto-selection only accepts Espressif 303A:1001 (ROM download mode) or the
    UNO R4 WiFi bridge 2341:1002.  Random /dev/cu.usbmodem* devices are ignored.
  * An explicitly supplied port is rejected if its USB ID is clearly unrelated,
    unless --force-port is given.
  * The chip is always addressed as ESP32-S3, so esptool aborts before writing
    if the selected port belongs to a classic ESP32 or another MCU.

The default action backs up the full 8 MB flash the first time, then writes the
merged image at offset 0x0 and verifies it.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from uno_r4_wifi_common import (
    BRIDGE_PID,
    BRIDGE_VID,
    ESP32S3_PID,
    ESP32S3_VID,
    backup_path_for,
    bridge_ports,
    default_firmware_path,
    download_ports,
    enter_download_mode,
    flash_image,
    run_esptool,
    serial_ports,
)


def _check_port_identity(port: str, *, force: bool) -> None:
    match = next((candidate for candidate in serial_ports() if candidate.device == port), None)
    if not match or match.vid is None or match.pid is None:
        return
    if (match.vid, match.pid) in ((ESP32S3_VID, ESP32S3_PID), (BRIDGE_VID, BRIDGE_PID)):
        return
    if force:
        print(f"Warning: --force-port used with unrelated USB device {match.describe()}")
        return
    raise SystemExit(
        f"Refusing to flash {match.describe()}.\n"
        "That USB ID does not belong to the UNO R4 WiFi. Use --force-port only if "
        "you really mean it."
    )


def _check_mode(args: argparse.Namespace) -> int:
    port = args.port
    if not port:
        ports = download_ports()
        if len(ports) == 1:
            port = ports[0].device
        elif len(ports) > 1:
            print("Multiple Espressif USB-Serial-JTAG ports found:")
            for item in ports:
                print("  " + item.describe())
            print("Pass --port explicitly.")
            return 1
        else:
            bridges = bridge_ports()
            if bridges:
                print(f"Found UNO R4 WiFi bridge: {bridges[0].describe()}")
                print("The board is not in download mode yet; run the flash command to enter it.")
                return 0
            print("No UNO R4 WiFi ESP32-S3 port found (expected 303A:1001 or 2341:1002).")
            print("  * Plug the board in with a USB-C data cable and make sure the Mac's")
            print("    screen is unlocked (macOS accessory protection can hide new devices).")
            print("  * If it still does not appear, short J6 pin 4 (GPIO0) to pin 6 (GND),")
            print("    plug in USB-C, then remove the jumper to force download mode.")
            print("  * Or pass --port /dev/cu.usbmodemXXXX explicitly.")
            return 1

    proc = run_esptool(
        ["--chip", "esp32s3", "--port", port, "--baud", str(args.baud), "flash_id"],
        capture=True,
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    print(output.strip())
    if "Chip is ESP32-S3" not in output:
        if "This chip is" in output:
            print("\nThis port is not an ESP32-S3. Nothing was written.")
        elif "Could not open" in output or "Resource temporarily unavailable" in output:
            print("\nThe port could not be opened (busy or missing). Nothing was written.")
            print("Close other serial monitors/flashers and check the cable, then retry.")
        else:
            print("\nCould not identify an ESP32-S3 on this port. Nothing was written.")
        return 1
    print("\nESP32-S3 detected. Ready to flash.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--firmware", type=Path, help="merged image to flash (default: firmware/WLED_*_UNO_R4_WiFi.bin)")
    parser.add_argument("--port", help="serial port; auto-detected by USB ID when omitted")
    parser.add_argument("--baud", type=int, default=921600)
    parser.add_argument("--timeout", type=float, default=45.0, help="seconds to wait for download mode")
    parser.add_argument("--backup", type=Path, help="path for the 8 MB factory-flash backup")
    parser.add_argument("--no-backup", action="store_true", help="do not read the factory flash first")
    parser.add_argument("--no-verify", action="store_true", help="skip the post-write verification pass")
    parser.add_argument("--erase", action="store_true", help="erase the whole flash before writing (destructive)")
    parser.add_argument("--force-port", action="store_true", help="allow an unrelated USB serial device")
    parser.add_argument("--check", action="store_true", help="detect the board/chip and exit without writing")
    parser.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args()

    try:
        firmware = args.firmware or default_firmware_path()
    except FileNotFoundError as exc:
        print(exc)
        return 1
    if not firmware.is_file():
        print(f"Firmware not found: {firmware}")
        return 1

    if args.check:
        return _check_mode(args)

    if args.port:
        _check_port_identity(args.port, force=args.force_port)

    try:
        port = enter_download_mode(args.port, timeout=args.timeout)
    except RuntimeError as exc:
        print(f"\n{exc}")
        return 1

    _check_port_identity(port, force=args.force_port)

    backup = None
    if not args.no_backup:
        backup = args.backup or backup_path_for(port)
        if backup.exists():
            print(f"Existing factory backup: {backup}")
        else:
            print(f"Factory backup will be written to: {backup}")

    print()
    print("This will replace the ESP32-S3 firmware on the UNO R4 WiFi.")
    print("The RA4M1 (Arduino sketch MCU) and its flash are not touched.  The")
    print("on-board 12x8 matrix needs the RA4M1 bridge sketch from")
    print("arduino/uno_r4_matrix_bridge (see docs/FLASHING.md).")
    print("Restore the original Arduino USB/WiFi firmware later with:")
    print("    python3 scripts/restore_arduino_firmware.py")
    print()
    if not args.yes:
        answer = input("Type 'flash' to continue: ").strip().lower()
        if answer != "flash":
            print("Aborted.")
            return 1

    try:
        flash_image(
            port,
            firmware,
            baud=args.baud,
            backup=backup,
            verify=not args.no_verify,
            erase=args.erase,
            timeout=args.timeout,
        )
    except Exception as exc:
        print(f"\nFlash failed: {exc}")
        print("\nThe board is not bricked: the ESP32-S3 ROM loader is in mask ROM.")
        print("Use the J6 GPIO0-to-GND jumper and retry, or restore with:")
        print("    python3 scripts/restore_arduino_firmware.py")
        return 1

    print()
    print("Done. WLED should boot on the ESP32-S3.")
    print("Default firmware WiFi: 'Duvspot' (set in platformio.ini CLIENT_SSID/CLIENT_PASS).")
    print("If it cannot connect it opens 'WLED-AP' (password wled1234) at http://4.3.2.1.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
