
import streamlit as st
import pandas as pd
import plotly.express as px

from factory_layout import create_factory_layout

import plotly.graph_objects as go

import live_state

from database.db_manager import (
    get_all_incidents,
    get_filtered_incidents,
    get_incident,
    resolve_incident,
)

from reports import build_incident_report, incidents_to_csv

from copilot.copilot_engine import answer_question


# =========================================================
# PAGE CONFIGURATION
# =========================================================

st.set_page_config(
    page_title="Industrial Safety Intelligence",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded"
)


# =========================================================
# THEME
# =========================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Rajdhani:wght@500;600;700&display=swap');

.stApp {
    background: #0b1118;
    color: #e5edf5;
    font-family: 'Inter', sans-serif;
}

[data-testid="stSidebar"] {
    background: #101923;
    border-right: 1px solid #263746;
}

[data-testid="stSidebar"] * {
    color: #dce6ed;
}

.main-title {
    font-family: 'Rajdhani', sans-serif;
    font-size: 34px;
    font-weight: 700;
    color: #eaf3f8;
    letter-spacing: 1px;
}

.sub-title {
    color: #8297a8;
    font-size: 12px;
    letter-spacing: 2px;
    text-transform: uppercase;
}

.section-title {
    font-family: 'Rajdhani', sans-serif;
    font-size: 23px;
    font-weight: 700;
    color: #dceaf2;
    border-bottom: 1px solid #263746;
    padding-bottom: 8px;
    margin-top: 15px;
}

.metric-card {
    background: linear-gradient(145deg, #172431, #111b25);
    border: 1px solid #2a3d4c;
    border-radius: 9px;
    padding: 17px;
    min-height: 105px;
}

.metric-label {
    font-size: 11px;
    color: #8da3b3;
    letter-spacing: 1.3px;
    text-transform: uppercase;
}

.metric-value {
    font-family: 'Rajdhani', sans-serif;
    font-size: 31px;
    font-weight: 700;
    color: #e9f2f7;
    margin-top: 5px;
}

.panel {
    background: #121e29;
    border: 1px solid #293d4c;
    border-radius: 9px;
    padding: 16px;
}

.status-line {
    color: #91a7b7;
    font-size: 12px;
}

div[data-testid="stMetric"] {
    background: #14212c;
    border: 1px solid #2b4050;
    padding: 15px;
    border-radius: 8px;
}

div[data-testid="stMetricLabel"] {
    color: #91a7b7;
}

div[data-testid="stMetricValue"] {
    color: #e9f2f7;
    font-family: 'Rajdhani', sans-serif;
}

.stButton button {
    background: #1b3444;
    color: #dff7fa;
    border: 1px solid #34596a;
    border-radius: 6px;
}

.stButton button:hover {
    background: #245064;
    border-color: #42c8d5;
    color: white;
}

[data-testid="stDataFrame"] {
    border: 1px solid #293d4c;
    border-radius: 8px;
}

hr {
    border-color: #293d4c;
}

[data-testid="stChatMessage"] {
    background: #121e29;
    border: 1px solid #293d4c;
    border-radius: 9px;
}

[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li,
[data-testid="stChatMessage"] div {
    color: #e5edf5;
}

</style>
""", unsafe_allow_html=True)


# =========================================================
# DATA HANDLING
# =========================================================

@st.cache_data(ttl=3, show_spinner=False)
def load_incidents():

    records = get_all_incidents()

    columns = [
        "ID",
        "Timestamp",
        "Hazard",
        "Source",
        "Severity",
        "Description",
        "Sensor Data",
        "Status"
    ]

    if not records:
        return pd.DataFrame(columns=columns)

    return pd.DataFrame(records, columns=columns)


def get_filtered_data(hazard, severity, status):

    records = get_filtered_incidents(
        hazard_type=None if hazard == "All" else hazard,
        severity=None if severity == "All" else severity,
        status=None if status == "All" else status
    )

    if not records:
        return pd.DataFrame(columns=[
            "ID", "Timestamp", "Hazard", "Source",
            "Severity", "Description", "Sensor Data", "Status"
        ])

    return pd.DataFrame(records, columns=[
        "ID", "Timestamp", "Hazard", "Source",
        "Severity", "Description", "Sensor Data", "Status"
    ])


def chat_text(text):
    """Keep single line breaks (reports, live answers) instead of letting Markdown merge them."""

    return str(text).replace("\n", "  \n")


def section_heading(title):
    st.markdown(
        f'<div class="section-title">{title}</div>',
        unsafe_allow_html=True
    )


def metric_card(label, value, color="#42c8d5"):

    st.markdown(f"""
    <div class="metric-card">
        <div class="metric-label">{label}</div>
        <div class="metric-value" style="color:{color}">
            {value}
        </div>
    </div>
    """, unsafe_allow_html=True)


def chart_theme(fig):

    fig.update_layout(
        paper_bgcolor="#121e29",
        plot_bgcolor="#121e29",
        font_color="#dce6ed",
        margin=dict(l=15, r=15, t=35, b=15),
        legend=dict(
            bgcolor="rgba(0,0,0,0)",
            font=dict(color="#b9cbd7")
        ),
        xaxis=dict(
            gridcolor="#263746",
            zerolinecolor="#263746",
            tickfont=dict(color="#b9cbd7"),
            title_font=dict(color="#b9cbd7")
        ),
        yaxis=dict(
            gridcolor="#263746",
            zerolinecolor="#263746",
            tickfont=dict(color="#b9cbd7"),
            title_font=dict(color="#b9cbd7")
        )
    )

    return fig


def show_incident_table(data):

    if data.empty:
        st.info("No incident records available.")
        return

    display_columns = [
        "ID", "Timestamp", "Hazard",
        "Source", "Severity", "Status"
    ]

    st.dataframe(
        data[display_columns],
        use_container_width=True,
        hide_index=True
    )


# =========================================================
# LIVE STATE HELPERS
# =========================================================

STATUS_COLORS = dict(live_state.STATUS_COLOR, **{"Not installed": "#4a5b68"})

LEVEL_COLORS = {
    "safe": "#50c99a", "watch": "#9ccf5a", "warning": "#e7a747",
    "danger": "#ef6262", "critical": "#ff3b3b",
}

ASSET_DEVICE = {
    "USB Camera": "USB camera",
    "MQ-2 Sensor": "MQ-2",
    "Flame Sensor": "Flame sensor",
    "SW-420 Sensor 01": "Vibration (SW-420)",
    "SW-420 Sensor 02": None,          # the prototype has one vibration sensor
    "Temperature / Humidity": "DHT11",
    "ESP32": "ESP32",
}

live = live_state.read_state()
devices = live_state.device_status(live)


def asset_status(name, fallback_color):
    """Return (status text, colour) for an asset from the live state."""

    if name in ASSET_DEVICE and ASSET_DEVICE[name] is None:
        return "Not installed on the prototype", STATUS_COLORS["Not installed"]

    key = ASSET_DEVICE.get(name, name)
    status, detail = devices.get(key, ("Offline", ""))

    return f"{status} · {detail}", STATUS_COLORS.get(status, fallback_color)


def _fragment(fn):
    """Re-run just this block every 2 seconds (needs Streamlit 1.37+)."""

    decorator = getattr(st, "fragment", None)

    return decorator(run_every=2)(fn) if decorator else fn


@_fragment
def render_live_monitor():

    state = live_state.read_state()
    dev = live_state.device_status(state)

    if state is None:
        st.info(
            "Live monitoring is not running. In a second terminal run:  "
            "`python run_live.py --port COM6`"
        )
        return

    if not state["online"]:
        st.warning(
            f"Live monitoring is offline. The last update was {state['age']:.0f} s ago. "
            "Check that run_live.py is still running."
        )

    analysis = state.get("analysis")
    sensors = state.get("sensors")

    top_left, top_mid, top_right = st.columns([1.1, 1.3, 1.3])

    with top_left:

        score = analysis["score"] if analysis else 0
        level = analysis["level"] if analysis else "safe"

        gauge = go.Figure(go.Indicator(
            mode="gauge+number",
            value=score,
            number={"font": {"size": 44, "color": "#e9f2f7"}},
            gauge={
                "axis": {"range": [0, 100], "tickcolor": "#8297a8"},
                "bar": {"color": LEVEL_COLORS.get(level, "#42c8d5")},
                "bgcolor": "#172431",
                "steps": [
                    {"range": [0, 25], "color": "#173026"},
                    {"range": [25, 50], "color": "#2a3320"},
                    {"range": [50, 75], "color": "#3a3020"},
                    {"range": [75, 100], "color": "#3d2121"},
                ],
            },
        ))
        gauge.update_layout(
            height=230, margin=dict(l=20, r=20, t=20, b=0),
            paper_bgcolor="#121e29", font_color="#dce6ed",
        )
        st.plotly_chart(gauge, use_container_width=True, config={"displayModeBar": False})

        st.markdown(
            f'<div style="text-align:center;font-family:Rajdhani;font-size:24px;'
            f'font-weight:700;color:{LEVEL_COLORS.get(level)}">{level.upper()}</div>',
            unsafe_allow_html=True,
        )

    with top_mid:

        st.markdown("**HAZARDS**")

        if analysis and analysis["hazards"]:
            for hazard in analysis["hazards"]:
                st.markdown(f"- {hazard}")
        elif analysis:
            st.markdown("No hazard detected.")
        else:
            st.markdown("Waiting for sensor data.")

        if analysis:
            st.markdown("**EVIDENCE**")
            for line in analysis["evidence"]:
                st.markdown(f"- {line}")
            if analysis.get("calibrating"):
                st.caption("Gas baseline is still calibrating. Keep the sensor in clean air.")
            else:
                st.caption(f"Gas baseline: {analysis['baseline']}")

    with top_right:

        st.markdown("**CAMERA**")

        frame_ok = (
            live_state.FRAME_PATH.exists()
            and state.get("camera_mode") == "real"
            and state["online"]
        )

        if frame_ok:
            st.image(str(live_state.FRAME_PATH), use_container_width=True)
        elif state.get("camera_mode") == "simulated":
            st.warning("Camera is simulated (no camera or YOLO model). Nothing is stored.")
        else:
            st.info("No camera image.")

    section_heading("SENSOR READINGS")

    if sensors:

        c1, c2, c3, c4, c5 = st.columns(5)

        with c1:
            metric_card("Gas (MQ-2)", round(sensors["gas"]), "#e7a747")
        with c2:
            metric_card("Flame", "FLAME" if sensors["flame"] else "None",
                        "#ef6262" if sensors["flame"] else "#50c99a")
        with c3:
            metric_card("Vibration", "Shaking" if sensors["vib"] else "Still",
                        "#e7a747" if sensors["vib"] else "#50c99a")
        with c4:
            temp = sensors.get("temp")
            metric_card("Temperature", "–" if temp is None else f"{temp:.1f} °C", "#a78bfa")
        with c5:
            hum = sensors.get("hum")
            metric_card("Humidity", "–" if hum is None else f"{hum:.0f} %", "#42c8d5")

    else:
        st.info("No sensor data is arriving from the ESP32. " + str(state.get("serial_error") or ""))

    history = state.get("history", [])

    if len(history) > 1:

        section_heading("RISK SCORE OVER TIME")

        hist_df = pd.DataFrame(history, columns=["time", "score"])
        hist_df["time"] = pd.to_datetime(hist_df["time"], unit="s")

        fig = px.area(hist_df, x="time", y="score", range_y=[0, 100])
        fig.update_traces(line_color="#42c8d5")

        st.plotly_chart(chart_theme(fig), use_container_width=True,
                        config={"displayModeBar": False})

    section_heading("PPE DETECTIONS")

    detections = state.get("detections", [])

    if detections and state.get("camera_mode") == "real":

        def ppe(value):
            return "Unknown" if value is None else ("Worn" if value else "MISSING")

        st.dataframe(
            pd.DataFrame([
                {"Person": d["person_id"], "Helmet": ppe(d["helmet"]),
                 "Vest": ppe(d["vest"]), "Confidence": d["confidence"]}
                for d in detections
            ]),
            use_container_width=True, hide_index=True,
        )

    else:
        st.caption("No people detected by the camera.")

    section_heading("DEVICE STATUS")

    st.dataframe(
        pd.DataFrame(
            [[name, status, detail] for name, (status, detail) in dev.items()],
            columns=["Device", "Status", "Detail"],
        ),
        use_container_width=True, hide_index=True,
    )


# =========================================================
# SIDEBAR
# =========================================================

with st.sidebar:

    st.markdown("""
    <div style="padding:10px 0 20px 0;">
        <div style="font-family:Rajdhani;font-size:25px;
                    font-weight:700;color:#42c8d5;">
            INDUSTRIAL AI
        </div>
        <div style="font-size:10px;letter-spacing:2px;
                    color:#8499a9;">
            SAFETY INTELLIGENCE SYSTEM
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.divider()

    page = st.radio(
        "NAVIGATION",
        [
            "Overview",
            "Live Monitor",
            "Facility Monitoring",
            "Incident Management",
            "AI Copilot"
        ],
        label_visibility="visible"
    )

    st.divider()

    st.markdown("### SYSTEM STATUS")

    st.markdown(
        '<p class="status-line">● Dashboard: Online</p>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<p class="status-line">● Database: Connected</p>',
        unsafe_allow_html=True
    )

    hardware_online = bool(live and live["online"] and live.get("sensors"))

    st.markdown(
        '<p class="status-line">● Hardware: '
        + ("Live (ESP32 connected)" if hardware_online
           else "Offline (start run_live.py)")
        + "</p>",
        unsafe_allow_html=True
    )

    camera_mode = (live or {}).get("camera_mode") if (live and live["online"]) else None

    st.markdown(
        '<p class="status-line">● Camera: '
        + {"real": "Live (YOLO)", "simulated": "Simulated"}.get(camera_mode, "Offline")
        + "</p>",
        unsafe_allow_html=True
    )

    st.divider()

    if st.button("↻ Refresh Dashboard", use_container_width=True):
        load_incidents.clear()
        st.rerun()


# =========================================================
# LOAD DATA
# =========================================================

data = load_incidents()

total_incidents = len(data)

active_count = (
    len(data[data["Status"].astype(str).str.upper() == "ACTIVE"])
    if not data.empty else 0
)

resolved_count = (
    len(data[data["Status"].astype(str).str.upper() == "RESOLVED"])
    if not data.empty else 0
)

high_count = (
    len(data[data["Severity"].astype(str).str.upper() == "HIGH"])
    if not data.empty else 0
)


# =========================================================
# HEADER
# =========================================================

st.markdown(
    '<div class="main-title">INDUSTRIAL SAFETY INTELLIGENCE</div>',
    unsafe_allow_html=True
)

st.markdown(
    '<div class="sub-title">MULTIMODAL SENSOR FUSION '
    '• MACHINE LEARNING • AI COPILOT</div>',
    unsafe_allow_html=True
)

st.divider()


# =========================================================
# OVERVIEW
# =========================================================

if page == "Overview":

    st.markdown("## SYSTEM OVERVIEW")

    if live and live["online"] and live.get("analysis"):

        analysis = live["analysis"]

        st.markdown(
            f"""<div class="panel" style="border-left:4px solid
            {LEVEL_COLORS.get(analysis['level'])};margin-bottom:14px;">
            <b>LIVE RISK: {analysis['level'].upper()} ({analysis['score']}/100)</b>
            &nbsp;·&nbsp; {', '.join(analysis['hazards']) or 'no hazard detected'}
            </div>""",
            unsafe_allow_html=True,
        )

    else:
        st.caption("Live monitoring is offline. Start run_live.py to see sensor data here.")

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        metric_card("Total Incidents", total_incidents)

    with c2:
        metric_card("Active Incidents", active_count, "#ef6262")

    with c3:
        metric_card("Resolved Incidents", resolved_count, "#50c99a")

    with c4:
        metric_card("High Severity", high_count, "#e7a747")

    st.markdown("")

    left, right = st.columns([1.8, 1])

    with left:

        section_heading("FACILITY OVERVIEW")

        st.plotly_chart(
            create_factory_layout(devices),
            use_container_width=True,
            config={"displayModeBar": False}
        )

    with right:

        section_heading("ASSET HEALTH REVIEW")

        assets = [
            ("USB Camera", "VISION SYSTEM", "Integration Pending", "#42c8d5"),
            ("MQ-2 Sensor", "GAS DETECTION", "Integration Pending", "#e7a747"),
            ("Flame Sensor", "FIRE DETECTION", "Integration Pending", "#ef6262"),
            ("SW-420 Sensor 01", "MACHINE VIBRATION", "Integration Pending", "#50c99a"),
            ("SW-420 Sensor 02", "MACHINE VIBRATION", "Integration Pending", "#50c99a"),
            ("Temperature / Humidity", "ENVIRONMENT", "Integration Pending", "#a78bfa"),
            ("ESP32", "CONTROL UNIT", "Integration Pending", "#42c8d5")
        ]

        for name, category, status, color in assets:

            status, color = asset_status(name, color)

            st.markdown(f"""
            <div style="
                background:#172431;
                border:1px solid #2b4050;
                border-left:3px solid {color};
                padding:10px;
                margin-bottom:9px;
                border-radius:5px;
            ">
                <div style="font-weight:600;color:#e5edf5;">
                    {name}
                </div>
                <div style="font-size:10px;color:#8297a8;">
                    {category}
                </div>
                <div style="font-size:11px;color:{color};margin-top:5px;">
                    ● {status}
                </div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("")

    left, right = st.columns(2)

    with left:

        section_heading("SEVERITY DISTRIBUTION")

        if not data.empty:

            severity_data = (
                data["Severity"]
                .value_counts()
                .reset_index()
            )

            severity_data.columns = ["Severity", "Count"]

            fig = px.pie(
                severity_data,
                names="Severity",
                values="Count",
                hole=0.65
            )

            st.plotly_chart(
                chart_theme(fig),
                use_container_width=True
            )

        else:
            st.info("No severity records available.")

    with right:

        section_heading("HAZARD DISTRIBUTION")

        if not data.empty:

            hazard_data = (
                data["Hazard"]
                .value_counts()
                .reset_index()
            )

            hazard_data.columns = ["Hazard", "Count"]

            fig = px.bar(
                hazard_data,
                x="Hazard",
                y="Count",
                text="Count"
            )

            st.plotly_chart(
                chart_theme(fig),
                use_container_width=True
            )

        else:
            st.info("No hazard records available.")

    section_heading("RECENT INCIDENT RECORDS")

    show_incident_table(data.tail(8).iloc[::-1])


# =========================================================
# LIVE MONITOR
# =========================================================

elif page == "Live Monitor":

    section_heading("LIVE MONITOR")

    render_live_monitor()


# =========================================================
# FACILITY MONITORING
# =========================================================

elif page == "Facility Monitoring":

    section_heading("FACILITY MONITORING")

    st.markdown(
        "### INDUSTRIAL FACILITY • SENSOR LOCATION MAP"
    )

    st.plotly_chart(
        create_factory_layout(devices),
        use_container_width=True,
        config={"displayModeBar": False}
    )

    section_heading("INSTALLED SENSOR INVENTORY")

    inventory = [
        ("USB Camera", "Vision", "Production Area"),
        ("MQ-2 Sensor", "Gas / Smoke", "Processing Unit"),
        ("Flame Sensor", "Fire Detection", "Processing Unit"),
        ("SW-420 Sensor 01", "Vibration", "Machine 01"),
        ("SW-420 Sensor 02", "Vibration", "Machine 02"),
        ("Temperature / Humidity", "Environment", "Utility Zone"),
        ("ESP32", "Controller", "Control Room"),
    ]

    sensor_data = pd.DataFrame(
        [[n, f, loc, asset_status(n, "")[0]] for n, f, loc in inventory],
        columns=["Device", "Function", "Location", "Connection Status"]
    )

    st.dataframe(
        sensor_data,
        use_container_width=True,
        hide_index=True
    )

    st.caption(
        "Sensor positions are represented in the facility model. "
        "Status comes from run_live.py; the prototype has one vibration sensor."
    )


# =========================================================
# INCIDENT MANAGEMENT
# =========================================================

elif page == "Incident Management":

    section_heading("INCIDENT MANAGEMENT")

    f1, f2, f3 = st.columns(3)

    hazards = ["All"] + sorted(data["Hazard"].dropna().unique().tolist()) if not data.empty else ["All"]

    with f1:
        hazard_filter = st.selectbox(
            "HAZARD TYPE",
            hazards
        )

    with f2:
        severity_filter = st.selectbox(
            "SEVERITY",
            ["All", "HIGH", "MEDIUM", "LOW"]
        )

    with f3:
        status_filter = st.selectbox(
            "STATUS",
            ["All", "ACTIVE", "RESOLVED"]
        )

    filtered_data = get_filtered_data(
        hazard_filter,
        severity_filter,
        status_filter
    )

    st.markdown("")

    a, b, c = st.columns(3)

    with a:
        metric_card("Filtered Records", len(filtered_data))

    with b:
        filtered_active = (
            len(filtered_data[
                filtered_data["Status"].astype(str).str.upper() == "ACTIVE"
            ])
            if not filtered_data.empty else 0
        )
        metric_card("Active", filtered_active, "#ef6262")

    with c:
        filtered_high = (
            len(filtered_data[
                filtered_data["Severity"].astype(str).str.upper() == "HIGH"
            ])
            if not filtered_data.empty else 0
        )
        metric_card("High Severity", filtered_high, "#e7a747")

    section_heading("INCIDENT RECORDS")

    show_incident_table(filtered_data.iloc[::-1])

    if not filtered_data.empty:

        section_heading("INCIDENT DETAILS")

        selected_id = st.selectbox(
            "Select Incident ID",
            filtered_data["ID"].tolist()
        )

        selected = filtered_data[
            filtered_data["ID"] == selected_id
        ].iloc[0]

        st.markdown('<div class="panel">', unsafe_allow_html=True)

        st.write("**Incident ID:**", selected["ID"])
        st.write("**Timestamp:**", selected["Timestamp"])
        st.write("**Hazard:**", selected["Hazard"])
        st.write("**Source:**", selected["Source"])
        st.write("**Severity:**", selected["Severity"])
        st.write("**Status:**", selected["Status"])
        st.write("**Description:**", selected["Description"])
        st.write("**Sensor Data:**", selected["Sensor Data"])

        st.markdown('</div>', unsafe_allow_html=True)

        st.markdown("")

        act1, act2, act3 = st.columns(3)

        with act1:

            if str(selected["Status"]).upper() == "ACTIVE":

                if st.button("✔ Mark as resolved", use_container_width=True):
                    resolve_incident(int(selected_id))
                    load_incidents.clear()
                    st.rerun()

            else:
                st.caption("This incident is already resolved.")

        with act2:

            st.download_button(
                "⬇ Incident report (.txt)",
                build_incident_report(get_incident(int(selected_id))),
                file_name=f"incident_{int(selected_id)}.txt",
                use_container_width=True,
            )

        with act3:

            st.download_button(
                "⬇ Filtered records (.csv)",
                incidents_to_csv(filtered_data.values.tolist()),
                file_name="incidents.csv",
                mime="text/csv",
                use_container_width=True,
            )


# =========================================================
# AI COPILOT
# =========================================================

elif page == "AI Copilot":

    section_heading("AI SAFETY COPILOT")

    st.markdown(
        "Ask about recorded incidents, hazard patterns and severity, "
        "or about what is happening right now (live sensors and camera)."
    )

    if "copilot_messages" not in st.session_state:
        st.session_state.copilot_messages = []

    st.markdown("### QUICK QUERIES")

    q1, q2, q3, q4, q5 = st.columns(5)

    quick_question = None

    with q1:
        if st.button("Incident Summary"):
            quick_question = "Give me a summary of all recorded incidents."

    with q2:
        if st.button("Recurring Hazards"):
            quick_question = "Which hazards are recurring?"

    with q3:
        if st.button("High Severity"):
            quick_question = "Summarize all high severity incidents."

    with q4:
        if st.button("Is it safe now?"):
            quick_question = "Is it safe right now?"

    with q5:
        if st.button("Incident Report"):
            quick_question = "Write an incident report for the latest incident."

    for message in st.session_state.copilot_messages:

        with st.chat_message(message["role"]):
            st.markdown(chat_text(message["content"]))

    user_question = st.chat_input(
        "Ask the Industrial Safety Copilot..."
    )

    if quick_question:
        user_question = quick_question

    if user_question:

        st.session_state.copilot_messages.append({
            "role": "user",
            "content": user_question
        })

        with st.chat_message("user"):
            st.markdown(user_question)

        with st.chat_message("assistant"):

            with st.spinner("Analysing incident records..."):

                response = answer_question(user_question)

            st.markdown(chat_text(response))

        st.session_state.copilot_messages.append({
            "role": "assistant",
            "content": response
        })

    if st.button("Clear Conversation"):

        st.session_state.copilot_messages = []
        st.rerun()
