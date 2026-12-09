import requests
import streamlit as st

from settings_api import save_settings
from theme import CREAM, DARK_GREEN, PAGE, page_header
from units import CELSIUS, FAHRENHEIT
from user_api import is_admin


current = st.session_state["settings"]
page_header("Settings", "Manage greenhouse preferences and alert settings.")


st.set_page_config(
    page_title="Settings | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

st.markdown(f"""
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] {{
    background: {PAGE} !important;
}}
.st-key-temperature_section,
.st-key-alerts_section,
.st-key-privacy_section,
.st-key-admin_section {{
    border: 1px solid {DARK_GREEN};
    background: {CREAM};
    border-radius: 12px;
    padding: 1.25rem;
    margin-bottom: 1rem;
}}
.st-key-privacy_section button,
.st-key-admin_section button {{
    background: {DARK_GREEN} !important;
    border-color: {DARK_GREEN} !important;
}}
.st-key-privacy_section button,
.st-key-privacy_section button *,
.st-key-admin_section button,
.st-key-admin_section button * {{
    color: {CREAM} !important;
    -webkit-text-fill-color: {CREAM} !important;
}}
</style>
""", unsafe_allow_html=True)


with st.container(key="temperature_section"):
    st.subheader("Temperature")

    unit_options = [CELSIUS, FAHRENHEIT]
    selected_unit = st.radio(
        "Temperature Unit",
        unit_options,
        index=unit_options.index(current["temperature_unit"]),
        horizontal=True
    )

with st.container(key="alerts_section"):
    st.subheader("Alerts")

    alerts_enabled = st.toggle(
        "Enable Alerts",
        value=current["alerts_enabled"]
    )

    email_alerts = st.toggle(
        "Enable Email Notifications",
        value=current["email_alerts_enabled"]
    )

    email = st.text_input(
        "Notification Email",
        value=current["notification_email"] or ""
    )

with st.container(key="privacy_section"):
    st.subheader("Privacy/Security")
    if st.button("Change Password"):
        st.switch_page("views/change_pass.py")

if is_admin():
    with st.container(key="admin_section"):
        info, action = st.columns([4, 1], vertical_alignment="center")
        with info:
            st.subheader("Admin")
            st.write("Create accounts for new team members.")
        with action:
            if st.button("Add User"):
                st.switch_page("views/add_user.py")

# -------------------------
# Save
# -------------------------

if st.button(
    "Save Settings",
    type="primary",
    use_container_width=True
):
    new_settings = {
        "temperature_unit": selected_unit,
        "alerts_enabled": alerts_enabled,
        "email_alerts_enabled": email_alerts,
        "notification_email": email.strip() or None,
    }
    if new_settings["email_alerts_enabled"] and not new_settings["notification_email"]:
        st.error("Enter a notification email to turn on email alerts")
    else:
        try:
            saved = save_settings(new_settings)
            st.session_state["settings"] = saved
            st.session_state["temperature_unit"] = saved["temperature_unit"]
            st.success("Settings saved.")
        
        except requests.HTTPError as error:
            status = error.response.status_code
            if status == 401:
                st.error("You're not signed in or session has ended. Please sign in again.")
            elif status == 400:
                st.error(error.response.json().get("error", "Invalid settings"))
            else:
                st.error("Couldn't save settings. Please try again.")
        except requests.RequestException:
            st.error("Couldn't reach the server. Please try again.")
