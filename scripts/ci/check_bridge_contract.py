#!/usr/bin/env python3
"""shared/ bridge files name the same enums. Stdlib only — no PyYAML, no jsonschema."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TYPES = ROOT / "shared" / "types.ts"
BRIDGE_TS = ROOT / "shared" / "bridge-types.ts"
SCHEMA = ROOT / "shared" / "bridge.schema.json"
OPENAPI = ROOT / "shared" / "openapi.yaml"
BRIDGE_OPS = ROOT / "src" / "rokey_p2" / "api" / "bridge_ops.py"
APP = ROOT / "src" / "rokey_p2" / "api" / "app.py"
TELEMETRY_PY = ROOT / "src" / "rokey_p2" / "api" / "telemetry.py"
TELEMETRY_TS = ROOT / "web" / "frontend" / "lib" / "telemetry.ts"


def _const_list(text: str, name: str) -> list[str]:
    block = text.split(f"export const {name}", 1)[1].split("] as const", 1)[0]
    return re.findall(r'"([^"]+)"', block)


def _schema_enum(schema: dict, def_name: str, field: str) -> list[str]:
    return list(schema["$defs"][def_name]["properties"][field]["enum"])


def main() -> int:
    types = TYPES.read_text(encoding="utf-8")
    bridge = BRIDGE_TS.read_text(encoding="utf-8")
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    openapi = OPENAPI.read_text(encoding="utf-8")

    link = _const_list(types, "ROBOT_LINK_STATUSES")
    motion = _const_list(types, "ROBOT_MOTION_STATUSES")
    runtime = _const_list(types, "RUNTIME_STATUSES")
    if link != _schema_enum(schema, "RobotSnapshot", "link"):
        print("link enum drift: types.ts vs bridge.schema.json", file=sys.stderr)
        return 1
    if motion != _schema_enum(schema, "RobotSnapshot", "motion"):
        print("motion enum drift", file=sys.stderr)
        return 1
    if runtime != _schema_enum(schema, "RuntimeSnapshot", "status"):
        print("runtime status enum drift", file=sys.stderr)
        return 1
    for value in link:
        if f"enum: [{', '.join(link)}]" not in openapi and value not in openapi:
            print(f"openapi missing link value {value}", file=sys.stderr)
            return 1
    if "ok" in link:
        print("robot.link must not include ok", file=sys.stderr)
        return 1
    if "TELEMETRY_INTERVAL_SECONDS = 0.5" not in bridge:
        print("bridge-types.ts lost 0.5 s cadence", file=sys.stderr)
        return 1
    if "TELEMETRY_CLOSE_POLICY_VIOLATION = 1008" not in bridge:
        print("bridge-types.ts lost close 1008", file=sys.stderr)
        return 1
    if '"ok"' in json.dumps(schema["$defs"]["RobotSnapshot"]["properties"]["link"]):
        print("schema must not allow link=ok", file=sys.stderr)
        return 1
    telemetry_py = TELEMETRY_PY.read_text(encoding="utf-8")
    if "TELEMETRY_INTERVAL_SECONDS = 0.5" not in telemetry_py:
        print("api/telemetry.py cadence drifted from bridge-types.ts", file=sys.stderr)
        return 1
    ops = _const_list(bridge, "FORBIDDEN_BRIDGE_OPS")
    if not ops:
        print("FORBIDDEN_BRIDGE_OPS missing from bridge-types.ts", file=sys.stderr)
        return 1
    bridge_ops = BRIDGE_OPS.read_text(encoding="utf-8")
    app = APP.read_text(encoding="utf-8")
    telemetry_ts = TELEMETRY_TS.read_text(encoding="utf-8")
    for op in ops:
        if f'"{op}"' not in bridge_ops:
            print(f"bridge_ops.py missing forbidden op {op}", file=sys.stderr)
            return 1
    if "payload_carries_forbidden_bridge_ops" not in app:
        print("app.py does not guard forbidden client frames", file=sys.stderr)
        return 1
    if "FORBIDDEN_BRIDGE_OPS" not in telemetry_ts:
        print("telemetry.ts parser does not drop forbidden ops", file=sys.stderr)
        return 1
    if "/api/camera/snapshot" in app and "/api/camera/snapshot" not in openapi:
        print("GET /api/camera/snapshot is implemented without openapi.yaml", file=sys.stderr)
        return 1
    print("ok: bridge contract files agree")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
