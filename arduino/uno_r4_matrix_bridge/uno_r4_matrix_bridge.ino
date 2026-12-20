/*
 * UNO R4 WiFi 12x8 LED matrix bridge - RA4M1 firmware
 *
 * The ESP32-S3 in the Arduino UNO R4 WiFi cannot drive the on-board 12x8
 * charlieplexed LED matrix directly: the matrix is wired to the RA4M1.
 * This sketch turns the RA4M1 into a small display controller for WLED.
 *
 * Link:  ESP32-S3 GPIO43 (TX) -> RA4M1 P110 (RX)
 *        ESP32-S3 GPIO44 (RX) <- RA4M1 P109 (TX)
 *        500000 baud, 8N1 (Serial / SCI9 on the RA4M1)
 *
 * Frame format (99 bytes):
 *   0xA5 0x5A  b[0..95]  checksum
 *   b[i]     monochrome brightness 0..255 of pixel i (row-major, 12 wide x 8 high,
 *            top-left is pixel 0)
 *   checksum (0xA5 + 0x5A + sum(b[i])) & 0xFF
 *
 * The matrix is multiplexed at 100 kHz (one LED per 10 us tick, full scan
 * 0.96 ms ~= 1040 Hz). Each LED is sigma-delta dithered across scans with a
 * per-LED phase offset, so the 8-bit brightness values are reproduced without
 * visible flicker (mid-brightness pixels toggle around 500 Hz, not 50 Hz).
 *
 * If no valid frame arrives for FRAME_TIMEOUT_MS the matrix is blanked.
 * There is no USB on this side: the sketch is uploaded through the stock
 * Arduino USB-bridge firmware on the ESP32-S3 (see docs/FLASHING.md).
 */

#include <Arduino.h>
#include <FspTimer.h>

#define MATRIX_WIDTH        12
#define MATRIX_HEIGHT       8
#define MATRIX_LEDS         (MATRIX_WIDTH * MATRIX_HEIGHT)

#define MATRIX_BAUD         500000UL
#define FRAME_TIMEOUT_MS    800UL
#define PARTIAL_TIMEOUT_MS  20UL
#define TICK_FREQ_HZ        100000.0f  // 10 us per LED slot

static const uint8_t FRAME_HEADER_0 = 0xA5;
static const uint8_t FRAME_HEADER_1 = 0x5A;

/*
 * Matrix pin map and low-level LED switching (turnLed(), pins[]) come from
 * Arduino's LED_Matrix library, the reference driver for the UNO R4 WiFi
 * matrix.  We only reuse its LED table and pin switching; its timer/ISR is
 * not started, our own timer ISR below drives the scan so we can add
 * grayscale dithering.
 */
#include <Arduino_LED_Matrix.h>

// ---- display state shared with the timer ISR -------------------------------

static volatile uint8_t frameBrightness[MATRIX_LEDS]; // 0..255 per LED, written by loop()
static uint16_t ditherAcc[MATRIX_LEDS];               // sigma-delta accumulators, ISR only
static uint8_t isrLedIndex = 0;                       // ISR only
static FspTimer matrixTimer;

static void matrixISR(timer_callback_args_t *arg) {
  (void)arg;
  uint8_t i = isrLedIndex;
  uint8_t bri = frameBrightness[i];
  bool on = false;
  if (bri) {
    uint16_t acc = ditherAcc[i] + bri;
    if (acc >= 255) {
      acc -= 255;
      on = true;
    }
    ditherAcc[i] = acc;
  }
  turnLed(i, on);
  isrLedIndex = (i + 1) % MATRIX_LEDS;
}

// ---- serial frame receiver -------------------------------------------------

static uint8_t rxBuf[MATRIX_LEDS];
static uint8_t rxState = 0; // 0: header0, 1: header1, 2: data, 3: checksum
static uint8_t rxIndex = 0;
static uint8_t rxSum = 0;
static uint32_t lastByteMs = 0;
static uint32_t lastFrameMs = 0;
static bool frameSeen = false;

static void handleByte(uint8_t b, uint32_t now) {
  lastByteMs = now;
  switch (rxState) {
    case 0:
      if (b == FRAME_HEADER_0) rxState = 1;
      break;
    case 1:
      if (b == FRAME_HEADER_1) {
        rxState = 2;
        rxIndex = 0;
        rxSum = FRAME_HEADER_0 + FRAME_HEADER_1;
      } else if (b != FRAME_HEADER_0) {
        rxState = 0;
      }
      break;
    case 2:
      rxBuf[rxIndex++] = b;
      rxSum += b;
      if (rxIndex >= MATRIX_LEDS) rxState = 3;
      break;
    default: // checksum
      if (b == rxSum) {
        noInterrupts();
        for (uint8_t i = 0; i < MATRIX_LEDS; i++) frameBrightness[i] = rxBuf[i];
        interrupts();
        lastFrameMs = now;
        frameSeen = true;
      }
      // resync: the checksum byte may itself be the next start-of-frame
      rxState = (b == FRAME_HEADER_0) ? 1 : 0;
      break;
  }
}

static void blankMatrix() {
  noInterrupts();
  for (uint8_t i = 0; i < MATRIX_LEDS; i++) frameBrightness[i] = 0;
  interrupts();
}

void setup() {
  blankMatrix();
  // Spread dither phases across the 96 LEDs so a uniform solid color does not
  // switch the whole matrix on and off in lockstep.
  for (uint8_t i = 0; i < MATRIX_LEDS; i++) ditherAcc[i] = (uint16_t)i * 255u / MATRIX_LEDS;

  // Serial is SCI9 on P109 (TX, pin 22) / P110 (RX, pin 23) - the ESP32-S3 link.
  Serial.begin(MATRIX_BAUD);

  uint8_t timerType = GPT_TIMER;
  int8_t timerCh = FspTimer::get_available_timer(timerType);
  bool timerOk = false;
  if (timerCh >= 0) {
    timerOk  = matrixTimer.begin(TIMER_MODE_PERIODIC, timerType, (uint8_t)timerCh, TICK_FREQ_HZ, 50.0f, matrixISR);
    timerOk &= matrixTimer.setup_overflow_irq();
    timerOk &= matrixTimer.open();
    timerOk &= matrixTimer.start();
  }
  if (!timerOk) {
    // Nothing to display without the scan timer; stay dark and idle.
    blankMatrix();
    while (true) delay(100);
  }
}

void loop() {
  uint32_t now = millis();

  // Drain received bytes in bounded chunks so timeouts are still serviced.
  for (uint16_t n = 0; n < 256 && Serial.available() > 0; n++) {
    handleByte((uint8_t) Serial.read(), now);
  }

  // Abandon a partial frame if the stream stalled mid-frame.
  if (rxState != 0 && (uint32_t)(now - lastByteMs) > PARTIAL_TIMEOUT_MS) {
    rxState = 0;
  }

  // Blank the matrix when WLED stops sending frames (strip off / suspended).
  if (frameSeen && (uint32_t)(now - lastFrameMs) > FRAME_TIMEOUT_MS) {
    blankMatrix();
    frameSeen = false;
  }
}
