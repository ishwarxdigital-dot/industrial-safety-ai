"""One-shot vision check: YOLO detections -> safety events (-> database with --store).

    python main.py            # print what the camera sees and the events found
    python main.py --store    # also save real (non-simulated) events as incidents

For continuous monitoring with the ESP32 sensors use run_live.py instead.
"""
import argparse

from data.yolo_interface import get_yolo_detections
from database.db_manager import initialize_database, insert_incident
from events.event_detector import detect_safety_events

parser = argparse.ArgumentParser()
parser.add_argument("--store", action="store_true", help="save events to the incident database")
args = parser.parse_args()

detections = get_yolo_detections()

print("YOLO detections:")
for detection in detections:
    print(detection)

events = detect_safety_events(detections)

print("\nSafety events:")
for event in events:
    print(event)

if args.store:
    if any(d.get("simulated") for d in detections):
        print("\nDetections are simulated, so nothing was stored.")
    else:
        initialize_database()
        for event in events:
            label = event["event"].replace("NO_", "No ").title()
            insert_incident(label, "YOLO camera", event["severity"],
                            f"Camera sees a person without {label[3:].lower()} (person {event['person_id']}).",
                            sensor_data=event)
