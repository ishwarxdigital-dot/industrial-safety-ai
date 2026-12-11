"""Shared live state written by run_live.py and read by the dashboard and the copilot.

run_live.py writes live_state.json (and live_frame.jpg) about once a second. Everything
that wants to know "what is happening right now" reads it through this module, so the
dashboard, the copilot and the 3D map all agree.
"""
import json
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATE_PATH = BASE_DIR / "live_state.json"
FRAME_PATH = BASE_DIR / "live_frame.jpg"
STALE_AFTER = 6.0          # seconds without an update before the data counts as old

DEVICES = ["ESP32", "MQ-2", "Flame sensor", "Vibration (SW-420)", "DHT11", "USB camera"]


def read_state(path=None, now=None):
    """Return the live state dict, or None when run_live.py has never run.

    Adds "age" (seconds since the last update) and "online" (fresh data).
    """
    path = Path(path or STATE_PATH)
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text())
    except (ValueError, OSError):
        return None
    now = now or time.time()
    state["age"] = now - state.get("updated", 0)
    state["online"] = state["age"] <= STALE_AFTER
    return state


def device_status(state):
    """Return {device: (status, detail)} with status Live / Fault / Simulated / Offline."""
    off = ("Offline", "run_live.py is not running")
    if not state:
        return {d: off for d in DEVICES}
    if not state.get("online"):
        reason = f"no update for {state['age']:.0f} s"
        return {d: ("Offline", reason) for d in DEVICES}

    out = {}
    s = state.get("sensors")
    if s is None:
        why = state.get("serial_error") or "no data from the ESP32"
        for d in DEVICES[:-1]:
            out[d] = ("Offline", why)
    else:
        faults = " ".join((state.get("analysis") or {}).get("faults", []))
        out["ESP32"] = ("Live", "sending data")
        out["MQ-2"] = ("Fault", "reads 0") if "MQ-2" in faults else ("Live", f"gas {s.get('gas')}")
        out["Flame sensor"] = ("Live", "flame" if s.get("flame") else "no flame")
        out["Vibration (SW-420)"] = ("Live", "shaking" if s.get("vib") else "still")
        out["DHT11"] = ("Fault", "read failed") if s.get("hum") is None else ("Live", f"{s.get('hum'):.0f}% humidity")
    cam = state.get("camera_mode", "off")
    out["USB camera"] = {"real": ("Live", f"{len(state.get('detections', []))} person(s) in view"),
                         "simulated": ("Simulated", "no camera or model, data is not stored"),
                         }.get(cam, ("Offline", "camera disabled"))
    return out


STATUS_COLOR = {"Live": "#50c99a", "Fault": "#ef6262", "Simulated": "#e7a747", "Offline": "#6f8392"}


def summary_text(state):
    """Short plain-text summary for the copilot prompt and local answers."""
    if not state:
        return "LIVE MONITORING: not running. No live sensor data is available."
    if not state.get("online"):
        return f"LIVE MONITORING: offline (last update {state['age']:.0f} s ago). Do not treat old readings as current."
    lines = ["LIVE MONITORING: online."]
    a, s = state.get("analysis"), state.get("sensors")
    if a and s:
        lines.append(f"Risk score {a['score']}/100, level {a['level']}.")
        lines.append("Hazards: " + (", ".join(a["hazards"]) if a["hazards"] else "none") + ".")
        lines += [f"- {e}" for e in a.get("evidence", [])]
        if a.get("calibrating"):
            lines.append("Gas baseline is still calibrating, so gas judgements are provisional.")
    else:
        lines.append("No sensor data is arriving from the ESP32.")
    dets = state.get("detections", [])
    mode = state.get("camera_mode", "off")
    if mode == "real":
        miss = [d for d in dets if d.get("helmet") is False or d.get("vest") is False]
        lines.append(f"Camera: {len(dets)} person(s) in view, {len(miss)} with missing PPE.")
    elif mode == "simulated":
        lines.append("Camera: SIMULATED data only (no real camera or model).")
    else:
        lines.append("Camera: off.")
    return "\n".join(lines)
