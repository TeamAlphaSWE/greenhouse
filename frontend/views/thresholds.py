import streamlit as st
import requests
import pandas as ps
from sensor_api import get_zones
from theme import page_header

st.set_page_config(
    page_title="Thresholds | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

zones = get_zones()
# ------------- This function will be what the user sees ----------------- #
page_header("Thresholds", "Know Greenhouse Humidity and Temperature ranges.")
def user_print_thresholds():
    for z in zones:
        areas = z.get("areas", [])
        st.header(z.get("name"))
        if areas:
            temp_area = areas[0]
            target = temp_area.get("target_conditions", {})
            # ----------- obtain temp and humidity seperately here ----------- #
            temperature = target.get("temperature", {})
            humidity = target.get("humidity", {})

            st.subheader("\U0001F321 Temperature")
            st.write(f"**Max:**  {temperature.get("max", "null")}")
            st.write(f"**Min:** {temperature.get("min", "null")}")
            st.subheader("\U0001F4A7 Humidity")
            st.write(f"**Max:** {humidity.get("max", "null")}")
            st.write(f"**Min:** {humidity.get("min", "null")}")
            st.write("--------------------")
#user_print_thresholds()

# ---------------- What the admin will see since they can customize temperature/humidity limits ----------- #
def admin_print_thresholds():
    zone_options = {z["id"]: z.get("name") or z.get("status") for z in zones}
    zone_id = st.selectbox(
        "Choose zone to modify its temperature and humidity thresholds.",
        options = list(zone_options),
        format_func = lambda name: zone_options[name]
    )
    zone = next(z for z in zones if z["id"] == zone_id)
    areas = zone.get("areas", [])
    temp_area = areas[0]
    target = temp_area.get("target_conditions", {})
    # ----------- obtain temp and humidity seperately here ----------- #
    temperature = target.get("temperature", {})
    humidity = target.get("humidity", {})

    st.subheader("\U0001F321 Temperature")
    max_temp = st.number_input(f"**Current Max:**  {temperature.get("max", "null")}", step=5)
    min_temp = st.number_input(f"**Current Min:** {temperature.get("min", "null")}", step=5)
    st.subheader("\U0001F4A7 Humidity")
    max_humid = st.number_input(f"**Current Max:**  {humidity.get("max", "null")}", step=5)
    min_humid = st.number_input(f"**Current Min:** {humidity.get("min", "null")}", step=5)
admin_print_thresholds()