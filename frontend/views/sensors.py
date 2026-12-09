import pandas as pd
import requests
import streamlit as st
from charts import time_series_chart
from sensor_api import (
    activate_sensor,
    get_latest_sensor_data,
    get_sensor_data,
    get_sensor_health,
    get_sensors,
    get_zones,
    readings_to_frame,
    remove_sensor,
    replace_sensor_hardware,
    restore_sensor,
)
from theme import CREAM, DARK_GREEN, LIGHT_GREEN, PAGE, TEXT, page_header
from units import temperature_unit, to_display, to_local
from user_api import is_admin

st.set_page_config(
    page_title="Sensors | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

page_header("Sensors", "Monitor your greenhouse sensors.")

st.markdown(f"""
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] {{
    background: {PAGE} !important;
}}
.st-key-temperature_chart,
.st-key-humidity_chart,
.st-key-battery_chart {{
    background: #fff;
    border: 1px solid {LIGHT_GREEN};
    border-radius: 18px;
    padding: 20px;
}}
.st-key-all_sensors_section,
.st-key-sensor_health_section,
.st-key-sensor_details_section {{
    background: {CREAM};
    border: 1px solid {DARK_GREEN};
    border-radius: 12px;
    padding: 1rem;
    margin-bottom: 0.5rem;
}}
[data-testid="stMain"] hr {{
    margin: 0.5rem 0 !important;
}}
.st-key-sensor_health_section {{
    background: {CREAM};
}}
.st-key-all_sensors_section [data-testid="stHeading"],
.st-key-sensor_health_section [data-testid="stHeading"],
.st-key-sensor_details_section [data-testid="stHeading"] {{
    letter-spacing: 2px;
}}
.st-key-all_sensors_section [data-testid="stHeading"] h3,
.st-key-sensor_health_section [data-testid="stHeading"] h3,
.st-key-sensor_details_section [data-testid="stHeading"] h3 {{
    text-decoration: underline;
    text-decoration-color: {TEXT};
    text-underline-offset: 4px;
}}
.st-key-all_sensors_section [data-testid="stHeading"] *,
.st-key-sensor_health_section [data-testid="stHeading"] *,
.st-key-sensor_details_section [data-testid="stHeading"] * {{
    color: {TEXT} !important;
    -webkit-text-fill-color: {TEXT} !important;
}}
.st-key-sensor_health_section * {{
    color: {TEXT} !important;
}}
.st-key-sensor_page_sensor_selector [data-baseweb="select"] > div {{
    background: {DARK_GREEN} !important;
    border-color: {DARK_GREEN} !important;
}}
.st-key-sensor_page_sensor_selector [data-baseweb="select"] *,
[role="listbox"] [role="option"],
[role="listbox"] [role="option"] * {{
    color: #fff !important;
    -webkit-text-fill-color: #fff !important;
}}
[role="listbox"] [role="option"] {{
    background: {DARK_GREEN} !important;
}}
.st-key-sensor_page_date_range [data-baseweb="input"] > div {{
    background: {DARK_GREEN} !important;
    border-color: {DARK_GREEN} !important;
}}
.st-key-sensor_page_date_range input {{
    color: #fff !important;
    -webkit-text-fill-color: #fff !important;
}}
.sensor-status {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 8px;
    font-size: 0.875rem;
    background: #d9f4df;
    color: #284a30 !important;
}}
.sensor-status--pending {{
    background: #fff3cd;
    color: #664d03 !important;
}}
.sensor-status--removed {{
    background: #e9ecef;
    color: #495057 !important;
}}
</style>
""", unsafe_allow_html=True)

unit = temperature_unit()


def show(value, unit):
    return "—" if value is None or pd.isna(value) else f"{value:g}{unit}"


def show_limit(celsius):
    return "—" if celsius is None else f"{to_display(celsius, unit):g}"


HEALTH_STATUS_LABELS = {"warning": "⚠ Warning", "unknown": "? Unknown"}


def health_problems(sensor):
    problems = []
    if sensor.get("stale"):
        problems.append("Stale")
    if sensor.get("low_battery"):
        problems.append("Low battery")
    if not problems:
        if sensor.get("last_seen") is None:
            problems.append("No readings yet")
        elif sensor.get("battery") is None:
            problems.append("No battery data")
    return problems


def show_sensor_health(sensors):
    st.subheader("Sensor Health")
    try:
        health = get_sensor_health()
    except requests.RequestException:
        st.error("Could not load sensor health.")
        return
    hidden_ids = {s["id"] for s in sensors if s.get("status") in ("pending", "removed")}
    health = [h for h in health if h["id"] not in hidden_ids]

    col1, col2, col3 = st.columns(3)
    col1.metric("Healthy", sum(h["status"] == "healthy" for h in health))
    col2.metric("Warning", sum(h["status"] == "warning" for h in health))
    col3.metric("Unknown", sum(h["status"] == "unknown" for h in health))

    affected = sorted((h for h in health if h["status"] != "healthy"),
                      key=lambda h: h["status"] != "warning")
    if not health:
        st.caption("No active sensors.")
    elif not affected:
        st.caption("All sensors are reporting with a healthy battery.")
    else:
        st.dataframe(
            pd.DataFrame([{
                "Sensor": h["name"],
                "Status": HEALTH_STATUS_LABELS[h["status"]],
                "Problem": ", ".join(health_problems(h)),
                "Battery": f"{h['battery']:g}%" if h["battery"] is not None else "—",
                "Last reading": (
                    f"{to_local(pd.to_datetime(h['last_seen'], utc=True)):%Y-%m-%d %H:%M %Z}"
                    if h["last_seen"] is not None else "—"
                ),
            } for h in affected]),
            hide_index=True, use_container_width=True,
        )


def show_activation_form(sensor_id, sensors):
    if st.button("← Back to sensors"):
        st.session_state.pop("activating_sensor_id", None)
        st.rerun()

    sensor = next((s for s in sensors if s["id"] == sensor_id), None)
    if sensor is None or sensor.get("status") != "pending":
        st.info("This sensor is no longer pending activation.")
        return

    st.write(f"**Hardware ID:** {sensor['hardware_id']}")
    discovered = pd.to_datetime(sensor.get("created_at"), utc=True, errors="coerce")
    st.write(f"**Discovered:** {to_local(discovered):%Y-%m-%d %H:%M %Z}" if pd.notna(discovered) else "**Discovered:** unknown")

    try:
        latest = get_latest_sensor_data(sensor_id)
    except requests.RequestException:
        latest = None
        st.warning("Could not load this sensor's latest reading.")

    if latest:
        values = {v["type"]: v["value"] for v in latest.get("values", [])}
        col1, col2, col3 = st.columns(3)
        col1.metric("Temperature", show(to_display(values.get("temperature"), unit), f" {unit}"))
        col2.metric("Humidity", f"{values['humidity']:g} %" if "humidity" in values else "—")
        col3.metric("Battery", f"{values['battery']:g} %" if "battery" in values else "—")
        reading_time = pd.to_datetime(latest.get("timestamp"), utc=True, errors="coerce")
        if pd.notna(reading_time):
            st.caption(f"Reading from {to_local(reading_time):%Y-%m-%d %H:%M %Z}")
    else:
        st.caption("No readings from this sensor yet.")

    st.divider()

    try:
        zones = get_zones()
    except requests.RequestException:
        st.error("Could not load zones. Try again in a moment.")
        return

    if not zones:
        st.warning("No zones available. Create a zone before activating this sensor.")
        return

    name = st.text_input("Sensor name")

    zone_names = {zone["id"]: zone["name"] for zone in zones}
    zone_id = st.selectbox(
        "Zone", options=list(zone_names), index=None, placeholder="Select a zone",
        format_func=lambda zid: zone_names[zid],
    )
    if zone_id is None:
        return
    zone = next(z for z in zones if z["id"] == zone_id)

    areas = zone.get("areas", [])
    if not areas:
        st.warning("This zone has no areas. Choose a different zone.")
        return

    area_names = {area["id"]: area["name"] for area in areas}
    area_id = st.selectbox(
        "Area", options=list(area_names), index=None, placeholder="Select an area",
        format_func=lambda aid: area_names[aid],
    )
    if area_id is None:
        return
    area = next(a for a in areas if a["id"] == area_id)

    conditions = area.get("target_conditions", {})
    temp = conditions.get("temperature", {})
    humidity = conditions.get("humidity", {})
    st.caption(
        f"Target · Temperature: {show_limit(temp.get('min'))}–{show_limit(temp.get('max'))} {unit} · "
        f"Humidity: {humidity.get('min', '—')}–{humidity.get('max', '—')} %"
    )

    if st.button("Activate sensor", type="primary", disabled=not name.strip()):
        try:
            activate_sensor(sensor_id, name.strip(), area_id)
        except requests.RequestException:
            st.error("Could not activate this sensor. Try again.")
        else:
            st.session_state.pop("activating_sensor_id", None)
            st.rerun()


def show_replace_form(sensor_id, sensors):
    if st.button("← Back to sensors", key="replace_back"):
        st.session_state.pop("replacing_sensor_id", None)
        st.rerun()

    sensor = next((s for s in sensors if s["id"] == sensor_id), None)
    if sensor is None or sensor.get("status") == "pending":
        st.info("This sensor can no longer get new hardware.")
        return

    st.write(f"**Sensor:** {sensor.get('name') or sensor['hardware_id']}")
    st.write(f"**Current hardware ID:** {sensor['hardware_id']}")
    st.caption(
        "Pick the new device. It keeps this sensor's name, zone, area and history, "
        "and any readings the new device already sent move to this sensor."
    )

    pending = [s for s in sensors if s.get("status") == "pending"]
    if not pending:
        st.warning("No new device is waiting. Power on the new sensor so it sends a reading, then try again.")
        return

    pending_names = {s["id"]: s["hardware_id"] for s in pending}
    pending_id = st.selectbox(
        "New device", options=list(pending_names), index=None, placeholder="Select a device",
        format_func=lambda pid: pending_names[pid],
    )

    if st.button("Replace hardware", type="primary", disabled=pending_id is None):
        try:
            replace_sensor_hardware(sensor_id, pending_id)
        except requests.RequestException:
            st.error("Could not replace this sensor's hardware. Try again.")
        else:
            st.session_state.pop("replacing_sensor_id", None)
            st.rerun()


def run_action(action, sensor_id, error):
    try:
        action(sensor_id)
    except requests.RequestException:
        st.error(error)
    else:
        st.session_state.pop("removing_sensor_id", None)
        st.rerun()


try:
    sensors = get_sensors(include_removed=is_admin())
except requests.RequestException:
    st.error("Could not reach the backend. Try again in a moment.")
    st.stop()

if not is_admin():
    for key in ("activating_sensor_id", "replacing_sensor_id", "removing_sensor_id"):
        st.session_state.pop(key, None)

activating_sensor_id = st.session_state.get("activating_sensor_id")
if activating_sensor_id:
    st.subheader("Activate sensor")
    show_activation_form(activating_sensor_id, sensors)
    st.stop()

replacing_sensor_id = st.session_state.get("replacing_sensor_id")
if replacing_sensor_id:
    st.subheader("Replace hardware")
    show_replace_form(replacing_sensor_id, sensors)
    st.stop()

try:
    zone_names = {zone["id"]: zone["name"] for zone in get_zones()}
except requests.RequestException:
    st.error("Could not reach the backend. Try again in a moment.")
    st.stop()

if not sensors:
    st.info("No sensors available yet.")
    st.stop()

# -------------------- Sensors list --------------------

with st.container(key="all_sensors_section"):
    st.subheader("All Sensors")
    for s in sensors:
        row = st.columns([3, 2, 2, 2])
        row[0].write(s.get("name") or s["hardware_id"])
        if s.get("status") == "pending":
            row[1].markdown("<span class='sensor-status sensor-status--pending'>Pending</span>", unsafe_allow_html=True)
            if is_admin() and row[2].button("Activate", key=f"activate-{s['id']}"):
                st.session_state["activating_sensor_id"] = s["id"]
                st.rerun()
        elif s.get("status") == "removed":
            row[1].markdown("<span class='sensor-status sensor-status--removed'>Removed</span>", unsafe_allow_html=True)
            if is_admin() and row[2].button("Restore", key=f"restore-{s['id']}"):
                run_action(restore_sensor, s["id"], "Could not restore this sensor. Try again.")
        else:
            row[1].markdown("<span class='sensor-status'>Active</span>", unsafe_allow_html=True)
            if is_admin() and row[2].button("Replace hardware", key=f"replace-{s['id']}"):
                st.session_state["replacing_sensor_id"] = s["id"]
                st.rerun()
            if is_admin():
                row[3].button("Remove", key=f"remove-{s['id']}", on_click=st.session_state.update,
                              kwargs={"removing_sensor_id": s["id"]})
        if st.session_state.get("removing_sensor_id") == s["id"]:
            st.warning(
                f"Remove {s.get('name') or s['hardware_id']}? Its history stays, "
                "but readings from this device are ignored until you restore it."
            )
            confirm, cancel = st.columns([1, 1])
            if confirm.button("Confirm remove", key=f"confirm-remove-{s['id']}", type="primary"):
                run_action(remove_sensor, s["id"], "Could not remove this sensor. Try again.")
            cancel.button("Cancel", key=f"cancel-remove-{s['id']}", on_click=st.session_state.pop,
                          args=("removing_sensor_id", None))

st.divider()

with st.container(key="sensor_health_section"):
    show_sensor_health(sensors)

st.divider()

sensor_names = {s["id"]: s.get("name") or s["hardware_id"] for s in sensors}
sensor_id = st.selectbox(
    "Sensor",
    options=list(sensor_names),
    format_func=lambda sid: sensor_names[sid],
    key="sensor_page_sensor_selector",
)
sensor = next(s for s in sensors if s["id"] == sensor_id)

try:
    data = readings_to_frame(get_sensor_data(sensor_id))
except requests.RequestException:
    st.error("Could not load this sensor's data.")
    st.stop()

# -------------------- Sensor details --------------------

with st.container(key="sensor_details_section"):
    st.subheader("Sensor Details")
    latest = data.iloc[-1] if not data.empty else None

    col1, col2, col3 = st.columns(3)
    col1.metric("Temperature", show(None if latest is None else to_display(latest["temperature"], unit), f" {unit}"))
    col2.metric("Humidity", show(None if latest is None else latest["humidity"], " %"))
    col3.metric("Battery", show(None if latest is None else latest["battery"], " %"))

    last_seen = "never" if latest is None else to_local(latest["Date"]).strftime("%Y-%m-%d %H:%M %Z")
    st.write(f"**Zone:** {zone_names.get(sensor.get('zone_id'), 'Unassigned')}")
    st.write(f"**Status:** {sensor.get('status', 'unknown')}")
    st.write(f"**Hardware ID:** {sensor.get('hardware_id', '—')}")
    st.write(f"**Last reading:** {last_seen}")

# -------------------- Charts --------------------

if data.empty:
    st.info("This sensor has not sent any readings yet.")
    st.stop()

first_day, last_day = data["Date"].min().date(), data["Date"].max().date()
date_range = st.date_input(
    "Date range",
    value=(first_day, last_day),
    min_value=first_day,
    max_value=last_day,
    key="sensor_page_date_range",
)
if len(date_range) == 2:
    start, end = date_range
    data = data[(data["Date"].dt.date >= start) & (data["Date"].dt.date <= end)]

data = data.assign(temperature=to_display(data["temperature"], unit))

with st.container(key="temperature_chart"):
    st.subheader(f"Temperature ({unit})")
    st.altair_chart(
        time_series_chart(data, ["temperature"], colors=["#28734f"])
        .properties(background="#fff")
        .configure_axis(labelColor="#000", titleColor="#000"),
        use_container_width=True,
    )

with st.container(key="humidity_chart"):
    st.subheader("Humidity (%)")
    st.altair_chart(
        time_series_chart(data, ["humidity"], colors=["#91b44c"])
        .properties(background="#fff")
        .configure_axis(labelColor="#000", titleColor="#000"),
        use_container_width=True,
    )

with st.container(key="battery_chart"):
    st.subheader("Battery (%)")
    st.altair_chart(
        time_series_chart(data, ["battery"], colors=["#28734f"])
        .properties(background="#fff")
        .configure_axis(labelColor="#000", titleColor="#000"),
        use_container_width=True,
    )