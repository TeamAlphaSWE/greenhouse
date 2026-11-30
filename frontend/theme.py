"""Shared branding so every page looks like the same app, not just the dashboard.

Each piece sets its own background and text color together (like the dashboard's own
hero banner already did), so it reads correctly regardless of the viewer's light/dark
theme - unlike forcing the whole page to one background, which fights the real theme.
"""
import streamlit as st

DARK_GREEN = "#123d2d"
GOLD = "#d4af37"
CREAM = "#fffdf4"
PAGE = "#f6f7ef"
TEXT = "#18372a"
LIGHT_GREEN = "#dce4d6"
MAIN = ':is([data-testid="stMain"], [data-testid="stAppScrollToBottomContainer"])'


def inject_sidebar():
    """Dark-green sidebar with cream nav text, consistent on every page."""
    st.markdown(f"""
    <style>
    [data-testid="stSidebar"], [data-testid="stSidebarNav"] {{
        background:{DARK_GREEN} !important;
    }}
    [data-testid="stSidebarNav"] * {{
        color:{CREAM};
    }}
    .stApp, [data-testid="stHeader"], {MAIN}, [data-testid="stBottom"] > div {{
        background:{PAGE} !important;
    }}
    {MAIN}, [data-testid="stHeader"] {{
        color:{TEXT};
    }}
    {MAIN} [data-testid="stMarkdownContainer"],
    {MAIN} [data-testid="stWidgetLabel"],
    {MAIN} [data-testid="stMetricValue"],
    {MAIN} [data-testid="stMetricLabel"],
    {MAIN} [data-testid="stCaptionContainer"],
    {MAIN} [data-testid="stChatMessage"] {{
        color:{TEXT} !important;
    }}
    {MAIN} label,
    {MAIN} h1, {MAIN} h2, {MAIN} h3,
    {MAIN} h4, {MAIN} h5, {MAIN} h6 {{
        color:{TEXT};
    }}
    [data-testid="stHeader"] button, [data-testid="stHeader"] svg {{
        color:{TEXT};
    }}
    {MAIN} [data-testid^="stBaseButton-secondary"],
    {MAIN} [data-testid="stBaseButton-segmented_control"],
    {MAIN} [data-testid="stBaseButton-pills"] {{
        background:{CREAM};
        color:{TEXT};
        border-color:{LIGHT_GREEN};
    }}
    {MAIN} [data-testid^="stBaseButton-secondary"]:hover,
    {MAIN} [data-testid="stBaseButton-segmented_control"]:hover,
    {MAIN} [data-testid="stBaseButton-pills"]:hover {{
        background:{LIGHT_GREEN};
        color:{TEXT};
        border-color:{DARK_GREEN};
    }}
    {MAIN} [data-testid^="stBaseButton-primary"],
    {MAIN} [data-testid="stBaseButton-segmented_controlActive"],
    {MAIN} [data-testid="stBaseButton-pillsActive"] {{
        background:{DARK_GREEN};
        color:{CREAM};
        border-color:{DARK_GREEN};
    }}
    {MAIN} [data-testid^="stBaseButton"] [data-testid="stMarkdownContainer"] {{
        color:inherit !important;
    }}
    {MAIN} label[data-baseweb="checkbox"] > div:first-child,
    {MAIN} label[data-baseweb="radio"] > div:first-child {{
        background:{LIGHT_GREEN} !important;
    }}
    {MAIN} label[data-baseweb="checkbox"]:has(input:checked) > div:first-child,
    {MAIN} label[data-baseweb="radio"]:has(input:checked) > div:first-child {{
        background:{DARK_GREEN} !important;
    }}
    {MAIN} label[data-baseweb="checkbox"] > div:first-child > div,
    {MAIN} label[data-baseweb="radio"] > div:first-child > div {{
        background:{CREAM} !important;
    }}
    [data-testid="stChatMessage"] > div:first-child {{
        background:{LIGHT_GREEN} !important;
    }}
    {MAIN} [data-baseweb="input"],
    {MAIN} [data-baseweb="input"] > div,
    {MAIN} [data-baseweb="base-input"],
    {MAIN} [data-baseweb="select"] > div,
    {MAIN} [data-baseweb="textarea"],
    [data-testid="stChatInput"] [data-baseweb="textarea"],
    [data-testid="stChatInput"] [data-baseweb="base-input"],
    [data-testid="stChatInput"] textarea,
    [data-testid="stChatInput"] > div {{
        background:{LIGHT_GREEN};
        border-color:{LIGHT_GREEN};
    }}
    {MAIN} input, {MAIN} textarea,
    [data-testid="stChatInput"] textarea,
    {MAIN} [data-baseweb="select"] * {{
        color:{TEXT};
        -webkit-text-fill-color:{TEXT};
        caret-color:{TEXT};
    }}
    </style>
    """, unsafe_allow_html=True)


def page_header(title, subtitle=None):
    """A page's title as a branded hero banner, matching the dashboard's. Call once per
    page in place of st.title(); includes the shared sidebar styling."""
    inject_sidebar()
    subtitle_html = f'<p class="gh-page-sub">{subtitle}</p>' if subtitle else ""
    st.markdown(f"""
    <style>
    .gh-page-hero {{ background:{DARK_GREEN}; color:{CREAM}; padding:24px 30px;
     border-radius:20px; margin-bottom:24px; }}
    {MAIN} .gh-page-hero h1, {MAIN} .gh-page-hero h1 * {{ color:{CREAM} !important; }}
    {MAIN} .gh-page-sub {{ color:{GOLD} !important; }}
    .gh-page-hero h1 {{ color:{CREAM}; font-size:clamp(26px,4vw,38px);
     margin:0; padding:0; line-height:1.2; }}
    .gh-page-sub {{ color:{GOLD}; font-size:12px !important; font-weight:700;
     letter-spacing:2px; text-transform:uppercase; margin:8px 0 0;
     padding-top:5px; }}
    </style>
    <div class="gh-page-hero"><h1>{title}</h1>{subtitle_html}</div>
    """, unsafe_allow_html=True)
