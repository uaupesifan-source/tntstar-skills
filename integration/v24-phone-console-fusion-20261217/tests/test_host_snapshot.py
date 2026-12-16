from __future__ import annotations

import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
HOST = BUILD / "host"
ADAPTER_PATH = HOST / "v24_host_adapter.py"


def load_adapter():
    spec = importlib.util.spec_from_file_location("v24_host_adapter", ADAPTER_PATH)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class HostAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = load_adapter()

    def test_demo_snapshot_projection_is_strictly_allowlisted(self):
        raw = self.adapter.load_demo_snapshot(HOST / "v24-addon" / "demo-snapshot.json")
        safe = self.adapter.project_snapshot(raw)
        self.assertEqual(safe["mode"], "ISOLATED_TEST_ONLY")
        self.assertEqual(safe["approval_entry"], "MAIN-GROK")
        self.assertEqual(safe["policy"], {"spent": 120, "reserved": 0, "failures": 0, "stopped": 0})
        self.assertEqual(safe["tasks"], [{"id": "TEST-DEMO-001", "owner": "WIN-01", "status": "DONE", "version": 6}])
        self.assertEqual(set(safe), {"mode", "approval_entry", "parent_task", "roles", "tasks", "meetings", "policy"})

    def test_rejects_production_mode_and_unsafe_payload(self):
        raw = self.adapter.load_demo_snapshot(HOST / "v24-addon" / "demo-snapshot.json")
        raw["mode"] = "PRODUCTION"
        with self.assertRaises(ValueError):
            self.adapter.project_snapshot(raw)
        raw2 = self.adapter.load_demo_snapshot(HOST / "v24-addon" / "demo-snapshot.json")
        raw2["roles"].append(raw2["roles"][0])
        with self.assertRaises(ValueError):
            self.adapter.project_snapshot(raw2)

    def test_asset_allowlist_is_closed(self):
        self.assertEqual(set(self.adapter.ALLOWED_ASSETS), {"v24-panel.mjs", "v24-phone-integration.mjs"})
        self.assertNotIn("server.py", self.adapter.ALLOWED_ASSETS)
        self.assertNotIn("../demo-snapshot.json", self.adapter.ALLOWED_ASSETS)

    def test_patched_phone_keeps_original_surfaces_and_adds_slot(self):
        html = (HOST / "phone.html").read_text(encoding="utf-8")
        for marker in (
            'id="room-roster"',
            'id="tabbar"',
            'id="v24-addon-slot"',
            'id="tntstar-phone-bells"',
            'v24-phone-integration.mjs',
            'tntstar:v24-refresh',
        ):
            self.assertIn(marker, html)
        self.assertLess(html.index('id="v24-addon-slot"'), html.index('id="view"'))

    def test_public_copy_uses_documented_placeholders(self):
        html = (HOST / "phone.html").read_text(encoding="utf-8")
        server = (HOST / "project-master.py").read_text(encoding="utf-8")
        self.assertIn("example.invalid", html)
        self.assertIn("数字成员", html)
        self.assertIn("<user>", server)
        self.assertIsNone(re.search(r"C:\\Users\\(?!<user>)", server))


if __name__ == "__main__":
    unittest.main(verbosity=2)
