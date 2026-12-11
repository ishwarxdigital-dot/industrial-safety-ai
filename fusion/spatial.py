"""Spatial analysis for the camera branch: PPE counts, hazard zone and proximity.

The hazard zone is a rectangle in camera-pixel coordinates [x1, y1, x2, y2] (for example the
area around the gas line). A person counts by the point where they stand (bottom centre of
their box). Set it with:  python run_live.py --zone 200,100,500,400
Use --show to see the camera window and read the pixel positions.
"""


def feet_point(bbox):
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, float(y2))


def zone_status(bbox, zone, margin=60):
    """'inside', 'near' (within `margin` pixels of the zone edge) or 'outside'."""
    if not zone:
        return "outside"
    zx1, zy1, zx2, zy2 = zone
    x, y = feet_point(bbox)
    if zx1 <= x <= zx2 and zy1 <= y <= zy2:
        return "inside"
    dx = max(zx1 - x, 0, x - zx2)
    dy = max(zy1 - y, 0, y - zy2)
    return "near" if (dx * dx + dy * dy) ** 0.5 <= margin else "outside"


def parse_zone(text):
    """'200,100,500,400' -> [200, 100, 500, 400] (or None)."""
    if not text:
        return None
    parts = [float(p) for p in text.split(",")]
    if len(parts) != 4 or parts[2] <= parts[0] or parts[3] <= parts[1]:
        raise ValueError("zone must be x1,y1,x2,y2 with x2 > x1 and y2 > y1")
    return parts


def summarize_vision(detections, zone=None, margin=60):
    """Reduce the detections to the numbers the fusion engine needs."""
    mode = "off"
    if detections is not None:
        mode = "simulated" if any(d.get("simulated") for d in detections) else "real"
    people = detections or []
    inside = near = 0
    for d in people:
        s = zone_status(d["bbox"], zone, margin)
        d["zone"] = s
        inside += s == "inside"
        near += s == "near"
    return {"mode": mode, "people": len(people),
            "missing_helmet": sum(d.get("helmet") is False for d in people),
            "missing_vest": sum(d.get("vest") is False for d in people),
            "unsafe_posture": sum(d.get("posture") == "unsafe" for d in people),
            "inside": inside, "near": near, "zone_set": bool(zone)}
