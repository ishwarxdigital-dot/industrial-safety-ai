"""Incident report and CSV export. Plain text, no LLM needed, so it works offline."""
import csv
import io
from datetime import datetime

COLUMNS = ["ID", "Timestamp", "Hazard", "Source", "Severity", "Description", "Sensor Data", "Status"]

ACTIONS = {
    "gas": ["Remove ignition sources and keep people upwind.",
            "Ventilate the area and close the gas supply at a safe isolation valve.",
            "Confirm with a calibrated gas detector before anyone returns."],
    "fire": ["Raise the alarm and evacuate the area.",
             "Cut power or fuel to the equipment only if it is safe to do so.",
             "Call the fire service (101) or 112."],
    "vibration": ["Reduce the load or stop the machine and apply lockout-tagout.",
                  "Inspect mounts, bearings, belts and balance."],
    "overheat": ["Stop the heat source or process and let the equipment cool.",
                 "Check cooling, lubrication and airflow."],
    "helmet": ["Stop work for that person until a helmet is worn.",
               "Brief the team and check that helmets are available at the entrance."],
    "vest": ["Ask the person to put on a high-visibility vest before continuing.",
             "Check that vests are available at the entrance."],
}


def _actions_for(hazard):
    h = str(hazard).lower()
    for key, words in (("gas", ("gas", "smoke")), ("fire", ("fire", "explosion")),
                       ("vibration", ("vibration", "machine")), ("overheat", ("heat", "temperature")),
                       ("helmet", ("helmet",)), ("vest", ("vest",))):
        if any(w in h for w in words):
            return ACTIONS[key]
    return ["Investigate the cause and record what was done."]


def build_incident_report(incident):
    """incident: a row from the incidents table (id, timestamp, hazard, source, severity, description, sensor_data, status)."""
    if not incident:
        return "No incident found."
    i = dict(zip(["id", "timestamp", "hazard", "source", "severity", "description", "sensor_data", "status"], incident))
    live = "live" in str(i["source"]).lower() or "camera" in str(i["source"]).lower()
    lines = [
        "SAFETY INCIDENT REPORT",
        f"Generated: {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"Incident ID : {i['id']}",
        f"Time        : {i['timestamp']}",
        f"Hazard      : {i['hazard']}",
        f"Source      : {i['source']}",
        f"Severity    : {i['severity']}",
        f"Status      : {i['status']}",
        "",
        "Description",
        f"  {i['description']}",
        "",
        "Sensor data recorded",
        f"  {i['sensor_data'] or 'none recorded'}",
        "",
        "Recommended actions (suggestions, not actions already carried out)",
    ]
    lines += [f"  {n}. {a}" for n, a in enumerate(_actions_for(i["hazard"]), 1)]
    lines += ["", "Data quality",
              "  " + ("Recorded from prototype hardware. Sensors are uncalibrated; confirm with calibrated instruments."
                      if live else "Source is not live hardware (test or demo data). Treat as unverified.")]
    return "\n".join(lines)


def incidents_to_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    w.writerows(rows)
    return buf.getvalue()
