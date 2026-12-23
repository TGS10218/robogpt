"""Web → fake worker → WS loopback. Hardware and live ROS are not on this path."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify_bridge_loopback.py"


def test_bridge_loopback_script_passes() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        check=False,
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert report["ok"] is True
    cases = {case["name"]: case for case in report["cases"]}
    happy = cases["happy_pnp_ws"]
    assert happy["http_202"] == 202
    assert happy["saw_done"] is True
    assert happy["saw_plan"] is True
    assert happy["saw_lift"] is True
    assert happy["final_status"] == "running"
    assert happy["busy_code"] == "pnp_busy"
    assert happy["done_ws_ms"] is not None
    stale = cases["stale_command_503_ws_held"]
    assert stale["command_code"] == "telemetry_stale"
    assert stale["socket_held"] is True
    assert stale["pnp_left_runtime_idle"] is True
    assert cases["ttl_unwired_no_202"]["code"] == "pnp_unwired"
    assert cases["mjpeg_drop_oldest"]["latest_sequence"] == 5
