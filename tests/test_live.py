import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fusion.risk_engine import RiskEngine
from sensors.esp32_reader import parse_line
from data.yolo_interface import assign_ppe


def run(engine, n, **kw):
    a = None
    for _ in range(n):
        a = engine.update({"gas": 1950, "flame": 0, "vib": 0, "hum": 58.0, "temp": 25.0, **kw})
    return a


class Fusion(unittest.TestCase):
    def test_calm_is_safe(self):
        self.assertEqual(run(RiskEngine(), 30).level, "safe")

    def test_gas_leak_reaches_danger(self):
        e = RiskEngine(); run(e, 20)
        for i in range(30):
            a = e.update({"gas": 1950 + i * 50, "flame": 0, "vib": 0, "hum": 58, "temp": 25})
        self.assertIn(a.level, ("danger", "critical"))
        self.assertIn("gasleak", [h["id"] for h in a.hazards])

    def test_flame_is_critical_and_flame_plus_gas_is_explosion(self):
        e = RiskEngine(); run(e, 20)
        self.assertEqual(run(e, 1, flame=1).level, "critical")
        a = run(e, 1, flame=1, gas=3000)
        self.assertEqual(a.hazards[0]["id"], "explosion")

    def test_single_tap_is_ignored_repeated_vibration_is_not(self):
        e = RiskEngine(); run(e, 20)
        self.assertEqual(run(e, 1, vib=1).level, "safe")
        for _ in range(5):
            a = e.update({"gas": 1950, "flame": 0, "vib": 1, "hum": 58, "temp": 25})
        self.assertIn(a.level, ("warning", "danger"))


class Reader(unittest.TestCase):
    def test_json_with_pending_temp(self):
        _, t = parse_line("Gas:1915 Flame:0 Vib:1 Hum:58.20% Temp:25.00C | HAZARD:YES")
        r, t = parse_line('{"flame":0,"gas":1919,"vibration":1,"humidity":58.40}', t)
        self.assertEqual((r["gas"], r["flame"], r["vib"], r["hum"], r["temp"]), (1919, 0, 1, 58.4, 25.0))
        self.assertIsNone(t)

    def test_active_low_flame_and_garbage(self):
        r, _ = parse_line('{"flame":0,"gas":1900,"vibration":0,"humidity":50}', None, True)
        self.assertEqual(r["flame"], 1)
        self.assertEqual(parse_line("\x00\x7fgarbage", None), (None, None))
        self.assertEqual(parse_line("{broken", 3.0), (None, 3.0))


class Ppe(unittest.TestCase):
    def test_missing_helmet_and_unknown_vest(self):
        boxes = [("Person", .9, [100, 50, 200, 350]), ("NO-Hardhat", .8, [120, 50, 180, 100]),
                 ("Person", .9, [400, 50, 500, 350]), ("Hardhat", .8, [420, 50, 480, 100]),
                 ("Safety Vest", .8, [410, 120, 490, 250])]
        d = assign_ppe(boxes)
        self.assertEqual((d[0]["helmet"], d[0]["vest"]), (False, None))
        self.assertEqual((d[1]["helmet"], d[1]["vest"]), (True, True))
        self.assertEqual([x["person_id"] for x in d], [1, 2])

    def test_items_outside_person_are_ignored(self):
        d = assign_ppe([("person", .9, [0, 0, 100, 300]), ("NO-Hardhat", .9, [500, 0, 560, 50])])
        self.assertIsNone(d[0]["helmet"])


class Database(unittest.TestCase):
    def test_incident_lifecycle(self):
        import database.db_manager as db
        from pathlib import Path
        tmp = tempfile.mkdtemp()
        db.DB_PATH = Path(tmp) / "t.db"
        db.initialize_database()
        import run_live
        w = run_live.IncidentWriter()
        e = RiskEngine(); run(e, 20)
        for i in range(30):
            r = {"gas": 1950 + i * 50, "flame": 0, "vib": 0, "hum": 58, "temp": 25}
            w.sensors(e.update(r), r)
        rows = db.get_all_incidents()
        self.assertEqual(len([x for x in rows if x[2] == "Gas Leakage"]), 1)   # one row, not one per second
        self.assertEqual(rows[0][3], "ESP32 (live)")
        self.assertIn(rows[0][4], ("HIGH", "MEDIUM"))
        for _ in range(run_live.CALM_NEEDED + 40):
            r = {"gas": 1950, "flame": 0, "vib": 0, "hum": 58, "temp": 25}
            w.sensors(e.update(r), r)
        self.assertEqual(db.get_all_incidents()[0][7], "RESOLVED")
        # camera: simulated detections are never stored, real ones are
        before = len(db.get_all_incidents())
        w.camera([{"person_id": 1, "helmet": False, "vest": True, "simulated": True}], 1000)
        self.assertEqual(len(db.get_all_incidents()), before)
        w.camera([{"person_id": 1, "helmet": False, "vest": True}], 1000)
        w.camera([{"person_id": 1, "helmet": False, "vest": True}], 1001)
        rows = [x for x in db.get_all_incidents() if x[3] == "YOLO camera"]
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()



class AlarmPatterns(unittest.TestCase):
    def test_patterns(self):
        from alarm import Alarm, pattern_for
        self.assertEqual(pattern_for(10), [])
        self.assertEqual(len(pattern_for(55)), 1)
        self.assertEqual(pattern_for(80)[0][0], 300)
        self.assertEqual(len(pattern_for(95)), 3)
        self.assertFalse(Alarm().sound(5))
