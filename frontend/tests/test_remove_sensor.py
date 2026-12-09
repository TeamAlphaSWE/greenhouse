from pathlib import Path
import unittest
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / "views" / "sensors.py"

ACTIVE = {"id": "s1", "name": "Bed 1", "hardware_id": "shellyhtg3-old", "status": "active", "zone_id": "z1", "area_id": "a1"}
PENDING = {"id": "s2", "hardware_id": "shellyhtg3-new", "status": "pending", "created_at": "2026-11-01T10:00:00Z"}
REMOVED = {"id": "s3", "name": "Bed 3", "hardware_id": "shellyhtg3-gone", "status": "removed", "zone_id": "z1", "area_id": "a1"}


class Response:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"status {self.status_code}")

    def json(self):
        return self._payload


def make_get(sensors):
    def get(url, params=None, **kwargs):
        if url.endswith("/sensors"):
            if params and params.get("include_removed") == "true":
                return Response(payload={"sensors": sensors})
            return Response(payload={"sensors": [s for s in sensors if s["status"] != "removed"]})
        if url.endswith("/zones"):
            return Response(payload={"zones": [{"id": "z1", "name": "Zone A", "areas": []}]})
        if url.endswith("/sensors/health"):
            return Response(payload={"sensors": []})
        if "/sensor_data/" in url:
            return Response(payload={"sensor_data": []})
        raise AssertionError(f"unexpected GET {url}")
    return get


def buttons(app, label):
    return [b for b in app.button if b.label == label]


class RemoveSensorTests(unittest.TestCase):
    def run_app(self, sensors, admin=True):
        app = AppTest.from_file(str(PAGE))
        app.session_state["admin"] = admin
        return app.run()

    def test_admin_sees_removed_badge_and_restore(self):
        with patch("requests.get", side_effect=make_get([ACTIVE, REMOVED])):
            app = self.run_app([ACTIVE, REMOVED])
        self.assertFalse(app.exception)
        self.assertTrue(any("Removed" in m.value for m in app.markdown))
        self.assertEqual(len(buttons(app, "Restore")), 1)
        self.assertEqual(len(buttons(app, "Remove")), 1)

    def test_non_admin_sees_no_removed_sensors_or_actions(self):
        with patch("requests.get", side_effect=make_get([ACTIVE, REMOVED])):
            app = self.run_app([ACTIVE, REMOVED], admin=False)
        self.assertFalse(app.exception)
        self.assertFalse(any("Removed" in m.value for m in app.markdown))
        self.assertEqual(buttons(app, "Remove") + buttons(app, "Replace hardware") + buttons(app, "Restore"), [])

    def test_remove_asks_for_confirmation_then_posts(self):
        with patch("requests.get", side_effect=make_get([ACTIVE])), \
             patch("requests.post", return_value=Response(payload={"sensor": {"id": "s1"}})) as post:
            app = self.run_app([ACTIVE])
            buttons(app, "Remove")[0].click().run()
            post.assert_not_called()
            self.assertTrue(any("Remove Bed 1?" in w.value for w in app.warning))
            buttons(app, "Confirm remove")[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(post.call_args.args[0].endswith("/api/v1/sensors/s1/remove"))
        self.assertNotIn("removing_sensor_id", app.session_state)

    def test_cancel_remove_does_not_post(self):
        with patch("requests.get", side_effect=make_get([ACTIVE])), \
             patch("requests.post") as post:
            app = self.run_app([ACTIVE])
            buttons(app, "Remove")[0].click().run()
            buttons(app, "Cancel")[0].click().run()
        post.assert_not_called()
        self.assertEqual(buttons(app, "Confirm remove"), [])

    def test_restore_posts(self):
        with patch("requests.get", side_effect=make_get([REMOVED])), \
             patch("requests.post", return_value=Response(payload={"sensor": {"id": "s3"}})) as post:
            app = self.run_app([REMOVED])
            buttons(app, "Restore")[0].click().run()
        self.assertTrue(post.call_args.args[0].endswith("/api/v1/sensors/s3/restore"))

    def test_remove_error_is_shown(self):
        with patch("requests.get", side_effect=make_get([ACTIVE])), \
             patch("requests.post", return_value=Response(status_code=500)):
            app = self.run_app([ACTIVE])
            buttons(app, "Remove")[0].click().run()
            buttons(app, "Confirm remove")[0].click().run()
        self.assertIn("Could not remove this sensor. Try again.", [e.value for e in app.error])


class ReplaceHardwareTests(unittest.TestCase):
    def open_form(self, sensors):
        app = AppTest.from_file(str(PAGE))
        app.session_state["admin"] = True
        app.run()
        buttons(app, "Replace hardware")[0].click().run()
        return app

    def test_form_lists_pending_devices(self):
        with patch("requests.get", side_effect=make_get([ACTIVE, PENDING])):
            app = self.open_form([ACTIVE, PENDING])
        self.assertFalse(app.exception)
        self.assertIn("Replace hardware", app.subheader[0].value)
        device = [s for s in app.selectbox if s.label == "New device"][0]
        self.assertEqual(list(device.options), ["shellyhtg3-new"])
        self.assertTrue(buttons(app, "Replace hardware")[0].disabled)

    def test_no_pending_device_shows_warning(self):
        with patch("requests.get", side_effect=make_get([ACTIVE])):
            app = self.open_form([ACTIVE])
        self.assertTrue(any("No new device is waiting" in w.value for w in app.warning))

    def test_submit_posts_pending_sensor_id(self):
        with patch("requests.get", side_effect=make_get([ACTIVE, PENDING])), \
             patch("requests.post", return_value=Response(payload={"sensor": {"id": "s1"}})) as post:
            app = self.open_form([ACTIVE, PENDING])
            [s for s in app.selectbox if s.label == "New device"][0].set_value("s2").run()
            buttons(app, "Replace hardware")[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(post.call_args.args[0].endswith("/api/v1/sensors/s1/replace"))
        self.assertEqual(post.call_args.kwargs["json"], {"pending_sensor_id": "s2"})
        self.assertNotIn("replacing_sensor_id", app.session_state)
        self.assertIn("All Sensors", app.subheader[0].value)

    def test_back_returns_to_list(self):
        with patch("requests.get", side_effect=make_get([ACTIVE, PENDING])):
            app = self.open_form([ACTIVE, PENDING])
            buttons(app, "← Back to sensors")[0].click().run()
        self.assertNotIn("replacing_sensor_id", app.session_state)
        self.assertIn("All Sensors", app.subheader[0].value)


if __name__ == "__main__":
    unittest.main()
