"""Tests for the live state, copilot, reports, database actions and the Streamlit dashboard."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import database.db_manager as db
import live_state
import reports


def fresh_env():
    tmp = Path(tempfile.mkdtemp())
    db.DB_PATH = tmp / "t.db"
    live_state.STATE_PATH = tmp / "live_state.json"
    live_state.FRAME_PATH = tmp / "live_frame.jpg"
    db.initialize_database()
    return tmp


def write_state(**over):
    st = {"updated": time.time(), "sensors": {"gas": 3300, "flame": 0, "vib": 0, "hum": 58.0, "temp": 25.0},
          "analysis": {"score": 78, "level": "danger", "hazards": ["Gas leak"],
                       "evidence": ["Gas 3300 (+1350 vs baseline 1950)"], "baseline": 1950,
                       "calibrating": False, "faults": []},
          "detections": [], "camera_mode": "off", "serial_error": None, "history": [[time.time() - 5, 10], [time.time(), 78]]}
    st.update(over)
    live_state.STATE_PATH.write_text(json.dumps(st))


class LiveState(unittest.TestCase):
    def setUp(self):
        fresh_env()

    def test_no_file_means_everything_offline(self):
        self.assertIsNone(live_state.read_state())
        self.assertTrue(all(v[0] == "Offline" for v in live_state.device_status(None).values()))

    def test_fresh_state_is_live_and_old_state_is_offline(self):
        write_state()
        s = live_state.read_state()
        self.assertTrue(s["online"])
        self.assertEqual(live_state.device_status(s)["MQ-2"][0], "Live")
        write_state(updated=time.time() - 60)
        s = live_state.read_state()
        self.assertFalse(s["online"])
        self.assertEqual(live_state.device_status(s)["ESP32"][0], "Offline")
        self.assertIn("offline", live_state.summary_text(s))

    def test_dht_and_camera_status(self):
        write_state(sensors={"gas": 1900, "flame": 0, "vib": 0, "hum": None, "temp": None}, camera_mode="simulated")
        d = live_state.device_status(live_state.read_state())
        self.assertEqual(d["DHT11"][0], "Fault")
        self.assertEqual(d["USB camera"][0], "Simulated")

    def test_corrupt_file_is_ignored(self):
        live_state.STATE_PATH.write_text("{half")
        self.assertIsNone(live_state.read_state())


class Copilot(unittest.TestCase):
    def setUp(self):
        fresh_env()
        os.environ.pop("GEMINI_API_KEY", None)
        from copilot import copilot_engine
        self.ask = copilot_engine.answer_question

    def test_safe_now_uses_live_state(self):
        write_state()
        a = self.ask("Is it safe to enter right now?")
        self.assertIn("Risk score 78", a)
        self.assertIn("Do not enter", a)

    def test_old_state_is_not_presented_as_current(self):
        write_state(updated=time.time() - 120)
        self.assertIn("offline", self.ask("what is happening now?").lower())

    def test_report_without_gemini(self):
        db.insert_incident("Gas Leakage", "ESP32 (live)", "HIGH", "Gas leak", {"gas": 3300})
        r = self.ask("write an incident report")
        self.assertIn("SAFETY INCIDENT REPORT", r)
        self.assertIn("Gas Leakage", r)
        self.assertIn("Recommended actions", r)
        self.assertIn("Incident ID : 1", self.ask("report for incident 1"))

    def test_database_questions_still_work(self):
        db.insert_incident("Fire", "x", "HIGH", "d")
        db.insert_incident("Fire", "x", "LOW", "d")
        self.assertIn("2 total", self.ask("how many incidents are there?"))
        self.assertIn("Fire: 2", self.ask("Which hazards are recurring?"))

    def test_no_key_gives_offline_summary_not_a_crash(self):
        self.assertIn("Gemini is not configured", self.ask("explain the pattern in the incidents"))


class DatabaseActions(unittest.TestCase):
    def test_resolve_and_lookup(self):
        fresh_env()
        db.insert_incident("Fire", "x", "HIGH", "d")
        self.assertEqual(db.get_incident(1)[7], "ACTIVE")
        self.assertTrue(db.resolve_incident(1))
        self.assertEqual(db.get_incident(1)[7], "RESOLVED")
        self.assertFalse(db.resolve_incident(99))
        self.assertEqual(db.get_latest_incident()[0], 1)
        with self.assertRaises(ValueError):
            db.set_incident_status(1, "BANANA")

    def test_csv_and_demo_seed(self):
        fresh_env()
        import seed_demo
        sys.argv = ["seed_demo.py"]
        seed_demo.main()
        rows = db.get_all_incidents()
        self.assertEqual(len(rows), 7)
        csv_text = reports.incidents_to_csv(rows)
        self.assertEqual(len(csv_text.strip().splitlines()), 8)
        self.assertIn("not live hardware", reports.build_incident_report(rows[0]))
        sys.argv = ["seed_demo.py", "--clear"]
        seed_demo.main()
        self.assertEqual(db.get_all_incidents(), [])


class DashboardSmoke(unittest.TestCase):
    """Runs the real dashboard.py headlessly through every page."""

    def run_pages(self, with_live):
        from streamlit.testing.v1 import AppTest
        fresh_env()
        os.environ.pop("GEMINI_API_KEY", None)
        db.insert_incident("Gas Leakage", "ESP32 (live)", "HIGH", "Gas leak", {"gas": 3300})
        db.insert_incident("No Helmet", "YOLO camera", "HIGH", "d")
        if with_live:
            write_state(camera_mode="real", detections=[
                {"person_id": 1, "object": "person", "confidence": .9, "bbox": [1, 2, 3, 4], "helmet": False, "vest": None}])
        at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60).run()
        self.assertFalse(at.exception, at.exception)
        for page in ["Overview", "Live Monitor", "Facility Monitoring", "Incident Management", "AI Copilot"]:
            at.sidebar.radio[0].set_value(page).run()
            self.assertFalse(at.exception, f"{page}: {at.exception}")
        return at

    def test_pages_with_live_data(self):
        at = self.run_pages(True)
        at.sidebar.radio[0].set_value("Incident Management").run()
        self.assertTrue(any("resolved" in b.label for b in at.button))
        [b for b in at.button if "resolved" in b.label][0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(sorted(r[7] for r in db.get_all_incidents()), ["ACTIVE", "RESOLVED"])

    def test_report_keeps_its_line_breaks_in_the_chat(self):
        at = self.run_pages(True)
        at.sidebar.radio[0].set_value("AI Copilot").run()
        [b for b in at.button if b.label == "Incident Report"][0].click().run()
        shown = [m.value for m in at.markdown if "SAFETY INCIDENT REPORT" in m.value][0]
        self.assertIn("  \nHazard      :", shown)

    def test_pages_with_nothing_running(self):
        self.run_pages(False)


if __name__ == "__main__":
    unittest.main()
