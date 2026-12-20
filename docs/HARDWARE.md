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
                         │  WLED lives here ──► GPIO42 ──► WS2812   │
                         │         │                                │
                         │         │ GPIO43/44 UART1 ⇄ RA4M1 SCI9  │
                         │         │ (500000 baud, 99-byte frames)  │
                         │         ▼                                │
                         │  Renesas RA4M1 (5 V)                     │
                         │  matrix bridge sketch                    │
                         │  ──► on-board 12x8 LED matrix            │
                         └──────────────────────────────────────────┘
```

* **RA4M1** - the "Arduino" MCU. It runs your sketch, owns the Arduino headers
  and the on-board 12x8 LED matrix. WLED does **not** run here. With
  `arduino/uno_r4_matrix_bridge` installed it acts as the display controller
  for the on-board matrix.
* **ESP32-S3-MINI-1-N8** - 8 MB flash, no PSRAM, 2.4 GHz WiFi + BLE. On a
  stock board it runs Arduino's USB-serial/CMSIS-DAP/WiFi bridge firmware. This
  port replaces that firmware with WLED.

The two chips are connected by a small set of signals (UART, SWD, reset, boot
mode). WLED uses only GPIO43/44 as a UART (UART1) to send matrix frames to the
bridge sketch on the RA4M1; the other RA4M1 control signals are left alone. If
the RA4M1 still has its factory sketch, it keeps showing the factory animation
and ignores the frame stream. The RA4M1 can no longer be programmed through the
ESP32-S3 USB bridge while WLED is installed; restore Arduino's bridge firmware
first (see [FLASHING.md](FLASHING.md#install-the-ra4m1-matrix-bridge)).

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
| 1 | `ESP_IO42` | **GPIO42** | Clean GPIO. **Default WS2812 output** (bus 1, 30 LEDs). |
| 2 | `ESP_IO41` | **GPIO41** | Clean GPIO. Good second output. |
| 3 | `ESP_TXD0` | GPIO43 via R17 0R | UART0 TX. Also goes through R47 to RA4M1 `P110_SCI9_RXD`. **Default matrix link**: UART1 TX -> RA4M1 RX. |
| 4 | `ESP_DOWNLOAD` | GPIO0 | Boot strap. 100k pull-up R58. Hold low at reset for ROM download mode. **Do not use a button or data line that holds it low at boot.** |
| 5 | `ESP_RXD0` | GPIO44 via R18 0R | UART0 RX. Also goes through R48 to RA4M1 `P109_SCI9_TXD`. **Default matrix link**: UART1 RX <- RA4M1 TX. **Do not use as an LED output.** |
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
| 4 | 8 | `ESP_IO4` -> level shifter -> RA4M1 RESET | - | Reserved; WLED pulses it low/high at boot to reset the RA4M1 |
| 5 | 9 | `ESP_IO5` -> RA4M1 `P502_SCI1_RXD` | - | Reserved |
| 6 | 10 | `ESP_IO6` -> RA4M1 `P501_SCI1_TXD` | - | Reserved |
| 7 | 11 | `ESP_IO7` -> RA4M1 `P300_SWCLK` | - | Reserved |
| 8 | 12 | `ESP_IO8` -> RA4M1 `P108_SWDIO` | - | Reserved |
| 9 | 13 | `ESP_IO9` -> RA4M1 `MD` (boot) | - | Reserved; WLED drives it HIGH at boot (normal run mode) |
| 10-18 | 14-22 | NC | - | - |
| 19 | 23 | USB D- | - | USB |
| 20 | 24 | USB D+ | - | USB |
| 21 | 25 | NC | - | - |
| 26-32 | 26-32 | Module SPI flash | - | Reserved |
| 33-38 | 28-34 | Module flash / NC | - | Reserved |
| 39 | 35 | `ESP_MTCK` test point | - | Not on header |
| 40 | 36 | `ESP_MTDO` test point | - | Not on header |
| 41 | 37 | `ESP_IO41` | 2 | **Clean GPIO** |
| 42 | 38 | `ESP_IO42` | 1 | **Clean GPIO; default WS2812 output** |
| 43 | 39 | `U0TXD` -> R17 -> `ESP_TXD0`; R47 -> RA4 `P110_SCI9_RXD` | 3 | **Default matrix UART TX** (UART1, 500000 baud); caveats below |
| 44 | 40 | `U0RXD` -> R18 -> `ESP_RXD0`; R48 -> RA4 `P109_SCI9_TXD` | 5 | **Default matrix UART RX** (UART1, 500000 baud); do not use for LEDs |
| 45 | 41 | NC (VDD_SPI strap) | - | - |
| 46 | 44 | NC (ROM-message strap) | - | - |
| 47 | 27 | NC | - | - |
| 48 | 30 | NC | - | - |
| EN | 45 | `ESP32_ENABLE`, 100k pull-up R26 | - | Module enable |

GPIO39/40 (MTCK/MTDO) and GPIO1 have exposed test points/pads but are not on
J6. Soldering to them is possible for advanced users, but they are not part of
the supported wiring.

### GPIO43 / GPIO44 caveats

GPIO43 and GPIO44 are UART0 and are also the ESP32-S3 <-> RA4M1 SCI9 link. In
the default WLED configuration they are assigned to the **UNO R4 12x8 Matrix
(red)** bus (bus 0, type 96) as UART1 TX/RX at 500000 baud:

* GPIO43 (`ESP_TXD0`) is an ESP32-S3 **output** and the RA4M1's
  `P110_SCI9_RXD` input. WLED drives it as UART1 TX to the matrix bridge. If
  you disable the matrix bus, driving it as an LED output is electrically
  possible, but the ROM bootloader may emit boot logs on UART0 at reset and the
  RA4M1 will see that data on its RX pin.
* GPIO44 (`ESP_RXD0`) is an ESP32-S3 **input** and the RA4M1's
  `P109_SCI9_TXD` output. If the RA4M1 sketch enables `Serial` (the bridge
  sketch does), it drives this net. Driving it from the ESP32-S3 at the same
  time causes contention. **Do not use GPIO44 for LED data.**

The matrix bus needs both pins. If you want additional LED outputs, use
GPIO41/42 (the two clean choices); GPIO43 is the least-bad fallback only if
the matrix bus is disabled.

### GPIO0 caveats

GPIO0 selects the boot mode at reset (low = ROM download mode). It has a 100k
pull-up, and the module has a weak pull-up too, but an external button or a
faulty LED data line can hold it low. If the board always enters download mode
after wiring, disconnect GPIO0 and retry.

## RA4M1 connections

| ESP32-S3 | Direction | RA4M1 signal | Purpose on stock firmware / WLED |
| --- | --- | --- | --- |
| GPIO4 | out | `RESET` (level-shifted, active low) | Arduino bridge: reset the RA4M1. WLED: pulsed low then high at boot to restart the RA4M1 |
| GPIO5 | in | `P502_SCI1_RXD` | Arduino bridge: SCI1 receive. WLED: untouched, reserved |
| GPIO6 | out | `P501_SCI1_TXD` | Arduino bridge: SCI1 transmit. WLED: untouched, reserved |
| GPIO7 | out | `P300_SWCLK` | Arduino bridge: SWD clock. WLED: untouched, reserved |
| GPIO8 | in/out | `P108_SWDIO` | Arduino bridge: SWD data. WLED: untouched, reserved |
| GPIO9 | out | `MD` | Arduino bridge: RA4M1 boot mode. WLED: driven HIGH at boot (normal flash execution) |
| GPIO43 | out | `P110_SCI9_RXD` | UART0 / SCI9 link; **WLED matrix UART1 TX at 500000 baud** |
| GPIO44 | in | `P109_SCI9_TXD` | UART0 / SCI9 link; **WLED matrix UART1 RX at 500000 baud** |

WLED leaves GPIO5-8 untouched (PinManager reserves GPIO4-9 for LED outputs),
but it does drive GPIO9 high and pulse GPIO4 low/high at the very start of
setup. This matters after a cold power-up: the RA4M1 samples `MD` at reset
(low = ROM boot/DFU mode, high = normal flash execution), and if GPIO9 were
left floating the RA4M1 could stay in boot mode and the matrix would stay dark.
The reset pulse restarts the sketch with `MD` already high. The RA4M1 keeps
running whatever sketch is in its flash. The RA4M1 cannot be reprogrammed
through USB-C until the Arduino bridge firmware is restored; the bridge can
also drive GPIO4/9 to put the RA4M1 into its bootloader for uploads.

## On-board 12x8 matrix bridge

The matrix is a 12x8 charlieplexed array driven by 11 RA4M1 GPIOs (Arduino
pins 28-38: P003, P004, P011, P012, P013, P015, P204, P205, P206, P212, P213).
The board's `Arduino_LED_Matrix` library documents the wiring; the bridge sketch
uses its `pins[][]` table and `turnLed()` function directly, but runs its own
scan timer.

### Protocol

WLED's `BusUnoR4Matrix` sends one frame per `show()` (~42 fps) over UART1
(GPIO43 TX -> RA4M1 P110 RX, 500000 baud, 8N1). A frame is 99 bytes:

| Offset | Size | Meaning |
| --- | --- | --- |
| 0 | 1 | header `0xA5` |
| 1 | 1 | header `0x5A` |
| 2 | 96 | monochrome brightness `0..255`, pixel index = `y*12 + x` |
| 98 | 1 | checksum = `(0xA5 + 0x5A + sum(b[0..95])) & 0xFF` |

* Pixel index is row-major, 12 columns wide, 8 rows high, top-left is index 0.
  This matches the Arduino LED_Matrix `loadPixels()` / `renderBitmap()` order
  and WLED's single default 12x8 panel at `(0,0)` with no reverse/vertical/
  serpentine options, so logical WLED pixel `i` maps 1:1 to matrix LED `i`.
* WLED computes each byte as the brightest RGB channel after gamma correction
  and applies the bus brightness with the same `color_fade(..., video=true)`
  math used by digital buses. The matrix itself is monochrome.
* WLED has no red-only bus type: it models outputs as RGB, RGBW, CCT or
  single-channel white. The matrix bus therefore remains RGB-capable for 2D
  effects/palettes, but `Bus::isMonochrome()` is true for type 96 and
  `Segment::refreshLightCapabilities()` sets `SEG_CAPABILITY_MONO` (`0x10`) on
  segments that only cover monochrome buses. The main UI uses that bit to hide
  hue/saturation/picker/RGB/hex controls, display red brightness swatches and
  keep the Value/brightness slider; `/json/state` reports `lc: 17` for the
  matrix segment (`0x01 | 0x10`) and `lc: 1` for the RGB strip segment.
* The RA4M1 parser is a small state machine: `A5`, `5A`, 96 bytes, checksum;
  it resynchronises on the checksum byte if it is `A5`. A stalled partial frame
  is dropped after 20 ms. If no valid frame arrives for 800 ms the matrix is
  blanked.
* A frame takes about 99 * 10 / 500000 = 1.98 ms on the wire.

### RA4M1 scan and grayscale

The matrix is charlieplexed, so only one LED can be driven at a time; each LED
is visited once per scan and its brightness comes from pulse timing/dithering.
The scan rate therefore has to be high enough that the pulses are above the
flicker-fusion frequency.

* `FspTimer` periodic interrupt at 100 kHz: one LED slot every 10 us, 96 slots
  per scan = 0.96 ms per full refresh (~1040 Hz per LED; the measured tick rate
  on the board was about 98,300 Hz, with UART frames still arriving at 43 fps
  and 0 checksum errors).
* Each slot calls `turnLed(i, on)`. The library's `turnLed()` masks the matrix
  pins on ports 0/2 and, when on, configures the selected anode/cathode pins as
  high/low outputs. When off it leaves the matrix un-driven.
* Sigma-delta dithering: each LED has a 16-bit accumulator. On each scan
  `acc += brightness`; if `acc >= 255`, `acc -= 255` and the LED is turned on.
  Over 255 scans this produces the exact average brightness `b/255` using only
  the 1-bit LED drive. Accumulators are initialised with evenly spread phase
  offsets (`i * 255 / 96`) so a uniform solid color does not switch the whole
  matrix on and off in lockstep.
* With the 1 kHz scan, a mid-brightness pixel (e.g. 127/255) toggles around
  500 Hz instead of ~50 Hz; the earlier 10 kHz / 104 Hz scan with in-phase
  accumulators produced visible flicker on a solid color and was replaced by
  this 10x faster scan.
* The sketch uses `Serial` (SCI9, P109 TX / P110 RX). It never touches USB:
  the RA4M1's USB peripheral is not started, so the USB mux stays on the
  ESP32-S3.

### Cold boot and RA4M1 reset

The RA4M1 samples its `MD` pin (ESP32 GPIO9 through level shifter U4) at
reset. Low selects Renesas ROM boot/DFU mode; high selects normal execution
from flash. WLED configures GPIO9 as an output and drives it high at the start
of `WLED::setup()`, then pulses GPIO4 (RA4M1 RESET, active low) low for 10 ms
and high. The RA4M1 therefore restarts in normal mode with the bridge sketch
already loaded. Before this handshake existed, a cold power cycle left the
matrix dark while WLED itself kept running; a telemetry build confirmed the
sketch received frames again immediately after the WLED-triggered reset.

### Default WLED bus and panel

`[env:uno_r4_wifi]` in `platformio.ini` sets:

```
DATA_PINS=43,44,42
PIXEL_COUNTS=96,30
LED_TYPES=TYPE_UNO_R4_MATRIX,TYPE_WS2812_RGB
CLIENT_SSID='"Duvspot"'
CLIENT_PASS='"qazqazqa"'
```

On a fresh config, `cfg.cpp` adds bus 0 (`TYPE_UNO_R4_MATRIX = 96`, 96 LEDs,
start 0, pins 43/44), bus 1 (`TYPE_WS2812_RGB`, 30 LEDs, start 96, pin 42) and,
because a matrix bus exists but no `hw.led.matrix` section was stored, a
default 12x8 panel `(x=0,y=0,w=12,h=8, b=r=v=s=0)`. Auto segments are enabled
for multi-bus default configs, giving segment 0 (2D 12x8 matrix) and segment 1
(1D 30-LED strip). The default-bus generator now accumulates `start` offsets so
the two buses do not overlap.

The WiFi credentials are compile-time defaults baked into the WLED image (and
into `firmware/*.bin`): the board joins `Duvspot` on first boot and falls back
to the `WLED-AP` access point (`wled1234`, `http://4.3.2.1`) if it cannot
connect. Change `CLIENT_SSID`/`CLIENT_PASS` in `platformio.ini` for a different
network.

## USB path

The USB-C connector goes through a two-channel analog mux (U2/U6,
NLASB3157) controlled by the RA4M1 pin **P408** and the solder jumper **SJ1**.
By default the mux selects the **ESP32-S3** USB pins (GPIO19/20). If the RA4M1
firmware starts its own USB peripheral, it can take the port over.

With WLED installed, USB-C belongs to the ESP32-S3's native USB-Serial-JTAG:

* WLED's serial console appears as a USB CDC device.
* `esptool` can reset the ESP32-S3 into ROM download mode over this port
  (DTR/RTS sequence), so reflashing WLED does not normally need the J6 jumper.
* After flashing WLED, the flasher resets the chip by toggling USB-Serial-JTAG
  RTS/DTR explicitly; esptool's `--after hard_reset` is a no-op when its flash
  stub is already running after a `no_reset` verify.
* The Arduino bridge's CMSIS-DAP and USB-CDC functions are gone until you
  restore the official firmware. The matrix bridge sketch on the RA4M1 does not
  use the RA4M1 USB peripheral, so the mux remains on the ESP32-S3. To upload a
  new RA4M1 sketch, restore the bridge firmware first (which also makes the
  bridge's 1200-baud touch reset the RA4M1 into its bootloader).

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

The current WLED application is about 1.20 MB, so both OTA slots are usable.
The merged USB image is 1,267,296 bytes; the OTA image is the application-only
image and belongs at `0x10000` (WLED's update page handles that for you).

The RA4M1's own flash is separate (256 KB application flash, 32 KB RAM on the
RA4M1). The matrix bridge sketch uses about 54 KB of program storage and 7 KB
of RAM, and is uploaded through the ESP32-S3 Arduino bridge, not through
`esptool`.

## References

* Arduino UNO R4 WiFi schematic **ABX00087** (PDF in Arduino's documentation).
* Arduino `uno-r4-wifi-usb-bridge`:
  <https://github.com/arduino/uno-r4-wifi-usb-bridge>
* Arduino `Arduino_LED_Matrix` library (pin table and `turnLed()`), part of the
  `arduino:renesas_uno` core:
  `libraries/Arduino_LED_Matrix/src/Arduino_LED_Matrix.h`
* Arduino support: *Restore the USB connectivity firmware on UNO R4 WiFi with
  espflash*.
* WLED: <https://github.com/wled/WLED>
