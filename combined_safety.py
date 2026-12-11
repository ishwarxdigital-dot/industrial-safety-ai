
import cv2
import winsound
import math
import ctypes
import threading
import os
from ultralytics import YOLO

# ==========================================
# 1. LOAD MODELS
# ==========================================

PPE_MODEL_PATH = r"C:\Users\shrad\OneDrive\Documents\mini project\Industrial_Safety_AI\runs\detect\ppe_training-8\weights\best.pt"

# Look for the PPE model in a few places (this laptop may not have Shradha's folder).
# If none is found the script still runs, with the posture check only.
candidates = [
    os.getenv("PPE_MODEL", ""),
    PPE_MODEL_PATH,
    os.path.join("models", "ppe.pt"),
    os.path.join("runs", "detect", "ppe_training-8", "weights", "best.pt"),
]

print("Loading PPE model...")

ppe_model = None
for path in candidates:
    if path and os.path.exists(path):
        ppe_model = YOLO(path)
        print("PPE model loaded:", path)
        print("PPE classes:", ppe_model.names)
        break

if ppe_model is None:
    print("PPE model not found (copy best.pt to models/ppe.pt). Running with the posture check only.")

print("Loading YOLOv8 Pose model...")

pose_model = YOLO("yolov8n-pose.pt")

print("Pose model loaded!")

# ==========================================
# 2. CAMERA SETTINGS
# ==========================================

cap = cv2.VideoCapture(1, cv2.CAP_DSHOW)

if not cap.isOpened():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
    print("Camera not opening!")
    raise SystemExit

# Camera resolution
cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

print("Industrial Safety AI Started!")

# ==========================================
# 3. SAFETY SETTINGS
# ==========================================

BEND_THRESHOLD = 15

KEYPOINT_CONFIDENCE = 0.25

previous_unsafe = False

# ==========================================
# 4. BUZZER FUNCTION
# ==========================================

def play_buzzer():

    try:
        winsound.Beep(1000, 3000)

    except Exception as error:
        print("Buzzer error:", error)


# ==========================================
# 5. PPE CLASSIFICATION
# ==========================================

def classify_ppe(label):

    name = "".join(
        character.lower()
        for character in label
        if character.isalnum()
    )

    if ("helmet" in name or "hardhat" in name):

        if name.startswith("no"):
            return "NO HELMET"

        return "HELMET"

    if "vest" in name:

        if name.startswith("no"):
            return "NO VEST"

        return "SAFETY VEST"

    return label.upper()


# ==========================================
# 6. SCREEN SETTINGS
# ==========================================

screen_width = ctypes.windll.user32.GetSystemMetrics(0)
screen_height = ctypes.windll.user32.GetSystemMetrics(1)

window_name = "INDUSTRIAL SAFETY AI"

cv2.namedWindow(
    window_name,
    cv2.WINDOW_NORMAL
)

cv2.setWindowProperty(
    window_name,
    cv2.WND_PROP_FULLSCREEN,
    cv2.WINDOW_FULLSCREEN
)

# ==========================================
# 7. MAIN LOOP
# ==========================================

try:

    while True:

        ret, frame = cap.read()

        if not ret:
            print("Cannot read camera frame!")
            break

        output = frame.copy()

        # ==================================
        # PPE DETECTION
        # ==================================

        ppe_results = (
            ppe_model.predict(frame, conf=0.40, verbose=False)
            if ppe_model is not None else []
        )

        detected_ppe = set()

        for result in ppe_results:

            for box in result.boxes:

                class_id = int(box.cls[0])

                confidence = float(box.conf[0])

                label = ppe_model.names[class_id]

                ppe_status = classify_ppe(label)

                detected_ppe.add(ppe_status)

                x1, y1, x2, y2 = map(
                    int, box.xyxy[0]
                )

                if ppe_status in ["NO HELMET", "NO VEST"]:

                    color = (0, 0, 255)

                elif ppe_status in ["HELMET", "SAFETY VEST"]:

                    color = (0, 255, 0)

                else:

                    color = (255, 255, 0)

                cv2.rectangle(
                    output,
                    (x1, y1),
                    (x2, y2),
                    color,
                    2
                )

                cv2.putText(
                    output,
                    f"{ppe_status} {confidence:.2f}",
                    (x1, max(y1 - 8, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    2
                )

        # ==================================
        # POSE DETECTION
        # ==================================

        pose_results = pose_model.predict(
            frame,
            conf=0.35,
            verbose=False
        )

        person_count = 0

        unsafe_persons = []

        unclear_persons = []

        if pose_results:

            pose_result = pose_results[0]

            if pose_result.keypoints is not None:

                keypoints = (
                    pose_result.keypoints.xy.cpu().numpy()
                )

                if pose_result.keypoints.conf is not None:

                    keypoint_conf = (
                        pose_result.keypoints.conf.cpu().numpy()
                    )

                else:

                    keypoint_conf = None

                person_count = len(keypoints)

                # Draw skeletons
                output = pose_result.plot(img=output)

                # ==================================
                # PROCESS EACH PERSON
                # ==================================

                for index, points in enumerate(keypoints):

                    person_number = index + 1

                    y_position = 145 + index * 65

                    # COCO keypoint numbers
                    left_shoulder = 5
                    right_shoulder = 6
                    left_hip = 11
                    right_hip = 12

                    required = [
                        left_shoulder,
                        right_shoulder,
                        left_hip,
                        right_hip
                    ]

                    if len(points) < 13:
                        continue

                    # Check keypoint confidence
                    if keypoint_conf is not None:

                        if any(
                            keypoint_conf[index][k]
                            < KEYPOINT_CONFIDENCE
                            for k in required
                        ):

                            unclear_persons.append(person_number)

                            cv2.putText(
                                output,
                                f"PERSON {person_number}: KEYPOINTS NOT CLEAR",
                                (20, y_position),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.55,
                                (0, 255, 255),
                                2
                            )

                            continue

                    # ==================================
                    # SHOULDER COORDINATES
                    # ==================================

                    ls = points[left_shoulder]

                    rs = points[right_shoulder]

                    shoulder_x = (ls[0] + rs[0]) / 2

                    shoulder_y = (ls[1] + rs[1]) / 2

                    # ==================================
                    # HIP COORDINATES
                    # ==================================

                    lh = points[left_hip]

                    rh = points[right_hip]

                    hip_x = (lh[0] + rh[0]) / 2

                    hip_y = (lh[1] + rh[1]) / 2

                    # ==================================
                    # BENDING ANGLE
                    # ==================================

                    dx = abs(shoulder_x - hip_x)

                    dy = abs(shoulder_y - hip_y)

                    angle = math.degrees(
                        math.atan2(dx, dy + 0.0001)
                    )

                    print(
                        f"PERSON {person_number} | "
                        f"ANGLE: {angle:.1f} DEG | "
                        f"THRESHOLD: {BEND_THRESHOLD} DEG"
                    )

                    # ==================================
                    # SAFE / UNSAFE DETECTION
                    # ==================================

                    if angle >= BEND_THRESHOLD:

                        unsafe_persons.append(
                            person_number
                        )

                        status = "UNSAFE POSTURE"

                        color = (0, 0, 255)

                    else:

                        status = "SAFE POSTURE"

                        color = (0, 255, 0)

                    # ==================================
                    # DISPLAY PERSON STATUS
                    # ==================================

                    cv2.putText(
                        output,
                        f"PERSON {person_number}: {status}",
                        (20, y_position),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.65,
                        color,
                        2
                    )

                    cv2.putText(
                        output,
                        f"BENDING ANGLE: {angle:.1f} DEG",
                        (20, y_position + 27),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (255, 255, 0),
                        2
                    )

        # ==================================
        # PPE STATUS DISPLAY
        # ==================================

        ppe_y = screen_height  # Not used for drawing

        ppe_display = [
            ("HELMET", "HELMET"),
            ("NO HELMET", "NO HELMET"),
            ("SAFETY VEST", "VEST"),
            ("NO VEST", "NO VEST")
        ]

        for i, (status_name, display_name) in enumerate(ppe_display):

            if status_name in detected_ppe:

                status_text = "DETECTED"

                status_color = (0, 255, 0)

            else:

                status_text = "NOT DETECTED"

                status_color = (0, 165, 255)

            cv2.putText(
                output,
                f"{display_name}: {status_text}",
                (max(20, frame.shape[1] - 360), 35 + i * 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                status_color,
                2
            )

        # ==================================
        # UNSAFE WARNING AND BUZZER
        # ==================================

        current_unsafe = len(unsafe_persons) > 0

        if current_unsafe:

            unsafe_text = ", ".join(
                str(person)
                for person in unsafe_persons
            )

            # RED WARNING BANNER
            cv2.rectangle(
                output,
                (10, 10),
                (min(frame.shape[1] - 10, 900), 105),
                (0, 0, 255),
                -1
            )

            cv2.putText(
                output,
                "WARNING! UNSAFE POSTURE DETECTED",
                (25, 48),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.75,
                (255, 255, 255),
                2
            )

            cv2.putText(
                output,
                f"UNSAFE PERSON NUMBER: {unsafe_text}",
                (25, 85),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (255, 255, 255),
                2
            )

            cv2.putText(
                output,
                f"UNSAFE PERSON COUNT: {len(unsafe_persons)}",
                (20, 115),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 0, 255),
                2
            )

            # Buzzer only when unsafe condition starts
            if not previous_unsafe:

                threading.Thread(
                    target=play_buzzer,
                    daemon=True
                ).start()

        elif person_count > 0:

            cv2.putText(
                output,
                "SAFE - NORMAL POSTURE",
                (20, 45),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2
            )

        else:

            cv2.putText(
                output,
                "PERSON / POSTURE NOT DETECTED",
                (20, 45),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (255, 255, 255),
                2
            )

        # ==================================
        # UPDATE UNSAFE STATE
        # ==================================

        previous_unsafe = current_unsafe

        # ==================================
        # DISPLAY TOTAL PERSONS
        # ==================================

        cv2.putText(
            output,
            f"TOTAL PERSONS: {person_count}",
            (20, frame.shape[0] - 55),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 0),
            2
        )

        cv2.putText(
            output,
            f"BENDING LIMIT: {BEND_THRESHOLD} DEGREES",
            (20, frame.shape[0] - 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            2
        )

        # ==================================
        # FULL SCREEN DISPLAY
        # ==================================

        display_frame = cv2.resize(
            output,
            (screen_width, screen_height)
        )

        cv2.imshow(
            window_name,
            display_frame
        )

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

finally:

    # ==================================
    # RELEASE CAMERA
    # ==================================

    cap.release()

    cv2.destroyAllWindows()

    print("Industrial Safety AI Stopped!")
