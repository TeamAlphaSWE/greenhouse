import requests
import streamlit as st

from theme import CREAM, DARK_GREEN, LIGHT_GREEN, PAGE, page_header
from user_api import create_user, is_admin

st.set_page_config(
    page_title="Add User | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

st.markdown(f"""
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] {{
    background: {PAGE} !important;
}}
[data-testid="stMain"] [data-testid="stForm"] {{
    background: {LIGHT_GREEN};
    border: none;
    border-radius: 12px;
    padding: 1.25rem;
}}
[data-testid="stMain"] [data-testid="stForm"] input {{
    background: {CREAM} !important;
}}
[data-testid="stMain"] [data-testid="stFormSubmitButton"] button {{
    background: {DARK_GREEN} !important;
    border-color: {DARK_GREEN} !important;
}}
[data-testid="stMain"] [data-testid="stFormSubmitButton"] button,
[data-testid="stMain"] [data-testid="stFormSubmitButton"] button * {{
    color: {CREAM} !important;
    -webkit-text-fill-color: {CREAM} !important;
}}
.st-key-created_user {{
    background: {CREAM};
    border: 1px dashed {DARK_GREEN};
    border-radius: 12px;
    padding: 1rem 1.25rem;
}}
</style>
""", unsafe_allow_html=True)

if st.button("← Back to Settings"):
    st.switch_page("views/settings.py")

page_header("Add User", "Create an account for a new team member.")

if not is_admin():
    st.error("Only admins can add users.")
    st.stop()

with st.form("add_user_form", clear_on_submit=True):
    username = st.text_input("Username")
    password = st.text_input("Temporary Password")
    st.caption("You will share this with them directly after creating the account. No email is sent.")
    admin = st.checkbox("Grant admin access")
    submitted = st.form_submit_button("Create User")

if submitted:
    username = username.strip()
    if not username or not password:
        st.error("Enter a username and a temporary password.")
    else:
        try:
            user = create_user(username, password, admin)
        except requests.HTTPError as error:
            status = error.response.status_code
            if status == 401:
                st.error("You're not signed in or session has ended. Please sign in again.")
            elif status == 403:
                st.error("Only admins can add users.")
            elif status in (400, 409):
                st.error(error.response.json().get("error", "Couldn't create the user."))
            else:
                st.error("Couldn't create the user. Please try again.")
        except requests.RequestException:
            st.error("Couldn't reach the server. Please try again.")
        else:
            with st.container(key="created_user"):
                st.markdown(f"**User {user['username']} created.** Share this temporary password with them directly.")
                st.code(password, language=None)
                st.caption("This password won't be shown again.")
