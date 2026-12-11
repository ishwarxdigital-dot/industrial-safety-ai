"""Real YOLOv8 PPE detection. Drop-in replacement for the old stub.

get_yolo_detections() still returns the same list of dicts the rest of the project uses:
    {"person_id", "object", "confidence", "bbox", "helmet", "vest"}
helmet / vest are True (worn), False (missing) or None (model cannot tell).
events/event_detector.py only raises an event when the value is False, so None never
causes a false alarm.

Pose verification: a second model (yolov8n-pose.pt, downloaded automatically) finds the head and
torso keypoints so a helmet or vest only counts if it is on the right body part. If it cannot load,
detection still works without it (the "pose" field then says "n/a").

Model: set PPE_MODEL to a YOLOv8 weights file trained on PPE classes (for example a Roboflow
"construction site safety" model with classes such as Hardhat, NO-Hardhat, Safety Vest,
NO-Safety Vest, Person). Without such weights the plain COCO model finds people only
(helmet = vest = None), so nothing is reported as missing.

If no camera or no model can be opened, it falls back to the old simulated list and marks
each item "simulated": True so that data is never presented as real.
"""
import os

# Camera: CAMERA_INDEX (or run_live.py --camera N) picks one camera. If not set, try the external USB
# camera (1) first and then the built-in one (0), the same order as Shradha's webcam scripts.
_CAM_ENV = os.getenv("CAMERA_INDEX")
CAMERA_ORDER = [int(_CAM_ENV)] if _CAM_ENV not in (None, "") else [1, 0]
PPE_MODEL = os.getenv("PPE_MODEL", "models/ppe.pt")
CONF = float(os.getenv("YOLO_CONF", "0.40"))              # PPE detection, same as combined_safety.py
POSE_CONF = float(os.getenv("POSE_CONF", "0.35"))         # person / pose detection, same as combined_safety.py

HELMET_YES = {"helmet", "hardhat", "hard hat", "hard-hat", "hard_hat"}
HELMET_NO = {"no-hardhat", "no hardhat", "no helmet", "no-helmet", "no_helmet", "nohelmet", "no-hard hat"}
VEST_YES = {"vest", "safety vest", "safety-vest", "safety_vest"}
VEST_NO = {"no-safety vest", "no safety vest", "no-vest", "no vest", "no_vest", "novest", "no-safety-vest"}
PERSON = {"person", "worker"}

_model = None
_cap = None
_model_names = {}


# ----- pose keypoint verification (pure logic, tested without a camera) -------
# COCO keypoint order: 0 nose, 1/2 eyes, 3/4 ears, 5/6 shoulders, 11/12 hips
HEAD_KP, TORSO_KP = (0, 1, 2, 3, 4), (5, 6, 11, 12)
KP_CONF = 0.3
POSTURE_KP_CONF = 0.25   # keypoint confidence for the bending angle, same as combined_safety.py
# Posture: torso lean from vertical, measured from the shoulder and hip keypoints (0 = upright,
# 90 = horizontal). A person counts as bending unsafely when the angle is inside BEND_MIN..BEND_MAX.
# Default 15 and above (Shradha's combined_safety.py). For only a deep bend use BEND_MIN=80.
BEND_MIN = float(os.getenv("BEND_MIN", "15"))
BEND_MAX = float(os.getenv("BEND_MAX", "180"))
POSTURE_KP = (5, 6, 11, 12)        # shoulders and hips


def torso_points(keypoints):
    """((shoulder_x, shoulder_y), (hip_x, hip_y)) or None if the shoulders and hips are not clearly visible."""
    if keypoints is None or len(keypoints) < 13:
        return None
    if any(keypoints[i][2] < POSTURE_KP_CONF for i in POSTURE_KP):
        return None
    return (((keypoints[5][0] + keypoints[6][0]) / 2, (keypoints[5][1] + keypoints[6][1]) / 2),
            ((keypoints[11][0] + keypoints[12][0]) / 2, (keypoints[11][1] + keypoints[12][1]) / 2))


def bend_angle(keypoints):
    """Torso lean from vertical in degrees, or None if the shoulders and hips are not clearly visible."""
    import math
    t = torso_points(keypoints)
    if t is None:
        return None
    (sx, sy), (hx, hy) = t
    return math.degrees(math.atan2(abs(sx - hx), abs(sy - hy) + 1e-4))


def posture_of(angle):
    """'unsafe' / 'safe' / None (cannot tell)."""
    if angle is None:
        return None
    return "unsafe" if BEND_MIN <= angle <= BEND_MAX else "safe"


def _share_inside(points, box, grow_x=0.2, grow_down=0.4, grow_up=0.1):
    """Share of (x, y) points inside the box, which is grown a little to allow for loose fits."""
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    x1, x2 = x1 - w * grow_x, x2 + w * grow_x
    y1, y2 = y1 - h * grow_up, y2 + h * grow_down
    return sum(x1 <= x <= x2 and y1 <= y <= y2 for x, y in points) / len(points)


def verify_with_pose(kind, item_box, keypoints):
    """Check that a detected helmet / vest is really ON the person.

    kind: "helmet" or "vest". keypoints: 17 (x, y, confidence) tuples for one person.
    Returns True (on the body), False (the box is elsewhere, e.g. a helmet in the hand or on a
    table) or None (not enough visible keypoints to tell)."""
    idx = HEAD_KP if kind == "helmet" else TORSO_KP
    pts = [(k[0], k[1]) for i, k in enumerate(keypoints) if i in idx and k[2] >= KP_CONF]
    if len(pts) < 2:
        return None
    if kind == "helmet":
        return _share_inside(pts, item_box) >= 0.5
    return _share_inside(pts, item_box, grow_x=0.15, grow_down=0.15, grow_up=0.15) >= 0.5


def _iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = w * h
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0


def match_pose(person_box, poses):
    """poses: list of {"bbox": [...], "kpts": [(x, y, c) * 17]}. Best overlapping pose or None."""
    best = max(poses or [], key=lambda p: _iou(person_box, p["bbox"]), default=None)
    return best if best and _iou(person_box, best["bbox"]) >= 0.3 else None


# ----- pure logic (tested without a camera) --------------------------------
def _norm(name):
    return str(name).strip().lower()


def _kind(name):
    """Map any PPE class name to helmet_yes / helmet_no / vest_yes / vest_no (or None).
    Ignores case and punctuation, so Hardhat, NO-Hardhat, no_helmet, Safety Vest, NO_VEST all work."""
    a = "".join(ch for ch in str(name).lower() if ch.isalnum())
    neg = a.startswith("no") or a.startswith("without") or a.startswith("missing")
    if "helmet" in a or "hardhat" in a:
        return "helmet_no" if neg else "helmet_yes"
    if "vest" in a:
        return "vest_no" if neg else "vest_yes"
    return None


def _overlap(person, item):
    """Share of the item box that lies inside the person box (0..1)."""
    px1, py1, px2, py2 = person
    ix1, iy1, ix2, iy2 = item
    w = max(0, min(px2, ix2) - max(px1, ix1))
    h = max(0, min(py2, iy2) - max(py1, iy1))
    area = max(1e-6, (ix2 - ix1) * (iy2 - iy1))
    return (w * h) / area


def assign_ppe(boxes, poses=None):
    """boxes: list of (class_name, confidence, [x1,y1,x2,y2]). poses: optional pose results used to
    confirm that a detected helmet / vest is really worn. Returns detection dicts."""
    people = [b for b in boxes if _norm(b[0]) in PERSON]
    for ps in poses or []:      # a person the pose model sees but the PPE model does not (its classes may have no person)
        if all(_iou(ps["bbox"], b[2]) < 0.3 for b in people):
            people.append(("person", ps.get("conf", 0.5), ps["bbox"]))
    items = [(_kind(n), c, bb) for n, c, bb in boxes if _norm(n) not in PERSON and _kind(n)]
    out = []
    for i, (_, conf, pb) in enumerate(sorted(people, key=lambda b: b[2][0]), start=1):
        h = v = None
        px1, py1, px2, py2 = pb
        head_zone = [px1, py1, px2, py1 + (py2 - py1) * 0.4]   # upper 40 % of the person
        body_zone = [px1, py1 + (py2 - py1) * 0.2, px2, py1 + (py2 - py1) * 0.8]
        best = {"h": (0, None), "v": (0, None)}
        boxes_of = {"h": None, "v": None}
        for name, c, bb in items:
            key = "h" if name.startswith("helmet") else "v"
            if _overlap(pb, bb) < 0.5:
                continue
            if c > best[key][0]:
                best[key] = (c, name.endswith("_yes"))
                boxes_of[key] = bb
        h, v = best["h"][1], best["v"][1]
        pose_check = "n/a"
        pose = match_pose(pb, poses)
        if pose is not None:                       # pose keypoint verification
            pose_check = "unclear"
            for kind, val, key in (("helmet", h, "h"), ("vest", v, "v")):
                if val is True and boxes_of[key] is not None:
                    ok = verify_with_pose(kind, boxes_of[key], pose["kpts"])
                    if ok is False:                # a helmet / vest was detected but is not on the body
                        if kind == "helmet":
                            h = False
                        else:
                            v = False
                        pose_check = "failed"
                    elif ok and pose_check != "failed":
                        pose_check = "verified"
        angle = bend_angle(pose["kpts"]) if pose is not None else None
        tp = torso_points(pose["kpts"]) if pose is not None else None
        out.append({"person_id": i, "object": "person", "confidence": round(float(conf), 2),
                    "bbox": [int(x) for x in pb], "helmet": h, "vest": v, "pose": pose_check,
                    "bend_angle": None if angle is None else round(angle, 1), "posture": posture_of(angle),
                    "torso": None if tp is None else [[int(tp[0][0]), int(tp[0][1])], [int(tp[1][0]), int(tp[1][1])]]})
    return out


# ----- camera + model --------------------------------------------------------
def _load():
    global _model, _model_names
    if _model is not None:
        return _model
    from ultralytics import YOLO  # pip install ultralytics
    path = PPE_MODEL if os.path.exists(PPE_MODEL) else "yolov8n.pt"
    _model = YOLO(path)
    _model_names = _model.names
    print(f"[yolo] model: {path}  classes: {list(_model_names.values())[:12]}")
    return _model


_last_try = 0.0
_cam_hint = False


def _grab():
    global _cap, _last_try, _cam_hint
    import sys
    import time
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")   # hide OpenCV's "can't be used to capture by index" spam
    import cv2
    if _cap is None:
        if time.time() - _last_try < 4.0:                # do not hammer the camera; retry every 4 s
            return None
        _last_try = time.time()
        backends = ([cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY])
        for index in CAMERA_ORDER:
            for backend in backends:
                cap = cv2.VideoCapture(index, backend)
                ok, _f = cap.read() if cap.isOpened() else (False, None)
                if ok:
                    _cap = cap
                    print(f"[yolo] camera {index} opened")
                    return _f
                cap.release()
        if not _cam_hint:
            _cam_hint = True
            print("[yolo] CAMERA NOT AVAILABLE. Close every other app that uses the camera (Chrome, Teams, Zoom, "
                  "Windows Camera, an old run_live.py window) and check Settings > Privacy > Camera. Retrying every 4 s.")
        return None
    ok, frame = _cap.read()
    if not ok:                                           # camera went away: reopen next time
        _cap.release()
        _cap = None
        return None
    return frame


_pose_model = None
_pose_failed = False


def _poses(frame):
    """Run the YOLOv8-pose model (set USE_POSE=0 to switch it off). Returns a list or None."""
    global _pose_model, _pose_failed
    if _pose_failed or os.getenv("USE_POSE", "1") == "0":
        return None
    try:
        if _pose_model is None:
            from ultralytics import YOLO
            _pose_model = YOLO(os.getenv("POSE_MODEL", "yolov8n-pose.pt"))
        r = _pose_model.predict(frame, conf=POSE_CONF, verbose=False)[0]
        if r.keypoints is None:
            return []
        return [{"bbox": b.xyxy[0].tolist(), "conf": float(b.conf), "kpts": [tuple(map(float, k)) for k in kp.tolist()]}
                for b, kp in zip(r.boxes, r.keypoints.data)]
    except Exception as e:
        _pose_failed = True
        print(f"[yolo] pose verification off ({type(e).__name__}: {e})")
        return None


def detect_frame(frame):
    """Run YOLO on one BGR image and return detection dicts."""
    model = _load()
    res = model.predict(frame, conf=CONF, verbose=False)[0]
    boxes = [(_model_names[int(b.cls)], float(b.conf), b.xyxy[0].tolist()) for b in res.boxes]
    return assign_ppe(boxes, _poses(frame))


_warned = False


def get_yolo_detections(frame=None):
    global _warned
    try:
        if frame is None:
            frame = _grab()
        if frame is None:
            raise RuntimeError("no camera frame")
        return detect_frame(frame)
    except Exception as e:
        if not _warned:
            print(f"[yolo] using SIMULATED detections ({type(e).__name__}: {e}). Nothing is stored in the database.")
            _warned = True
        return [
            {"person_id": 1, "object": "person", "confidence": 0.94, "bbox": [120, 80, 240, 350],
             "helmet": False, "vest": True, "simulated": True},
            {"person_id": 2, "object": "person", "confidence": 0.91, "bbox": [400, 100, 520, 370],
             "helmet": True, "vest": True, "simulated": True},
        ]
