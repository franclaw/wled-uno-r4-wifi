# WLED on the Arduino UNO R4 WiFi

**WLED 16.0.1 running on the ESP32-S3 co-processor inside the Arduino UNO R4 WiFi.**

[![Build firmware](https://github.com/franclaw/wled-uno-r4-wifi/actions/workflows/build-uno-r4-wifi.yml/badge.svg)](https://github.com/franclaw/wled-uno-r4-wifi/actions/workflows/build-uno-r4-wifi.yml)

The UNO R4 WiFi is two computers on one board: a Renesas RA4M1 (the Arduino
sketch MCU) and an **ESP32-S3-MINI-1-N8** (8 MB flash, no PSRAM) that Arduino
uses as a USB-serial/WiFi bridge. This project replaces the firmware on the
**ESP32-S3** with WLED, giving you WLED's WiFi web UI, effects, presets, API,
and addressable-LED output on a board you may already have on your desk.

This is a real port, not a simulation: WLED is compiled for the exact module,
with a custom PlatformIO board definition, an 8 MB partition layout, a merged
USB-flash image, one-command flashing, a factory backup, and a restore path.

> [!WARNING]
> Flashing this **replaces Arduino's ESP32-S3 USB-bridge firmware**. While WLED
> is installed:
>
> * Arduino IDE uploads to the RA4M1 do **not** work over USB-C.
> * The on-board 12x8 LED matrix is **not** controlled by WLED (it is wired to
>   the RA4M1, not the ESP32-S3).
> * Only the ESP32-S3 pins exposed on the 6-pin **J6 ESP header** can drive
>   LEDs. The Arduino headers are RA4M1 pins.
>
> The RA4M1 itself is not modified or erased, and the official Arduino
> USB/WiFi firmware can be restored at any time with
> `scripts/restore_arduino_firmware.py`.

## What works, what doesn't

| Feature | Status |
| --- | --- |
| WLED web UI, JSON API, presets, effects, OTA updates | **Yes** (ESP32-S3 WiFi) |
| Addressable LEDs (WS2812/SK6812/etc.) | **Yes**, on J6-exposed GPIOs |
| 2.4 GHz WiFi | **Yes** |
| USB serial console from WLED | **Yes** (ESP32-S3 native USB) |
| 8 MB flash / dual 2 MB OTA app slots / ~3.9 MB filesystem | **Yes** |
| On-board 12x8 red LED matrix | **No** - RA4M1 GPIOs |
| Arduino IDE uploads to the RA4M1 while WLED is installed | **No** - restore first |
| Arduino `WiFiS3` library / Arduino WiFi | **No** - that is the bridge firmware |
| Audio-reactive WLED | Not built (no ESP32-S3 I2S pins on J6); can be enabled by advanced users |
| Bluetooth | Not used by WLED |

## Quick start (prebuilt firmware)

Requirements: Python 3.9+, pip, a USB-C **data** cable, and the UNO R4 WiFi.

```bash
git clone https://github.com/franclaw/wled-uno-r4-wifi.git
cd wled-uno-r4-wifi

python3 -m pip install -r requirements-flash.txt
python3 scripts/flash_uno_r4_wifi.py
```

The flasher:

1. Finds the board by USB ID (it will **not** touch unrelated serial devices).
2. If the original Arduino bridge is running, asks it to reboot into the
   ESP32-S3 ROM download loader using the same HID request as Arduino's
   official updater.
3. Backs up the full 8 MB factory flash to `backups/` the first time.
4. Writes `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` at `0x0`.
5. Verifies the flash and resets the board into WLED.

If the board is already in download mode, or WLED is already installed, the
script detects that and skips the HID step.

### If the automatic download-mode request fails

Short **J6 pin 4 (GPIO0 / DOWNLOAD)** to **J6 pin 6 (GND)** with a jumper or
tweezers, plug in USB-C, then remove the jumper. Then run the flasher again.

> [!IMPORTANT]
> **macOS screen-lock gotcha:** on Apple silicon Macs, macOS can block *new*
> USB accessories while the screen is locked ("Ask for New Accessories" in
> Privacy & Security). The UNO's ROM loader then appears in `ioreg` but gets no
> `/dev/cu.usbmodem*` device. Unlock the Mac, click **Allow** if prompted, and
> re-run the flasher. This project's scripts detect this case and print the same
> hint. See [docs/FLASHING.md](docs/FLASHING.md#macos-usb-accessory-protection).

## Verified on hardware

Tested on a real Arduino UNO R4 WiFi (ESP32-S3-MINI-1-N8, 8 MB GD flash, USB serial
`DC:54:75:CC:41:DC`):

* `scripts/download_mode.py` put the stock Arduino bridge (`2341:1002`) into ROM
  download mode (`303A:1001`) with the HID `0xAA` request.
* The full 8 MB factory flash was backed up to `backups/` (SHA-256
  `18dca33e…26b04`) before anything was written.
* The merged image was written at `0x0` and verified against the file before
  the first boot.
* WLED boots cleanly and stays up (no watchdog resets). One hardware gotcha was
  found and fixed: a **QIO bootloader header boot-looped** with
  `rst:0x7 (TG0WDT_SYS_RST)` every ~1.3 s on this board; the image is therefore
  merged with `--flash_mode dio` (DIO 80 MHz), which boots reliably.

## Build from source

```bash
python3 -m pip install --user platformio
./scripts/build.sh
```

`scripts/build.sh` installs the web UI dependencies, builds the UI, runs
`pio run -e uno_r4_wifi`, and produces:

| File | Use |
| --- | --- |
| `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` | **USB flashing** (merged image, write at `0x0`) |
| `firmware/WLED_16.0.1_UNO_R4_WiFi.ota.bin` | **WLED OTA update** (application-only image) |

The merged image contains the ESP32-S3 bootloader (`0x0`), partition table
(`0x8000`), `boot_app0` (`0xe000`), and WLED (`0x10000`). Do not upload the
merged image through WLED's OTA page; use the `.ota.bin` for that.

## Wiring

The ESP32-S3 is only broken out on the 6-pin **J6 ESP header** (next to the
USB-C connector). There is **no 5 V or 3.3 V pin on J6** - power the LEDs from
the Arduino 5 V pin or a separate 5 V supply, and connect the grounds together.

![J6 ESP header pinout](docs/j6-pinout.svg)

| J6 pin | Net | ESP32-S3 GPIO | Recommended use |
| --- | --- | --- | --- |
| 1 | `ESP_IO42` | **GPIO42** | **Default LED data output** (clean pin) |
| 2 | `ESP_IO41` | **GPIO41** | Second clean LED output |
| 3 | `ESP_TXD0` | GPIO43 (via 0R) | UART0 TX / also wired to RA4M1 SCI9 RX; usable with caveats |
| 4 | `ESP_DOWNLOAD` | GPIO0 | Boot strap / download mode; **do not hold low at boot** |
| 5 | `ESP_RXD0` | GPIO44 (via 0R) | UART0 RX / also wired to RA4M1 SCI9 TX; **not recommended** for LEDs |
| 6 | `GND` | GND | Common ground with the LED power supply |

Minimal single-strip wiring:

```
UNO R4 WiFi 5V  ──────────────  LED strip +5V
UNO R4 WiFi GND ──────┬───────  LED strip GND
J6 pin 6 (GND) ───────┘
J6 pin 1 (GPIO42) ────[330R]──  LED strip DIN
```

* Data is **3.3 V logic**. Many WS2812B strips work directly, but a 74AHCT125
  (or similar) level shifter is recommended for reliable 5 V operation.
* Add a 330-470 ohm resistor in series with DIN and a 470-1000 uF capacitor
  across the strip's 5 V/GND near the first LED.
* For large strips, use a separate 5 V power supply. Do not power hundreds of
  LEDs from the board's 5 V regulator.
* Avoid GPIO0 for LED data unless you understand the boot strap: a data line or
  button that holds GPIO0 low at reset puts the ESP32-S3 into download mode.
* Avoid GPIO44 as an LED output: the RA4M1's SCI9 TX pin is on the same net and
  can fight the ESP32-S3.

Full details, including every ESP32-S3 pin and the RA4M1 connections, are in
[docs/HARDWARE.md](docs/HARDWARE.md).

## First boot

1. WLED starts an access point: **`WLED-AP`**, password **`wled1234`**.
2. Open **http://4.3.2.1** and configure your WiFi network.
3. In **Config > LED Preferences**, the defaults are:
   * LED type: WS2812/SK6812 RGB
   * Length: 30
   * Data GPIO: **42** (J6 pin 1)
4. Change the length/type/pin as needed. GPIO41 is a good second output.

WLED's AP is available even after WiFi is configured (unless you disable it in
WiFi settings). The board's ESP32-S3 antenna is the one inside the UNO R4 WiFi;
WiFi range is typical for an ESP32-S3 module.

## Restore the original Arduino firmware

```bash
python3 scripts/restore_arduino_firmware.py
```

This downloads Arduino's official `unor4wifi-update-<os>.zip`, extracts the
`UNOR4-WIFI-S3-*.bin` image, and flashes it at `0x0`. Alternatively, restore the
8 MB factory dump created during the first flash:

```bash
python3 scripts/restore_arduino_firmware.py --backup backups/uno_r4_wifi_esp32s3_<serial>.bin
```

The RA4M1 and any Arduino sketch on it are untouched. After restoring and
replugging USB-C, the board enumerates as **`UNO WiFi R4 CMSIS-DAP`** and works
with the Arduino IDE again.

## Repository layout

```
boards/arduino_uno_r4_wifi.json   Custom PlatformIO board (ESP32-S3-MINI-1-N8)
platformio.ini                    [env:uno_r4_wifi] + WLED 16.0.1
pio-scripts/uno_r4_wifi_merge.py  Post-build merged USB image + OTA image
scripts/flash_uno_r4_wifi.py      Safe flashing, HID download mode, backup, verify
scripts/download_mode.py          Send the 0xAA HID request only
scripts/restore_arduino_firmware.py
scripts/uno_r4_wifi_common.py     Shared USB/port/esptool helpers
scripts/build.sh                  Web UI + firmware build (same as `make build`)
requirements-flash.txt            esptool / pyserial / hidapi for the flasher
Makefile                          make build | flash | check | restore | clean
firmware/                         Prebuilt merged + OTA images and SHA-256 sums
docs/HARDWARE.md                  Architecture, complete pin map, electrical notes
docs/FLASHING.md                  Flashing, download mode, troubleshooting, restore
docs/j6-pinout.svg                J6 header diagram
docs/UPSTREAM_WLED_README.md      Original WLED readme, kept for reference
.github/workflows/                CI: builds and publishes the images
```

Convenience targets:

```bash
make build     # build web UI + firmware, produce firmware/*.bin
make check     # detect the board and confirm it is an ESP32-S3
make flash     # back up the factory flash and write WLED
make restore   # put Arduino's USB-bridge firmware back
```

## Technical notes

* **Target:** WLED `v16.0.1` (upstream commit `29b389d`), ESP32-S3 Arduino core
  2.0.18 (Tasmota platform 2024.06.00, ESP-IDF 4.4.x).
* **Board:** `ESP32-S3-MINI-1-N8`, 8 MB flash, 80 MHz **DIO**, **no PSRAM**.
  DIO (not QIO) is required: with a QIO bootloader header this board reset in a
  ~1.3 s watchdog loop before the app started. The stock Arduino bootloader
  also uses DIO.
* **USB:** native USB-Serial-JTAG (`ARDUINO_USB_MODE=1`,
  `ARDUINO_USB_CDC_ON_BOOT=1`). No external USB-serial chip is involved.
* **Partitions:** `tools/WLED_ESP32_8MB.csv` - 2 MB app0 + 2 MB app1 (OTA),
  ~3.9 MB SPIFFS. Current app size is about 1.19 MB, leaving room for OTA.
* **Default output:** 30 WS2812 RGB pixels on GPIO42, GRB order, no default
  button (`BTNPIN=-1`), no relay/IR pins. These are only first-boot defaults;
  everything is configurable in WLED.
* **Pin map source:** Arduino UNO R4 WiFi schematic **ABX00087** and the
  `arduino/uno-r4-wifi-usb-bridge` firmware sources. Details and caveats are in
  [docs/HARDWARE.md](docs/HARDWARE.md).

## Status and scope

This is a community port, not an official Arduino or WLED product. It targets
the ESP32-S3 because that is the only MCU on the board that WLED can run on.
The RA4M1 is intentionally left alone; WLED cannot use the on-board LED matrix
or the Arduino headers because those belong to the RA4M1.

The ESP32-S3 ROM loader is in mask ROM, so a bad flash cannot permanently brick
the board. Use the J6 download jumper and reflash, or restore Arduino's
firmware.

## Credits and license

* [WLED](https://github.com/wled/WLED) by Christian Schwinne and contributors,
  licensed under the **EUPL-1.2**. This repository is a fork of WLED v16.0.1;
  the original license and copyright notices are preserved.
* Arduino UNO R4 WiFi documentation, schematic ABX00087, and the
  [uno-r4-wifi-usb-bridge](https://github.com/arduino/uno-r4-wifi-usb-bridge)
  firmware, used to derive the pin map and restore path.
* Arduino and UNO are trademarks of Arduino SA. This project is not affiliated
  with or endorsed by Arduino.
