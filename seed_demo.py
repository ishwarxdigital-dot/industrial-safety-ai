"""Fill the database with clearly labelled DEMO incidents (for screenshots and rehearsals).

    python seed_demo.py           # add demo incidents
    python seed_demo.py --clear   # remove them again

Every row has the source "SIMULATED DEMO", so reports and the copilot treat it as unverified.
Real incidents from run_live.py are never touched.
"""
import sys
from datetime import datetime, timedelta

from database.db_manager import get_connection, initialize_database

SOURCE = "SIMULATED DEMO"

DEMO = [  # (days ago, hazard, severity, status, description)
    (6, "Gas Leakage", "HIGH", "RESOLVED", "Demo: gas level far above baseline near the processing unit."),
    (5, "Abnormal Vibration", "MEDIUM", "RESOLVED", "Demo: repeated vibration on Machine 01."),
    (4, "No Helmet", "HIGH", "RESOLVED", "Demo: person without a helmet in the production area."),
    (3, "Gas Leakage", "MEDIUM", "RESOLVED", "Demo: gas level high, ventilation increased."),
    (2, "No Vest", "MEDIUM", "RESOLVED", "Demo: person without a high-visibility vest."),
    (1, "Fire", "HIGH", "RESOLVED", "Demo: flame sensor triggered during a drill."),
    (0, "Abnormal Vibration", "LOW", "ACTIVE", "Demo: short vibration burst, being watched."),
]


def main():
    initialize_database()
    con = get_connection()
    if "--clear" in sys.argv:
        n = con.execute("DELETE FROM incidents WHERE source = ?", (SOURCE,)).rowcount
        print(f"Removed {n} demo incidents.")
    else:
        now = datetime.now()
        for days, hazard, sev, status, text in DEMO:
            ts = (now - timedelta(days=days, hours=days)).strftime("%Y-%m-%d %H:%M:%S")
            con.execute(
                "INSERT INTO incidents (timestamp, hazard_type, source, severity, description, sensor_data, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (ts, hazard, SOURCE, sev, text, "simulated", status))
        print(f"Added {len(DEMO)} demo incidents.")
    con.commit()
    con.close()


if __name__ == "__main__":
    main()
