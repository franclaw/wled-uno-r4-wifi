# Hardware: Arduino UNO R4 WiFi + ESP32-S3

This document is the reference for the port: what the two MCUs do, every
ESP32-S3 pin that matters, how the J6 header is wired, and which pins are safe
for LED output.

The pin data comes from the **Arduino UNO R4 WiFi schematic, ABX00087**, and
from Arduino's `uno-r4-wifi-usb-bridge` firmware sources. If you need to verify
something, those are the authoritative documents.

## Two computers, one board

```
                         ┌──────────────────────────────────────────┐
 USB-C ──► USB mux U2/U6 │  ESP32-S3-MINI-1-N8                      │
           (RA4 P408)    │  8 MB flash, no PSRAM, WiFi/BLE          │
                         │                                          │
                         │  WLED lives here  ──► GPIO42 ──► LEDs    │
                         │         │                                │
                         │         │ UART0 / SWD / reset / boot     │
                         │         ▼                                │
                         │  Renesas RA4M1 (5 V)                     │
                         │  Arduino sketch MCU, 12x8 LED matrix     │
                         └──────────────────────────────────────────┘
```

* **RA4M1** - the "Arduino" MCU. It runs your sketch, owns the Arduino headers
  and the on-board 12x8 LED matrix. WLED does **not** run here and does not
  support it.
* **ESP32-S3-MINI-1-N8** - 8 MB flash, no PSRAM, 2.4 GHz WiFi + BLE. On a
  stock board it runs Arduino's USB-serial/CMSIS-DAP/WiFi bridge firmware. This
  port replaces that firmware with WLED.

The two chips are connected by a small set of signals (UART, SWD, reset, boot
mode). WLED leaves those signals alone; the RA4M1 keeps running whatever sketch
was already in its flash, but it can no longer be programmed through the
ESP32-S3 USB bridge.

## ESP32-S3 module

| Property | Value |
| --- | --- |
| Module | ESP32-S3-MINI-1-N8 |
| Flash | 8 MB, quad SPI, 80 MHz **DIO** (QIO boot-loop; see note below) |
| PSRAM | None |
| CPU | 2x Xtensa LX7, 240 MHz |
| WiFi | 2.4 GHz 802.11 b/g/n |
| USB | Native USB-Serial-JTAG on GPIO19/20 |
| Arduino core | 2.0.18 (Tasmota platform 2024.06.00, ESP-IDF 4.4.x) |

The module's in-package flash uses the SPI pins (GPIO26-GPIO37 area), so those
pins are not available for LEDs. Only the J6 header and a few test points are
broken out.

> **Flash mode: the image header must say DIO, not QIO.** The stock Arduino
> bootloader uses DIO at 80 MHz. A WLED build with a QIO bootloader header (the
> first version of this port) boot-looped on the real board: the ROM printed
> its banner, then reset with `rst:0x7 (TG0WDT_SYS_RST)` every ~1.3 s without
> ever starting the app. Re-merging the same images with `--flash_mode dio`
> fixed it immediately. Because the ESP32-S3 Arduino core only ships an 8 MB
> no-PSRAM SDK variant called `qio_qspi`, the PlatformIO build still uses
> `board_build.flash_mode = qio` to select that SDK, and
> `pio-scripts/uno_r4_wifi_merge.py` re-merges the final image with
> `--flash_mode dio`. Always flash the merged image, not `bootloader.bin`.

## J6 ESP header

J6 is the 2x3 header next to the USB-C connector. It is the **only** place where
ESP32-S3 GPIOs are exposed.

```
        J6 (PH2-06-UA)                 logical view
   ┌─────────────────────┐
   │  1            2     │        1 GPIO42      2 GPIO41
   │  3            4     │        3 GPIO43/TX   4 GPIO0/DOWNLOAD
   │  5            6     │        5 GPIO44/RX   6 GND
   └─────────────────────┘
```

| Pin | Schematic net | ESP32-S3 | Notes |
| --- | --- | --- | --- |
| 1 | `ESP_IO42` | **GPIO42** | Clean GPIO. **Default WLED output.** |
| 2 | `ESP_IO41` | **GPIO41** | Clean GPIO. Good second output. |
| 3 | `ESP_TXD0` | GPIO43 via R17 0R | UART0 TX. Also goes through R47 to RA4M1 `P110_SCI9_RXD`. Usable as an output with caveats (boot logs, RA4M1 RX). |
| 4 | `ESP_DOWNLOAD` | GPIO0 | Boot strap. 100k pull-up R58. Hold low at reset for ROM download mode. **Do not use a button or data line that holds it low at boot.** |
| 5 | `ESP_RXD0` | GPIO44 via R18 0R | UART0 RX. Also goes through R48 to RA4M1 `P109_SCI9_TXD`. **Avoid as LED output** - the RA4M1 can drive this net. |
| 6 | `GND` | GND | Common ground. **There is no 5 V or 3.3 V pin on J6.** |

### Electrical notes

* **3.3 V logic, not 5 V tolerant.** Use a level shifter (74AHCT125, 74HCT245,
  etc.) when driving 5 V WS2812/SK6812 strips for best reliability. Many strips
  work directly at 3.3 V, but it is outside the datasheet's guaranteed `VIH`.
* **Power the LEDs separately** for anything beyond a few pixels. The board's
  5 V rail is not a LED power supply. Connect the LED PSU ground to J6 pin 6
  (and/or the Arduino GND) so data has a common reference.
* Put a **330-470 ohm resistor** in series with the data line at the first LED,
  and a **470-1000 uF** capacitor across the strip's 5 V/GND near the strip.
* Do not back-feed 5 V into J6. It has no power pin, only signals and GND.

## Complete ESP32-S3 pin map

"NC" means not connected on the UNO R4 WiFi. "Reserved" means wired to the
RA4M1 or to the module's flash and not usable by WLED.

| GPIO | Module pin | Net / connection | J6 | WLED use |
| --- | --- | --- | --- | --- |
| 0 | 4 | `ESP_DOWNLOAD` | 4 | Boot strap; usable with care |
| 1 | 5 | `ESP_IO1` test point, 100k pull-up R56 | - | Not on header |
| 2 | 6 | NC | - | - |
| 3 | 7 | NC (JTAG-source strap, floating) | - | - |
| 4 | 8 | `ESP_IO4` -> level shifter -> RA4M1 RESET | - | Reserved |
| 5 | 9 | `ESP_IO5` -> RA4M1 `P502_SCI1_RXD` | - | Reserved |
| 6 | 10 | `ESP_IO6` -> RA4M1 `P501_SCI1_TXD` | - | Reserved |
| 7 | 11 | `ESP_IO7` -> RA4M1 `P300_SWCLK` | - | Reserved |
| 8 | 12 | `ESP_IO8` -> RA4M1 `P108_SWDIO` | - | Reserved |
| 9 | 13 | `ESP_IO9` -> RA4M1 `MD` (boot) | - | Reserved |
| 10-18 | 14-22 | NC | - | - |
| 19 | 23 | USB D- | - | USB |
| 20 | 24 | USB D+ | - | USB |
| 21 | 25 | NC | - | - |
| 26-32 | 26-32 | Module SPI flash | - | Reserved |
| 33-38 | 28-34 | Module flash / NC | - | Reserved |
| 39 | 35 | `ESP_MTCK` test point | - | Not on header |
| 40 | 36 | `ESP_MTDO` test point | - | Not on header |
| 41 | 37 | `ESP_IO41` | 2 | **Clean GPIO** |
| 42 | 38 | `ESP_IO42` | 1 | **Clean GPIO; default output** |
| 43 | 39 | `U0TXD` -> R17 -> `ESP_TXD0`; R47 -> RA4 `P110_SCI9_RXD` | 3 | Caveats |
| 44 | 40 | `U0RXD` -> R18 -> `ESP_RXD0`; R48 -> RA4 `P109_SCI9_TXD` | 5 | Avoid |
| 45 | 41 | NC (VDD_SPI strap) | - | - |
| 46 | 44 | NC (ROM-message strap) | - | - |
| 47 | 27 | NC | - | - |
| 48 | 30 | NC | - | - |
| EN | 45 | `ESP32_ENABLE`, 100k pull-up R26 | - | Module enable |

GPIO39/40 (MTCK/MTDO) and GPIO1 have exposed test points/pads but are not on
J6. Soldering to them is possible for advanced users, but they are not part of
the supported wiring.

### GPIO43 / GPIO44 caveats

GPIO43 and GPIO44 are UART0 and are also the ESP32-S3 <-> RA4M1 SCI9 link:

* GPIO43 (`ESP_TXD0`) is an ESP32-S3 **output** and the RA4M1's
  `P110_SCI9_RXD` input. Driving it as an LED output is electrically possible,
  but the ROM bootloader may emit boot logs on UART0 at reset, and the RA4M1
  will see that data on its RX pin.
* GPIO44 (`ESP_RXD0`) is an ESP32-S3 **input** and the RA4M1's
  `P109_SCI9_TXD` output. If the RA4M1 sketch enables `Serial`, it will drive
  this net. Driving it from the ESP32-S3 at the same time causes contention.
  **Do not use GPIO44 for LED data.**

If you need a third output, GPIO43 is the least-bad option. GPIO41/42 are the
two clean choices.

### GPIO0 caveats

GPIO0 selects the boot mode at reset (low = ROM download mode). It has a 100k
pull-up, and the module has a weak pull-up too, but an external button or a
faulty LED data line can hold it low. If the board always enters download mode
after wiring, disconnect GPIO0 and retry.

## RA4M1 connections (not used by WLED)

| ESP32-S3 | Direction | RA4M1 signal | Purpose on stock firmware |
| --- | --- | --- | --- |
| GPIO4 | out | `RESET` (level-shifted) | Reset the RA4M1 |
| GPIO5 | in | `P502_SCI1_RXD` | SCI1 receive |
| GPIO6 | out | `P501_SCI1_TXD` | SCI1 transmit |
| GPIO7 | out | `P300_SWCLK` | SWD clock |
| GPIO8 | in/out | `P108_SWDIO` | SWD data |
| GPIO9 | out | `MD` | RA4M1 boot mode |
| GPIO43 | out | `P110_SCI9_RXD` | UART0 / SCI9 link |
| GPIO44 | in | `P109_SCI9_TXD` | UART0 / SCI9 link |

WLED does not configure GPIO4-9, so the RA4M1's reset/boot/SWD lines are left
to the board's pull resistors. The RA4M1 continues to run its existing sketch.
It cannot be reprogrammed through USB-C until the Arduino bridge firmware is
restored.

## USB path

The USB-C connector goes through a two-channel analog mux (U2/U6,
NLASB3157) controlled by the RA4M1 pin **P408** and the solder jumper **SJ1**.
By default the mux selects the **ESP32-S3** USB pins (GPIO19/20). If the RA4M1
firmware starts its own USB peripheral, it can take the port over.

With WLED installed, USB-C belongs to the ESP32-S3's native USB-Serial-JTAG:

* WLED's serial console appears as a USB CDC device.
* `esptool` can reset the ESP32-S3 into ROM download mode over this port
  (DTR/RTS sequence), so reflashing WLED does not normally need the J6 jumper.
* The Arduino bridge's CMSIS-DAP and USB-CDC functions are gone until you
  restore the official firmware.

## Flash layout

`tools/WLED_ESP32_8MB.csv`:

| Offset | Size | Contents |
| --- | --- | --- |
| `0x000000` | - | ESP32-S3 bootloader |
| `0x008000` | 4 KB | Partition table |
| `0x00e000` | 8 KB | `boot_app0` (OTA selector) |
| `0x010000` | 2 MB | app0 (WLED) |
| `0x210000` | 2 MB | app1 (OTA slot) |
| `0x410000` | ~3.9 MB | SPIFFS (presets, config, web assets) |

The current WLED application is about 1.19 MB, so both OTA slots are usable.
The USB image is merged at `0x0`; the OTA image is the application-only image
and belongs at `0x10000` (WLED's update page handles that for you).

## References

* Arduino UNO R4 WiFi schematic **ABX00087** (PDF in Arduino's documentation).
* Arduino `uno-r4-wifi-usb-bridge`:
  <https://github.com/arduino/uno-r4-wifi-usb-bridge>
* Arduino support: *Restore the USB connectivity firmware on UNO R4 WiFi with
  espflash*.
* WLED: <https://github.com/wled/WLED>
