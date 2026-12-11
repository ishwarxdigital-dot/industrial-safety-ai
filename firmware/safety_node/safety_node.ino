/*
  SAFETY NODE  -  the "local controller (ESP32)" of the block diagram

     physical sensors --> ESP32 --USB--> laptop (run_live.py: camera + sensors -> fusion -> risk)
                           ^                         |
                           +---- "RISK:level,score" -+     ESP32 shows it on the OLED and sounds the buzzer

  * Reads MQ-2 gas, flame, vibration (SW-420) and DHT11 once per second.
  * Works out its own 0-100 risk score (same rules as the laptop engine), so the buzzer and OLED
    still work with the laptop unplugged.
  * When the laptop is connected it sends the fused score (camera + sensors). The ESP32 then uses
    whichever is HIGHER, so a camera-only hazard (e.g. person in the danger zone) sounds the buzzer too.
  * Prints two lines per second at 115200 baud (text line + JSON line) for run_live.py.

  Libraries (Arduino IDE -> Library Manager):
      "DHT sensor library" (Adafruit) + "Adafruit Unified Sensor", "Adafruit SSD1306" (or "Adafruit SH110X" for the 1.3" OLED), "Adafruit GFX Library"
  Board: ESP32 Dev Module.   WiFi is NOT used (MQ-2 is on ADC2).

  PINS (ESP32 left side)
      MQ-2 A0   -> D4        Flame D0 -> D18      SW-420 DO -> D19      DHT11 OUT -> D5
      OLED SDA  -> D21       OLED SCK -> D22      (I2C address 0x3C)
      BUZZER    -> TX2 (GPIO17) -> 1k resistor -> CL100 base   (buzzer + to 3V3, buzzer - to CL100 collector,
                                                                CL100 emitter to GND)
      All sensors: + to the 3V3 rail, - to the GND rail.
*/
#include <Wire.h>
#include <Adafruit_GFX.h>
#define OLED_SH1106 true     // true = 1.3" OLED (SH1106/SH1107, library "Adafruit SH110X"); false = 0.96" SSD1306
#if OLED_SH1106
  #include <Adafruit_SH110X.h>
  #define OLED_WHITE SH110X_WHITE
#else
  #include <Adafruit_SSD1306.h>
  #define OLED_WHITE SSD1306_WHITE
#endif
#include <DHT.h>

// ---------------- pins ----------------
#define MQ2_PIN     4
#define FLAME_PIN   18
#define VIB_PIN     19
#define DHT_PIN     5
#define OLED_SDA    21
#define OLED_SCL    22
#define BUZZER_PIN  17          // TX2
#define BUZZER_ACTIVE true      // true = buzzer has +/- marks and beeps by itself on steady power (yours)
                                // false = passive buzzer (needs a tone from the ESP32)

// ---------------- polarity: a calm sensor must print 0 ----------------
#define FLAME_ACTIVE_LOW true   // your flame module gives 0 on fire
#define VIB_ACTIVE_HIGH  true   // set to false if Vib prints 1 while the sensor is still

// ---------------- risk settings ----------------
#define GAS_WARN     300        // ADC counts above the clean-air baseline
#define GAS_DANGER   700
#define TEMP_WARN    40.0
#define TEMP_DANGER  55.0
#define CAL_SAMPLES  15         // first 15 s: learn the clean-air baseline
#define PC_TIMEOUT   4000       // ms: laptop score counts as fresh for this long

#if OLED_SH1106
  Adafruit_SH1106G display(128, 64, &Wire, -1);
#else
  Adafruit_SSD1306 display(128, 64, &Wire, -1);   // for the small 128x32 OLED use (128, 32, ...)
#endif
DHT dht(DHT_PIN, DHT11);
bool oledOk = false;

int calBuf[CAL_SAMPLES];
int calN = 0;
float baseline = 0;
int vibHist[10];
int vibIdx = 0;
int localScore = 0;
float hum = -1, temp = NAN;
unsigned long lastTick = 0, lastDht = 0;

int pcScore = 0;                // last score received from the laptop
unsigned long pcAt = 0;
bool pcEverSeen = false;
char rxBuf[40];
int rxLen = 0;

float clamp01(float x) { return x < 0 ? 0 : (x > 1 ? 1 : x); }

const char* levelName(int s) {
  if (s >= 90) return "CRITICAL";
  if (s >= 75) return "DANGER";
  if (s >= 50) return "WARNING";
  if (s >= 25) return "WATCH";
  return "SAFE";
}

// ---------------- buzzer (active: steady ON; passive: toggled at ~2 kHz) ----------------
void beep(int ms) {
  if (BUZZER_ACTIVE) {                          // active buzzer: steady voltage makes its own tone
    digitalWrite(BUZZER_PIN, HIGH); delay(ms); digitalWrite(BUZZER_PIN, LOW);
    return;
  }
  unsigned long end = millis() + ms;
  while (millis() < end) {
    digitalWrite(BUZZER_PIN, HIGH); delayMicroseconds(250);
    digitalWrite(BUZZER_PIN, LOW);  delayMicroseconds(250);
  }
  digitalWrite(BUZZER_PIN, LOW);
}

void soundFor(int score) {
  if (score >= 90)      { beep(120); delay(80); beep(120); delay(80); beep(120); }   // CRITICAL: 3 quick beeps
  else if (score >= 75) { beep(300); }                                              // DANGER:   1 long beep
  else if (score >= 50) { beep(100); }                                              // WARNING:  1 short beep
}

int median15() {
  int a[CAL_SAMPLES];
  for (int i = 0; i < CAL_SAMPLES; i++) a[i] = calBuf[i];
  for (int i = 1; i < CAL_SAMPLES; i++) {
    int v = a[i], j = i - 1;
    while (j >= 0 && a[j] > v) { a[j + 1] = a[j]; j--; }
    a[j + 1] = v;
  }
  return a[CAL_SAMPLES / 2];
}

// ---------------- messages from the laptop:  RISK:3,78 ----------------
void readLaptop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      rxBuf[rxLen] = 0;
      if (rxLen > 5 && strncmp(rxBuf, "RISK:", 5) == 0) {
        int rank = 0, score = 0;
        if (sscanf(rxBuf + 5, "%d,%d", &rank, &score) == 2 && score >= 0 && score <= 100) {
          pcScore = score; pcAt = millis(); pcEverSeen = true;
        }
      }
      rxLen = 0;
    } else if (rxLen < (int)sizeof(rxBuf) - 1) {
      rxBuf[rxLen++] = c;
    } else {
      rxLen = 0;                                  // garbage: start again
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(FLAME_PIN, INPUT);
  pinMode(VIB_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);
  analogReadResolution(12);
  dht.begin();
  Wire.begin(OLED_SDA, OLED_SCL);
#if OLED_SH1106
  oledOk = display.begin(0x3C, true);
#else
  oledOk = display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
#endif
  if (!oledOk) Serial.println("OLED not found, continuing without it");
  for (int i = 0; i < 10; i++) vibHist[i] = 0;
  if (oledOk) {
    display.clearDisplay(); display.setTextColor(OLED_WHITE); display.setTextSize(1);
    display.setCursor(0, 0);  display.println("INDUSTRIAL SAFETY AI");
    display.setCursor(0, 16); display.println("Learning clean air...");
    display.setCursor(0, 28); display.println("Keep gas away 15 s");
    display.display();
  }
  beep(80);                                       // short start-up beep = buzzer works
}

void loop() {
  readLaptop();
  if (millis() - lastTick < 1000) return;
  lastTick = millis();

  // ---------- 1. read the sensors ----------
  int gas = analogRead(MQ2_PIN);
  bool flame = FLAME_ACTIVE_LOW ? (digitalRead(FLAME_PIN) == LOW) : (digitalRead(FLAME_PIN) == HIGH);
  bool vib = VIB_ACTIVE_HIGH ? (digitalRead(VIB_PIN) == HIGH) : (digitalRead(VIB_PIN) == LOW);
  if (millis() - lastDht >= 2000) {               // DHT11 is slow: read every 2 s
    lastDht = millis();
    float h = dht.readHumidity(), t = dht.readTemperature();
    if (isnan(h) || isnan(t)) { hum = -1; temp = NAN; Serial.println("DHT:read_failed"); }
    else { hum = h; temp = t; }
  }
  vibHist[vibIdx] = vib ? 1 : 0;
  vibIdx = (vibIdx + 1) % 10;
  int vibN = 0;
  for (int i = 0; i < 10; i++) vibN += vibHist[i];

  // ---------- 2. gas baseline ----------
  bool calibrating = calN < CAL_SAMPLES;
  if (calibrating) {
    calBuf[calN++] = gas;
    if (calN == CAL_SAMPLES) baseline = median15();
  } else if (localScore < 25 && !flame) {         // slow drift only while everything is calm
    float d = gas - baseline;
    if (d < -40) baseline += d * 0.05;
    else if (fabs(d) < GAS_WARN * 0.4) baseline += d * 0.003;
  }

  // ---------- 3. local risk score ----------
  int score = 0;
  if (!calibrating) {
    float gasDelta = gas - baseline;
    float rg = clamp01(gasDelta / GAS_DANGER);
    float rv = clamp01(vibN / 6.0);
    float rt = isnan(temp) ? 0 : clamp01((temp - TEMP_WARN) / (TEMP_DANGER - TEMP_WARN));
    float rf = flame ? 1.0 : 0.0;
    float p = 1.0 - (1.0 - 0.85 * rf) * (1.0 - 0.75 * rg) * (1.0 - 0.55 * rv) * (1.0 - 0.6 * rt);
    bool gasHigh = gasDelta >= GAS_WARN;
    if (flame && gasHigh) p = max(p, 0.97f);      // flame + gas = explosion risk
    else if (flame)       p = max(p, 0.90f);      // fire
    if (gasDelta >= GAS_DANGER) p = max(p, 0.78f);
    else if (gasHigh)           p = max(p, 0.55f);
    if (vibN >= 6)       p = max(p, 0.65f);
    else if (vibN >= 3)  p = max(p, 0.52f);
    if (!isnan(temp) && temp >= TEMP_DANGER)    p = max(p, 0.72f);
    else if (!isnan(temp) && temp >= TEMP_WARN) p = max(p, 0.50f);
    if (vibN >= 3 && gasHigh) p = min(1.0f, p + 0.10f);
    int raw = (int)(p * 100 + 0.5);
    score = raw >= localScore ? raw : (int)(localScore * 0.8 + raw * 0.2 + 0.5);   // rises at once, falls slowly
  }
  localScore = score;

  // ---------- 4. final score = the higher of ESP32 and laptop (laptop adds the camera) ----------
  bool pcFresh = pcEverSeen && (millis() - pcAt < PC_TIMEOUT);
  int finalScore = (pcFresh && pcScore > localScore) ? pcScore : localScore;
  const char* level = calibrating ? "CALIBRATING" : levelName(finalScore);
  const char* src = pcFresh ? "ESP32+PC" : "ESP32";

  // ---------- 5. output to the laptop (format read by run_live.py) ----------
  bool hazard = finalScore >= 50;
  Serial.printf("Gas:%d Flame:%d Vib:%d Hum:%.2f%% Temp:%.2fC | HAZARD:%s\n",
                gas, flame ? 1 : 0, vib ? 1 : 0, hum, isnan(temp) ? 0.0f : temp, hazard ? "YES" : "no");
  Serial.printf("{\"flame\":%d,\"gas\":%d,\"vibration\":%d,\"humidity\":%.2f,\"risk\":%d,\"level\":\"%s\",\"src\":\"%s\"}\n",
                flame ? 1 : 0, gas, vib ? 1 : 0, hum, finalScore, level, src);

  // ---------- 6. OLED ----------
  if (oledOk) {
    display.clearDisplay();
    display.setTextSize(2); display.setCursor(0, 0);
    if (calibrating) display.printf("CAL %d/%d", calN, CAL_SAMPLES);
    else display.printf("RISK %d", finalScore);
    display.setTextSize(1); display.setCursor(0, 18);
    display.printf("%s  [%s]", level, src);
    display.setCursor(0, 28); display.printf("Gas:%d Flame:%s", gas, flame ? "YES" : "no");
    display.setCursor(0, 38); display.printf("Vib:%s", vib ? "YES" : "no");
    if (!isnan(temp)) display.printf(" %.1fC %.0f%%", temp, hum);
    display.drawRect(0, 52, 128, 10, OLED_WHITE);                  // risk bar
    if (!calibrating) display.fillRect(2, 54, (int)(124.0 * finalScore / 100.0), 6, OLED_WHITE);
    display.display();
  }

  // ---------- 7. buzzer ----------
  if (!calibrating) soundFor(finalScore);
}
