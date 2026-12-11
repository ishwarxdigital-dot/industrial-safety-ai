import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.yolo_interface import _kind, assign_ppe, bend_angle, posture_of
from events.event_detector import detect_safety_events
from fusion.risk_engine import RiskEngine
from fusion.spatial import summarize_vision


def kpts(shoulder, hip, conf=0.9):
    """17 keypoints; only shoulders (5, 6) and hips (11, 12) matter."""
    k = [(0.0, 0.0, 0.0)] * 17
    k[5], k[6] = (shoulder[0] - 20, shoulder[1], conf), (shoulder[0] + 20, shoulder[1], conf)
    k[11], k[12] = (hip[0] - 15, hip[1], conf), (hip[0] + 15, hip[1], conf)
    return k


class ClassNames(unittest.TestCase):
    def test_common_ppe_class_names(self):
        want = {"Hardhat": "helmet_yes", "NO-Hardhat": "helmet_no", "helmet": "helmet_yes", "no_helmet": "helmet_no",
                "No Helmet": "helmet_no", "Safety Vest": "vest_yes", "NO-Safety Vest": "vest_no", "vest": "vest_yes",
                "no_vest": "vest_no", "Person": None, "mask": None}
        for name, kind in want.items():
            self.assertEqual(_kind(name), kind, name)

    def test_helmet_and_vest_from_her_style_names(self):
        boxes = [("Person", 0.9, [100, 100, 300, 500]), ("no_helmet", 0.8, [150, 100, 250, 180]),
                 ("vest", 0.8, [120, 220, 280, 380])]
        d = assign_ppe(boxes)[0]
        self.assertIs(d["helmet"], False)
        self.assertIs(d["vest"], True)


class Posture(unittest.TestCase):
    def test_upright_is_safe_and_bent_is_unsafe(self):
        upright = kpts((200, 200), (200, 350))            # shoulders directly above hips
        bent = kpts((350, 300), (200, 300))               # shoulders level with hips: torso horizontal
        self.assertLess(bend_angle(upright), 5)
        self.assertGreater(bend_angle(bent), 80)
        self.assertEqual(posture_of(bend_angle(upright)), "safe")
        self.assertEqual(posture_of(bend_angle(bent)), "unsafe")

    def test_default_limit_is_15_degrees(self):
        self.assertEqual(posture_of(10), "safe")
        self.assertEqual(posture_of(16), "unsafe")
        self.assertEqual(posture_of(90), "unsafe")

    def test_unclear_keypoints_give_no_verdict(self):
        self.assertIsNone(bend_angle(kpts((200, 200), (200, 350), conf=0.1)))
        self.assertIsNone(posture_of(None))

    def test_posture_flows_into_detection_and_event(self):
        person = ("Person", 0.9, [100, 100, 400, 500])
        pose = {"bbox": [100, 100, 400, 500], "kpts": kpts((350, 300), (200, 300))}
        d = assign_ppe([person], [pose])[0]
        self.assertEqual(d["posture"], "unsafe")
        self.assertEqual([e["event"] for e in detect_safety_events([d])], ["UNSAFE_POSTURE"])
        pose_ok = {"bbox": [100, 100, 400, 500], "kpts": kpts((200, 200), (200, 350))}
        self.assertEqual(assign_ppe([person], [pose_ok])[0]["posture"], "safe")

    def test_no_pose_means_no_posture_claim(self):
        d = assign_ppe([("Person", 0.9, [100, 100, 400, 500])])[0]
        self.assertIsNone(d["posture"])
        self.assertEqual(detect_safety_events([d]), [])


class Fusion(unittest.TestCase):
    def reading(self):
        return {"gas": 1950, "flame": 0, "vib": 0, "hum": 58.0, "temp": 25.0}

    def test_unsafe_posture_raises_a_warning_but_simulated_data_is_ignored(self):
        det = [{"person_id": 1, "bbox": [0, 0, 10, 10], "helmet": True, "vest": True, "posture": "unsafe"}]
        e = RiskEngine()
        for _ in range(20):
            e.update(self.reading())
        a = e.update(self.reading(), summarize_vision(det))
        self.assertIn("posture", [h["id"] for h in a.hazards])
        self.assertGreaterEqual(a.score, 50)
        sim = [dict(det[0], simulated=True)]
        e2 = RiskEngine()
        for _ in range(20):
            e2.update(self.reading())
        a2 = e2.update(self.reading(), summarize_vision(sim))
        self.assertNotIn("posture", [h["id"] for h in a2.hazards])

    def test_upright_person_does_not_alarm(self):
        det = [{"person_id": 1, "bbox": [0, 0, 10, 10], "helmet": True, "vest": True, "posture": "safe"}]
        e = RiskEngine()
        for _ in range(20):
            e.update(self.reading())
        self.assertEqual(e.update(self.reading(), summarize_vision(det)).level, "safe")


if __name__ == "__main__":
    unittest.main()


class PoseOnlyPeople(unittest.TestCase):
    def test_person_seen_only_by_pose_model_still_gets_posture(self):
        """Her PPE model may have no 'person' class: the pose model must still create the person."""
        pose = {"bbox": [100, 100, 400, 500], "conf": 0.8, "kpts": kpts((350, 300), (200, 300))}
        out = assign_ppe([("Hardhat", 0.9, [150, 100, 250, 160])], [pose])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["posture"], "unsafe")
        self.assertTrue(out[0]["torso"])
        self.assertIs(out[0]["helmet"], True)

    def test_pose_and_ppe_person_are_not_counted_twice(self):
        pose = {"bbox": [100, 100, 400, 500], "conf": 0.8, "kpts": kpts((200, 200), (200, 350))}
        out = assign_ppe([("Person", 0.9, [105, 95, 395, 505])], [pose])
        self.assertEqual(len(out), 1)
