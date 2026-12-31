from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1]
HOST = BUILD / "host"
TESTS = BUILD / "tests"


def run(name, args, cwd, env=None):
    e = os.environ.copy()
    if env:
        e.update(env)
    p = subprocess.run(args, cwd=str(cwd), env=e, text=True, encoding="utf-8", errors="replace", capture_output=True)
    print(f"\n===== {name} | exit={p.returncode} =====")
    if p.stdout:
        print(p.stdout.rstrip())
    if p.stderr:
        print(p.stderr.rstrip())
    if p.returncode:
        raise SystemExit(p.returncode)


if __name__ == "__main__":
    py = sys.executable
    run("node: HQ addon panel tests (8)", ["node", "--test", "test_panel.mjs"], TESTS)
    run("python: host adapter/redaction tests", [py, "test_host_snapshot.py"], TESTS)
    run("python: patched Flask routes tests", [py, "test_flask_routes.py"], TESTS)
    run("node: syntax check panel", ["node", "--check", "v24-panel.mjs"], HOST / "v24-addon")
    run("node: syntax check integration", ["node", "--check", "v24-phone-integration.mjs"], HOST / "v24-addon")
    run("python: syntax check host server", [py, "-m", "py_compile", "project-master.py", "v24_host_adapter.py"], HOST)
    print("\nALL_TESTS_PASS")
