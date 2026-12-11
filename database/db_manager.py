import sqlite3
from pathlib import Path


# Find the main project directory
BASE_DIR = Path(__file__).resolve().parent.parent

# Database file location
DB_PATH = BASE_DIR / "database" / "safety.db"


# Connect to SQLite database
def get_connection():
    return sqlite3.connect(DB_PATH)


# Initialize database and create incidents table
def initialize_database():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            hazard_type TEXT NOT NULL,
            source TEXT,
            severity TEXT,
            description TEXT,
            sensor_data TEXT,
            status TEXT DEFAULT 'ACTIVE'
        )
    """)

    connection.commit()
    connection.close()

    print("Safety database initialized successfully!")


# Insert a new incident
def insert_incident(
    hazard_type,
    source,
    severity,
    description,
    sensor_data=None
):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        INSERT INTO incidents
        (hazard_type, source, severity, description, sensor_data)
        VALUES (?, ?, ?, ?, ?)
    """, (
        hazard_type,
        source,
        severity,
        description,
        str(sensor_data) if sensor_data is not None else None
    ))

    connection.commit()
    connection.close()

    print("Incident recorded successfully!")


# Retrieve all incidents
def get_all_incidents():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT * FROM incidents
        ORDER BY timestamp DESC
    """)

    incidents = cursor.fetchall()

    connection.close()

    return incidents


# Filter incidents based on hazard, severity or status
def get_filtered_incidents(
    hazard_type=None,
    severity=None,
    status=None
):

    connection = get_connection()
    cursor = connection.cursor()

    query = "SELECT * FROM incidents WHERE 1=1"
    parameters = []

    if hazard_type:
        query += " AND LOWER(hazard_type) = LOWER(?)"
        parameters.append(hazard_type)

    if severity:
        query += " AND LOWER(severity) = LOWER(?)"
        parameters.append(severity)

    if status:
        query += " AND LOWER(status) = LOWER(?)"
        parameters.append(status)

    query += " ORDER BY timestamp DESC"

    cursor.execute(query, parameters)

    incidents = cursor.fetchall()

    connection.close()

    return incidents


# Get overall incident statistics
def get_incident_statistics():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT
            COUNT(*) AS total_incidents,

            SUM(CASE
                WHEN LOWER(status) = 'active'
                THEN 1 ELSE 0
            END) AS active_incidents,

            SUM(CASE
                WHEN LOWER(status) = 'resolved'
                THEN 1 ELSE 0
            END) AS resolved_incidents

        FROM incidents
    """)

    statistics = cursor.fetchone()

    connection.close()

    return statistics


# Get incident counts based on severity
def get_severity_statistics():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT severity, COUNT(*)
        FROM incidents
        GROUP BY severity
        ORDER BY severity
    """)

    statistics = cursor.fetchall()

    connection.close()

    return statistics


# Get incident counts based on hazard type
def get_hazard_statistics():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT hazard_type, COUNT(*)
        FROM incidents
        GROUP BY hazard_type
        ORDER BY COUNT(*) DESC
    """)

    statistics = cursor.fetchall()

    connection.close()

    return statistics


# Get recurring hazards (hazards with more than one incident)
def get_recurring_hazards():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT hazard_type, COUNT(*) AS incident_count
        FROM incidents
        GROUP BY hazard_type
        HAVING COUNT(*) > 1
        ORDER BY incident_count DESC
    """)

    recurring_hazards = cursor.fetchall()

    connection.close()

    return recurring_hazards


# Get incident trends based on date
def get_incident_trends():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("""
        SELECT DATE(timestamp), COUNT(*)
        FROM incidents
        GROUP BY DATE(timestamp)
        ORDER BY DATE(timestamp) ASC
    """)

    trends = cursor.fetchall()

    connection.close()

    return trends


# Get one incident by its ID
def get_incident(incident_id):

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,))
    incident = cursor.fetchone()

    connection.close()

    return incident


# Change an incident's status (ACTIVE or RESOLVED). Returns True if a row changed.
def set_incident_status(incident_id, status):

    status = str(status).upper()

    if status not in ("ACTIVE", "RESOLVED"):
        raise ValueError("status must be ACTIVE or RESOLVED")

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute(
        "UPDATE incidents SET status = ? WHERE id = ?",
        (status, incident_id)
    )

    changed = cursor.rowcount > 0

    connection.commit()
    connection.close()

    return changed


def resolve_incident(incident_id):
    return set_incident_status(incident_id, "RESOLVED")


# Get the newest incident (or None)
def get_latest_incident():

    connection = get_connection()
    cursor = connection.cursor()

    cursor.execute("SELECT * FROM incidents ORDER BY id DESC LIMIT 1")
    incident = cursor.fetchone()

    connection.close()

    return incident


# Test database functionality
if __name__ == "__main__":

    initialize_database()

    print("\n--- OVERALL INCIDENT STATISTICS ---")
    print(get_incident_statistics())

    print("\n--- SEVERITY STATISTICS ---")

    for severity_name, count in get_severity_statistics():
        print(f"{severity_name}: {count}")

    print("\n--- HAZARD STATISTICS ---")

    for hazard, count in get_hazard_statistics():
        print(f"{hazard}: {count}")

    print("\n--- INCIDENT TRENDS ---")

    for date, count in get_incident_trends():
        print(f"{date}: {count} incidents")

    print("\n--- RECURRING HAZARDS ---")

    for hazard, count in get_recurring_hazards():
        print(f"{hazard}: {count} incidents")
