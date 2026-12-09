from pathlib import Path
import unittest
from unittest.mock import patch

import requests
from streamlit.testing.v1 import AppTest

PAGE = Path(__file__).resolve().parents[1] / "views" / "sensors.py"

ACTIVE = {"id": "s1", "name": "Bed 1", "hardware_id": "shellyhtg3-old", "status": "active", "zone_id": "z1", "area_id": "a1"}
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
        self.assertEqual(buttons(app, "Remove") + buttons(app, "Restore"), [])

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


if __name__ == "__main__":
    unittest.main()
