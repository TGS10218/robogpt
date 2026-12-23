#!/usr/bin/env python3
"""Read-only queue 31 observer, using cached GET /api/robot at a target 50 Hz.

State 6 = EMERGENCY_STOP; state 3 = SAFE_OFF. Never calls the DSR service,
moves the arm, stops ROS, resets safety, or certifies physical stopping time.
Python 3.12 standard library only. A~D procedures remain operator-owned.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

STATE_NAMES = {
    0: "INITIALIZING",
    1: "STANDBY",
    2: "MOVING",
    3: "SAFE_OFF",
    4: "TEACHING",
    5: "SAFE_STOP",
    6: "EMERGENCY_STOP",
    7: "HOMMING",
    8: "RECOVERY",
    9: "SAFE_STOP2",
    10: "SAFE_OFF2",
    15: "NOT_READY",
}
CASES = {
    "A": "E-Stop만: 체결·상태 조회·60초 알람·해제/펜던트 복구",
    "B": "ROS 종료만: SIGINT·알람·재기동",
    "C": "E-Stop 후 ROS 종료: 튜터 입회",
    "D": "E-Stop 해제 후 ROS 복구: 튜터 사전 허용",
}
PERIOD_S = 0.020
MAX_BYTES = 1_048_576


class MeasurementError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def clock_domain() -> str | None:
    """Linux boot identity + monotonic implementation; not a wall-clock timestamp."""
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        return None
    implementation = time.get_clock_info("monotonic").implementation
    return hashlib.sha256((boot + "|" + implementation).encode()).hexdigest()[:24]


class CachedRobotApi:
    def __init__(self, base_url: str, token: str, timeout_s: float):
        parsed = urllib.parse.urlsplit(base_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
            or any(ord(c) < 33 for c in base_url)
        ):
            raise MeasurementError("base URL must be an http(s) origin")
        if not token or not token.isascii() or any(ord(c) < 33 for c in token):
            raise MeasurementError("set ROKEY_VIEW_TOKEN or ROKEY_OPERATOR_TOKEN")
        header = "X-View-Token" if os.environ.get("ROKEY_VIEW_TOKEN") else "X-Operator-Token"
        self.request = urllib.request.Request(
            base_url.rstrip("/") + "/api/robot",
            headers={header: token, "Accept": "application/json"},
            method="GET",
        )
        self.timeout_s = timeout_s
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def read(self):
        try:
            with self.opener.open(self.request, timeout=self.timeout_s) as response:
                status, raw = response.status, response.read(MAX_BYTES + 1)
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read(MAX_BYTES + 1)
            exc.close()
        except (OSError, urllib.error.URLError) as exc:
            raise MeasurementError(f"GET transport error: {type(exc).__name__}") from exc
        if status != 200:
            raise MeasurementError(f"GET /api/robot: HTTP {status}")
        if len(raw) > MAX_BYTES:
            raise MeasurementError("robot response exceeds 1 MiB")
        try:
            payload = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise MeasurementError("robot response is not JSON") from exc
        if not isinstance(payload, dict):
            raise MeasurementError("robot response must be an object")
        return payload


def classify_snapshot(snapshot: dict[str, Any], max_age_s: float, received_utc: str):
    state = snapshot.get("robot_state")
    revision = snapshot.get("revision")
    if state is not None and type(state) is not int:
        raise MeasurementError("robot_state must be an integer or null")
    if type(revision) is not int or revision < 0:
        raise MeasurementError("invalid snapshot revision")
    if snapshot.get("link") not in {"connected", "disconnected", "stale", "error"}:
        raise MeasurementError("invalid robot link")
    observed_at = snapshot.get("observed_at")
    age_ms = None
    if observed_at is not None:
        try:
            observed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
            if observed.tzinfo is None:
                raise ValueError("timezone missing")
            age_ms = (datetime.fromisoformat(received_utc) - observed).total_seconds() * 1000.0
        except (TypeError, AttributeError, ValueError) as exc:
            raise MeasurementError("invalid observed_at") from exc
    fresh = age_ms is not None and -100.0 <= age_ms <= max_age_s * 1000.0
    return {
        "state": state,
        "state_name": STATE_NAMES.get(state, "UNOBSERVED_OR_UNKNOWN"),
        "revision": revision,
        "observed_at": observed_at,
        "link": snapshot["link"],
        "age_ms": age_ms,
        "fresh": fresh,
        "usable": fresh and snapshot["link"] == "connected" and state in STATE_NAMES,
    }


def collect(api, duration_s: float, max_age_s: float, sink):
    start = time.monotonic()
    next_poll = start
    rows = []
    last_display = None
    while time.monotonic() - start < duration_s:
        delay = next_poll - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        requested_ns = time.monotonic_ns()
        row = {"type": "sample", "sequence": len(rows) + 1, "request_monotonic_ns": requested_ns}
        try:
            snapshot = api.read()
            row["receive_monotonic_ns"] = time.monotonic_ns()
            row["receive_utc"] = datetime.now(UTC).isoformat()
            row["snapshot"] = snapshot
            row.update(classify_snapshot(snapshot, max_age_s, row["receive_utc"]))
            row["error"] = None
        except MeasurementError as exc:
            row["receive_monotonic_ns"] = time.monotonic_ns()
            row["receive_utc"] = datetime.now(UTC).isoformat()
            row["error"] = str(exc)
            row["usable"] = False
        row["rtt_ms"] = (row["receive_monotonic_ns"] - requested_ns) / 1_000_000
        rows.append(row)
        sink(row)
        display = (row.get("link"), row.get("state"), row["error"], row.get("fresh"))
        if display != last_display:
            print(
                f"+{time.monotonic() - start:7.3f}s | link={row.get('link')} | "
                f"state={row.get('state')} {row.get('state_name', '')} | "
                f"fresh={row.get('fresh')} error={row['error']}"
            )
            last_display = display
        if row.get("snapshot", {}).get("motion") == "moving":
            raise MeasurementError(
                "unexpected motion during a no-motion A~D trial; operator stop required"
            )
        next_poll += PERIOD_S
        if next_poll < time.monotonic():
            next_poll = time.monotonic()  # Skip overrun slots; never burst/catch up.
    return rows


def percentile(values, percent):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * percent / 100) - 1)]


def load_marker(path: Path | None, domain: str | None):
    if path is None:
        return None
    try:
        marker = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MeasurementError("button marker file missing or invalid") from exc
    if not isinstance(marker, dict):
        raise MeasurementError("button marker must be an object")
    if (
        marker.get("event") != "button_pressed"
        or marker.get("source") not in {"external_button_edge", "operator_keypress"}
        or domain is None
        or marker.get("clock_domain") != domain
        or type(marker.get("monotonic_ns")) is not int
        or marker["monotonic_ns"] <= 0
        or type(marker.get("uncertainty_ms")) not in {int, float}
        or not math.isfinite(marker["uncertainty_ms"])
        or marker["uncertainty_ms"] < 0
        or not isinstance(marker.get("evidence"), str)
        or not marker["evidence"].strip()
    ):
        raise MeasurementError(
            "marker requires same clock domain, source, uncertainty and evidence"
        )
    return marker


def analyze(rows, marker=None):
    unique = []
    transitions = []
    duplicates = 0
    regressions = 0
    inconsistent = 0
    last_key = None
    last_state = None
    last_revision = None
    baseline = None
    previous = None
    previous_poll = None
    target = None
    for row in rows:
        if row.get("error"):
            continue
        key = (row["revision"], row["observed_at"])
        if last_revision is not None and row["revision"] < last_revision:
            regressions += 1
            baseline, previous, previous_poll = None, None, None  # Never bridge a node restart.
        if key == last_key:
            duplicates += 1
            if row["state"] != last_state:
                inconsistent += 1
                baseline, previous, previous_poll = None, None, None
            elif row["usable"]:
                previous_poll = row
            continue
        last_key, last_state, last_revision = key, row["state"], row["revision"]
        unique.append(row)
        if not row["usable"]:
            continue
        if previous is None or row["state"] != previous["state"]:
            transitions.append(
                {
                    "sequence": row["sequence"],
                    "receive_utc": row["receive_utc"],
                    "monotonic_ns": row["receive_monotonic_ns"],
                    "state": row["state"],
                    "state_name": row["state_name"],
                    "link": row["link"],
                }
            )
        if row["state"] == 1 and baseline is None:
            baseline = row
        if row["state"] == 6 and baseline is not None and target is None:
            target = (baseline, previous_poll, row)
        previous = row
        previous_poll = row
    starts = [r["request_monotonic_ns"] for r in rows]
    periods = [(b - a) / 1_000_000 for a, b in pairwise(starts)]
    fresh_times = [r["receive_monotonic_ns"] for r in unique if r["usable"]]
    intervals = [(b - a) / 1_000_000 for a, b in pairwise(fresh_times)]
    period_mean = sum(periods) / len(periods) if periods else None
    result = {
        "sample_count": len(rows),
        "http_errors": sum(bool(r.get("error")) for r in rows),
        "unique_snapshots": len(unique),
        "duplicate_snapshots": duplicates,
        "unusable_samples": sum(not r.get("usable", False) for r in rows),
        "revision_regressions": regressions,
        "inconsistent_cache_samples": inconsistent,
        "target_poll_hz": 50.0,
        "actual_poll_hz": 1000.0 / period_mean if period_mean and period_mean > 0 else None,
        "nonpositive_poll_intervals": sum(value <= 0 for value in periods),
        "poll_period_p95_ms": percentile(periods, 95),
        "poll_period_max_ms": max(periods) if periods else None,
        "http_rtt_p95_ms": percentile([r["rtt_ms"] for r in rows], 95),
        "unique_snapshot_interval_p95_ms": percentile(intervals, 95),
        "connected_standby_then_emergency_seen": target is not None,
        "continuous_usable_trace_to_emergency": False,
        "transitions": transitions,
        "last_non6_to_first6_receive_interval_ms": None,
        "reference_to_first6_ms": None,
        "button_to_web_visible_interval_ms": None,
        "physical_stopping_time_ms": None,
        "a_to_d_acceptance": "NOT_ASSESSED",
    }
    if target:
        baseline, prior, first6 = target
        result["continuous_usable_trace_to_emergency"] = all(
            row.get("usable", False)
            for row in rows
            if baseline["sequence"] <= row["sequence"] <= first6["sequence"]
        )
        if prior is not None and prior["state"] != 6:
            result["last_non6_to_first6_receive_interval_ms"] = (
                first6["receive_monotonic_ns"] - prior["receive_monotonic_ns"]
            ) / 1_000_000
        if marker is not None:
            if (
                not baseline["receive_monotonic_ns"]
                <= marker["monotonic_ns"]
                <= first6["receive_monotonic_ns"]
            ):
                raise MeasurementError(
                    "button marker is outside the observed baseline-to-6 interval"
                )
            delta = (first6["receive_monotonic_ns"] - marker["monotonic_ns"]) / 1_000_000
            result["reference_to_first6_ms"] = delta
            if marker["source"] == "external_button_edge":
                uncertainty = marker["uncertainty_ms"]
                result["button_to_web_visible_interval_ms"] = [
                    max(0.0, delta - uncertainty),
                    delta + uncertainty,
                ]
    return result


def md_cell(value):
    return str(value).replace("|", r"\|").replace("\n", " ").replace("\r", " ")


def render_report(args, summary, raw_path: Path, metadata, marker, error):
    lines = [
        "# E-Stop 가시성 시험 A~D — 관측 보고서",
        "",
        "> 합성 dry-run"
        if args.dry_run
        else "> 실기 관측 수집. 판정·물리 정지시간은 별도 증적 필요.",
        "",
        "| 항목 | 기록 |",
        "| --- | --- |",
        f"| UTC 시작 | {metadata['started_utc']} |",
        f"| 작업자 / 승인자 | {md_cell(args.operator_name)} / {md_cell(args.approved_by)} |",
        f"| 수집 대상 시험 | {args.case} |",
        f"| 배포 소스 ref(작업자 입력) | {md_cell(args.source_ref)} |",
        f"| 계측 스크립트 SHA-256 | {metadata['script_sha256']} |",
        f"| ROS_DOMAIN_ID(환경 기록) | {md_cell(metadata['ros_domain_id'])} |",
        f"| 시계 도메인 | {metadata['clock_domain']} |",
        f"| 수집 오류 | {md_cell(error or '없음')} |",
        "",
        "## 자동 수집 결과",
        "",
        "| 관측량 | 값 |",
        "| --- | --- |",
    ]
    for key, value in summary.items():
        if key != "transitions":
            lines.append(f"| {key} | {md_cell(json.dumps(value, ensure_ascii=False))} |")
    lines += [
        "",
        "50 Hz는 HTTP 캐시 조회 목표다. 실제 드라이버 robot_state 취득 주기는 이 로그만으로",
        "확정할 수 없다. snapshot revision/observed_at 갱신도 그 필드만의 취득시각을 뜻하지 않는다.",
        "중복·stale·null·연결 단절은 E-Stop 전이 증거로 세지 않는다.",
        "",
        "last_non6_to_first6는 수신 표본 간격이며 물리 버튼→제어기 반응시간의 상한이 아니다.",
        "동일 시계의 외부 버튼 엣지와 오차 범위가 있으면 button_to_web_visible_interval_ms는",
        "그 엣지부터 첫 HTTP 관측 수신까지의 구간을 뜻한다. 브레이크 체결·관절 정지·STO 시간은 아니다.",
        "operator_keypress는 사람 반응 지연을 포함하므로 물리 버튼 지연으로 승격하지 않는다.",
        "",
        "## 연결 유지 중 관측된 상태 전이",
        "",
        "| 표본 # | UTC 수신 | link | robot_state |",
        "| ---: | --- | --- | --- |",
    ]
    for row in summary["transitions"]:
        lines.append(
            f"| {row['sequence']} | {row['receive_utc']} | {row['link']} | "
            f"{row['state']} {row['state_name']} |"
        )
    if not summary["transitions"]:
        lines.append("| — | 미관측 | — | — |")
    lines += [
        "",
        "## 0907 §4 원문 증적 표 — 시험마다 한 줄",
        "",
        "터미널 A=bringup, B=rosout/error, C=get_robot_state/복구 서비스 원문이다.",
        "아래 A~D 시험명과 터미널 A/B/C를 혼동하지 않는다.",
        "",
        "| 시험 | 시각·절차 | 터미널 A/B/C 원문 | 펜던트 알람·사진 | 웹 원문 | 판정 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for case, description in CASES.items():
        selected = case == args.case
        lines.append(
            f"| {case} | {description}; "
            f"{metadata['started_utc'] if selected else '미실행'} | "
            f"{md_cell(args.terminal_evidence) if selected else '미첨부'} | "
            f"{md_cell(args.pendant_evidence) if selected else '미첨부'} | "
            f"{raw_path.name if selected else '미첨부'} | "
            f"{'합성·인수 제외' if args.dry_run and selected else '사람 판정 대기' if selected else '미실행'} |"
        )
    lines += [
        "",
        "## 수동으로 보완할 증적",
        "",
        "- A: 체결 전/10초 뒤 상태, 60초 뒤 알람, 해제·펜던트 복구 후 상태.",
        "- B: SIGINT 시각과 3014/7122의 코드·param 원문, 재기동 기록.",
        "- C: 튜터 입회 기록, E-Stop 뒤 SIGINT 시각과 7122/param 원문.",
        "- D: 튜터 허용 기록, 복구 서비스 응답 원문과 실제 STANDBY(1), 알람 소멸.",
        "- raw JSONL의 시각과 펜던트 영상/사진·터미널 로그의 시계 대응.",
        "- 실기 승인·최종 판정·v1.0.0 태그는 이 러너가 작성하거나 실행하지 않는다.",
        "",
        "## 버튼 시각 참조",
        "",
        "버튼 참조 없음 — 물리 입력 지연 미측정."
        if marker is None
        else "~~~json\n" + json.dumps(marker, ensure_ascii=False, indent=2) + "\n~~~",
        "",
        f"원시 HTTP 관측: [{raw_path.name}]({raw_path.name}).",
        "",
    ]
    return "\n".join(lines)


def synthetic_rows():
    """20 ms requests / 100 ms distinct source snapshots; one 1 -> 6 transition."""
    rows = []
    base_ns = 10_000_000_000
    for i in range(11):
        index = i // 5
        state = 1 if index == 0 else 6
        received = base_ns + i * 20_000_000 + 1_000_000
        row = {
            "type": "sample",
            "sequence": i + 1,
            "request_monotonic_ns": received - 1_000_000,
            "receive_monotonic_ns": received,
            "receive_utc": "2026-09-10T00:00:00+00:00",
            "rtt_ms": 1.0,
            "state": state,
            "state_name": STATE_NAMES[state],
            "revision": index + 1,
            "observed_at": f"2026-09-10T00:00:00.{index:01d}00+00:00",
            "link": "connected",
            "age_ms": (i % 5) * 20,
            "fresh": True,
            "usable": True,
            "error": None,
        }
        row["snapshot"] = {
            "robot_state": state,
            "link": "connected",
            "motion": "idle",
            "revision": row["revision"],
            "observed_at": row["observed_at"],
            "tcp_mm_deg": None,
            "joints_deg": None,
            "detail": "SYNTHETIC",
        }
        rows.append(row)
    return rows


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--observe", action="store_true", help="read HTTP cache only; never actuate")
    mode.add_argument("--clock-info", action="store_true")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--case", choices=CASES, default="A")
    p.add_argument("--duration-s", type=float, default=90.0)
    p.add_argument("--http-timeout-s", type=float, default=0.5)
    p.add_argument("--max-age-s", type=float, default=2.0)
    p.add_argument("--operator-name")
    p.add_argument("--approved-by")
    p.add_argument("--source-ref", default="UNRECORDED")
    p.add_argument(
        "--button-marker", type=Path, help="external recorder JSON, read after collection"
    )
    p.add_argument("--terminal-evidence", default="미첨부")
    p.add_argument("--pendant-evidence", default="미첨부")
    p.add_argument("--output-prefix", type=Path)
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.clock_info:
        print(
            json.dumps(
                {"clock_domain": clock_domain(), "monotonic_ns": time.monotonic_ns()}, indent=2
            )
        )
        return 0
    for key in ("duration_s", "http_timeout_s", "max_age_s"):
        value = getattr(args, key)
        if not math.isfinite(value) or value <= 0:
            p.error(f"{key} must be finite and positive")
    if args.observe and (not args.operator_name or not args.approved_by):
        p.error("--observe requires --operator-name and --approved-by for the trial record")
    if args.dry_run:
        args.operator_name, args.approved_by, args.source_ref = (
            "SIMULATED",
            "NOT_APPLICABLE",
            "SYNTHETIC",
        )
        if args.button_marker:
            p.error("--dry-run does not accept real button evidence")
    prefix = args.output_prefix or Path("config/local") / (
        "estop-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    )
    raw_path, report_path = Path(str(prefix) + ".jsonl"), Path(str(prefix) + ".md")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if report_path.exists() or raw_path.exists():
        p.error("output files already exist; choose a new prefix")
    metadata = {
        "type": "metadata",
        "simulated": args.dry_run,
        "started_utc": datetime.now(UTC).isoformat(),
        "clock_domain": "simulation" if args.dry_run else clock_domain(),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "ros_domain_id": os.environ.get("ROS_DOMAIN_ID", "UNRECORDED"),
        "case": args.case,
        "operator_name": args.operator_name,
        "approved_by": args.approved_by,
        "source_ref": args.source_ref,
    }
    rows = []
    error = None
    marker = None
    fd = os.open(raw_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as raw:

        def sink(row):
            raw.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            raw.flush()
            if row.get("type") == "sample":
                rows.append(row)

        sink(metadata)
        try:
            if args.dry_run:
                print("DRY RUN — 합성 입력, 네트워크·로봇 연결 0")
                for row in synthetic_rows():
                    sink(row)
            else:
                token = os.environ.get("ROKEY_VIEW_TOKEN") or os.environ.get(
                    "ROKEY_OPERATOR_TOKEN", ""
                )
                api = CachedRobotApi(args.base_url, token, args.http_timeout_s)
                collect(api, args.duration_s, args.max_age_s, sink)
                marker = load_marker(args.button_marker, metadata["clock_domain"])
        except (MeasurementError, OSError, ValueError, KeyboardInterrupt) as exc:
            error = str(exc) if isinstance(exc, MeasurementError) else type(exc).__name__
        try:
            summary = analyze(rows, marker)
        except MeasurementError as exc:
            error = str(exc)
            summary = analyze(rows)
        sink({"type": "summary", "summary": summary, "error": error, "marker": marker})
    report = render_report(args, summary, raw_path, metadata, marker, error)
    fd = os.open(report_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(report)
    print(json.dumps(summary, ensure_ascii=False))
    print(f"원시 기록: {raw_path}\n보고서: {report_path}")
    usable = any(r.get("usable") for r in rows)
    return 0 if error is None and usable else 2  # Collection status, NOT safety acceptance.


if __name__ == "__main__":
    raise SystemExit(main())
