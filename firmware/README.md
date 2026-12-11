# ESP32 firmware: `safety_node/safety_node.ino`

The "local controller (ESP32)" of the block diagram: reads the sensors, works out a 0-100 risk score,
shows it on the OLED, sounds the buzzer, and talks to the laptop (`run_live.py`) over USB.

## Pin map (ESP32 left side)
| Part | Wire | ESP32 pin |
|---|---|---|
| MQ-2 gas | A0 | D4 (GPIO4, ADC2: WiFi stays off) |
| Flame sensor | D0 | D18 |
| Vibration SW-420 | DO | D19 |
| DHT11 | OUT | D5 |
| OLED | SDA / SCK | D21 / D22 (address 0x3C) |
| **Buzzer** | via CL100 transistor | **TX2 = GPIO17** |
| All sensors + OLED | + / - | 3V3 rail / GND rail |

Buzzer (passive, through the transistor):
`TX2 -> 1k resistor -> CL100 base` | `CL100 emitter -> GND` | `buzzer minus -> CL100 collector` | `buzzer plus -> 3V3`.
Never connect the buzzer straight to a GPIO.

## What it does
- Prints two lines per second at 115200 baud (text + JSON, read by `run_live.py`).
- Own risk score (same rules as `fusion/risk_engine.py`), so OLED and buzzer work with the laptop unplugged.
- Laptop sends `RISK:<level 0-4>,<score>` every second (camera + sensors fused). The ESP32 uses whichever
  score is higher, and the OLED shows `[ESP32]` or `[ESP32+PC]`.
- Buzzer: Warning (50+) 1 short beep, Danger (75+) 1 long beep, Critical (90+) 3 quick beeps.
- First 15 s: learns the clean-air gas baseline (OLED shows CAL n/15, no alarm).

## Settings at the top of the sketch
`FLAME_ACTIVE_LOW`, `VIB_ACTIVE_HIGH` (a calm sensor must print 0), `GAS_WARN`, `GAS_DANGER`, `TEMP_WARN`, `TEMP_DANGER`.
