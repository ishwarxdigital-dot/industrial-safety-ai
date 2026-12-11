# How the three parts connect

ESP32 (Priyanshu) --USB--> run_live.py --> database + live_state.json --> dashboard + Gemini copilot (Suman)
                                ^
                       camera / YOLO (Shradha)

## Who provides what
| Part | Owner | File | What is needed |
|---|---|---|---|
| ESP32 sensors, OLED, buzzer | Priyanshu | `firmware/safety_node/safety_node.ino` | Wiring finished, sketch uploaded |
| YOLO (PPE, people, pose) | Shradha | `data/yolo_interface.py` | Trained weights saved as `models/ppe.pt` |
| Dashboard + copilot | Suman | `dashboard.py`, `copilot/` | Gemini key in `.env` |
| Glue + fusion | shared | `run_live.py`, `fusion/` | nothing |

If Shradha's code uses other class names or functions, only `data/yolo_interface.py` changes
(it must return the detections list that `get_yolo_detections(frame)` returns today).

## Shradha's YOLO part: how it is connected
- `data/yolo_interface.py` runs her kind of model: helmet / vest classes (any naming such as Hardhat, NO-Hardhat,
  no_helmet, Safety Vest, no_vest) plus `yolov8n-pose.pt` keypoints.
- NEW: posture. The torso lean from the shoulder and hip keypoints is measured (0 = upright, 90 = horizontal).
  A torso lean of 15 degrees or more (BEND_MIN=15, same as her `combined_safety.py`) raises an "Unsafe posture"
  warning, which goes into the risk score, the dashboard, the database, the copilot and the alarm.
  To change it in PowerShell before running: `$env:BEND_MIN="30"`. For only deep bends use 80.
- Her trained PPE model is NOT in the repo (it lives on her laptop: `runs\detect\ppe_training-8\weights\best.pt`).
  Copy it to `models\ppe.pt`. Until then the camera finds people and posture only (helmet / vest are unknown, so no
  false "missing helmet" alerts).
- Camera: tries the USB camera 1 first, then the built-in camera 0 (same as her scripts). Use `--camera N` to force one.
- Detection settings match her `combined_safety.py`: PPE 0.40, pose 0.35, keypoints 0.25, limit 15 degrees.
- `combined_safety.py` also runs on its own (`python combined_safety.py`, press q to quit). It now looks for the PPE model in
  `models\\ppe.pt` too, and runs posture-only if there is none. It is not connected to the sensors or dashboard; `run_live.py` is.
- Her other scripts are kept unchanged: `webcam_test.py` and `shradha_webcam_demo.py`
  (her old `main.py`, renamed because `main.py` is the one-shot check used by the project).

## Run it
1. `pip install -r requirements.txt`, copy `.env.example` to `.env`, add the Gemini key
2. Close the Arduino Serial Monitor (only one program can use the COM port)
3. `python run_live.py --port COM6 --alarm`   (add `--no-camera` until the weights are ready)
4. In a second terminal: `streamlit run dashboard.py` -> Live Monitor page

`--alarm` makes the laptop beep with the same patterns as the buzzer:
Warning 1 short, Danger 1 long, Critical 3 quick. The ESP32 buzzer works on its own, with or without the laptop.

## Before pushing to GitHub
Tell Suman: several of his files changed (dashboard.py, db_manager.py, copilot/*). Ask Shradha to add `models/ppe.pt`.


## SafetyAI Command Center (new dashboard)

One extra window, no extra installs (Python standard library only):

    python live_dashboard.py          # opens http://localhost:8765

Run it next to `run_live.py` (same folder). It shows the fused risk gauge, the four sensors with
live graphs, the camera frame with helmet / vest / posture for every person, the incident log
(with a Resolve button), statistics, system health and the AI copilot chat. It only reads
`live_state.json`, `live_frame.jpg` and `database/safety.db`, so it never blocks the sensors.
The Streamlit dashboard (`dashboard.py`) still works if you prefer it.
