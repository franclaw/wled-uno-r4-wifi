# Flashing and restoring the UNO R4 WiFi ESP32-S3

This page covers the practical details: which USB IDs matter, how to enter the
ESP32-S3 ROM loader, how to flash safely, how to update over WiFi, and how to
put Arduino's firmware back.

## TL;DR

```bash
python3 -m pip install -r requirements-flash.txt
python3 scripts/flash_uno_r4_wifi.py
```

If that cannot find the board, use the hardware jumper (J6 pin 4 to pin 6),
plug in USB-C, remove the jumper, and run it again. On macOS, unlock the screen
first (see [macOS USB accessory protection](#macos-usb-accessory-protection)).

## USB identities

| Mode | VID:PID | Product string | Serial port |
| --- | --- | --- | --- |
| Arduino bridge firmware | `2341:1002` | `UNO WiFi R4 CMSIS-DAP` | yes |
| ESP32-S3 ROM download | `303A:1001` | `USB JTAG/serial debug unit` | yes |
| WLED running | `303A:1001` | `USB JTAG/serial debug unit` | yes (USB CDC console) |

The ESP32-S3's native USB-Serial-JTAG keeps the same `303A:1001` identity in ROM
download mode and while WLED runs. That is why `esptool` can reset a
WLED-running board back into download mode automatically.

The flasher **only** auto-selects those two USB IDs. A random
`/dev/cu.usbmodem*` (an ESP32 badge, a GPS, a modem, etc.) is ignored. If you
pass `--port` explicitly and the USB ID is clearly unrelated, the script refuses
unless you add `--force-port`. It also always tells esptool `--chip esp32s3`, so
a classic ESP32 is rejected before anything is written.

## Install the tools

```bash
python3 -m pip install -r requirements-flash.txt
```

This installs:

* `esptool` (4.x) - reads/writes the ESP32-S3 flash
* `pyserial` - serial-port discovery and VID/PID filtering
* `hidapi` - sends the download-mode HID request to the Arduino bridge

Building from source additionally needs PlatformIO and Node.js:

```bash
python3 -m pip install --user platformio
./scripts/build.sh
```

## Enter download mode

### Software: while the Arduino bridge is running

The official Arduino updater puts the board into download mode with a HID
feature report. The bridge firmware's `DAPHIDDevice::_onSetFeature()` checks for
`0xAA` and calls `usb_persist_restart(RESTART_BOOTLOADER)`. Our helper does the
same:

```bash
python3 scripts/download_mode.py
```

The `scripts/flash_uno_r4_wifi.py` command does this automatically when it sees
`2341:1002`. It then waits up to 45 seconds for `303A:1001` to appear.

### Hardware: J6 jumper (always works)

1. Unplug USB-C.
2. Short **J6 pin 4 (`ESP_DOWNLOAD` / GPIO0)** to **J6 pin 6 (GND)** with a
   jumper wire, tweezers, or a paper clip.
3. Plug in USB-C. The ESP32-S3 samples GPIO0 low and enters ROM download mode.
4. Remove the jumper. The board stays in download mode until reset or power
   loss.
5. Run the flasher.

No 3.3 V or 5 V is involved; J6 only has signals and GND. Do not short pin 4 to
anything except pin 6.

### While WLED is already running

WLED uses the ESP32-S3's native USB-Serial-JTAG (`ARDUINO_USB_MODE=1`). esptool
can normally reset it into download mode with its standard DTR/RTS sequence, so
just run the flasher. If the board has crashed or USB is not responding, use the
J6 jumper.

## Flash

### Recommended: the script

```bash
python3 scripts/flash_uno_r4_wifi.py
```

What it does:

1. Finds the board by USB ID.
2. Enters download mode if needed (HID or explicit port).
3. On the first run, reads the full **8 MB** factory flash into
   `backups/uno_r4_wifi_esp32s3_<serial>.bin`. This is your personal restore
   image, including the RA4M1's companion data and the ESP32-S3's factory NVS.
4. Writes `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` at `0x0`.
5. Verifies the written region.
6. Resets the board into WLED.

Useful options:

```bash
# Only detect the board/chip; write nothing
python3 scripts/flash_uno_r4_wifi.py --check

# Use a specific port (still verified as ESP32-S3 by esptool)
python3 scripts/flash_uno_r4_wifi.py --port /dev/cu.usbmodemXXXX

# Skip the 8 MB backup (faster, but keep a backup somewhere!)
python3 scripts/flash_uno_r4_wifi.py --no-backup

# Erase NVS/SPIFFS too (destructive; normally not needed)
python3 scripts/flash_uno_r4_wifi.py --erase

# Fully non-interactive
python3 scripts/flash_uno_r4_wifi.py -y
```

### Manual esptool

If you prefer to see every command:

```bash
# Backup the full 8 MB flash
python3 -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX --baud 921600 \
  read_flash 0 0x800000 backups/factory.bin

# Write the merged image at 0x0
python3 -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX --baud 921600 \
  write_flash -z 0x0 firmware/WLED_16.0.1_UNO_R4_WiFi.bin

# Verify
python3 -m esptool --chip esp32s3 --port /dev/cu.usbmodemXXXX --baud 921600 \
  verify_flash 0x0 firmware/WLED_16.0.1_UNO_R4_WiFi.bin
```

The merged image contains the bootloader, partition table, `boot_app0`, and WLED,
so `0x0` is correct for the ESP32-S3. Do not write it at `0x10000`.

## After flashing

WLED boots and creates an access point:

* SSID: **`WLED-AP`**
* Password: **`wled1234`**
* URL: **<http://4.3.2.1>**

Configure your WiFi, then set the LED output in **Config > LED Preferences**.
The build default is 30 WS2812 RGB pixels on **GPIO42** (J6 pin 1). GPIO41 (J6
pin 2) is the other clean output.

## Updating WLED over WiFi (OTA)

Use the **application-only** image, not the merged USB image:

```
firmware/WLED_16.0.1_UNO_R4_WiFi.ota.bin
```

Upload it from WLED's **Security & Updates** page. The 8 MB layout has two 2 MB
app slots, so OTA works and can be rolled back by flashing the other slot.

Do **not** upload `WLED_16.0.1_UNO_R4_WiFi.bin` (the merged image) through the
OTA page. It starts with a bootloader header and is meant for `esptool` at
`0x0`.

## Restore Arduino's firmware

### Automatic (recommended)

```bash
python3 scripts/restore_arduino_firmware.py
```

The script downloads Arduino's official updater bundle for your OS from
`arduino/uno-r4-wifi-usb-bridge` (latest release), extracts the
`UNOR4-WIFI-S3-*.bin` image, and writes it at `0x0`. The RA4M1 is not touched.

### From your own factory backup

```bash
python3 scripts/restore_arduino_firmware.py \
  --backup backups/uno_r4_wifi_esp32s3_<serial>.bin
```

This restores the full 8 MB image captured by the flasher. It is the most
faithful restore if you want the exact factory state.

### Manual official updater

Arduino also publishes a GUI/terminal updater for Windows, macOS, and Linux:

<https://github.com/arduino/uno-r4-wifi-usb-bridge/releases/latest>

Download `unor4wifi-update-<os>.zip`, extract it, and run `update.command`
(macOS/Linux) or `update.bat` (Windows). It uses the same HID request and
`espflash` to write the bridge firmware. The bundled binaries are x86_64; on
Apple silicon they run under Rosetta 2.

After restoring, unplug and replug USB-C. The board should enumerate as
`UNO WiFi R4 CMSIS-DAP` and Arduino IDE uploads work again.

## macOS USB accessory protection

This one is worth knowing because it looks like a dead board but is not.

On Apple silicon Macs, macOS protects the USB-C ports with **Transport
Restriction Manager (TRM)** and the **"Allow accessories to connect"** setting
(default: *Ask for New Accessories*). While the screen is **locked**, a *new*
USB device can be enumerated but is not registered with a driver. Symptoms:

* `ioreg` shows `USB JTAG/serial debug unit` (`303A:1001`).
* No `/dev/cu.usbmodem*` device appears.
* `system_profiler SPUSBDataType` may show nothing useful.
* The kernel log says `device functionality blocked by transport restrictions`.
* `esptool` cannot open a port.

The fix is physical:

1. Unlock the Mac.
2. If macOS asks **"Allow accessory to connect?"**, click **Allow**.
3. Re-run the flasher. If the device still does not appear, unplug and replug
   USB-C (while unlocked).

The UNO's ROM loader is fine; only the host's USB policy is in the way. This is
also why a board that flashed earlier can suddenly "disappear" after the screen
locks and the board resets.

## Linux permissions

For `/dev/ttyACM*`, add your user to the `dialout` group (Debian/Ubuntu) or
`uucp` (Arch):

```bash
sudo usermod -aG dialout "$USER"
# log out and back in
```

If the Espressif USB device is not accessible, a udev rule also works:

```bash
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="303a", MODE="0666"' | \
  sudo tee /etc/udev/rules.d/60-esp32s3.rules
sudo udevadm control --reload-rules
sudo udevadm trigger
```

## Windows notes

Windows 10/11 usually binds the ESP32-S3 USB-Serial-JTAG to the built-in CDC
driver and exposes a `COMx` port. If no port appears, install the Espressif
USB-JTAG/Serial driver or try a different USB-C cable/port. The flasher filters
by USB VID/PID, but you can also pass `--port COMx`.

## Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `Could not find the UNO R4 WiFi ESP32-S3 USB download port` | Cable/port, locked macOS screen, or board not in download mode. Use the J6 jumper. |
| Board visible in `ioreg` but no `/dev/cu.usbmodem*` | macOS TRM / locked screen. Unlock and Allow, then replug. |
| `This chip is ESP32, not ESP32-S3` | You selected an unrelated ESP32 board. Nothing was written. Pick the UNO's port. |
| `Could not open ... Resource temporarily unavailable` | Another serial monitor/flasher has the port. Close it and retry. |
| `Failed to connect to ESP32-S3` | Try the J6 jumper, a different cable, or lower `--baud 115200`. |
| Flash succeeds but no `WLED-AP` | Wait 10-15 s, check the serial console, and confirm the app image was used for OTA (not the merged image). |
| Serial shows `ESP-ROM ... rst:0x7 (TG0WDT_SYS_RST)` repeating every ~1.3 s | The bootloader image header is QIO; this board needs **DIO**. Flash the merged image built by `pio-scripts/uno_r4_wifi_merge.py` (it re-merges with `--flash_mode dio`), not `bootloader.bin` directly. |
| On-board 12x8 matrix stays dark | Expected: it is wired to the RA4M1, not the ESP32-S3. |
| Arduino IDE cannot upload after flashing WLED | Expected: the USB bridge is replaced. Run the restore script. |
| WLED OTA upload fails | Use the `.ota.bin`, not the merged `.bin`. |
| Want the factory state back | `scripts/restore_arduino_firmware.py` or restore your 8 MB backup. |

## Recovery

The ESP32-S3 ROM bootloader is in mask ROM and cannot be erased. Even after a
bad flash or an interrupted write:

1. Unplug USB-C.
2. Short J6 pin 4 to pin 6.
3. Plug in USB-C, remove the jumper.
4. Flash the merged WLED image or Arduino's official firmware.

The RA4M1 is a separate MCU with its own flash; it is not erased by any of these
ESP32-S3 operations.
