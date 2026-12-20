# Flashing and restoring the UNO R4 WiFi ESP32-S3

This page covers the practical details: which USB IDs matter, how to enter the
ESP32-S3 ROM loader, how to flash safely, how to update over WiFi, and how to
put Arduino's firmware back.

## TL;DR

```bash
python3 -m pip install -r requirements-flash.txt
python3 scripts/flash_uno_r4_wifi.py
```

To also drive the on-board 12x8 LED matrix, install the RA4M1 bridge sketch as
well (one-time setup, needs `arduino-cli` and the `arduino:renesas_uno` core):

```bash
python3 scripts/install_uno_r4_matrix.py --erase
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

The matrix bridge sketch additionally needs `arduino-cli` and the Arduino
Renesas core (tested with `arduino:renesas_uno` 1.6.0):

```bash
arduino-cli core update-index
arduino-cli core install arduino:renesas_uno@1.6.0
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

> `verify_flash` with `--before no_reset` leaves esptool's stub running, and
> esptool's `--after hard_reset` does not reset the chip from that state. The
> project flasher toggles the ESP32-S3 USB-Serial-JTAG RTS/DTR lines explicitly
> after verification. If you run the manual commands, reset the board yourself
> (toggle RTS/DTR through USB-Serial-JTAG, or unplug/replug USB-C) after the
> verify step.

## Install the RA4M1 matrix bridge

The on-board 12x8 LED matrix is wired to the **RA4M1**, not to the ESP32-S3.
WLED drives it through `arduino/uno_r4_matrix_bridge`, a sketch that runs on
the RA4M1 and listens on the ESP32-S3 <-> RA4M1 UART link (500000 baud). The
default WLED configuration includes the matrix bus at start 0 and a 30-LED
WS2812 strip on GPIO42 after it.

### Automatic (recommended)

```bash
python3 scripts/install_uno_r4_matrix.py --erase
```

The script:

1. If no Arduino bridge port (`2341:1002`) is present, restores Arduino's
   ESP32-S3 USB-bridge firmware with `scripts/restore_arduino_firmware.py` and
   waits for it to enumerate. This is needed when WLED is already running.
2. Compiles `arduino/uno_r4_matrix_bridge` with `arduino-cli` for
   `arduino:renesas_uno:unor4wifi` and uploads it to the RA4M1 through the
   bridge's USB-CDC port. The bridge's 1200-baud touch resets the RA4M1 into
   its bootloader and `bossac` writes the sketch.
3. Flashes `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` back to the ESP32-S3 and
   resets into WLED.

Options:

* `--erase` erases the ESP32-S3 flash before flashing WLED so the default
  matrix + strip configuration is regenerated. Use it the first time, or when
  upgrading from an older WLED build that only had the 30-LED strip. It also
  wipes WLED WiFi settings; the build's compile-time default (`Duvspot`,
  credentials in `platformio.ini`) is used again.
* Without `--erase`, existing WLED settings are kept. Use this to reinstall or
  update the RA4M1 sketch after the default configuration is already in place.
* `--skip-wled` leaves Arduino's bridge firmware on the ESP32-S3 instead of
  reflashing WLED.
* `--arduino-cli /path/to/arduino-cli` (or the `ARDUINO_CLI` environment
  variable) selects a specific `arduino-cli` binary.

### Manual equivalent

```bash
# 1. If WLED is running: restore Arduino's bridge firmware on the ESP32-S3
python3 scripts/restore_arduino_firmware.py -y

# 2. Compile and upload the sketch to the RA4M1 using the bridge port
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi arduino/uno_r4_matrix_bridge
arduino-cli upload -p /dev/cu.usbmodemXXXX \
  --fqbn arduino:renesas_uno:unor4wifi arduino/uno_r4_matrix_bridge

# 3. Put WLED back (--erase once to load the default matrix + strip config)
python3 scripts/flash_uno_r4_wifi.py -y --erase
```

A prebuilt sketch binary is also in `firmware/uno_r4_matrix_bridge.bin` (built
for `arduino:renesas_uno:unor4wifi` core 1.6.0).

### Replacing the sketch later / recovery

Once the bridge sketch is on the RA4M1 it does not use USB at all; its
`Serial` is the link to the ESP32-S3. To upload a new RA4M1 sketch:

1. Restore Arduino's ESP32-S3 bridge firmware (`scripts/restore_arduino_firmware.py`).
   The board enumerates as `2341:1002` `UNO WiFi R4 CMSIS-DAP` even while the
   matrix bridge sketch is running on the RA4M1.
2. Upload with `arduino-cli upload` or the Arduino IDE. The bridge's 1200-baud
   touch toggles the RA4M1 reset/boot lines, so the RA4M1 bootloader is
   reachable without pressing any board button. We verified this sequence:
   restore bridge → upload → flash WLED → repeat.
3. Flash WLED back if you want WLED running.

To replace the bridge with a normal Arduino sketch (for example one of
Arduino's LED_Matrix examples), restore the bridge and upload that sketch the
same way. The restore script touches only the ESP32-S3; there is no RA4M1
factory-firmware backup made by this project.

## After flashing

With the compile-time defaults in `platformio.ini`, a fresh WLED boot joins
the **`Duvspot`** WiFi network (the password is `CLIENT_PASS` in
`platformio.ini`; this repository's prebuilt firmware is built with those
credentials). The board is then reachable by mDNS or at the DHCP address your
router assigns. WLED's default mDNS name is `wled-<last 6 hex of the ESP32-S3
MAC>` (`wled-cc41dc.local` for this board's MAC `DC:54:75:CC:41:DC`); if you
set a custom name in WLED (for example `unor4`), use that name instead
(`http://unor4.local`).

If `Duvspot` cannot be reached, WLED falls back to its access point after about
12 seconds:

* SSID: **`WLED-AP`**
* Password: **`wled1234`**
* URL: **<http://4.3.2.1>**

The default outputs are:

* Bus 0: `UNO R4 12x8 Matrix (red)` (type 96), 96 LEDs, TX GPIO43 -> RA4M1 RX,
  RX GPIO44 <- RA4M1 TX
* Bus 1: 30 WS2812 RGB pixels on **GPIO42** (J6 pin 1)
* Auto segments enabled: segment 0 is the 2D 12x8 matrix, segment 1 is the
  trailing 30-LED strip

GPIO41 (J6 pin 2) is the other clean ESP32-S3 output. Everything is editable
in **Config > LED Preferences** and **Config > 2D Configuration**. A fresh
flash with `--erase` is needed once when upgrading from the earlier WLED image
that had only the 30-LED strip.

> **WiFi defaults are compile-time settings.** `CLIENT_SSID` / `CLIENT_PASS`
> live in `platformio.ini` under `[env:uno_r4_wifi]` (and are embedded in the
> prebuilt `firmware/*.bin`). Make sure you are comfortable publishing them if
> you push this repository, or change them to your own values.

## Updating WLED over WiFi (OTA)

Use the **application-only** image, not the merged USB image:

```
firmware/WLED_16.0.1_UNO_R4_WiFi.ota.bin
```

Upload it from WLED's **Security & Updates** page. The 8 MB layout has two 2 MB
app slots, so OTA works and can be rolled back by flashing the other slot. OTA
updates only the ESP32-S3 application; the RA4M1 matrix bridge sketch and the
WLED configuration stay in place, so the matrix keeps working after an OTA
update.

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
faithful restore if you want the exact factory state. The backup and the
automatic restore cover the **ESP32-S3** only; the RA4M1 has a separate flash.

If you installed the matrix bridge sketch, the RA4M1 keeps it after restoring
the ESP32-S3 bridge. You can then upload any Arduino sketch to the RA4M1
through the restored bridge (1200-baud touch resets the RA4M1 into its
bootloader). There is no RA4M1 factory animation backup in this project; upload
a sketch such as an `Arduino_LED_Matrix` example if you want a different
matrix demo.

### Manual official updater

Arduino also publishes a GUI/terminal updater for Windows, macOS, and Linux:

<https://github.com/arduino/uno-r4-wifi-usb-bridge/releases/latest>

Download `unor4wifi-update-<os>.zip`, extract it, and run `update.command`
(macOS/Linux) or `update.bat` (Windows). It uses the same HID request and
`espflash` to write the bridge firmware. The bundled binaries are x86_64; on
Apple silicon they run under Rosetta 2.

After restoring, the board enumerates as `UNO WiFi R4 CMSIS-DAP` and Arduino
IDE uploads work again. The script resets the ESP32-S3 automatically and waits
for the bridge port; if you used the manual updater, unplug and replug USB-C if
the bridge does not appear.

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
| Flash succeeds but the board cannot be found on the LAN | Wait 10-15 s for the WiFi join; `Duvspot` must be a 2.4 GHz network reachable by the ESP32-S3. Try the board's configured mDNS name (`wled-<last6mac>.local` by default, or a custom name such as `unor4.local`) or its DHCP IP. If it cannot connect, WLED opens `WLED-AP` (password `wled1234`, `http://4.3.2.1`). Check `/json/cfg` `nw.ins` and the `CLIENT_SSID`/`CLIENT_PASS` build flags. |
| Serial shows `ESP-ROM ... rst:0x7 (TG0WDT_SYS_RST)` repeating every ~1.3 s | The bootloader image header is QIO; this board needs **DIO**. Flash the merged image built by `pio-scripts/uno_r4_wifi_merge.py` (it re-merges with `--flash_mode dio`), not `bootloader.bin` directly. |
| On-board 12x8 matrix still shows the factory animation | The RA4M1 still runs its factory sketch. Install `arduino/uno_r4_matrix_bridge` with `scripts/install_uno_r4_matrix.py`. |
| Matrix worked but is dark after a power cycle | Use the current WLED image: its boot code drives GPIO9 (RA4M1 `MD`) high and pulses GPIO4 (`RESET`), so the RA4M1 starts in normal run mode after power-up. Older images left `MD` floating and the RA4M1 could stay in boot mode. |
| Matrix stays dark in WLED | Check that bus 0 exists with type `UNO R4 12x8 Matrix (red)` (id 96), 96 LEDs, TX GPIO43, RX GPIO44. If you upgraded from the earlier WLED build without the matrix bus, flash once with `--erase` (or reset WLED settings) to load the default buses. |
| Matrix bus shows as invalid / LED count wrong | Use exactly 96 LEDs for `UNO R4 12x8 Matrix (red)`; the RA4M1 frame always carries 96 bytes. |
| `arduino-cli` compile/upload fails | Install the core: `arduino-cli core update-index && arduino-cli core install arduino:renesas_uno@1.6.0`. The upload must go to the **bridge** port (`2341:1002`), not the ESP32-S3 port while WLED is running; `install_uno_r4_matrix.py` handles the bridge restore. |
| Arduino IDE cannot upload to the RA4M1 after flashing WLED | Expected: the ESP32-S3 USB bridge is replaced. Run the restore script; the RA4M1 bootloader is then reachable through the bridge. |
| WLED OTA upload fails | Use the `.ota.bin`, not the merged `.bin`. |
| Want the factory state back | `scripts/restore_arduino_firmware.py` or restore your 8 MB backup. The RA4M1 sketch is separate; upload a stock/Arduino sketch if desired. |

## Recovery

The ESP32-S3 ROM bootloader is in mask ROM and cannot be erased. Even after a
bad flash or an interrupted write:

1. Unplug USB-C.
2. Short J6 pin 4 to pin 6.
3. Plug in USB-C, remove the jumper.
4. Flash the merged WLED image or Arduino's official firmware.

The RA4M1 is a separate MCU with its own flash; it is not erased by any of these
ESP32-S3 operations. If you want to change or recover the RA4M1 firmware,
restore the ESP32-S3 bridge and upload a sketch with `arduino-cli` or the
Arduino IDE; the bridge's 1200-baud touch resets the RA4M1 into its ROM
bootloader, so no physical button sequence is required.
