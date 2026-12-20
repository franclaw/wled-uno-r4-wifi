# WLED on the Arduino UNO R4 WiFi

**WLED 16.0.1 running on the ESP32-S3 co-processor inside the Arduino UNO R4 WiFi, plus a bridge sketch that lets WLED drive the on-board 12x8 LED matrix.**

[![Build firmware](https://github.com/franclaw/wled-uno-r4-wifi/actions/workflows/build-uno-r4-wifi.yml/badge.svg)](https://github.com/franclaw/wled-uno-r4-wifi/actions/workflows/build-uno-r4-wifi.yml)

The UNO R4 WiFi is two computers on one board: a Renesas RA4M1 (the Arduino
sketch MCU) and an **ESP32-S3-MINI-1-N8** (8 MB flash, no PSRAM) that Arduino
uses as a USB-serial/WiFi bridge. This project replaces the firmware on the
**ESP32-S3** with WLED, giving you WLED's WiFi web UI, effects, presets, API,
and addressable-LED output on a board you may already have on your desk.

The RA4M1 owns the on-board 12x8 charlieplexed LED matrix, so WLED cannot reach
it over GPIO. `arduino/uno_r4_matrix_bridge` turns the RA4M1 into a small
display controller instead: WLED sends 96 brightness values over the existing
ESP32-S3 <-> RA4M1 UART link, and the RA4M1 scans and dims the matrix. The
default WLED config includes both the matrix and a 30-LED WS2812 strip on
GPIO42.

This is a real port, not a simulation: WLED is compiled for the exact module,
with a custom PlatformIO board definition, an 8 MB partition layout, a merged
USB-flash image, one-command flashing, a factory backup, a restore path, and a
real RA4M1 sketch that is built with `arduino-cli`.

> [!WARNING]
> Flashing WLED **replaces Arduino's ESP32-S3 USB-bridge firmware**. While WLED
> is installed:
>
> * Arduino IDE uploads to the RA4M1 do **not** work over USB-C until you
>   restore the Arduino bridge.
> * The on-board matrix only works if the RA4M1 is running
>   `arduino/uno_r4_matrix_bridge` (installed by
>   `scripts/install_uno_r4_matrix.py`). If the RA4M1 still has its factory
>   sketch, the matrix keeps showing the factory animation.
> * Installing the matrix bridge replaces the sketch in the RA4M1's flash. The
>   restore script restores the **ESP32-S3** bridge only; the RA4M1 keeps the
>   bridge sketch until you upload another Arduino sketch to it.
> * With the bridge installed, GPIO43/44 are used for the RA4M1 UART link and
>   are not available as LED outputs. Only pins on the 6-pin **J6 ESP header**
>   can drive LEDs; the Arduino headers are RA4M1 pins.

## What works, what doesn't

| Feature | Status |
| --- | --- |
| WLED web UI, JSON API, presets, effects, OTA updates | **Yes** (ESP32-S3 WiFi) |
| Addressable LEDs (WS2812/SK6812/etc.) | **Yes**, on J6-exposed GPIOs |
| On-board 12x8 LED matrix | **Yes**, with `arduino/uno_r4_matrix_bridge` on the RA4M1 |
| 2D matrix effects (FX, palettes, scrolling text, DDP/Art-Net/E1.31) | **Yes**, 12x8 panel, monochrome brightness |
| 2.4 GHz WiFi | **Yes** |
| USB serial console from WLED | **Yes** (ESP32-S3 native USB) |
| 8 MB flash / dual 2 MB OTA app slots / ~3.9 MB filesystem | **Yes** |
| Arduino IDE uploads to the RA4M1 while WLED is installed | **No** - restore the bridge first |
| Arduino `WiFiS3` library / Arduino WiFi | **No** - that is the bridge firmware |
| Audio-reactive WLED | Not built (no ESP32-S3 I2S pins on J6); can be enabled by advanced users |
| Bluetooth | Not used by WLED |

## How the matrix bridge works

```
 ESP32-S3 (WLED)                                  RA4M1 (uno_r4_matrix_bridge)
 ┌──────────────────────┐   GPIO43 TX ─────────► P110 RX  (SCI9 / Serial)
 │ BusUnoR4Matrix       │                          │
 │ 96 pixels, 8-bit     │   500000 baud, 8N1       ▼
 │ 0xA5 0x5A + 96 bri   │   ~99 bytes / frame   parser + 96-byte frame
 │ + checksum           │                     100 kHz FspTimer ISR
 └──────────────────────┘                          │ 10 us per LED slot
                                                   ▼
                                        on-board 12x8 LED matrix
```

* **WLED bus type `UNO R4 12x8 Matrix (red)` (id 96, tag `MU`)**: 96 logical pixels
  in a 12x8 panel at the start of the strip. `show()` converts each pixel to a
  monochrome brightness byte (`max(R,G,B)` after WLED gamma and bus brightness)
  and sends a fixed 99-byte frame over UART1 at 500000 baud:
  `0xA5 0x5A`, 96 brightness bytes (row-major, 12 wide x 8 high, top-left first),
  checksum = sum of the preceding bytes mod 256. A frame takes about 2 ms on
  the wire; WLED sends one per `show()` (~42 fps).
* **RA4M1 sketch**: receives frames on `Serial` (SCI9, P110 RX / P109 TX),
  checks the header and checksum, and stores 96 brightness values. A periodic
  `FspTimer` interrupt runs at 100 kHz (one LED per 10 us slot, full scan
  0.96 ms = ~1040 Hz) and drives the charlieplexed matrix using the pin table
  and `turnLed()` from Arduino's LED_Matrix library. Each LED is sigma-delta
  dithered across scans with a per-LED phase offset, giving 8-bit grayscale
  from the 1-bit matrix: mid-brightness pixels toggle around 500 Hz (not
  ~50 Hz), so solid colors do not visibly flicker. If no valid frame arrives
  for 800 ms, the matrix is blanked.
* **Mapping**: WLED's single-panel 12x8 default (`x=0,y=0,w=12,h=8`, not
  vertical/reversed/serpentine) maps logical pixel `y*12+x` to physical LED
  `y*12+x`, which is exactly what the Arduino LED_Matrix reference calls pixel
  `i` (row-major, 12 columns). Use WLED's 2D LED map if your panel orientation
  differs.
* **What it is not**: the matrix is monochrome (one brightness per pixel). RGB
  colors are reduced to their brightest channel, so hue differences disappear
  and only intensity, timing and patterns remain.
* **Monochrome awareness / 1-colour LEDs**: WLED itself models LED outputs as
  RGB, RGBW, CCT or single-channel white; it has no dedicated red-only bus
  type. The matrix bus therefore stays RGB-capable internally so 2D palettes
  and effects still work, but segments that cover only the matrix are tagged
  with a monochrome capability bit (`SEG_CAPABILITY_MONO`, `lc` bit `0x10`).
  The main UI responds by hiding hue/saturation/picker/RGB/hex controls,
  showing red brightness swatches and a Value/brightness slider, and the LED
  type is listed as `UNO R4 12x8 Matrix (red)`. In the `/json/state` API,
  segment 0 reports `lc: 17` (`0x01 | 0x10`); the trailing WS2812 segment
  reports `lc: 1`. Palettes remain available because effects still generate
  RGB and the RA4M1 maps each pixel to its brightest channel (red brightness).
* **Cold boot / RA4M1 reset**: the RA4M1 samples its `MD` pin (ESP32 GPIO9) at
  reset; low selects ROM boot mode and high selects normal flash execution.
  WLED's setup drives GPIO9 high and pulses the RA4M1 reset line (GPIO4,
  active low) before initializing the strip, so the sketch on the RA4M1 starts
  reliably after a power cycle. GPIO4-9 are reserved for the RA4M1 link in this
  build. Without this reset sequencing the matrix stayed dark after a cold
  power-up because WLED left the `MD` line floating.

The full protocol and timing notes are in [docs/HARDWARE.md](docs/HARDWARE.md#on-board-12x8-matrix-bridge).

## Quick start

Requirements: Python 3.9+, pip, a USB-C **data** cable, and the UNO R4 WiFi.
For the matrix bridge you also need `arduino-cli` with the
`arduino:renesas_uno` core (tested with core 1.6.0).

### Install WLED + matrix bridge

```bash
git clone https://github.com/franclaw/wled-uno-r4-wifi.git
cd wled-uno-r4-wifi

python3 -m pip install -r requirements-flash.txt

# once: install arduino-cli from https://arduino.github.io/arduino-cli/ and the core
arduino-cli core update-index
arduino-cli core install arduino:renesas_uno

# builds/uploads the RA4M1 sketch, flashes WLED, resets into WLED
python3 scripts/install_uno_r4_matrix.py --erase
```

`install_uno_r4_matrix.py` does the three steps:

1. If the board is running WLED (or anything other than Arduino's bridge), it
   runs `scripts/restore_arduino_firmware.py` to put the Arduino USB-bridge
   firmware back on the ESP32-S3, then waits for the bridge USB device.
2. Compiles `arduino/uno_r4_matrix_bridge` with `arduino-cli` and uploads it to
   the RA4M1 through the bridge's USB-CDC port (the bridge's 1200-baud touch
   resets the RA4M1 into its bootloader).
3. Flashes `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` to the ESP32-S3 with
   `scripts/flash_uno_r4_wifi.py`, then resets into WLED.

`--erase` wipes the ESP32-S3 flash (including WLED WiFi settings and
`/cfg.json`) so WLED regenerates the new default configuration with the matrix
bus and the trailing 30-LED strip. The firmware's compile-time first-boot WiFi
defaults are set in `platformio.ini` (`CLIENT_SSID` / `CLIENT_PASS`): this
repository build is configured to join **`Duvspot`** (password in
`platformio.ini`). Use `--erase` the first time, or when upgrading from a WLED
build that had no matrix bus. After that, normal updates do not need `--erase`:

```bash
# Reinstall/update the RA4M1 sketch and return to WLED without erasing WLED settings
python3 scripts/install_uno_r4_matrix.py

# Update only WLED (keeps the RA4M1 sketch and WLED settings)
python3 scripts/flash_uno_r4_wifi.py -y
# or upload the .ota.bin from WLED's Settings > Security & Updates page
```

If you do not want the matrix bridge, flash WLED alone:

```bash
python3 scripts/flash_uno_r4_wifi.py
```

The flasher:

1. Finds the board by USB ID (it will **not** touch unrelated serial devices).
2. If the original Arduino bridge is running, asks it to reboot into the
   ESP32-S3 ROM download loader using the same HID request as Arduino's
   official updater.
3. Backs up the full 8 MB factory flash to `backups/` the first time.
4. Writes `firmware/WLED_16.0.1_UNO_R4_WiFi.bin` at `0x0`.
5. Verifies the flash, then resets the ESP32-S3 into the new firmware through
   USB-Serial-JTAG (esptool's `--after hard_reset` is a no-op when its stub is
   already running, so the helper toggles RTS/DTR explicitly).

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
* The full matrix path was checked on the board with a temporary telemetry
  build of the bridge sketch (the same code without the telemetry `Serial.print`
  statements that ships in `arduino/uno_r4_matrix_bridge`):
  * WLED sent ~43 frames/s at 42 fps target; the RA4M1 received 261 frames in
    6.1 s with **0 checksum errors** while the timer ran at ~98,300 ticks/s
    (100 kHz nominal, one LED per 10 us slot, ~1040 Hz matrix refresh).
  * At WLED master brightness 128 and 255, every one of the 96 received
    brightness bytes was 127 and 255 respectively (matching WLED's fade math).
  * A DDP realtime pattern with white pixels at indexes `[0, 95]`, `[47]` and
    `[1, 12, 13, 94]` gave brightness sums of `2*127`, `1*127` and `4*127` at
    the expected indexes (master brightness 128), confirming per-pixel delivery
    and the 1:1 mapping.
  * The 100 kHz timer interrupt ran continuously alongside UART reception; the
    LED pin table and `turnLed()` are taken directly from Arduino's LED_Matrix
    library.
* `scripts/restore_arduino_firmware.py` → `arduino-cli upload` of the RA4M1
  sketch → `scripts/flash_uno_r4_wifi.py --erase` was repeated end-to-end on
  the board; the fixed flasher resets the ESP32-S3 into WLED automatically and
  the RA4M1 sketch can be replaced again at any time through the restored
  bridge.
* After a fresh flash with the final firmware, WLED reports 126 LEDs, a 12x8
  matrix, two auto segments (matrix + 30-LED strip) and 43 fps. With the
  compile-time WiFi defaults in `platformio.ini`, the board joined `Duvspot`
  and answered on the LAN; `/json/cfg` showed `nw.ins[0].ssid = "Duvspot"` and
  the two default buses.

## Default configuration

A fresh flash (or `--erase`) generates this configuration:

| Bus | WLED type | LEDs | Pins | Segment |
| --- | --- | --- | --- | --- |
| 0 | `UNO R4 12x8 Matrix (red)` (id 96, `MU`) | 96 | TX GPIO43 -> RA4M1 RX, RX GPIO44 <- RA4M1 TX | 0: 2D 12x8 panel |
| 1 | WS2812/SK6812 RGB | 30 | GPIO42 (J6 pin 1) | 1: 1D 30 LEDs |

Auto segments are enabled, so the matrix and the trailing strip each get their
own segment out of the box. The 2D panel is one 12x8 panel at `(0,0)` with no
serpentine/vertical/reverse options. Everything is editable in **Config > LED
Preferences** and **Config > 2D Configuration**.

> [!NOTE]
> If you previously installed this port's WLED build before the matrix bridge
> existed, its `/cfg.json` only has the 30-LED WS2812 bus. Flash the new image
> with `--erase` (or reset WLED's settings) once so the default buses include
> the matrix; a normal update keeps the old config and will not add the matrix
> bus automatically.

## Wiring

The on-board matrix needs **no wiring** — it is already connected to the RA4M1.
The ESP32-S3 is only broken out on the 6-pin **J6 ESP header** (next to the
USB-C connector). There is **no 5 V or 3.3 V pin on J6** - power the LEDs from
the Arduino 5 V pin or a separate 5 V supply, and connect the grounds together.

![J6 ESP header pinout](docs/j6-pinout.svg)

| J6 pin | Net | ESP32-S3 GPIO | Recommended use |
| --- | --- | --- | --- |
| 1 | `ESP_IO42` | **GPIO42** | **Default WS2812 LED data output** (clean pin) |
| 2 | `ESP_IO41` | **GPIO41** | Second clean LED output |
| 3 | `ESP_TXD0` | GPIO43 | **RA4M1 matrix link**: UART1 TX -> RA4M1 RX (default bus 0) |
| 4 | `ESP_DOWNLOAD` | GPIO0 | Boot strap / download mode; **do not hold low at boot** |
| 5 | `ESP_RXD0` | GPIO44 | **RA4M1 matrix link**: UART1 RX <- RA4M1 TX (default bus 0) |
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
* GPIO43/44 are wired to the RA4M1 and are used by the default matrix bus. If
  you disable the matrix bus they can be used with the caveats in
  [docs/HARDWARE.md](docs/HARDWARE.md#gpio43--gpio44-caveats), but do not assign
  them as LED outputs while the matrix bridge is active.

Full details, including every ESP32-S3 pin and the RA4M1 connections, are in
[docs/HARDWARE.md](docs/HARDWARE.md).

## First boot

The `[env:uno_r4_wifi]` build flags in `platformio.ini` set the first-boot WiFi
credentials: `CLIENT_SSID` is `Duvspot` and `CLIENT_PASS` is `qazqazqa`. These
are compile-time defaults, so they are visible in the source and in the
prebuilt firmware; change them in `platformio.ini` if you use a different
network. (The rest of the scripts never touch the host computer's WiFi
settings.)

1. On a fresh flash, WLED joins **`Duvspot`** automatically. Find it on your
   LAN at its mDNS name or the IP address your DHCP server assigned. WLED's
   default mDNS name is `wled-<last 6 hex of MAC>` (`wled-cc41dc.local` for
   this board's MAC `DC:54:75:CC:41:DC`), unless you set a custom name in WLED
   (for example `unor4.local`).
2. If `Duvspot` is not reachable, WLED opens its fallback access point
   **`WLED-AP`** (password `wled1234`) at **http://4.3.2.1** after about 12 s.
3. In **Config > LED Preferences**, the defaults are:
   * Bus 0: LED type `UNO R4 12x8 Matrix (red)`, 96 LEDs, TX `43`, RX `44`
   * Bus 1: LED type `WS2812/SK6812 RGB`, 30 LEDs, data GPIO **42**
   * Auto segments enabled (matrix segment 0, strip segment 1)
4. The default effect (solid orange at master brightness 128) should make the
   matrix glow orange at half brightness and the strip show the same color.
   Pick a 2D effect on segment 0 for patterns or scrolling text, and a 1D effect
   on segment 1 for the strip.

The board's ESP32-S3 antenna is the one inside the UNO R4 WiFi; WiFi range is
typical for an ESP32-S3 module.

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

The RA4M1 is not touched by the restore script, so the board re-enumerates as
**`UNO WiFi R4 CMSIS-DAP`** and works with the Arduino IDE again. If you
installed the matrix bridge, the RA4M1 still runs that sketch; to replace it
with another Arduino sketch (for example one of the Arduino LED_Matrix
examples), upload it with the Arduino IDE or `arduino-cli` while the bridge is
restored. The bridge's 1200-baud touch resets the RA4M1 into its bootloader, so
no physical button is needed. There is no RA4M1 factory-firmware backup made
by these scripts.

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
| `firmware/uno_r4_matrix_bridge.bin` | RA4M1 matrix bridge sketch binary (built with `arduino-cli`) |

If `arduino-cli` and the `arduino:renesas_uno` core are installed, the build
script also rebuilds the RA4M1 sketch and updates
`firmware/uno_r4_matrix_bridge.bin`; otherwise it keeps the prebuilt copy.
`firmware/SHA256SUMS` lists all three images.

The merged WLED image contains the ESP32-S3 bootloader (`0x0`), partition table
(`0x8000`), `boot_app0` (`0xe000`), and WLED (`0x10000`). Do not upload the
merged image through WLED's OTA page; use the `.ota.bin` for that.

## Repository layout

```
boards/arduino_uno_r4_wifi.json       Custom PlatformIO board (ESP32-S3-MINI-1-N8)
platformio.ini                        [env:uno_r4_wifi] + WLED 16.0.1
pio-scripts/uno_r4_wifi_merge.py      Post-build merged USB image, OTA image, SHA256SUMS
arduino/uno_r4_matrix_bridge/         RA4M1 sketch that drives the on-board 12x8 matrix
scripts/install_uno_r4_matrix.py      Bridge -> compile/upload RA4M1 sketch -> flash WLED
scripts/flash_uno_r4_wifi.py          Safe ESP32-S3 flashing, HID download mode, backup, verify
scripts/download_mode.py              Send the 0xAA HID request only
scripts/restore_arduino_firmware.py   Put Arduino's ESP32-S3 USB-bridge firmware back
scripts/uno_r4_wifi_common.py         Shared USB/port/esptool/reset helpers
scripts/build.sh                      Web UI + WLED + (if available) RA4M1 build
requirements-flash.txt                esptool / pyserial / hidapi for the flasher
Makefile                              make build | flash | matrix | check | restore | clean
firmware/                             Prebuilt ESP32-S3 and RA4M1 images + SHA-256 sums
docs/HARDWARE.md                      Architecture, pin map, matrix protocol, electrical notes
docs/FLASHING.md                      Flashing, matrix bridge install, troubleshooting, restore
docs/j6-pinout.svg                    J6 header diagram
docs/UPSTREAM_WLED_README.md          Original WLED readme, kept for reference
.github/workflows/                    CI: builds and publishes the images
```

Convenience targets:

```bash
make build     # build web UI + WLED (+ RA4M1 if arduino-cli/core present), produce firmware/*.bin
make check     # detect the board and confirm it is an ESP32-S3
make flash     # back up the factory flash and write WLED
make matrix    # install the RA4M1 matrix bridge sketch and return to WLED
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
  ~3.9 MB SPIFFS. Current app size is about 1.20 MB, leaving room for OTA.
* **Default outputs:** `UNO R4 12x8 Matrix (red)` on the RA4M1 UART link (GPIO43 TX,
  GPIO44 RX; type 96) and 30 WS2812 RGB pixels on GPIO42, auto segments on, no
  default button (`BTNPIN=-1`), no relay/IR pins. These are only first-boot
  defaults; everything is configurable in WLED.
* **Matrix bus implementation:** `TYPE_UNO_R4_MATRIX = 96` in `const.h`;
  `BusUnoR4Matrix` in `wled00/bus_manager.h/.cpp`; default buses and the 12x8
  panel in `wled00/cfg.cpp`; UI support in `wled00/data/settings_leds.htm`.
  The default-bus generator in `cfg.cpp` was also fixed to accumulate bus start
  offsets so the matrix (0-95) and strip (96-125) do not overlap.
* **RA4M1 sketch:** `arduino/uno_r4_matrix_bridge/uno_r4_matrix_bridge.ino`,
  built for `arduino:renesas_uno:unor4wifi` (core 1.6.0). It uses SCI9
  (`Serial`, P109 TX / P110 RX), a 100 kHz `FspTimer` periodic interrupt
  (10 us per LED, ~1040 Hz refresh) and phase-spread sigma-delta grayscale on
  the matrix; Arduino's LED_Matrix library supplies the LED pin table and
  `turnLed()`.
* **RA4M1 boot handshake:** `UNO_R4_WIFI_MATRIX` in the build flags enables
  WLED's early boot code in `wled00/wled.cpp`: GPIO9 (RA4M1 `MD`) is driven
  high and GPIO4 (RA4M1 `RESET`) is pulsed low then high. `PinManager` marks
  GPIO4-9 unavailable for LED outputs.
* **Pin map source:** Arduino UNO R4 WiFi schematic **ABX00087** and the
  `arduino/uno-r4-wifi-usb-bridge` firmware sources. Details and caveats are in
  [docs/HARDWARE.md](docs/HARDWARE.md).

## Status and scope

This is a community port, not an official Arduino or WLED product. It targets
the ESP32-S3 for WLED and uses the RA4M1 as a dedicated display controller for
the on-board matrix; the Arduino headers remain RA4M1 GPIOs and are not
available to WLED. The matrix output is monochrome brightness only.

The ESP32-S3 ROM loader is in mask ROM, so a bad flash cannot permanently brick
the board. The RA4M1 bootloader is also in ROM; if the RA4M1 sketch is ever
unresponsive, restore the ESP32-S3 bridge and upload a sketch again (the bridge
controls the RA4M1 reset/boot lines).

## Credits and license

* [WLED](https://github.com/wled/WLED) by Christian Schwinne and contributors,
  licensed under the **EUPL-1.2**. This repository is a fork of WLED v16.0.1;
  the original license and copyright notices are preserved.
* Arduino UNO R4 WiFi documentation, schematic ABX00087, the LED_Matrix
  library (`turnLed()` and the matrix pin table), and the
  [uno-r4-wifi-usb-bridge](https://github.com/arduino/uno-r4-wifi-usb-bridge)
  firmware, used to derive the pin map, matrix bridge and restore path.
* Arduino and UNO are trademarks of Arduino SA. This project is not affiliated
  with or endorsed by Arduino.
