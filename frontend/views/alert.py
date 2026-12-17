import requests
import streamlit as st

from alert_utils import alert_status, alert_zone_context, describe_alert
from sensor_api import get_alerts, get_sensors, get_zones
from theme import CREAM, DARK_GREEN, LIGHT_GREEN, PAGE, page_header
from units import fmt, temperature_unit, to_display

st.set_page_config(
    page_title="Alerts | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

page_header("Greenhouse Alerts", "View temperature and humidity alerts for greenhouse zones.")

st.markdown(f"""
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] {{
    background: {PAGE} !important;
}}
.gh-page-hero {{
    margin-bottom: 8px !important;
}}
[data-testid="stMain"] hr {{
    margin: 0.25rem 0 !important;
}}
.st-key-alert_summary_section,
.st-key-recent_alerts_section {{
    background: {LIGHT_GREEN};
    border: 1px solid {LIGHT_GREEN};
    border-radius: 12px;
    padding: 1.25rem;
    margin-bottom: 1rem;
}}
.st-key-recent_alerts_section {{
    background: {CREAM};
    border: 1px solid {DARK_GREEN};
    border-radius: 12px;
}}
.st-key-alert_summary_section {{
    background: {CREAM};
    border: 1px solid {DARK_GREEN};
    border-radius: 12px;
}}
[class*="st-key-recent_alert_"],
[class*="st-key-unknown_temperature_alert_"] {{
    color: #292313 !important;
    background: #fff3cd !important;
    border-radius: 18px !important;
}}
[class*="st-key-recent_alert_"] [data-testid="stVerticalBlockBorderWrapper"],
[class*="st-key-unknown_temperature_alert_"] [data-testid="stVerticalBlockBorderWrapper"] {{
    color: #292313 !important;
    background: #fff3cd !important;
    border: 1px solid #d4af37 !important;
    border-radius: 18px !important;
    padding: 1rem 1.25rem !important;
}}
[class*="st-key-recent_alert_"] [data-testid="stMarkdownContainer"],
[class*="st-key-unknown_temperature_alert_"] [data-testid="stMarkdownContainer"],
[class*="st-key-recent_alert_"] [data-testid="stMetricLabel"],
[class*="st-key-unknown_temperature_alert_"] [data-testid="stMetricLabel"],
[class*="st-key-recent_alert_"] [data-testid="stMetricValue"],
[class*="st-key-unknown_temperature_alert_"] [data-testid="stMetricValue"] {{
    color: #292313 !important;
    font-weight: 700 !important;
}}
[class*="st-key-recent_alert_"] [data-testid="stCaptionContainer"],
[class*="st-key-unknown_temperature_alert_"] [data-testid="stCaptionContainer"] {{
    color: #6b5b2a !important;
}}
.alert-status {{
    display: inline-block;
    color: #ff6b6b;
    background: #2b0d0d;
    border-radius: 999px;
    padding: 0.35rem 0.8rem;
    font-weight: 600;
    box-sizing: border-box;
    min-width: 4.5rem;
    text-align: center;
}}
.alert-status--old {{
    color: #4b4b4b;
    background: #e1e1e1;
}}
.alert-icon {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: #ff6b6b;
    font-size: 2rem;
    line-height: 1;
    width: 2rem;
    transform: translateY(10px);
}}
[class*="st-key-alert_current_temperature_"] [data-testid="stMetricValue"] {{
    color: #8b0000 !important;
}}
[class*="st-key-alert_current_humidity_"] [data-testid="stMetricValue"] {{
    color: #ff6b6b !important;
}}
[class*="linked_alert_"] {{
    background: #fff3cd !important;
}}
[class*="linked_alert_"] [data-testid="stVerticalBlockBorderWrapper"] {{
    background: #fff3cd !important;
    border: 1px solid #ad8b24 !important;
}}
[class*="st-key-alert_ai_explanation_"] {{
    background: #fffbe8 !important;
    border: 0 !important;
    border-radius: 12px !important;
    padding: 0.75rem 1rem !important;
}}
[class*="st-key-alert_ai_explanation_"] [data-testid="stMarkdownContainer"] {{
    color: #292313 !important;
}}
</style>
""", unsafe_allow_html=True)


def update_alerts():
    """Render the alert summary and recent alert details for the greenhouse dashboard."""
    st.divider()

    try:
        alerts = get_alerts()
        zones = get_zones()
    except requests.RequestException:
        st.error("Could not load alerts from the backend. Try again in a moment.")
        st.stop()

    with st.container(key="alert_summary_section"):
        st.subheader("Alert Summary")

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric("Total Alerts", len(alerts))

        with col2:
            temperature_count = 0

            for alert in alerts:
                # Count only alerts triggered by temperature readings.
                if alert["type"] == "temperature":
                    temperature_count += 1

            st.metric("Temperature Alerts", temperature_count)
        with col3:
            humidity_count = 0

            for alert in alerts:
                # Count only alerts triggered by humidity readings.
                if alert["type"] == "humidity":
                    humidity_count += 1

            st.metric("Humidity Alerts", humidity_count)

    linked_alert_id = st.query_params.get("alert_id")

    with st.container(key="recent_alerts_section"):
        st.subheader("Recent Alerts")

        sensors = []
        # Fetch sensor metadata only when an alert needs sensor identification.
        if any(alert.get("sensor_id") for alert in alerts):
            try:
                sensors = get_sensors(include_removed=True)
            except requests.RequestException:
                st.warning("Could not load sensor names; alert details are still available.")

        # Show an empty-state message when the backend returned no alerts.
        if not alerts:
            st.info("No alerts yet. Every reading is inside its area's limits.")

        # Warn when the URL points to an alert that is no longer in the returned list.
        if linked_alert_id and not any(alert.get("id") == linked_alert_id for alert in alerts):
            st.warning("This alert is no longer in the recent list.")

        for alert_index, alert in enumerate(alerts):
            text = describe_alert(alert, zones)
            zone_name, limits = alert_zone_context(alert, zones)
            sensor = next(
                (
                    item
                    for item in sensors
                    # Match sensor IDs as strings to handle differing API ID types.
                    if alert.get("sensor_id") is not None
                    and str(item.get("id")) == str(alert["sensor_id"])
                ),
                None,
            )
            sensor_name = (
                alert.get("sensor_name")
                # Prefer the name from the alert, then sensor metadata, then hardware ID.
                or (sensor.get("name") if sensor else None)
                or (sensor.get("hardware_id") if sensor else None)
            )
            # Retry zone lookup with sensor metadata if the initial lookup lacks context.
            if alert.get("sensor_id") and (zone_name == "Unknown zone" or not limits):
                zone_name, limits = alert_zone_context(alert, zones, sensors)
            sensor_display = sensor_name or alert.get("sensor_id")

            direction = text["direction"]
            # Infer alert direction from the value and limits if the description lacks it.
            if direction is None:
                value = alert.get("value")
                # A value above the configured maximum is a high alert.
                if limits.get("max") is not None and value > limits["max"]:
                    direction = "above"
                # Otherwise, check whether it falls below the configured minimum.
                elif limits.get("min") is not None and value < limits["min"]:
                    direction = "below"
            unknown_temperature = (
                alert.get("type") == "temperature"
                and direction is None
            )
            is_linked = linked_alert_id is not None and alert.get("id") == linked_alert_id

            # Use a distinct key for temperature alerts whose direction is unknown.
            container_key = (
                f"unknown_temperature_alert_{alert_index}"
                if unknown_temperature
                else f"recent_alert_{alert_index}"
            )
            # Add a distinct key so the linked alert can receive its visual treatment.
            if is_linked:
                container_key += f"_linked_alert_{alert_index}"

            with st.container(border=True, key=container_key):
                icon_col, title_col, status_col = st.columns([0.06, 0.79, 0.15])
                status = alert_status(alert)
                alert_type = alert.get("type", "").capitalize()
                # Include high/low wording when the alert direction is known.
                title = (
                    f"{'High' if direction == 'above' else 'Low'} {alert_type} — {zone_name}"
                    if direction is not None
                    else f"{alert_type} Alert — {zone_name}"
                )
                # Use a direction-specific caption when possible, otherwise retain its description.
                message = (
                    f"{alert_type} threshold exceeded"
                    if direction == "above"
                    else f"{alert_type} below minimum threshold"
                    if direction == "below"
                    else text["message"]
                )

                with icon_col:
                    st.markdown("<span class='alert-icon'>⚠</span>", unsafe_allow_html=True)
                with title_col:
                    st.markdown(f"#### {title}")
                    # Add sensor identification to the caption when available.
                    caption = (
                        message
                        if not sensor_display
                        else f"{message} · Sensor: {sensor_display}"
                    )
                    st.caption(caption)

                with status_col:
                    status_class = {
                        "Active": "alert-status",
                        "Old": "alert-status alert-status--old",
                    }[status]
                    st.markdown(
                        f"<span class='{status_class}'>{status}</span>",
                        unsafe_allow_html=True,
                    )

                unit = temperature_unit()
                threshold_is_minimum = direction == "below" or (
                    direction is None
                    and limits.get("max") is None
                    and limits.get("min") is not None
                )
                # Select the limit on the side that triggered the alert.
                trigger_threshold = limits.get(
                    "min" if threshold_is_minimum else "max"
                )
                # Label the displayed limit according to whether it is a minimum or maximum.
                threshold_label = (
                    "Minimum threshold"
                    if threshold_is_minimum
                    else "Maximum threshold"
                )
                # Convert temperature values for display; humidity values are percentages.
                if alert.get("type") == "temperature":
                    current_value = f"{fmt(to_display(alert['value'], unit))}{unit}"
                    # Show a dash instead of attempting to format a missing limit.
                    threshold_value = (
                        f"{fmt(to_display(trigger_threshold, unit))}{unit}"
                        if trigger_threshold is not None
                        else "—"
                    )
                    trigger_threshold_value = (
                        f"{fmt(to_display(trigger_threshold, unit))}{unit}"
                        if trigger_threshold is not None
                        else None
                    )
                    current_label = "Current temperature"
                else:
                    current_value = text["value"]
                    # Show a dash instead of attempting to format a missing limit.
                    threshold_value = (
                        f"{trigger_threshold:g}%"
                        if trigger_threshold is not None
                        else "—"
                    )
                    trigger_threshold_value = (
                        f"{trigger_threshold:g}%"
                        if trigger_threshold is not None
                        else None
                    )
                    current_label = "Current humidity"

                measurement = alert.get("type", "measurement")
                # Explain a high alert when its configured threshold is known.
                if direction == "above" and trigger_threshold_value:
                    trigger_reason = (
                        f"The recorded {measurement} ({current_value}) exceeded "
                        f"the maximum threshold ({trigger_threshold_value})."
                    )
                # Explain a low alert when its configured threshold is known.
                elif direction == "below" and trigger_threshold_value:
                    trigger_reason = (
                        f"The recorded {measurement} ({current_value}) fell below "
                        f"the minimum threshold ({trigger_threshold_value})."
                    )
                # Use a generic explanation if direction or matching threshold is unavailable.
                else:
                    trigger_reason = (
                        "The alert was recorded as out of range, but its threshold "
                        "could not be matched to the zone settings."
                    )

                value_col, threshold_col = st.columns(2)
                with value_col:
                    # Give temperature and humidity metrics distinct styling keys.
                    value_key = (
                        f"alert_current_temperature_{alert_index}"
                        if alert.get("type") == "temperature"
                        else f"alert_current_humidity_{alert_index}"
                    )
                    with st.container(key=value_key):
                        st.metric(current_label, current_value)
                with threshold_col:
                    st.metric(threshold_label, threshold_value)

                st.divider()
                st.markdown("#### ✧ AI Explanation")
                with st.container(key=f"alert_ai_explanation_{alert_index}"):
                    explanation = alert.get("explanation")
                    # Prefer the generated explanation when the backend returned nonblank text.
                    if isinstance(explanation, str) and explanation.strip():
                        st.write(explanation)
                    else:
                        explanation_status = alert.get("explanation_status")
                        # Show a pending message only before generation has finished.
                        if explanation_status in (None, "pending"):
                            st.write(f"AI explanation is pending. {trigger_reason}")
                        else:
                            st.write(trigger_reason)


update_alerts()