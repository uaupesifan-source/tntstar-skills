from __future__ import annotations

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
HOST = BUILD / "host"


def load_project_master(token: str):
    os.environ["COORD_TOKEN"] = token
    if str(HOST) not in sys.path:
        sys.path.insert(0, str(HOST))
    for name in ("project-master.py",):
        path = HOST / name
        spec = importlib.util.spec_from_file_location("project_master_under_test", path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["project_master_under_test"] = mod
        assert spec and spec.loader
        spec.loader.exec_module(mod)
        return mod


class FlaskRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.token = "local-test-token"
        cls.mod = load_project_master(cls.token)
        cls.client = cls.mod.app.test_client()

    def test_phone_route_contains_explicit_empty_slot_and_module(self):
        res = self.client.get("/phone")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        res.close()
        self.assertIn('id="v24-addon-slot"', html)
        self.assertIn('/v24-addon/v24-phone-integration.mjs', html)

    def test_addon_assets_are_allowlisted_and_served_as_javascript(self):
        for name in ("v24-panel.mjs", "v24-phone-integration.mjs"):
            res = self.client.get(f"/v24-addon/{name}")
            self.assertEqual(res.status_code, 200, name)
            self.assertIn("javascript", res.headers.get("Content-Type", ""))
            self.assertIn("no-store", res.headers.get("Cache-Control", ""))
            res.close()
        for denied in ("server.py", "demo-snapshot.json", "../demo-snapshot.json"):
            res = self.client.get(f"/v24-addon/{denied}")
            self.assertEqual(res.status_code, 404, denied)
            res.close()

    def test_snapshot_requires_token_when_coord_token_enabled(self):
        res = self.client.get("/api/v24/host-snapshot")
        self.assertEqual(res.status_code, 401)
        res.close()
        res2 = self.client.get("/api/v24/host-snapshot", headers={"X-Coord-Token": self.token})
        self.assertEqual(res2.status_code, 200)
        data = json.loads(res2.get_data(as_text=True))
        self.assertEqual(data["mode"], "ISOLATED_TEST_ONLY")
        self.assertEqual(data["approval_entry"], "MAIN-GROK")
        self.assertEqual(data["tasks"][0]["id"], "TEST-DEMO-001")
        self.assertNotIn("device", json.dumps(data, ensure_ascii=False))
        self.assertIn("no-store", res2.headers.get("Cache-Control", ""))
        res2.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
