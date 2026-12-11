
import cv2
import winsound
import math
import os
from ultralytics import YOLO

# ==========================================
# 1. LOAD PPE MODEL
# ==========================================

PPE_MODEL_PATH = r"C:\Users\shrad\OneDrive\Documents\mini project\Industrial_Safety_AI\runs\detect\ppe_training-8\weights\best.pt"

# Also check the current project folder
if not os.path.exists(PPE_MODEL_PATH):
    alternative_path = os.path.join(
        os.getcwd(),
        "runs", "detect", "ppe_training-8", "weights", "best.pt"
    )
    if os.path.exists(alternative_path):
        PPE_MODEL_PATH = alternative_path
    else:
        raise FileNotFoundError(
            "PPE best.pt model not found. Check the model path!"
        )

print("Loading PPE model...")
ppe_model = YOLO(PPE_MODEL_PATH)

print("Loading YOLO Pose model...")
pose_model = YOLO("yolov8n-pose.pt")

print("Both models loaded successfully!")

# ==========================================
# 2. OPEN WEBCAM
# ==========================================

# Try external USB camera first
cap = cv2.VideoCapture(1, cv2.CAP_DSHOW)

if not cap.isOpened():
    cap.release()
    print("USB camera not found. Trying camera 0...")
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
    print("ERROR: Camera not opening!")
    raise SystemExit

print("Industrial Safety AI Started!")
print("Press Q to exit.")

# ==========================================
# 3. POSTURE SETTINGS
# ==========================================

BEND_MIN = 80
BEND_MAX = 100

previous_unsafe = False

# ==========================================
# 4. MAIN LOOP
# ==========================================

while True:

    ret, frame = cap.read()

    if not ret:
        print("Cannot read webcam frame!")
        break

    output = frame.copy()

    # --------------------------------------
    # PPE DETECTION
    # --------------------------------------

    ppe_results = ppe_model.predict(
        frame,
        conf=0.40,
        verbose=False
    )

    for result in ppe_results:

        for box in result.boxes:

            class_id = int(box.cls[0])
            confidence = float(box.conf[0])
            label = ppe_model.names[class_id]

            x1, y1, x2, y2 = map(
                int, box.xyxy[0]
            )

            if label.lower().startswith("no_"):
                color = (0, 0, 255)
            else:
                color = (0, 255, 0)

            cv2.rectangle(
                output,
                (x1, y1),
                (x2, y2),
                color,
                2
            )

            cv2.putText(
                output,
                f"{label} {confidence:.2f}",
                (x1, max(y1 - 8, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                2
            )

    # --------------------------------------
    # YOLO POSE KEYPOINT DETECTION
    # --------------------------------------

    pose_results = pose_model.predict(
        frame,
        conf=0.50,
        verbose=False
    )

    if pose_results:
        output = pose_results[0].plot(img=output)

    unsafe_posture = False
    person_count = 0
    bending_angles = []

    for result in pose_results:

        if result.keypoints is None:
            continue

        keypoints = result.keypoints.xy.cpu().numpy()

        if result.keypoints.conf is not None:
            keypoint_conf = (
                result.keypoints.conf.cpu().numpy()
            )
        else:
            keypoint_conf = None

        person_count += len(keypoints)

        for index, points in enumerate(keypoints):

            if len(points) < 13:
                continue

            # COCO keypoint indexes:
            # 5 = Left shoulder
            # 6 = Right shoulder
            # 11 = Left hip
            # 12 = Right hip

            required = [5, 6, 11, 12]

            # Check keypoint confidence
            if keypoint_conf is not None:

                if any(
                    keypoint_conf[index][k] < 0.5
                    for k in required
                ):
                    continue

            left_shoulder = points[5]
            right_shoulder = points[6]

            left_hip = points[11]
            right_hip = points[12]

            # Calculate shoulder centre
            shoulder_x = (
                left_shoulder[0] +
                right_shoulder[0]
            ) / 2

            shoulder_y = (
                left_shoulder[1] +
                right_shoulder[1]
            ) / 2

            # Calculate hip centre
            hip_x = (
                left_hip[0] +
                right_hip[0]
            ) / 2

            hip_y = (
                left_hip[1] +
                right_hip[1]
            ) / 2

            # Torso inclination relative to vertical
            dx = abs(shoulder_x - hip_x)
            dy = abs(shoulder_y - hip_y)

            angle = math.degrees(
                math.atan2(dx, dy)
            )

            bending_angles.append(angle)

            # Detect approximately 90-degree bending
            if BEND_MIN <= angle <= BEND_MAX:
                unsafe_posture = True

            cv2.putText(
                output,
                f"Bend Angle: {angle:.1f}",
                (
                    int(shoulder_x),
                    max(int(shoulder_y) - 20, 20)
                ),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 0),
                2
            )

    # --------------------------------------
    # POSTURE STATUS AND BUZZER
    # --------------------------------------

    if bending_angles:

        if unsafe_posture:

            cv2.putText(
                output,
                "UNSAFE - 90 DEGREE BENDING!",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 255),
                3
            )

            # Buzzer only when unsafe posture starts
            if not previous_unsafe:
                winsound.Beep(1000, 700)

        else:

            cv2.putText(
                output,
                "SAFE - NORMAL POSTURE",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                3
            )

    else:

        cv2.putText(
            output,
            "POSTURE: NOT DETECTED",
            (20, 40),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2
        )

    previous_unsafe = unsafe_posture

    # --------------------------------------
    # PERSON COUNT
    # --------------------------------------

    cv2.putText(
        output,
        f"Persons: {person_count}",
        (20, 80),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (255, 255, 0),
        2
    )

    cv2.putText(
        output,
        "Press Q to quit",
        (20, 115),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (255, 255, 255),
        2
    )

    # --------------------------------------
    # DISPLAY CAMERA OUTPUT
    # --------------------------------------

    cv2.imshow(
        "Industrial Safety AI - PPE + Pose Keypoints",
        output
    )

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

# ==========================================
# 5. RELEASE RESOURCES
# ==========================================

cap.release()
cv2.destroyAllWindows()

print("Industrial Safety AI Stopped!")
