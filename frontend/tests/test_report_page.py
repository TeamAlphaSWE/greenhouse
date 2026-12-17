import csv
import io
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
import streamlit
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parent.parent / "views" / "report.py"
NO_DATA = "No data for this time range can be reported, please choose another time to report on."

ZONES = [{"id": "z1", "name": "North Bench"}, {"id": "z2", "name": "South Bench"}]
SENSORS = [
    {"id": "s1", "name": "Sensor 1", "hardware_id": "h1", "status": "active"},
    {"id": "s2", "name": "Sensor 2", "hardware_id": "h2", "status": "active"},
    {"id": "s3", "hardware_id": "shelly-pending", "status": "pending"},
]
STATS = {"temperature": {"min": 21.2, "max": 24.8, "avg": 22.9},
         "humidity": {"min": 62, "max": 75, "avg": 69}}
ALL_ZONES = {
    "period": {"start": "a", "end": "b"},
    "zones": [
        {"zone": "z1", "zone_name": "North Bench", "report": STATS, "alerts": 2},
        {"zone": "z2", "zone_name": "South Bench", "report": {}, "alerts": 0, "message": NO_DATA},
    ],
}


def fake_response(body, status=200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = body
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(response=response)
    return response


def fake_get(url, **kwargs):
    if url.endswith("/zones"):
        return fake_response({"zones": ZONES})
    if url.endswith("/sensors"):
        return fake_response({"sensors": SENSORS})
    return fake_response({})


LIST_VALUES = tuple(int(part) for part in streamlit.__version__.split(".")[:2]) < (1, 60)


def segmented(value):
    return [value] if LIST_VALUES else value


def pin_segmented_controls(app):
    if not LIST_VALUES:
        return
    for widget in app.get("button_group"):
        if isinstance(widget.value, str):
            widget.set_value([widget.value])


def run(app, post):
    pin_segmented_controls(app)
    with patch("requests.get", side_effect=fake_get), patch("requests.post", side_effect=post):
        app.run()
    return app


def load(unit=None):
    app = AppTest.from_file(str(PAGE), default_timeout=10)
    app.session_state["token"] = "abc"
    if unit:
        app.session_state["temperature_unit"] = unit
    return app


def generate(app, post):
    run(app, post)
    [b for b in app.button if b.label == "Generate Report"][0].click()
    return run(app, post)


def markdown_text(app):
    return " ".join(m.value for m in app.markdown)


def test_ai_summary_checkbox_is_checked_by_default():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = run(load(), post)

    assert not app.exception
    assert app.checkbox(key="report_include_ai_summary").value is True
    post.assert_not_called()


def test_generating_a_report_sends_include_ai_summary_true_by_default():
    post = MagicMock(return_value=fake_response({**ALL_ZONES, "ai_summary": "All good."}))
    app = generate(load(), post)

    assert post.call_args.kwargs["json"]["include_ai_summary"] is True
    assert "All good." in markdown_text(app)


def test_unchecking_ai_summary_skips_it_in_the_request_and_shows_no_fallback():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = load()
    run(app, post)
    app.checkbox(key="report_include_ai_summary").set_value(False)
    app = generate(app, post)

    assert post.call_args.kwargs["json"]["include_ai_summary"] is False
    assert "AI summary could not be generated." not in markdown_text(app)
    assert "AI summary" not in markdown_text(app)


def test_failed_ai_summary_shows_fallback_text():
    post = MagicMock(return_value=fake_response({**ALL_ZONES, "ai_summary": None}))
    app = generate(load(), post)

    assert "AI summary could not be generated." in markdown_text(app)


def test_single_zone_shows_its_ai_summary():
    post = MagicMock(return_value=fake_response({"report": STATS, "alerts": 1, "ai_summary": "Stable all period."}))
    app = load()
    run(app, post)
    app.selectbox(key="report_zone").set_value("z2")
    app = generate(app, post)

    assert "Stable all period." in markdown_text(app)


def test_page_shows_filters_and_no_raw_json_before_generating():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = run(load(), post)

    assert not app.exception
    assert [b.label for b in app.button] == ["Generate Report"]
    assert not app.json
    assert "Report results" not in [s.value for s in app.subheader]
    post.assert_not_called()


def test_all_zones_report_shows_a_card_per_zone():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = generate(load(), post)

    assert not app.exception
    assert not app.json
    text = markdown_text(app)
    assert "North Bench" in text and "South Bench" in text
    assert "22.9" in text and "21.2 – 24.8 °C" in text
    assert "69" in text and "62 – 75 %" in text
    assert "2 alerts" in text and "No alerts" in text
    assert "No readings in this period." in text
    assert "All Zones" in text
    body = post.call_args.kwargs["json"]
    assert "zone" not in body and "sensor" not in body
    assert post.call_args.kwargs["headers"] == {"Authorization": "Bearer abc"}
    assert post.call_args.kwargs["timeout"] == 120


def test_report_uses_the_chosen_temperature_unit():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = generate(load(unit="°F"), post)

    text = markdown_text(app)
    assert "73.2" in text and "70.2 – 76.6 °F" in text


def test_single_zone_sends_its_id():
    post = MagicMock(return_value=fake_response({"report": STATS, "alerts": 1}))
    app = load()
    run(app, post)
    app.selectbox(key="report_zone").set_value("z2")
    generate(app, post)

    assert post.call_args.kwargs["json"]["zone"] == "z2"
    text = markdown_text(app)
    assert "South Bench" in text and "1 alert" in text


def test_all_sensors_uses_one_breakdown_request():
    breakdown = {"sensors": [
        {"sensor": "s1", "sensor_name": "Sensor 1", "report": STATS, "alerts": 0},
        {"sensor": "s2", "sensor_name": None, "report": STATS, "alerts": 1},
    ], "ai_summary": "Every sensor stayed in range."}
    post = MagicMock(return_value=fake_response(breakdown))
    app = load()
    run(app, post)
    app.button_group(key="report_filter_by").set_value(segmented("Sensor"))
    generate(app, post)

    post.assert_called_once()
    assert post.call_args.kwargs["json"]["sensor"] == "All"
    text = markdown_text(app)
    assert "Sensor 1" in text and "Sensor 2" in text and "shelly-pending" not in text
    assert "All Sensors" in text
    assert text.count("Every sensor stayed in range.") == 1


def test_all_history_sends_a_date_range():
    post = MagicMock(return_value=fake_response(ALL_ZONES))
    app = load()
    run(app, post)
    app.button_group(key="report_range").set_value(segmented("All history"))
    generate(app, post)

    body = post.call_args.kwargs["json"]
    assert body["start"].startswith("2000-01-01") and body["end"]
    assert "All history" in markdown_text(app)


def test_no_data_report_shows_a_clear_message():
    empty = {"zones": [{"zone": "z1", "zone_name": "North Bench", "report": {}, "alerts": 0, "message": NO_DATA}]}
    post = MagicMock(return_value=fake_response(empty))
    app = generate(load(), post)

    assert [i.value for i in app.info] == [NO_DATA]
    assert "North Bench" not in markdown_text(app)


def test_backend_error_shows_an_error():
    post = MagicMock(return_value=fake_response({"error": "boom"}, status=500))
    app = generate(load(), post)

    assert not app.exception
    assert app.error[0].value.startswith("There was an issue generating your requested report")


def test_export_csv_contains_the_shown_data():
    post = MagicMock(return_value=fake_response({**ALL_ZONES, "ai_summary": "All good."}))
    download = MagicMock()
    app = load()
    with patch("streamlit.elements.widgets.button.ButtonMixin.download_button", download):
        generate(app, post)

    args = download.call_args
    assert args.args[0] == "Export CSV"
    assert args.kwargs["mime"] == "text/csv"
    text = args.kwargs["data"].decode("utf-8")
    banner_line, table_text = text.split("\n", 1)
    assert banner_line.strip() == "AI summary: All good."
    rows = list(csv.DictReader(io.StringIO(table_text)))
    assert [r["Zone"] for r in rows] == ["North Bench", "South Bench"]
    assert rows[0]["Alerts"] == "2"
    assert rows[0]["Temperature avg (°C)"] == "22.9"
    assert rows[0]["Temperature min (°C)"] == "21.2"
    assert rows[0]["Humidity max (%)"] == "75.0"
    assert rows[1]["Note"] == "No readings in this period."
    assert rows[1]["Temperature avg (°C)"] == ""


def test_export_csv_for_a_single_zone_has_its_own_ai_summary_column_not_a_banner():
    post = MagicMock(return_value=fake_response({"report": STATS, "alerts": 1, "ai_summary": "Stable all period."}))
    download = MagicMock()
    app = load()
    run(app, post)
    app.selectbox(key="report_zone").set_value("z2")
    with patch("streamlit.elements.widgets.button.ButtonMixin.download_button", download):
        generate(app, post)

    args = download.call_args
    rows = list(csv.DictReader(io.StringIO(args.kwargs["data"].decode("utf-8"))))
    assert len(rows) == 1
    assert rows[0]["AI Summary"] == "Stable all period."
