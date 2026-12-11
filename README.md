# Industrial Safety Intelligence

Multimodal sensor fusion and AI copilot for industrial hazard detection
(ESP32 sensors + YOLOv8 camera + SQLite incident database + Gemini copilot + live web dashboard).
Sir MVIT, ETE mini project.

## What it does
- **ESP32 node:** MQ-2 gas/smoke, flame, vibration (SW-420), DHT11 temperature/humidity, OLED and buzzer.
- **Sensor fusion** (`fusion/risk_engine.py`): turns the readings into a 0-100 risk score and hazards.
  Gas is judged against a baseline learned in clean air. Flame + gas = explosion risk.
- **YOLO PPE detection** (`data/yolo_interface.py`): helmet and vest per person from a webcam.
- **Incident database** (`database/`): SQLite. Incidents are opened and closed automatically.
- **AI copilot** (`copilot/`): answers questions about incidents (Gemini) and about *right now*
  (live state). Reports and live answers work without Gemini.
- **Dashboard** (`dashboard.py`): overview, live monitor, 3D facility map, incident management
  (resolve, report, CSV), copilot.

```
ESP32 --USB--> sensors/esp32_reader.py --\                         /--> dashboard.py (Streamlit)
                                          >-- run_live.py --> SQLite + live_state.json
camera ------> data/yolo_interface.py --/        (fusion)          \--> copilot (Gemini / local)
```

## ESP32 firmware
Upload `firmware/safety_node/safety_node.ino` (see `firmware/README.md` for pins and buzzer wiring) before running `run_live.py`.

## Setup
```
python -m venv .venv && .venv\Scripts\activate        # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                                  # then put GEMINI_API_KEY in .env
```
PPE weights: put a YOLOv8 PPE model at `models/ppe.pt` (classes Hardhat / NO-Hardhat,
Safety Vest / NO-Safety Vest, Person). Without it the plain COCO model finds people only, and
helmet/vest stay "Unknown", so nothing is reported as missing by mistake.

## Run (two windows, or one double-click)
```
start_all.bat                            # Windows: opens both windows for you (edit the COM port inside)

python run_live.py --port COM6 --alarm   # window 1: ESP32 sensors + camera + fusion + laptop alarm
python live_dashboard.py                 # window 2: SafetyAI Command Center at http://localhost:8765
streamlit run dashboard.py               # (older Streamlit dashboard, still works)
```
Pages in the Command Center: Overview, Live Monitor (camera, PPE, posture), Facility Map, Incidents
(filter, resolve, report, CSV), Analytics, AI Copilot. First time on a new laptop: `setup_windows.bat`.
See `GITHUB_GUIDE.md` for how to get the project onto GitHub and run it from a fresh clone.
Useful options: `--no-camera`, `--no-serial`, `--show` (camera window), `--flame-active-low`.
Close the Arduino Serial Monitor first: only one program can use the COM port.

Other commands
```
python main.py [--store]                 # one-shot camera check
python -m copilot.main                   # copilot in the terminal
python seed_demo.py [--clear]            # labelled demo incidents for rehearsals/screenshots
python -m unittest discover tests -v     # 22 tests
```

## ESP32 serial format (115200 baud, one pair per second)
```
Gas:1915 Flame:0 Vib:1 Hum:58.20% Temp:25.00C | HAZARD:YES
{"flame":0,"gas":1919,"vibration":1,"humidity":58.40}
```
Temperature is only in the text line; the reader adds it to the JSON reading. The sketch must send
`flame = 1` for fire (or run with `--flame-active-low`).

## Pins
MQ-2 A0 -> D4 (ADC2, so WiFi stays off) | Flame D0 -> D18 | SW-420 DO -> D19 | DHT11 -> D5 |
OLED SDA/SCK -> D21/D22 | Buzzer -> TX2 through a CL100 transistor | sensors powered from 3V3 and GND.

## Honest limits
- The MQ-2 cannot tell which gas is present, and none of the sensors is calibrated.
- The flame sensor reacts to any infrared source (sun, bulbs).
- The prototype has one vibration sensor (the map shows a second position, marked "Not installed").
- Simulated camera data is never written to the database.
- This is a college prototype, not a certified safety system.
