"""The live dashboard server: state API, incidents, copilot fallback, safe static serving."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import live_dashboard
import live_state


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class DashboardServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls._old = (live_state.STATE_PATH, live_state.FRAME_PATH)
        live_state.STATE_PATH = cls.tmp / "live_state.json"
        live_state.FRAME_PATH = cls.tmp / "live_frame.jpg"
        import database.db_manager as dbm
        cls._old_db = dbm.DB_PATH
        dbm.DB_PATH = cls.tmp / "safety.db"
        dbm.initialize_database()
        dbm.insert_incident("Fire", "ESP32 sensors", "HIGH", "Fire test")
        cls.srv = live_dashboard.make_server("127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        live_state.STATE_PATH, live_state.FRAME_PATH = cls._old
        import database.db_manager as dbm
        dbm.DB_PATH = cls._old_db

    def write_state(self, **kw):
        st = {"sensors": {"gas": 1200, "flame": 0, "vib": 0, "hum": 40.0, "temp": 27.0},
              "analysis": {"score": 12, "level": "safe", "hazards": [], "evidence": [], "baseline": 1100,
                           "calibrating": False, "faults": []},
              "detections": [{"person_id": 1, "confidence": 0.9, "bbox": [1, 2, 3, 4], "helmet": False,
                              "vest": True, "posture": "unsafe", "bend_angle": 40.0}],
              "camera_mode": "real", "history": [[1, 5], [2, 12]], "port": "COM6", "updated": time.time()}
        st.update(kw)
        live_state.STATE_PATH.write_text(json.dumps(st))

    def test_page_and_health(self):
        code, body = get(self.base + "/")
        self.assertEqual(code, 200)
        self.assertIn(b"SafetyAI Command Center", body)
        self.assertEqual(get(self.base + "/api/health")[0], 200)

    def test_state_offline_when_no_file(self):
        if live_state.STATE_PATH.exists():
            live_state.STATE_PATH.unlink()
        s = json.loads(get(self.base + "/api/state")[1])
        self.assertFalse(s["online"])
        self.assertIsNone(s["sensors"])
        self.assertEqual(s["devices"]["ESP32"]["status"], "Offline")

    def test_state_live_with_people_and_stats(self):
        self.write_state()
        s = json.loads(get(self.base + "/api/state")[1])
        self.assertTrue(s["online"])
        self.assertEqual(s["analysis"]["score"], 12)
        self.assertEqual(s["people"][0]["posture"], "unsafe")
        self.assertIs(s["people"][0]["helmet"], False)
        self.assertEqual(s["port"], "COM6")
        self.assertEqual(s["incidents"]["total"], 1)

    def test_state_goes_stale(self):
        self.write_state(updated=time.time() - 60)
        s = json.loads(get(self.base + "/api/state")[1])
        self.assertFalse(s["online"])

    def test_incidents_and_resolve(self):
        rows = json.loads(get(self.base + "/api/incidents?status=ACTIVE")[1])
        self.assertEqual(rows[0]["hazard_type"], "Fire")
        self.assertTrue(rows[0]["timestamp"].endswith("Z"))
        code, body = get(self.base + f"/api/incidents/{rows[0]['id']}/resolve", b"{}")
        self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(json.loads(get(self.base + "/api/incidents?status=ACTIVE")[1]), [])

    def test_copilot_never_crashes(self):
        code, body = get(self.base + "/api/ask", json.dumps({"question": "what is the risk?"}).encode())
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["answer"])
        code, body = get(self.base + "/api/ask", b"not json")
        self.assertEqual(code, 400)

    def test_no_path_escape(self):
        self.assertEqual(get(self.base + "/../live_dashboard.py")[0], 404)
        self.assertEqual(get(self.base + "/%2e%2e/live_dashboard.py")[0], 404)
        self.assertEqual(get(self.base + "/nothing")[0], 404)

    def test_report_download(self):
        code, body = get(self.base + "/api/incidents/1/report")
        self.assertEqual(code, 200)
        self.assertIn(b"SAFETY INCIDENT REPORT", body)
        self.assertIn(b"No incident found", get(self.base + "/api/incidents/9999/report")[1])

    def test_state_reports_gemini_flag(self):
        self.write_state()
        s = json.loads(get(self.base + "/api/state")[1])
        self.assertIn("gemini", s)
        self.assertIsInstance(s["gemini"], bool)

    def test_frame(self):
        if live_state.FRAME_PATH.exists():
            live_state.FRAME_PATH.unlink()
        self.assertEqual(get(self.base + "/frame.jpg")[0], 404)
        live_state.FRAME_PATH.write_bytes(b"\xff\xd8\xff")
        self.assertEqual(get(self.base + "/frame.jpg")[0], 200)


if __name__ == "__main__":
    unittest.main()
