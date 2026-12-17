import csv
import html
import io
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st
from reports_api import print_report
from sensor_api import get_sensors, get_zones
from theme import CREAM, DARK_GREEN, LIGHT_GREEN, TEXT, page_header
from units import fmt, temperature_unit, to_display, viewer_timezone

st.set_page_config(
    page_title="Report | Greenhouse",
    page_icon="🌱",
    layout="wide"
)

page_header("Report", "Get more detailed insight to the Greenhouse info")

st.markdown(f"""
<style>
.st-key-report_filters,
.st-key-report_export,
[class*="st-key-report_card_"] {{
    background: {CREAM};
    border: 1px solid {LIGHT_GREEN};
    border-radius: 16px;
    padding: 1.25rem 1.5rem;
}}
.report-card-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
}}
.report-card-name {{
    font-size: 1.15rem;
    font-weight: 700;
    color: {TEXT};
}}
.report-badge {{
    padding: 2px 10px;
    border-radius: 999px;
    font-size: 0.85rem;
    white-space: nowrap;
    background: #d9f4df;
    color: #284a30;
}}
.report-badge--alert {{
    background: #fff3cd;
    color: #664d03;
}}
.report-stats {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
}}
.report-stat-label {{
    font-size: 0.8rem;
    font-weight: 600;
    letter-spacing: 1px;
    text-transform: uppercase;
    color: {TEXT};
}}
.report-stat-value {{
    font-size: 1.6rem;
    font-weight: 700;
    color: {DARK_GREEN};
}}
.report-stat-unit, .report-stat-range, .report-empty {{
    color: {TEXT};
}}
.report-period {{
    text-align: right;
    color: {TEXT};
    padding-top: 0.6rem;
}}
.report-ai-summary {{
    margin-top: 12px;
    color: {TEXT};
}}
.st-key-report_actions {{
    display: flex;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 1rem 1.5rem;
}}
.st-key-report_actions > .stElementContainer:last-child {{
    margin-left: auto;
}}
</style>
""", unsafe_allow_html=True)

RANGES = {"24 hours": 1, "7 days": 7, "30 days": 30}
ALL = "All"
NO_DATA = "No data for this time range can be reported, please choose another time to report on."
NO_READINGS = "No readings in this period."
AI_SUMMARY_UNAVAILABLE = "AI summary could not be generated."
ALL_HISTORY_START = datetime(2000, 1, 1, tzinfo=timezone.utc)


def stats_in_unit(stats, unit):
    stats = stats or {}
    return {key: to_display(stats.get(key), unit) for key in ("avg", "min", "max")}


def make_block(name, result, unit, include_ai_summary):
    report = result.get("report") or {}
    return {
        "name": name,
        "alerts": result.get("alerts", 0),
        "temperature": stats_in_unit(report.get("temperature"), unit),
        "humidity": stats_in_unit(report.get("humidity"), None),
        "message": result.get("message"),
        "ai_summary": result.get("ai_summary") if include_ai_summary else None,
        "show_ai_summary": include_ai_summary,
    }


def build_blocks(filter_by, choice, zones, sensors, start, end, unit, include_ai_summary):
    """Returns (blocks, overall_ai_summary). Only the all-zones and all-sensors
    breakdowns produce one summary for the whole report instead of one per block."""
    zone_names = {z["id"]: z.get("name") or z["id"] for z in zones}
    sensor_names = {s["id"]: s.get("name") or s["hardware_id"] for s in sensors}
    if filter_by == "Zone" and choice != ALL:
        result = print_report(start=start, end=end, zone=choice, include_ai_summary=include_ai_summary)
        return [make_block(zone_names[choice], result, unit, include_ai_summary)], None
    if filter_by == "Sensor" and choice != ALL:
        result = print_report(start=start, end=end, sensor=choice, include_ai_summary=include_ai_summary)
        return [make_block(sensor_names[choice], result, unit, include_ai_summary)], None
    if filter_by == "Sensor":
        data = print_report(start=start, end=end, sensor=ALL, include_ai_summary=include_ai_summary)
        blocks = [
            make_block(s.get("sensor_name") or sensor_names.get(s.get("sensor"), s.get("sensor")), s, unit, False)
            for s in data.get("sensors", [])
        ]
        return blocks, (data.get("ai_summary") if include_ai_summary else None)
    data = print_report(start=start, end=end, include_ai_summary=include_ai_summary)
    blocks = [
        make_block(z.get("zone_name") or zone_names.get(z.get("zone"), z.get("zone")), z, unit, False)
        for z in data.get("zones", [])
    ]
    return blocks, (data.get("ai_summary") if include_ai_summary else None)


def show_number(value):
    return "—" if value is None else fmt(value)

def report_frame(report):
    unit = report["unit"]
    rows = []
    for b in report["blocks"]:
        row = {
            "Period": report["period"],
            report["filter_by"]: b["name"],
            "Alerts": b["alerts"],
            f"Temperature avg ({unit})": b["temperature"]["avg"],
            f"Temperature min ({unit})": b["temperature"]["min"],
            f"Temperature max ({unit})": b["temperature"]["max"],
            "Humidity avg (%)": b["humidity"]["avg"],
            "Humidity min (%)": b["humidity"]["min"],
            "Humidity max (%)": b["humidity"]["max"],
            "Note": NO_READINGS if b["message"] else "",
        }
        if report["include_ai_summary"] and b["show_ai_summary"]:
            row["AI Summary"] = b["ai_summary"] or AI_SUMMARY_UNAVAILABLE
        rows.append(row)
    return pd.DataFrame(rows)


def report_csv(report):
    """One AI Summary cell per row when each block has its own (a single
    zone/sensor); a banner line above the header instead when it's one
    summary for the whole report (the all-zones/all-sensors case), so the
    same text isn't repeated down an entire column."""
    body = report_frame(report).to_csv(index=False, float_format="%.1f")
    blocks = report["blocks"]
    if report["include_ai_summary"] and not any(b["show_ai_summary"] for b in blocks):
        summary = report["ai_summary"] or AI_SUMMARY_UNAVAILABLE
        banner = io.StringIO()
        csv.writer(banner).writerow([f"AI summary: {summary}"])
        body = banner.getvalue() + body
    return body.encode("utf-8")


def period_label(period, start, end, tz):
    if period == "All history":
        return "All history"
    first = start.astimezone(tz).date()
    last = (end - timedelta(microseconds=1)).astimezone(tz).date() if period == "Custom" else end.astimezone(tz).date()
    return f"{first:%b %d, %Y} – {last:%b %d, %Y}"


def stat_html(label, stats, unit):
    if stats["avg"] is None:
        return (f"<div><div class='report-stat-label'>{label}</div>"
                f"<div class='report-empty'>No readings</div></div>")
    return (
        f"<div><div class='report-stat-label'>{label}</div>"
        f"<div><span class='report-stat-value'>{show_number(stats['avg'])}</span> "
        f"<span class='report-stat-unit'>{unit} avg</span></div>"
        f"<div class='report-stat-range'>{show_number(stats['min'])} – {show_number(stats['max'])} {unit}</div></div>"
    )


def card_html(block, unit):
    alerts = block["alerts"]
    if alerts:
        badge = f"<span class='report-badge report-badge--alert'>⚠ {alerts} alert{'s' if alerts != 1 else ''}</span>"
    else:
        badge = "<span class='report-badge'>✓ No alerts</span>"
    head = f"<div class='report-card-head'><span class='report-card-name'>{html.escape(str(block['name']))}</span>{badge}</div>"
    if block["message"]:
        return head + f"<div class='report-empty'>{NO_READINGS}</div>"
    body = (
        "<div class='report-stats'>"
        + stat_html("Temperature", block["temperature"], unit)
        + stat_html("Humidity", block["humidity"], "%")
        + "</div>"
    )
    if block["show_ai_summary"]:
        summary = html.escape(block["ai_summary"] or AI_SUMMARY_UNAVAILABLE)
        body += f"<div class='report-ai-summary'><strong>AI summary:</strong> {summary}</div>"
    return head + body

def show_filters(zones, sensors):
    with st.container(key="report_filters"):
        period = st.segmented_control(
            "Time range", options=[*RANGES, "All history", "Custom"],
            default="7 days", key="report_range", selection_mode="single",
        ) or "7 days"
        tz = ZoneInfo(viewer_timezone())
        now = datetime.now(timezone.utc)
        if period in RANGES:
            start, end = now - timedelta(days=RANGES[period]), now
        elif period == "All history":
            start, end = ALL_HISTORY_START, now
        else:
            today = now.astimezone(tz).date()
            dates = st.date_input("Start and end dates", value=(today - timedelta(days=7), today),
                                  key="report_dates", format="YYYY-MM-DD")
            if not isinstance(dates, (tuple, list)) or len(dates) != 2:
                st.info("Select both a start date and an end date.")
                return None
            first, last = dates
            if first > last:
                st.error("The end date must be on or after the start date.")
                return None
            start = datetime.combine(first, time.min, tzinfo=tz).astimezone(timezone.utc)
            end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)

        with st.container(key="report_actions"):
            filter_by = st.segmented_control(
                "Filter by", options=["Zone", "Sensor"], default="Zone",
                key="report_filter_by", selection_mode="single",
            ) or "Zone"
            if filter_by == "Zone":
                names = {ALL: "All Zones", **{z["id"]: z.get("name") or z["id"] for z in zones}}
            else:
                names = {ALL: "All Sensors", **{s["id"]: s.get("name") or s["hardware_id"] for s in sensors}}
            choice = st.selectbox(filter_by, options=list(names), format_func=lambda key: names[key],
                                  key=f"report_{filter_by.lower()}", width=260)
            include_ai_summary = st.checkbox(
                "Include AI summary", value=True, key="report_include_ai_summary",
                help="Including it may slow down report generation.",
            )
            generate = st.button("Generate Report", type="primary")
    if not generate:
        return None
    return {"period": period, "start": start, "end": end, "tz": tz,
            "filter_by": filter_by, "choice": choice, "choice_name": names[choice],
            "include_ai_summary": include_ai_summary}




def show_results(report):
    head = st.columns([1, 1])
    head[0].subheader("Report results")
    head[1].markdown(
        f"<div class='report-period'>{html.escape(report['period'])} · {html.escape(report['choice_name'])}</div>",
        unsafe_allow_html=True,
    )
    blocks = report["blocks"]
    if not blocks:
        st.info(f"There are no {report['filter_by'].lower()}s to report on yet.")
        return
    if all(b["message"] for b in blocks):
        st.info(blocks[0]["message"] or NO_DATA)
        return
    if report["include_ai_summary"] and not any(b["show_ai_summary"] for b in blocks):
        st.markdown(f"**AI summary:** {report['ai_summary'] or AI_SUMMARY_UNAVAILABLE}")
    columns = st.columns(2)
    for i, block in enumerate(blocks):
        with columns[i % 2].container(key=f"report_card_{i}"):
            st.markdown(card_html(block, report["unit"]), unsafe_allow_html=True)

    with st.container(key="report_export"):
        text, button = st.columns([3, 1], vertical_alignment="center")
        text.markdown("**Export this report**")
        text.caption("Includes the data shown above")
        button.download_button(
            "Export CSV", data=report_csv(report),
            file_name=f"greenhouse-report-{datetime.now():%Y-%m-%d}.csv",
            mime="text/csv", width="stretch",
        )


try:
    zones = get_zones()
    sensors = get_sensors(include_removed=True)
except requests.RequestException:
    st.error("Could not reach the backend. Try again in a moment.")
    st.stop()

request = show_filters(zones, sensors)
if request:
    unit = temperature_unit()
    with st.spinner("Generating your report, please wait..."):
        try:
            blocks, ai_summary = build_blocks(request["filter_by"], request["choice"], zones, sensors,
                                  request["start"], request["end"], unit, request["include_ai_summary"])
        except (requests.RequestException, ValueError, KeyError):
            st.session_state.pop("report_result", None)
            st.error("There was an issue generating your requested report. Try again in a moment.")
        else:
            st.session_state["report_result"] = {
                "period": period_label(request["period"], request["start"], request["end"], request["tz"]),
                "filter_by": request["filter_by"],
                "choice_name": request["choice_name"],
                "unit": unit,
                "blocks": blocks,
                "include_ai_summary": request["include_ai_summary"],
                "ai_summary": ai_summary,
            }

if "report_result" in st.session_state:
    show_results(st.session_state["report_result"])
