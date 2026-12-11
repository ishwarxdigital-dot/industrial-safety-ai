"""SafetyAI Command Center: the live dashboard. Pure Python standard library, nothing extra to install.

    python live_dashboard.py            # then open http://localhost:8765  (opens by itself)
    python live_dashboard.py --port 9000 --no-browser

Run it next to run_live.py. run_live.py writes live_state.json (sensors, risk score, camera
detections) and live_frame.jpg about once a second and saves incidents to database/safety.db.
This server only READS those and shows them. The AI copilot box calls the same copilot the
old Streamlit dashboard used, so it needs GEMINI_API_KEY in .env for full answers and falls
back to a plain live summary without one.
"""
import argparse
import json
import re
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import live_state

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAX_BODY = 20_000


# ------------------------------------------------------------------ data helpers

def _rows(sql, args=()):
    """Run a read query on the incident database. Returns [] if the DB does not exist yet."""
    try:
        from database.db_manager import DB_PATH, get_connection
        if not Path(DB_PATH).exists():
            return []
        con = get_connection()
        try:
            con.row_factory = None
            return con.execute(sql, args).fetchall()
        finally:
            con.close()
    except Exception:
        return []


def incident_list(limit=60, status=None):
    sql = "SELECT id, timestamp, hazard_type, source, severity, description, status, sensor_data FROM incidents"
    args = []
    if status in ("ACTIVE", "RESOLVED"):
        sql += " WHERE status = ?"
        args.append(status)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(max(1, min(int(limit), 500)))
    keys = ("id", "timestamp", "hazard_type", "source", "severity", "description", "status", "sensor_data")
    out = []
    for r in _rows(sql, args):
        d = dict(zip(keys, r))
        d["timestamp"] = str(d["timestamp"]).replace(" ", "T") + "Z"     # stored in UTC; the browser converts
        out.append(d)
    return out


def incident_stats():
    total = _rows("SELECT COUNT(*), SUM(status='ACTIVE'), SUM(status='RESOLVED') FROM incidents")
    t = total[0] if total else (0, 0, 0)
    by_sev = {s: n for s, n in _rows("SELECT severity, COUNT(*) FROM incidents GROUP BY severity")}
    by_hazard = [[h, n] for h, n in _rows(
        "SELECT hazard_type, COUNT(*) FROM incidents GROUP BY hazard_type ORDER BY COUNT(*) DESC LIMIT 6")]
    return {"total": t[0] or 0, "active": t[1] or 0, "resolved": t[2] or 0,
            "by_severity": by_sev, "by_hazard": by_hazard}


def _person(d):
    """Trim one camera detection to what the page needs."""
    return {"id": d.get("person_id"), "bbox": d.get("bbox"), "conf": d.get("confidence"),
            "helmet": d.get("helmet"), "vest": d.get("vest"), "posture": d.get("posture"),
            "angle": d.get("bend_angle"), "simulated": bool(d.get("simulated"))}


def build_state():
    st = live_state.read_state()
    now = time.time()
    out = {"now": now, "online": False, "age": None, "sensors": None, "analysis": None,
           "history": [], "camera_mode": "off", "people": [], "vision": None,
           "devices": {}, "port": None, "serial_error": None, "frame": False}
    if st:
        out.update({"online": bool(st.get("online")), "age": st.get("age"), "sensors": st.get("sensors"),
                    "analysis": st.get("analysis"), "history": st.get("history", []),
                    "camera_mode": st.get("camera_mode", "off"), "vision": st.get("vision"),
                    "port": st.get("port"), "serial_error": st.get("serial_error"),
                    "people": [_person(d) for d in st.get("detections", [])]})
    out["devices"] = {k: {"status": v[0], "detail": v[1]} for k, v in live_state.device_status(st).items()}
    try:
        fa = now - live_state.FRAME_PATH.stat().st_mtime
        out["frame"] = fa < 15 and out["camera_mode"] == "real"
    except OSError:
        pass
    out["incidents"] = incident_stats()
    try:
        from copilot.llm_interface import llm_available
        out["gemini"] = bool(llm_available())
    except Exception:
        out["gemini"] = False
    return out


_ask_lock = threading.Lock()


def ask_copilot(question):
    question = (question or "").strip()[:600]
    if not question:
        return "Ask me something about the plant, the sensors or the incidents."
    try:
        from copilot.copilot_engine import answer_question
        with _ask_lock:                       # one Gemini call at a time is plenty for one screen
            return str(answer_question(question))
    except Exception as e:                    # never let the copilot take the page down
        fallback = live_state.summary_text(live_state.read_state())
        return f"The copilot could not answer ({type(e).__name__}). Here is the live summary instead:\n\n{fallback}"


# ------------------------------------------------------------------ http server

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".jpg": "image/jpeg", ".ico": "image/x-icon"}


class Handler(BaseHTTPRequestHandler):
    server_version = "SafetyAI"

    def log_message(self, *a):                # keep the terminal quiet
        pass

    def _send(self, code, body, ctype="application/json", cache="no-store", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, default=str).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path in ("/", "/index.html"):
            return self._file(WEB_DIR / "index.html")
        if path == "/api/state":
            return self._send(200, build_state())
        if path == "/api/incidents":
            q = parse_qs(url.query)
            status = (q.get("status") or [""])[0].upper() or None
            return self._send(200, incident_list(int((q.get("limit") or ["60"])[0]), status))
        if path == "/frame.jpg":
            try:
                return self._send(200, live_state.FRAME_PATH.read_bytes(), "image/jpeg")
            except OSError:
                return self._send(404, b"", "image/jpeg")
        m = re.fullmatch(r"/api/incidents/(\d+)/report", path)
        if m:
            try:
                from database.db_manager import get_incident
                from reports import build_incident_report
                row = get_incident(int(m.group(1)))
                text = build_incident_report(row) if row else "No incident found."
            except Exception as e:
                text = f"Could not build the report: {e}"
            return self._send(200, text, "text/plain; charset=utf-8",
                              headers={"Content-Disposition": f'attachment; filename="incident_{m.group(1)}.txt"'})
        if path == "/favicon.ico":
            icon = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#4cc9f0" '
                    'stroke-width="2"><path d="M12 2l8 3v6c0 5-3.4 9.3-8 11-4.6-1.7-8-6-8-11V5z"/></svg>')
            return self._send(200, icon, "image/svg+xml", "max-age=86400")
        if path == "/api/health":
            return self._send(200, {"ok": True})
        # other static files under web/ (no directory escapes)
        target = (WEB_DIR / path.lstrip("/")).resolve()
        if WEB_DIR.resolve() in target.parents and target.is_file():
            return self._file(target)
        return self._send(404, {"error": "not found"})

    def _file(self, p):
        try:
            data = p.read_bytes()
        except OSError:
            return self._send(404, {"error": "missing " + p.name})
        self._send(200, data, TYPES.get(p.suffix.lower(), "application/octet-stream"))

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, MAX_BODY)) or b"{}")
        except (ValueError, OSError):
            return self._send(400, {"error": "bad request"})
        if path == "/api/ask":
            return self._send(200, {"answer": ask_copilot(body.get("question"))})
        m = re.fullmatch(r"/api/incidents/(\d+)/(resolve|reopen)", path)
        if m:
            from database.db_manager import set_incident_status
            ok = set_incident_status(int(m.group(1)), "RESOLVED" if m.group(2) == "resolve" else "ACTIVE")
            return self._send(200, {"ok": ok})
        return self._send(404, {"error": "not found"})


def make_server(host="127.0.0.1", port=8765):
    return ThreadingHTTPServer((host, port), Handler)


def main():
    ap = argparse.ArgumentParser(description="SafetyAI live dashboard")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 to open it from a phone on the same Wi-Fi")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    try:
        from database.db_manager import initialize_database
        initialize_database()
    except Exception:
        pass
    try:
        srv = make_server(a.host, a.port)
    except OSError as e:
        sys.exit(f"Could not start on port {a.port}: {e}. Try --port {a.port + 1}")
    url = f"http://localhost:{a.port}"
    print(f"SafetyAI dashboard running at {url}   (Ctrl+C to stop)")
    print("Keep run_live.py running in the other window: it feeds this page.")
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
