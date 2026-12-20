"""PlatformIO post-build hook: build a single flashable image for the UNO R4 WiFi.

The ESP32-S3 Arduino core produces four separate images.  Most flashers (and
`esptool write_flash 0x0 ...`) expect one merged image.  This hook mirrors what
WLED's CI does for its ESP32-S3 targets:

    0x00000  bootloader.bin
    0x08000  partitions.bin
    0x0e000  boot_app0.bin (from framework-arduinoespressif32)
    0x10000  firmware.bin (WLED application)

Flash mode is DIO (80 MHz): a QIO bootloader header made this board reset in a
watchdog loop before the application started.

The result is written to .pio/build/<env>/firmware-merged.bin and copied to
firmware/WLED_<version>_UNO_R4_WiFi.bin together with a SHA-256 checksum.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

Import("env")  # noqa: F821 - provided by PlatformIO/SCons


def _find_boot_app0(framework_dir: Path) -> Path:
    candidates = [
        framework_dir / "tools" / "partitions" / "boot_app0.bin",
        framework_dir / "tools" / "partitions" / "boot_app0.bin",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("boot_app0.bin not found in framework-arduinoespressif32")


def merge_images(source, target, env):
    project_dir = Path(env.subst("$PROJECT_DIR"))
    build_dir = Path(env.subst("$BUILD_DIR"))
    platform = env.PioPlatform()

    bootloader = build_dir / "bootloader.bin"
    partitions = build_dir / "partitions.bin"
    application = build_dir / "firmware.bin"
    merged = build_dir / "firmware-merged.bin"

    missing = [str(p) for p in (bootloader, partitions, application) if not p.is_file()]
    if missing:
        print(f"[uno_r4_wifi] Skipping merged image, missing: {', '.join(missing)}")
        return

    framework_dir = Path(platform.get_package_dir("framework-arduinoespressif32"))
    boot_app0 = _find_boot_app0(framework_dir)
    esptool_dir = Path(platform.get_package_dir("tool-esptoolpy"))
    esptool = esptool_dir / "esptool.py"
    if not esptool.is_file():
        esptool = esptool_dir / "esptool"

    cmd = [
        sys.executable,
        str(esptool),
        "--chip", "esp32s3",
        "merge_bin",
        "-o", str(merged),
        "--flash_mode", "dio",
        "--flash_freq", "80m",
        "--flash_size", "8MB",
        "0x0", str(bootloader),
        "0x8000", str(partitions),
        "0xe000", str(boot_app0),
        "0x10000", str(application),
    ]
    print("[uno_r4_wifi] Creating merged flash image")
    subprocess.check_call(cmd)

    version = json.loads((project_dir / "package.json").read_text(encoding="utf-8"))["version"]
    firmware_dir = project_dir / "firmware"
    firmware_dir.mkdir(exist_ok=True)
    output = firmware_dir / f"WLED_{version}_UNO_R4_WiFi.bin"
    ota_output = firmware_dir / f"WLED_{version}_UNO_R4_WiFi.ota.bin"
    shutil.copy2(merged, output)
    shutil.copy2(application, ota_output)

    merged_digest = hashlib.sha256(output.read_bytes()).hexdigest()
    ota_digest = hashlib.sha256(ota_output.read_bytes()).hexdigest()
    sums = [
        f"{merged_digest}  {output.name}",
        f"{ota_digest}  {ota_output.name}",
    ]
    # RA4M1 matrix bridge sketch, if present in firmware/ (built by scripts/build.sh
    # when arduino-cli and the arduino:renesas_uno core are installed).
    bridge_output = firmware_dir / "uno_r4_matrix_bridge.bin"
    if bridge_output.is_file():
        bridge_digest = hashlib.sha256(bridge_output.read_bytes()).hexdigest()
        sums.append(f"{bridge_digest}  {bridge_output.name}")
        print(f"[uno_r4_wifi] RA4M1 bridge:    {bridge_output.relative_to(project_dir)}")
    (firmware_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print(f"[uno_r4_wifi] USB flash image: {output.relative_to(project_dir)}")
    print(f"[uno_r4_wifi] OTA image:       {ota_output.relative_to(project_dir)}")
    print(f"[uno_r4_wifi] SHA-256:         {merged_digest}")


env.AddPostAction("$BUILD_DIR/firmware.bin", merge_images)  # noqa: F821
