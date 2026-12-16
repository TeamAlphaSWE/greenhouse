from urllib.parse import urlparse

import streamlit as st
import requests        # for making HTTP requests to the Flask local server
from settings_api import get_settings, DEFAULT_SETTINGS
from user_api import get_current_user
from auth_cookie import clear_token, read_token, save_token
from theme import CREAM, DARK_GREEN
# Pandas and Numpy are a packaged deal since Pandas relies on Numpy for numerical operations!!
# lets work on a dashboard!
login = st.Page("login.py", title="Login")

landing=st.Page("views/landing.py", title="Home", default=True)
sensors_page=st.Page("views/sensors.py", title="Sensors")
alert=st.Page("views/alert.py", title="Alert")
report=st.Page("views/report.py", title="Report")
ask=st.Page("views/ask.py", title="Ask Sprout 🌱")
settings=st.Page("views/settings.py", title="Settings")
credits=st.Page("views/credits.py", title="Credits")
zones=st.Page("views/zones.py", title="Zones")
thresholds=st.Page("views/thresholds.py", title="Thresholds")
change_password=st.Page("views/change_pass.py")
add_user=st.Page("views/add_user.py")

if not st.session_state.get("logged_in", False) and "_cookie_checked" not in st.session_state:
    st.session_state["_cookie_checked"] = True
    saved_token = read_token()
    if saved_token:
        st.session_state["token"] = saved_token
        try:
            user = get_current_user()
        except requests.HTTPError as error:
            st.session_state.pop("token")
            if error.response is not None and error.response.status_code == 401:
                st.session_state["_clear_cookie"] = True
        except (requests.RequestException, ValueError, KeyError):
            st.session_state.pop("token")
        else:
            st.session_state["logged_in"] = True
            st.session_state["username"] = user["username"]
            st.session_state["admin"] = user.get("admin") is True
            st.session_state["_cookie_saved"] = True

if not st.session_state.get("logged_in", False):
    if "redirect_to" not in st.session_state:
        path = urlparse(st.context.url or "").path.strip("/")
        if path:
            st.session_state["redirect_to"] = {"path": path, "query": dict(st.query_params)}

    nav = st.navigation(
        [login],
        position="hidden"
    )
    if st.session_state.pop("_clear_cookie", False):
        with st.sidebar:
            clear_token()
else:
    visible_pages = [landing, sensors_page, zones, alert, report, ask, settings, thresholds, credits]

    nav = st.navigation(
        [*visible_pages, change_password, add_user],
        position="hidden"
    )

    redirect_to = st.session_state.get("redirect_to")
    if redirect_to:
        pages_by_path = {page.url_path: page for page in visible_pages}
        target = pages_by_path.get(redirect_to["path"])
        if target is None:
            st.session_state.pop("redirect_to", None)
        elif nav.url_path == target.url_path:
            # st.switch_page() clears query_params as part of its own rerun, so they
            # have to be restored here, on the pass that actually lands on the target.
            st.query_params.update(redirect_to["query"])
            st.session_state.pop("redirect_to", None)
        else:
            st.switch_page(target)
    with st.sidebar:
        if st.session_state.get("token") and not st.session_state.get("_cookie_saved"):
            save_token(st.session_state["token"])
            st.session_state["_cookie_saved"] = True
        for page in visible_pages:
            st.markdown(
                f'<style>[data-testid="stPageLink"] *{{color:{CREAM} !important;}}</style>',
                unsafe_allow_html=True,
            )        
            st.page_link(page)
        st.markdown(f"""
        <style>
        .st-key-logout button {{
            background:transparent !important;
            border:1px solid {CREAM} !important;
        }}
        .st-key-logout button, .st-key-logout button * {{
            color:{CREAM} !important;
        }}
        .st-key-logout button:hover {{
            background:{CREAM} !important;
        }}
        .st-key-logout button:hover * {{
            color:{DARK_GREEN} !important;
        }}
        </style>
        """, unsafe_allow_html=True)
        if st.button("Log out", key="logout"):
            st.session_state.clear()
            st.session_state["_cookie_checked"] = True
            st.session_state["_clear_cookie"] = True
            st.rerun()
            
    if "settings" not in st.session_state:
        try:
            st.session_state["settings"] = get_settings()
        except requests.RequestException:
            st.session_state["settings"] = dict(DEFAULT_SETTINGS)
            st.toast("Saved settings could not be loaded. Settings will be set to defaults.")
        st.session_state["temperature_unit"] = st.session_state["settings"]["temperature_unit"]
    if "admin" not in st.session_state:
        try:
            st.session_state["admin"] = get_current_user().get("admin") is True
        except (requests.RequestException, ValueError, KeyError):
            st.session_state["admin"] = False

if st.session_state.get("_last_page") != nav.title:
    st.session_state.pop("activating_sensor_id", None)
st.session_state["_last_page"] = nav.title

nav.run()