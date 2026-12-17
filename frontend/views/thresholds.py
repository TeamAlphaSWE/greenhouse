import streamlit as st
from sensor_api import get_zones
from theme import CREAM, DARK_GREEN, LIGHT_GREEN, TEXT, page_header
from user_api import is_admin
from thresholds_api import update_thresholds
from units import temperature_unit, to_display, to_celsius

st.set_page_config(
    page_title="Thresholds | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

# ----------- Stylization ----------
st.markdown(f"""
<style>
.st-key-threshold_section [data-testid="stHeading"] h3 {{
    font-weight: bold;
}}

.st-key-view_threshold_section [data-testid="stHeading"] h3 {{
    font-weight: bold;
}}
</style>
""", unsafe_allow_html=True)

zones = get_zones()
# ------------- This function will be what the user sees, just the thresholds and are unable to change them ----------------- #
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
            units = temperature_unit()
            unit_temp_max, unit_temp_min = temperature.get("max"), temperature.get("min")
            display_max_temp = to_display(unit_temp_max, units)
            display_min_temp = to_display(unit_temp_min, units)

            st.subheader(f"\U0001F321 Temperature ({units})")
            st.write(f"**Max:**  {display_max_temp if display_max_temp is not None else 'null'}")
            st.write(f"**Min:** {display_min_temp if display_min_temp is not None else 'null'}")
            st.subheader("\U0001F4A7 Humidity")
            st.write(f"**Max:** {humidity.get('max', 'null')}")
            st.write(f"**Min:** {humidity.get('min', 'null')}")
            st.write("--------------------")

def admin_viewing_thresholds(container):
    with container.container(key="view_threshold_section"):
        user_print_thresholds()
        if st.button("Return to Edit Thresholds", type="primary"):
            st.rerun()

# ---------------- What the admin will see since they can customize temperature/humidity limits ----------- #
def admin_print_thresholds():
    edit_form = st.empty()
    with edit_form.container(key="threshold_section"):
        zone_options = {z["id"]: z.get("name") or z["id"] for z in zones}
        zone_id = st.selectbox(
            "Choose zone to modify its temperature and humidity thresholds.",
            options = list(zone_options),
            format_func = lambda name: zone_options[name]
        )
        zone = next(z for z in zones if z["id"] == zone_id)
        areas = zone.get("areas", [])
        temp_area = areas[0]
        area_id = temp_area.get("id")
        target = temp_area.get("target_conditions", {})

        # ------- convert to appropriate unit first C or F ----------
        units = temperature_unit()
        temperature = target.get("temperature", {})
        humidity = target.get("humidity", {})
        unit_temp_max, unit_temp_min = temperature.get("max", 0), temperature.get("min", 0)
        display_max_temp = round(to_display(unit_temp_max, units))
        display_min_temp = round(to_display(unit_temp_min, units))

        humid_max, humid_min = humidity.get("max", 0), humidity.get("min", 0)

        # ---------- display max and mins. Must convert F to C for update_thresholds() --------------
        st.subheader(f"\U0001F321 Temperature ({units})")
        user_max_temp = st.number_input(f"**Current Max:** {display_max_temp}", value=display_max_temp, step=5)
        user_min_temp = st.number_input(f"**Current Min:** {display_min_temp}", value=display_min_temp, step=5)
        st.subheader("\U0001F4A7 Humidity")
        max_humid = st.number_input(f"**Current Max:** {humid_max}", value=humid_max, step=5)
        min_humid = st.number_input(f"**Current Min:** {humid_min}", value=humid_min, step=5)

        # --------- Since these were intitially floats from F conversion and C is strictly int, this needs to be converted back from float --> int
        max_temp = int(round(to_celsius(user_max_temp, units)))
        min_temp = int(round(to_celsius(user_min_temp, units)))

        adjustments = {
            "temperature" : {"min" : min_temp, "max" : max_temp},
            "humidity" : {"min" : min_humid, "max" : max_humid}
        }

        # ---------- Confirm whether thresholds updated or not, when page is reloaded numbers change -----------
        if st.button("Apply Changes", type="primary"):
            if(update_thresholds(area_id, adjustments)):
                st.write("Updating thresholds successful!")
            else:
                st.write("Unable to update thresholds, please try again later.")
        if st.button("View Thresholds", type="secondary"):
            admin_viewing_thresholds(edit_form)
        

# --------- This checks username and if it is an admin account they see admin page otherwise just a viewing thresholds page for regular users
admin = is_admin()
if admin is True:
    admin_print_thresholds()
else:
    user_print_thresholds()