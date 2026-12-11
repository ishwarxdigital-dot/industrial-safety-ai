"""Live runner: ESP32 sensors + YOLO camera -> fusion -> SQLite incidents.

    python run_live.py --port COM6                 # sensors + camera
    python run_live.py --port COM6 --no-camera     # sensors only
    python run_live.py --no-serial --camera 0      # camera only
    python run_live.py --port COM6 --show          # also show the camera window

Close the Arduino Serial Monitor (and the SafetyAI web page) first: only one program can
use the COM port at a time. The Streamlit dashboard and the Gemini copilot read the same
database, so incidents appear there by themselves.
"""
import os
os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
import argparse
import collections
import json
import os
import statistics
import threading
import time

from database.db_manager import get_connection, initialize_database, insert_incident
from events.event_detector import detect_safety_events
from fusion.risk_engine import DB_NAMES, LEVEL_RANK, RiskEngine, severity_for
from fusion.spatial import parse_zone, summarize_vision
from live_state import FRAME_PATH, STATE_PATH

SENSOR_SOURCE = "ESP32 (live)"
CAMERA_SOURCE = "YOLO camera"
CALM_NEEDED = 8          # calm seconds before a sensor incident is closed
PPE_COOLDOWN = 60        # seconds between two records of the same PPE event
PPE_RESOLVE_AFTER = 30   # seconds without seeing the event before it is closed

SEV_RANK = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


def _last_id():
    con = get_connection()
    row = con.execute("SELECT MAX(id) FROM incidents").fetchone()
    con.close()
    return row[0]


def _update(incident_id, **fields):
    if not fields:
        return
    con = get_connection()
    cols = ", ".join(f"{k} = ?" for k in fields)
    con.execute(f"UPDATE incidents SET {cols} WHERE id = ?", (*fields.values(), incident_id))
    con.commit()
    con.close()


class IncidentWriter:
    """Turns analysis results into database rows: one row per hazard, opened and closed."""

    def __init__(self):
        self.sensor_open = {}   # db hazard name -> {"id", "sev", "calm"}
        self.ppe_open = {}      # event name -> {"id", "last_seen", "last_logged"}

    def sensors(self, analysis, reading):
        wanted = {}
        if analysis.score >= 50:
            for h in analysis.hazards:
                name = DB_NAMES.get(h["id"])
                if name and h["sev"] >= 2:
                    wanted.setdefault(name, h)
        sev = severity_for(analysis.level)
        for name, h in wanted.items():
            cur = self.sensor_open.get(name)
            if cur is None:
                insert_incident(name, SENSOR_SOURCE, sev,
                                f"{h['name']}. {h['why']} Risk score {analysis.score}/100 ({analysis.level}).",
                                sensor_data=reading)
                self.sensor_open[name] = {"id": _last_id(), "sev": sev, "calm": 0}
            else:
                cur["calm"] = 0
                if SEV_RANK[sev] > SEV_RANK[cur["sev"]]:
                    _update(cur["id"], severity=sev,
                            description=f"{h['name']}. {h['why']} Risk score {analysis.score}/100 ({analysis.level}).")
                    cur["sev"] = sev
        for name in list(self.sensor_open):
            if name not in wanted:
                cur = self.sensor_open[name]
                cur["calm"] += 1
                if cur["calm"] >= CALM_NEEDED:
                    _update(cur["id"], status="RESOLVED")
                    del self.sensor_open[name]

    def camera(self, detections, now):
        if any(d.get("simulated") for d in detections):
            return   # never store simulated detections as real incidents
        seen = {}
        for ev in detect_safety_events(detections):
            seen.setdefault(ev["event"], ev)
        for event, ev in seen.items():
            cur = self.ppe_open.get(event)
            if cur is None or now - cur["last_logged"] > PPE_COOLDOWN and cur.get("closed"):
                label = event.replace("NO_", "No ").replace("_", " ").title()
                text = (f"Camera sees a person bending past the posture limit (person {ev['person_id']})."
                        if event == "UNSAFE_POSTURE" else
                        f"Camera sees a person without {label[3:].lower()} (person {ev['person_id']}).")
                insert_incident(label, CAMERA_SOURCE, ev["severity"], text,
                                sensor_data={"event": event, "person_id": ev["person_id"]})
                self.ppe_open[event] = {"id": _last_id(), "last_seen": now, "last_logged": now}
            else:
                cur["last_seen"] = now
        for event in list(self.ppe_open):
            cur = self.ppe_open[event]
            if event not in seen and now - cur["last_seen"] > PPE_RESOLVE_AFTER:
                _update(cur["id"], status="RESOLVED")
                del self.ppe_open[event]


def _safe_grab(yolo):
    try:
        return yolo._grab()
    except Exception:       # OpenCV missing or camera unplugged: detector falls back to simulated
        return None


def draw(frame, detections, zone=None):
    import cv2
    if zone:
        cv2.rectangle(frame, tuple(int(v) for v in zone[:2]), tuple(int(v) for v in zone[2:]), (0, 165, 255), 2)
        cv2.putText(frame, "HAZARD ZONE", (int(zone[0]), max(15, int(zone[1]) - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 165, 255), 1)
    for d in detections:
        x1, y1, x2, y2 = d["bbox"]
        bad = d["helmet"] is False or d["vest"] is False or d.get("posture") == "unsafe"
        cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 0, 255) if bad else (0, 200, 0), 2)
        txt = f"P{d['person_id']} helmet:{d['helmet']} vest:{d['vest']} {d.get('zone', '')}"
        if d.get("bend_angle") is not None:
            txt += f" bend:{d['bend_angle']:.0f} {'UNSAFE' if d.get('posture') == 'unsafe' else 'ok'}"
        if d.get("torso"):
            col = (0, 0, 255) if d.get("posture") == "unsafe" else (0, 255, 0)
            cv2.line(frame, tuple(d["torso"][0]), tuple(d["torso"][1]), col, 3)
            cv2.circle(frame, tuple(d["torso"][0]), 6, col, -1)
        cv2.putText(frame, txt, (x1, max(15, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    n_bad = sum(d.get("posture") == "unsafe" for d in detections)
    if n_bad:
        cv2.rectangle(frame, (10, 10), (min(frame.shape[1] - 10, 700), 60), (0, 0, 255), -1)
        cv2.putText(frame, f"WARNING! UNSAFE POSTURE ({n_bad})", (22, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
    elif any(d.get("posture") == "safe" for d in detections):
        cv2.putText(frame, "SAFE - NORMAL POSTURE", (22, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 255, 0), 2)
    return frame


def write_state(state, path):
    """Save live_state.json. On Windows the dashboard may have the file open at that moment, so a rename can
    fail with 'Access is denied'. Retry, then fall back to writing in place. Never crash the sensor loop."""
    data = json.dumps(state, default=str)
    tmp = path + ".tmp"
    for _ in range(5):
        try:
            with open(tmp, "w") as f:
                f.write(data)
            os.replace(tmp, path)                   # write then rename: readers never see half a file
            return
        except OSError:
            time.sleep(0.05)
    try:
        with open(path, "w") as f:
            f.write(data)
    except OSError as e:
        print(f"[state] could not write {path}: {e} (will retry next second)")


class VisionWorker(threading.Thread):
    """Runs the camera and YOLO continuously on its own thread, so the picture is smooth and always current.
    The 1-second sensor loop only reads the latest result. Posture is smoothed over the last few frames so one
    bad frame does not flip the alarm."""

    def __init__(self, yolo, zone, margin, show):
        super().__init__(daemon=True)
        self.yolo, self.zone, self.margin, self.show = yolo, zone, margin, show
        self.lock = threading.Lock()
        self.dets, self.vision, self.mode, self.error = None, None, "off", None
        self.stop = threading.Event()
        self.history = collections.deque(maxlen=5)
        self.last_save = 0.0

    def snapshot(self):
        with self.lock:
            return self.dets, self.vision, self.mode

    def run(self):
        import cv2
        yolo = self.yolo
        while not self.stop.is_set():
            try:
                frame = _safe_grab(yolo)
                dets = yolo.get_yolo_detections(frame)
                vision = summarize_vision(dets, self.zone, self.margin)
                self.history.append(vision.get("unsafe_posture", 0))
                vision["unsafe_posture"] = int(statistics.median(self.history))      # smoothed over 5 frames
                mode = "simulated" if any(d.get("simulated") for d in dets) else "real"
                with self.lock:
                    self.dets, self.vision, self.mode = dets, vision, mode
                if frame is None:
                    time.sleep(0.3)
                    continue
                shown = draw(frame.copy(), dets, self.zone) if (mode == "real") else None
                if shown is not None and time.time() - self.last_save >= 1.0:
                    cv2.imwrite(str(FRAME_PATH), shown)
                    self.last_save = time.time()
                if self.show:
                    cv2.imshow("SafetyAI camera (q to quit)", shown if shown is not None else frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        self.stop.set()
            except Exception as e:                     # never let the camera thread kill the sensors
                self.error = f"{type(e).__name__}: {e}"
                print(f"[camera] {self.error}")
                time.sleep(1.0)
        if self.show:
            cv2.destroyAllWindows()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="ESP32 serial port, e.g. COM6 or /dev/ttyUSB0")
    ap.add_argument("--no-serial", action="store_true")
    ap.add_argument("--no-camera", action="store_true")
    ap.add_argument("--camera", type=int, default=None, help="camera index (default: try the USB camera 1, then the built-in camera 0)")
    ap.add_argument("--flame-active-low", action="store_true",
                    help="sketch sends the raw module value where 0 means fire")
    ap.add_argument("--show", action="store_true", help="show the camera window")
    ap.add_argument("--zone", help="hazard zone in camera pixels: x1,y1,x2,y2 (see fusion/spatial.py)")
    ap.add_argument("--zone-margin", type=float, default=60, help="pixels around the zone that count as 'near'")
    ap.add_argument("--no-feedback", action="store_true", help="do not send the risk level back to the ESP32")
    ap.add_argument("--alarm", action="store_true", help="beep from the laptop speaker on Warning/Danger/Critical")
    ap.add_argument("--state-file", default=str(STATE_PATH))
    args = ap.parse_args()

    if args.camera is not None:
        os.environ["CAMERA_INDEX"] = str(args.camera)
    zone = parse_zone(args.zone)
    initialize_database()

    reader = None
    if not args.no_serial:
        if not args.port:
            ap.error("give --port COM6 (or use --no-serial)")
        from sensors.esp32_reader import ESP32Reader
        reader = ESP32Reader(args.port, flame_active_low=args.flame_active_low).start()

    yolo = None
    if not args.no_camera:
        import data.yolo_interface as yolo

    alarm = None
    if args.alarm:
        from alarm import Alarm
        alarm = Alarm()
    engine, writer = RiskEngine(), IncidentWriter()
    state = {"sensors": None, "analysis": None, "detections": [], "camera_mode": "off",
             "serial_error": None, "port": args.port, "history": [], "vision": None,
             "zone": zone, "output_level": None}
    vision = None
    worker = None
    if yolo is not None:
        worker = VisionWorker(yolo, zone, args.zone_margin, args.show)
        worker.start()
    print("Running. Press Ctrl+C to stop.")
    last_reading_at = 0.0
    try:
        while True:
            t0 = time.time()
            if worker is not None:
                if worker.stop.is_set():
                    break                                   # q pressed in the camera window
                dets, vision, mode = worker.snapshot()
                if dets is not None:
                    writer.camera(dets, t0)
                    state["detections"], state["vision"], state["camera_mode"] = dets, vision, mode
            if reader is not None:
                if reader.error:
                    print(f"[serial] {reader.error}")
                if reader.latest and reader.latest_at != last_reading_at:
                    last_reading_at = reader.latest_at
                    a = engine.update(reader.latest, vision)
                    writer.sensors(a, reader.latest)
                    state["sensors"] = reader.latest
                    state["analysis"] = {"score": a.score, "level": a.level,
                                         "hazards": [h["name"] for h in a.hazards], "evidence": a.evidence,
                                         "baseline": round(engine.baseline or 0), "calibrating": engine.calibrating,
                                         "faults": a.faults}
                    state["history"] = (state["history"] + [[round(time.time()), a.score]])[-120:]
                    state["output_level"] = LEVEL_RANK[a.level]
                    if alarm is not None and not engine.calibrating:
                        alarm.sound(a.score)
                    if not args.no_feedback:
                        reader.send_risk(LEVEL_RANK[a.level], a.score)
                    t, h = reader.latest.get("temp"), reader.latest.get("hum")
                    dht = (f"temp {t:.1f}C hum {h:.0f}%" if t is not None and h is not None else
                           f"temp {t:.1f}C" if t is not None else "temp/hum n/a")
                    print(f"[sensors] score {a.score:3d} {a.level:8s} gas {reader.latest['gas']} "
                          f"flame {reader.latest['flame']} vib {reader.latest['vib']} {dht} "
                          f"{', '.join(x['name'] for x in a.hazards)}")
                elif reader.age() and reader.age() > 5:
                    print("[sensors] no data for 5 s. Is the ESP32 plugged in and the Serial Monitor closed?")
            state["updated"] = time.time()
            state["serial_error"] = reader.error if reader is not None else None
            write_state(state, args.state_file)
            time.sleep(max(0, 1.0 - (time.time() - t0)))
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        if worker:
            worker.stop.set()
        if reader:
            reader.stop()


if __name__ == "__main__":
    main()
