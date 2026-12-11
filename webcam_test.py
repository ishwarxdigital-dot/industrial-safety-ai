import cv2
from ultralytics import YOLO

model = YOLO("yolov8n.pt")

cap = cv2.VideoCapture(1, cv2.CAP_DSHOW)

if not cap.isOpened():
    print("Camera not opening!")
    exit()

print("YOLO Webcam Started!")

while True:
    ret, frame = cap.read()

    if not ret:
        print("Cannot read webcam")
        break

    results = model.predict(frame, verbose=False)

    output = results[0].plot()

    cv2.imshow("Industrial Safety AI - Webcam Detection", output)

    key = cv2.waitKey(1) & 0xFF

    if key == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()