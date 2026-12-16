import json

import streamlit as st
import streamlit.components.v1 as components

COOKIE_NAME = "greenhouse_token"
MAX_AGE_SECONDS = 7 * 24 * 60 * 60


def read_token():
    return st.context.cookies.get(COOKIE_NAME)


def _write_cookie(value, max_age):
    secure = (st.context.url or "").startswith("https://")
    cookie = f"{COOKIE_NAME}={value}; path=/; max-age={max_age}; SameSite=Strict"
    if secure:
        cookie += "; Secure"
    components.html(f"<script>window.parent.document.cookie = {json.dumps(cookie)};</script>", height=0)


def save_token(token):
    _write_cookie(token, MAX_AGE_SECONDS)


def clear_token():
    _write_cookie("", 0)
