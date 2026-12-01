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

page_header("Thresholds", "Know Greenhouse Humidity and Temperature Thresholds.")
def print_thresholds():
    for z in zones:
        st.write("Name:")
        st.write(z.get("name"))

print_thresholds()