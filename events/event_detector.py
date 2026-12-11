def detect_safety_events(detections):

    events = []

    for detection in detections:

        person_id = detection["person_id"]

        if detection["helmet"] is False:
            events.append({
                "person_id": person_id,
                "event": "NO_HELMET",
                "severity": "HIGH"
            })

        if detection["vest"] is False:
            events.append({
                "person_id": person_id,
                "event": "NO_VEST",
                "severity": "MEDIUM"
            })

    for detection in detections:
        if detection.get("posture") == "unsafe":
            events.append({
                "person_id": detection["person_id"],
                "event": "UNSAFE_POSTURE",
                "severity": "MEDIUM"
            })

    return events