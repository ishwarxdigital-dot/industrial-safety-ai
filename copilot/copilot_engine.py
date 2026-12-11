import re

import live_state
from copilot.llm_interface import generate_response, is_error, llm_available
from copilot.prompts import LIVE_DATA_RULES, SYSTEM_PROMPT
from reports import build_incident_report

from database.db_manager import (
    get_incident,
    get_latest_incident,
    get_filtered_incidents,
    get_incident_statistics,
    get_severity_statistics,
    get_hazard_statistics,
    get_incident_trends,
    get_recurring_hazards
)


# ==========================================
# IDENTIFY FILTERS
# ==========================================

def identify_filters(question):

    question = question.lower()

    hazard_type = None
    severity = None
    status = None

    if "gas leakage" in question or "gas leak" in question:
        hazard_type = "Gas Leakage"
    elif "fire" in question:
        hazard_type = "Fire"
    elif "smoke" in question:
        hazard_type = "Smoke"
    elif "vibration" in question:
        hazard_type = "Abnormal Vibration"

    if "high" in question:
        severity = "HIGH"
    elif "medium" in question:
        severity = "MEDIUM"
    elif "low" in question:
        severity = "LOW"

    if "active" in question or "ongoing" in question:
        status = "ACTIVE"
    elif "resolved" in question or "closed" in question:
        status = "RESOLVED"

    return hazard_type, severity, status


# ==========================================
# LOCAL RESPONSE ENGINE
# ==========================================

def local_response(question):

    q = question.lower()

    # Incident report (built locally, works without Gemini)
    if "report" in q:
        match = re.search(r"#?\b(?:incident\s*)?(\d+)\b", q)
        incident = get_incident(int(match.group(1))) if match else get_latest_incident()
        if incident is None:
            return "There is no incident to report on yet."
        return build_incident_report(incident)

    # Questions about the situation right now (answered from the live state)
    if re.search(r"\b(now|right now|live|safe to enter|is it safe|risk score|camera|helmet|"
                 r"vest|ppe|sensor reading|what is happening)", q) and not re.search(
                 r"how many|recurring|distribution|breakdown|summary|summarize", q):
        return live_answer()

    overall = get_incident_statistics()

    total = overall[0] or 0
    active = overall[1] or 0
    resolved = overall[2] or 0

    severity_stats = get_severity_statistics()
    hazard_stats = get_hazard_statistics()
    recurring = get_recurring_hazards()

    # Total incidents
    if "how many" in q and "incident" in q:

        if "active" in q or "ongoing" in q:
            return f"There are {active} active incidents in the database."

        if "resolved" in q or "closed" in q:
            return f"There are {resolved} resolved incidents in the database."

        return f"There are {total} total incidents in the database."

    # Recurring hazards
    if "recurring" in q or "occurred more than once" in q:

        if not recurring:
            return "No recurring hazards were found in the database."

        result = "\n".join(
            f"- {hazard}: {count} incidents"
            for hazard, count in recurring
        )

        return "Recurring hazards:\n" + result

    # Severity statistics
    if "severity" in q and (
        "distribution" in q or "breakdown" in q or "count" in q
    ):

        if not severity_stats:
            return "No severity records are available."

        result = "\n".join(
            f"- {level}: {count}"
            for level, count in severity_stats
        )

        return "Incident severity distribution:\n" + result

    # Hazard statistics
    if "hazard" in q and (
        "distribution" in q or "breakdown" in q or "count" in q
    ):

        if not hazard_stats:
            return "No hazard records are available."

        result = "\n".join(
            f"- {hazard}: {count}"
            for hazard, count in hazard_stats
        )

        return "Hazard distribution:\n" + result

    return None


# ==========================================
# LIVE STATE ANSWER
# ==========================================

def live_answer():

    state = live_state.read_state()
    text = live_state.summary_text(state)

    if state and state.get("online") and state.get("analysis"):
        level = state["analysis"]["level"]
        if level in ("danger", "critical"):
            text += ("\nDo not enter the area. Evacuate, remove ignition sources and "
                     "call 112 (fire: 101). Confirm with a calibrated detector before returning.")
        elif level == "warning":
            text += "\nTreat this as a warning: find the source and keep people away until it clears."
        elif level == "safe" and not state["analysis"].get("calibrating"):
            text += "\nNo hazard is detected by the prototype sensors. Readings are uncalibrated."

    return text


def offline_summary():
    """Used when Gemini cannot answer: live state plus database counts."""

    overall = get_incident_statistics()

    return (
        live_state.summary_text(live_state.read_state())
        + f"\n\nDATABASE: {overall[0] or 0} incidents, {overall[1] or 0} active, "
          f"{overall[2] or 0} resolved."
    )


# ==========================================
# MAIN QUESTION PROCESSING
# ==========================================

def answer_question(question):

    # Try local response first
    quick_answer = local_response(question)

    if quick_answer:
        return quick_answer

    # Retrieve matching incidents
    hazard, severity, status = identify_filters(question)

    incidents = get_filtered_incidents(
        hazard_type=hazard,
        severity=severity,
        status=status
    )

    if incidents:
        incident_context = "\n".join(
            str(incident) for incident in incidents
        )
    else:
        incident_context = (
            "No matching incidents found in the database."
        )

    # Retrieve database statistics
    overall_stats = get_incident_statistics()
    severity_stats = get_severity_statistics()
    hazard_stats = get_hazard_statistics()
    trend_stats = get_incident_trends()
    recurring_hazards = get_recurring_hazards()

    statistics_context = f"""
    OVERALL INCIDENT STATISTICS:
    Total: {overall_stats[0] or 0}
    Active: {overall_stats[1] or 0}
    Resolved: {overall_stats[2] or 0}

    SEVERITY DISTRIBUTION:
    {severity_stats}

    HAZARD DISTRIBUTION:
    {hazard_stats}

    INCIDENT TRENDS:
    {trend_stats}

    RECURRING HAZARDS:
    {recurring_hazards}
    """

    if not llm_available():
        return (
            "Gemini is not configured (no GEMINI_API_KEY), so here is what the system "
            "knows:\n\n" + offline_summary()
        )

    prompt = f"""
    {SYSTEM_PROMPT}
    {LIVE_DATA_RULES}

    {live_state.summary_text(live_state.read_state())}

    DATABASE INCIDENT RECORDS:
    {incident_context}

    DATABASE STATISTICS:
    {statistics_context}

    USER QUESTION:
    {question}

    INSTRUCTIONS:
    - Use the supplied database records and statistics.
    - Never invent incidents or sensor readings.
    - Clearly distinguish test data from verified live data.
    - Do not claim that recommended actions were performed.
    - Provide practical and professional safety advice.
    """

    response = generate_response(prompt)

    if is_error(response):
        return response + "\n\nHere is what the system knows without Gemini:\n\n" + offline_summary()

    return response
