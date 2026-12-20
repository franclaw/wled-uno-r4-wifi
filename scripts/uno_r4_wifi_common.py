"""Shared helpers for flashing the Arduino UNO R4 WiFi's ESP32-S3.

The UNO R4 WiFi is a two-MCU board:

* Renesas RA4M1  - runs Arduino sketches (not supported by WLED)
* ESP32-S3-MINI-1-N8 - 8 MB flash, no PSRAM, WiFi/BLE (this is where WLED runs)

The ESP32-S3 exposes a native USB-Serial-JTAG port (VID:PID 303A:1001) and can
be flashed with esptool.  When the original Arduino USB-bridge firmware is
running, a HID feature report (0xAA) asks it to reboot into the ROM download
loader first.  This module implements both paths and, importantly, only
auto-selects the two USB IDs that belong to this board.  Other serial devices
must never be flashed by accident.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

BRIDGE_VID = 0x2341
BRIDGE_PID = 0x1002
ESP32S3_VID = 0x303A
ESP32S3_PID = 0x1001

FLASH_BASE = 0x0
FLASH_SIZE = 8 * 1024 * 1024

# TinyUSB HID SET_REPORT(FEATURE) payload used by the official UNO R4 WiFi
# updater.  The first byte is HID report ID 0; the bridge firmware checks the
# next byte for 0xAA and calls usb_persist_restart(RESTART_BOOTLOADER).
DOWNLOAD_REPORT = bytes([0x00, 0xAA]) + bytes(63)

PROJECT_DIR = Path(__file__).resolve().parent.parent
FIRMWARE_DIR = PROJECT_DIR / "firmware"
DEFAULT_BACKUP_DIR = PROJECT_DIR / "backups"


@dataclass(frozen=True)
class PortInfo:
    device: str
    vid: Optional[int] = None
    pid: Optional[int] = None
    serial_number: Optional[str] = None
    product: Optional[str] = None
    manufacturer: Optional[str] = None

    @property
    def usb_id(self) -> str:
        if self.vid is None or self.pid is None:
            return "unknown"
        return f"{self.vid:04X}:{self.pid:04X}"

    def describe(self) -> str:
        bits = [self.device, f"[{self.usb_id}]"]
        if self.product:
            bits.append(self.product)
        if self.serial_number:
            bits.append(f"serial={self.serial_number}")
        return " ".join(bits)


def esptool_cmd() -> list[str]:
    """Return a command that runs esptool, preferring the installed module."""
    try:
        import esptool  # noqa: F401

        return [sys.executable, "-m", "esptool"]
    except Exception:
        pass

    pio_esptool = Path.home() / ".platformio" / "packages" / "tool-esptoolpy" / "esptool.py"
    if pio_esptool.is_file():
        return [sys.executable, str(pio_esptool)]

    for name in ("esptool.py", "esptool"):
        found = shutil.which(name)
        if found:
            return [found]

    raise RuntimeError(
        "esptool was not found. Install the flashing tools with:\n"
        "    python3 -m pip install -r requirements-flash.txt"
    )


def run(cmd: Iterable[str], *, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    cmd = [str(part) for part in cmd]
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, text=True, capture_output=capture)
    if check and proc.returncode != 0:
        detail = ""
        if capture:
            detail = (proc.stdout or "") + (proc.stderr or "")
        raise RuntimeError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{detail}".strip())
    return proc


def run_esptool(args: Iterable[str], *, capture: bool = False, check: bool = True) -> subprocess.CompletedProcess:
    return run([*esptool_cmd(), *args], capture=capture, check=check)


def serial_ports() -> list[PortInfo]:
    try:
        from serial.tools import list_ports
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "pyserial was not found. Install the flashing tools with:\n"
            "    python3 -m pip install -r requirements-flash.txt"
        ) from exc

    result: list[PortInfo] = []
    for port in list_ports.comports():
        result.append(
            PortInfo(
                device=port.device,
                vid=port.vid,
                pid=port.pid,
                serial_number=port.serial_number,
                product=port.product,
                manufacturer=port.manufacturer,
            )
        )
    return result


def ports_with(vid: int, pid: int) -> list[PortInfo]:
    return [port for port in serial_ports() if port.vid == vid and port.pid == pid]


def download_ports() -> list[PortInfo]:
    return ports_with(ESP32S3_VID, ESP32S3_PID)


def bridge_ports() -> list[PortInfo]:
    return ports_with(BRIDGE_VID, BRIDGE_PID)


def wait_for_download_port(timeout: float = 45.0, interval: float = 0.5) -> Optional[PortInfo]:
    deadline = time.monotonic() + timeout
    announced = False
    while time.monotonic() < deadline:
        ports = download_ports()
        if len(ports) == 1:
            return ports[0]
        if len(ports) > 1:
            names = ", ".join(port.device for port in ports)
            raise RuntimeError(
                f"More than one Espressif USB-Serial-JTAG device is connected ({names}). "
                "Pass --port explicitly so the right board is flashed."
            )
        if not announced:
            print("Waiting for the ESP32-S3 USB download port (303A:1001)", end="", flush=True)
            announced = True
        print(".", end="", flush=True)
        time.sleep(interval)
    if announced:
        print()
    return None


def hid_trigger_download_mode() -> tuple[bool, str]:
    """Send the 0xAA feature report to the Arduino USB bridge.

    Returns (success, human readable message).  Requires the ``hidapi`` module.
    """
    try:
        import hid
    except ImportError:
        return False, (
            "hidapi is not installed, so software download-mode entry is unavailable.\n"
            "Install it with: python3 -m pip install -r requirements-flash.txt\n"
            "Or use the hardware jumper: short J6 pin 4 (GPIO0) to pin 6 (GND), "
            "plug in USB-C, then remove the jumper."
        )

    try:
        infos = hid.enumerate(BRIDGE_VID, BRIDGE_PID)
    except Exception as exc:  # pragma: no cover - platform specific
        return False, f"Could not enumerate HID devices: {exc}"

    if not infos:
        return False, (
            "The Arduino USB bridge (2341:1002) is not visible over HID. "
            "The board may already be in download mode, unplugged, or the USB "
            "accessory was blocked by the operating system."
        )

    # Prefer the vendor-defined DAP HID interface, then try the rest.
    def rank(info: dict) -> tuple[int, int]:
        usage_page = int(info.get("usage_page") or 0)
        return (0 if usage_page >= 0xFF00 else 1, int(info.get("interface_number") or 0))

    errors: list[str] = []
    for info in sorted(infos, key=rank):
        device = hid.device()
        try:
            path = info["path"]
            if isinstance(path, str):
                path = path.encode()
            device.open_path(path)
            sent = device.send_feature_report(DOWNLOAD_REPORT)
            if sent is not None and int(sent) < 0:
                raise OSError(f"send_feature_report returned {sent}")
            return True, "Sent the 0xAA download-mode request to the UNO R4 WiFi bridge."
        except Exception as exc:  # try the next HID interface
            errors.append(str(exc))
        finally:
            try:
                device.close()
            except Exception:
                pass

    return False, "Could not send the download-mode request: " + "; ".join(errors)


def macos_usb_diagnosis() -> str:
    """Return an extra hint when macOS sees the board but exposes no serial port."""
    if sys.platform != "darwin":
        return ""
    try:
        proc = subprocess.run(
            ["ioreg", "-p", "IOUSB", "-l", "-w", "0"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except Exception:
        return ""

    out = proc.stdout
    if "USB JTAG/serial debug unit" in out:
        return (
            "\nmacOS can see the ESP32-S3 USB JTAG/serial debug unit, but did not "
            "create a serial device. This usually means the screen is locked and "
            "macOS accessory protection (Privacy & Security > Allow accessories to "
            "connect > Ask for New Accessories) is blocking the new USB device.\n"
            "Unlock the Mac, click Allow if prompted, then run this command again. "
            "If it still does not appear, unplug and replug the board's USB-C cable."
        )
    if "UNO WiFi R4 CMSIS-DAP" in out:
        return (
            "\nmacOS can see the Arduino USB bridge but no serial port was created. "
            "Unlock the screen, then replug the USB-C cable or use the hardware "
            "download-mode jumper."
        )
    return ""


def enter_download_mode(
    explicit_port: Optional[str] = None,
    *,
    timeout: float = 45.0,
    allow_hid: bool = True,
) -> str:
    """Return the serial device of the ESP32-S3 ROM download loader."""
    if explicit_port:
        explicit_bridge = next((port for port in bridge_ports() if port.device == explicit_port), None)
        if explicit_bridge is not None:
            if not allow_hid:
                raise RuntimeError(
                    f"{explicit_port} is the Arduino USB bridge, not the ROM download port. "
                    "Run scripts/download_mode.py or use the J6 GPIO0-to-GND jumper."
                )
            print(f"Found UNO R4 WiFi bridge: {explicit_bridge.describe()}")
            print("Requesting ESP32-S3 ROM download mode over USB HID...")
            ok, message = hid_trigger_download_mode()
            print(message)
            if ok:
                port = wait_for_download_port(timeout=timeout)
                if port:
                    print(f"Download port ready: {port.describe()}")
                    return port.device
            raise RuntimeError(
                "The board is running the Arduino bridge, but it did not enter download mode.\n"
                "Use the J6 hardware jumper (pin 4 GPIO0 to pin 6 GND) and retry."
                + macos_usb_diagnosis()
            )
        print(f"Using serial port {explicit_port}")
        return explicit_port

    ports = download_ports()
    if len(ports) == 1:
        print(f"Found ESP32-S3 download port: {ports[0].describe()}")
        return ports[0].device
    if len(ports) > 1:
        names = ", ".join(port.device for port in ports)
        raise RuntimeError(
            f"Multiple Espressif USB-Serial-JTAG devices found ({names}). "
            "Pass --port with the UNO R4 WiFi's port."
        )

    bridges = bridge_ports()
    if bridges and allow_hid:
        print(f"Found UNO R4 WiFi bridge: {bridges[0].describe()}")
        print("Requesting ESP32-S3 ROM download mode over USB HID...")
        ok, message = hid_trigger_download_mode()
        print(message)
        if ok:
            port = wait_for_download_port(timeout=timeout)
            if port:
                print(f"Download port ready: {port.describe()}")
                return port.device
    elif bridges:
        raise RuntimeError(
            "The board is running the Arduino USB bridge firmware. "
            "Run `python3 scripts/download_mode.py` first, or use the hardware jumper."
        )

    raise RuntimeError(
        "Could not find the UNO R4 WiFi ESP32-S3 USB download port.\n"
        "Expected one of:\n"
        "  * 303A:1001  ESP32-S3 USB JTAG/serial debug unit (ROM download mode)\n"
        "  * 2341:1002  UNO WiFi R4 CMSIS-DAP (Arduino bridge firmware)\n"
        "\n"
        "Checklist:\n"
        "  1. Use a USB-C data cable and a working USB-C port.\n"
        "  2. Unlock the Mac's screen. While locked, macOS can block new USB\n"
        "     accessories ('Ask for New Accessories'); unlock, click Allow if\n"
        "     prompted, then re-run this command.\n"
        "  3. If the board runs the original Arduino firmware, either run\n"
        "         python3 scripts/download_mode.py\n"
        "     or short J6 pin 4 (GPIO0 / DOWNLOAD) to pin 6 (GND), plug in USB-C,\n"
        "     then remove the jumper.\n"
        "  4. Unrelated USB serial devices are deliberately ignored; only the two\n"
        "     USB IDs above are auto-selected."
        + macos_usb_diagnosis()
    )


def recover_download_port(timeout: float = 45.0, reason: str = "after the backup reset") -> str:
    """After a reset, wait for USB to settle and return the ROM download port.

    The board either re-enumerates as the Arduino bridge (HID request needed)
    or remains a 303A:1001 download port.  A download port is only accepted
    once it has been continuously present for a moment, so a stale /dev node
    that is about to disappear is not returned.
    """
    deadline = time.monotonic() + timeout
    stable_since: Optional[float] = None
    stable_port: Optional[str] = None
    while time.monotonic() < deadline:
        bridges = bridge_ports()
        if len(bridges) == 1:
            print(f"Board rebooted into the Arduino bridge: {bridges[0].describe()}")
            print("Requesting ESP32-S3 ROM download mode over USB HID...")
            ok, message = hid_trigger_download_mode()
            print(message)
            if ok:
                port = wait_for_download_port(timeout=max(1.0, deadline - time.monotonic()))
                if port:
                    return port.device
            raise RuntimeError(
                "The board rebooted into the Arduino bridge but did not enter "
                "download mode again.\n"
                "Use the J6 hardware jumper (pin 4 GPIO0 to pin 6 GND) and retry."
                + macos_usb_diagnosis()
            )

        downloads = download_ports()
        if len(downloads) == 1:
            now = time.monotonic()
            if stable_port != downloads[0].device:
                stable_port = downloads[0].device
                stable_since = now
            elif stable_since is not None and now - stable_since >= 1.5:
                print(f"Board stayed in download mode: {downloads[0].describe()}")
                return stable_port
        else:
            stable_port = None
            stable_since = None
        time.sleep(0.25)

    raise RuntimeError(
        f"The UNO R4 WiFi did not re-appear on USB {reason}.\n"
        "Unplug and replug USB-C (with the Mac unlocked), then run the flasher again."
        + macos_usb_diagnosis()
    )


def firmware_version() -> str:
    try:
        return json.loads((PROJECT_DIR / "package.json").read_text(encoding="utf-8"))["version"]
    except Exception:
        return "unknown"


def default_firmware_path() -> Path:
    preferred = FIRMWARE_DIR / f"WLED_{firmware_version()}_UNO_R4_WiFi.bin"
    if preferred.is_file():
        return preferred
    candidates = sorted(FIRMWARE_DIR.glob("*UNO_R4_WiFi*.bin"))
    if candidates:
        return candidates[-1]
    merged = PROJECT_DIR / ".pio" / "build" / "uno_r4_wifi" / "firmware-merged.bin"
    if merged.is_file():
        return merged
    raise FileNotFoundError(
        "No flashable firmware found.\n"
        "Build it with ./scripts/build.sh, or use the prebuilt image in firmware/."
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def backup_path_for(port: str, backup_dir: Path = DEFAULT_BACKUP_DIR) -> Path:
    serial = None
    for candidate in serial_ports():
        if candidate.device == port:
            serial = candidate.serial_number
            break
    if not serial:
        serial = "unknown"
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in serial)
    return backup_dir / f"uno_r4_wifi_esp32s3_{safe}.bin"


def reset_usb_jtag(port: str) -> bool:
    """Reset an ESP32-S3 through its native USB-Serial-JTAG port.

    esptool's ``--after hard_reset`` is a no-op when the flash stub is already
    running (which is the case for ``verify_flash --before no_reset``), so the
    chip would stay in the loader instead of booting the new application.
    Toggling RTS/DTR like esptool's USBJTAGSerialReset does resets it into the
    application.  Returns False if the port could not be opened.
    """
    try:
        import serial
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise RuntimeError(
            "pyserial was not found. Install the flashing tools with:\n"
            "    python3 -m pip install -r requirements-flash.txt"
        ) from exc
    try:
        with serial.Serial(port, 115200, timeout=0.1) as con:
            con.dtr = False
            con.rts = True   # EN low -> reset
            time.sleep(0.2)
            con.rts = False  # EN high -> run
            time.sleep(0.2)
    except Exception as exc:
        print(f"Could not reset {port} through USB-Serial-JTAG: {exc}")
        return False
    return True


def flash_image(
    port: str,
    firmware: Path,
    *,
    baud: int = 921600,
    backup: Optional[Path] = None,
    verify: bool = True,
    erase: bool = False,
    timeout: float = 45.0,
) -> None:
    """Write a merged image at 0x0, optionally backing up the full 8 MB flash."""
    firmware = firmware.resolve()
    if not firmware.is_file():
        raise FileNotFoundError(firmware)
    if firmware.stat().st_size == 0:
        raise RuntimeError(f"Firmware file is empty: {firmware}")

    print()
    print(f"Firmware : {firmware}")
    print(f"Size     : {firmware.stat().st_size:,} bytes")
    print(f"SHA-256  : {sha256(firmware)}")
    print(f"Port     : {port}")
    print()

    base = ["--chip", "esp32s3", "--port", port, "--baud", str(baud)]

    if erase:
        print("Erasing the ESP32-S3 flash (NVS and filesystem will be lost)...")
        run_esptool([*base, "erase_flash"])
        port = enter_download_mode(None, timeout=timeout)

    if backup is not None:
        if backup.exists():
            print(f"Factory backup already exists, keeping it: {backup}")
        else:
            backup.parent.mkdir(parents=True, exist_ok=True)
            print(f"Reading the full 8 MB flash to {backup}")
            run_esptool([*base, "read_flash", hex(FLASH_BASE), hex(FLASH_SIZE), str(backup)])
            size = backup.stat().st_size
            if size != FLASH_SIZE:
                raise RuntimeError(f"Backup is {size} bytes, expected {FLASH_SIZE} bytes: {backup}")
            print(f"Backup written: {backup} ({sha256(backup)[:16]}...)")
            # read_flash hard-resets the chip.  It either boots the Arduino
            # bridge again (2341:1002) or stays in ROM download mode.  Wait for
            # USB to settle instead of trusting the port node that may be in
            # the middle of disappearing.
            port = recover_download_port(timeout=timeout)
            base = ["--chip", "esp32s3", "--port", port, "--baud", str(baud)]

    print("Writing WLED to the ESP32-S3...")
    run_esptool(
        [
            *base,
            "--before", "default_reset",
            "--after", "no_reset" if verify else "hard_reset",
            "write_flash", "-z",
            hex(FLASH_BASE), str(firmware),
        ]
    )

    if verify:
        # Verify while the chip is still in the ROM/stub loader, before the
        # application boots.  Once WLED runs it writes WiFi/NVS data into the
        # NVS partition at 0x9000, so a post-boot whole-image comparison would
        # always report a mismatch even though the app itself flashed fine.
        print("Verifying the written image...")
        try:
            run_esptool(
                [
                    "--chip", "esp32s3", "--port", port, "--baud", str(baud),
                    "--before", "no_reset",
                    "--after", "hard_reset",
                    "verify_flash",
                    hex(FLASH_BASE), str(firmware),
                ]
            )
            print("Flash verification passed.")
        except Exception as exc:
            print(f"Verification failed: {exc}")
            # Verification stops before the reset; reset the board manually so
            # it is not left in the loader.
            try:
                run_esptool(
                    [
                        "--chip", "esp32s3", "--port", port, "--baud", str(baud),
                        "--before", "no_reset", "--after", "hard_reset", "read_mac",
                    ]
                )
            except Exception:
                pass
            raise

    # Leave the loader and boot the freshly written image.  This has to be an
    # explicit USB-Serial-JTAG reset: see reset_usb_jtag().
    print("Resetting the ESP32-S3 into the new firmware...")
    reset_usb_jtag(port)
    time.sleep(0.5)


def platform_asset_name() -> str:
    system = platform.system()
    if system == "Darwin":
        return "unor4wifi-update-macos.zip"
    if system == "Linux":
        return "unor4wifi-update-linux.zip"
    if system == "Windows":
        return "unor4wifi-update-windows.zip"
    raise RuntimeError(f"Unsupported platform for the official updater: {system}")


def download_arduino_firmware(destination: Path) -> Path:
    """Download the official Arduino USB-bridge firmware image."""
    asset = platform_asset_name()
    url = (
        "https://github.com/arduino/uno-r4-wifi-usb-bridge/releases/latest/download/"
        + asset
    )
    destination.mkdir(parents=True, exist_ok=True)
    archive = destination / asset
    print(f"Downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "wled-uno-r4-wifi"})
    with urllib.request.urlopen(request, timeout=120) as response, archive.open("wb") as handle:
        shutil.copyfileobj(response, handle)

    with zipfile.ZipFile(archive) as bundle:
        members = [
            name
            for name in bundle.namelist()
            if name.lower().endswith(".bin") and "firmware/" in name.lower()
        ]
        if not members:
            members = [name for name in bundle.namelist() if name.lower().endswith(".bin")]
        if not members:
            raise RuntimeError(f"No firmware .bin found in {archive}")
        member = sorted(members)[-1]
        output = destination / Path(member).name
        with bundle.open(member) as source, output.open("wb") as handle:
            shutil.copyfileobj(source, handle)
    print(f"Extracted official firmware: {output}")
    return output
