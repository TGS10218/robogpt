#!/usr/bin/env python3
"""Read a completed bag; compare position-range candidates, never certify arrival.

ROS imports are confined to read_bag. The analysis uses only the standard library.
Intervals and stop command offsets are seconds from the first selected topic's
bag record timestamp (not wall-clock seconds or the first header timestamp).
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

NS = 1_000_000_000


@dataclass(frozen=True)
class Sample:
    record_ns: int
    header_ns: int
    names: tuple[str, ...]
    position: tuple[float, ...]  # radians, including on synthetic input


def read_bag(path: Path, topic: str) -> list[Sample]:
    """No node, publisher, bag replay, or hardware connection is created."""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    if path.name == "metadata.yaml":
        path = path.parent
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=str(path), storage_id=""),
        rosbag2_py.ConverterOptions("cdr", "cdr"),
    )
    metadata = {item.name: item for item in reader.get_all_topics_and_types()}
    if topic not in metadata or metadata[topic].type != "sensor_msgs/msg/JointState":
        raise ValueError(f"{topic}: sensor_msgs/msg/JointState topic required")
    reader.set_filter(rosbag2_py.StorageFilter(topics=[topic]))
    msg_type = get_message(metadata[topic].type)
    rows = []
    while reader.has_next():
        _, data, record_ns = reader.read_next()
        msg = deserialize_message(data, msg_type)
        rows.append(
            Sample(
                record_ns,
                msg.header.stamp.sec * NS + msg.header.stamp.nanosec,
                tuple(msg.name),
                tuple(msg.position),
            )
        )
    return rows


def prepare(rows: list[Sample]) -> tuple[list[int], list[int], list[tuple[float, ...]]]:
    """Fail visibly on corrupt clocks/data; never sort away a clock regression."""
    if len(rows) < 2:
        raise ValueError("at least two samples required")
    names = rows[0].names
    if len(names) != 6 or len(set(names)) != 6 or not all(names):
        raise ValueError("six distinct, nonempty arm joint names required")
    positions = []
    for i, row in enumerate(rows):
        if row.record_ns <= 0 or row.header_ns <= 0:
            raise ValueError(f"sample {i}: zero/negative record or header timestamp")
        if i and (row.record_ns <= rows[i - 1].record_ns or row.header_ns <= rows[i - 1].header_ns):
            raise ValueError(f"sample {i}: duplicate/regressing timestamp; input not sorted")
        if len(row.names) != 6 or set(row.names) != set(names) or len(row.position) != 6:
            raise ValueError(f"sample {i}: missing/duplicate/changed joint names or positions")
        if not all(math.isfinite(p) for p in row.position):
            raise ValueError(f"sample {i}: non-finite position")
        mapping = dict(zip(row.names, row.position, strict=True))
        positions.append(tuple(math.degrees(mapping[name]) for name in names))
    return (
        [row.record_ns - rows[0].record_ns for row in rows],
        [row.header_ns - rows[0].header_ns for row in rows],
        positions,
    )


def positive(value: str) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("finite positive number required")
    return number


def intervals(value: str) -> list[tuple[int, int]]:
    result = []
    for part in value.split(","):
        start, end = map(float, part.split(":"))
        if not all(math.isfinite(x) for x in (start, end)) or not 0 <= start < end:
            raise ValueError("interval requires finite 0 <= start < end")
        result.append((round(start * NS), round(end * NS)))
    result.sort()
    if any(b[0] <= a[1] for a, b in zip(result, result[1:], strict=False)):
        raise ValueError("intervals must not overlap or share endpoints")
    return result


def windows(
    times: list[int],
    headers: list[int],
    positions: list[tuple[float, ...]],
    spans: list[tuple[int, int]],
    duration_ns: int,
    max_gap_ns: int,
    min_samples: int,
) -> tuple[list[tuple[int, float]], dict[str, int]]:
    """Range=max_joint(max(position)-min(position)), in degrees.

    Use the last sample at/before t-T, with no interpolation. Thus the observed
    span covers T, with at most max_gap extra. Both clock streams must cover T.
    The entire observed window must fit a single labeled interval. This is
    conservative around label boundaries and no-data periods.
    """
    valid = []
    rejected = {"boundary": 0, "coverage": 0, "gap": 0}
    # Prefix count makes detecting a gap independent of window length.
    gaps = [0]
    for i in range(1, len(times)):
        bad = times[i] - times[i - 1] > max_gap_ns
        bad |= headers[i] - headers[i - 1] > max_gap_ns
        gaps.append(gaps[-1] + int(bad))
    for start, end in spans:
        for right in range(bisect.bisect_left(times, start), bisect.bisect_right(times, end)):
            left = bisect.bisect_right(times, times[right] - duration_ns) - 1
            if left < 0 or times[left] < start:
                rejected["boundary"] += 1
                continue
            if right - left + 1 < min_samples or headers[right] - headers[left] < duration_ns:
                rejected["coverage"] += 1
                continue
            if gaps[right] != gaps[left]:
                rejected["gap"] += 1
                continue
            columns = zip(*positions[left : right + 1], strict=True)
            change = max(max(column) - min(column) for column in columns)
            valid.append((times[right], change))
    return valid, rejected


def summarize(values: list[tuple[int, float]], rejected: dict[str, int]) -> dict:
    ordered = sorted(value for _, value in values)
    return {
        "valid_windows": len(ordered),
        "rejected_windows": rejected,
        "range_min_deg": ordered[0] if ordered else None,
        "range_p01_deg": ordered[max(0, math.ceil(len(ordered) * 0.01) - 1)] if ordered else None,
        "range_max_deg": ordered[-1] if ordered else None,
    }


def analyze(
    rows: list[Sample],
    labels: dict[str, list[tuple[int, int]]],
    durations: list[float],
    expected_hz: float,
    max_gap_s: float,
    stop_at_s: float | None = None,
    delta_deg: float | None = None,
) -> dict:
    times, headers, positions = prepare(rows)
    if not durations or any(not math.isfinite(x) or x <= 0 for x in durations):
        raise ValueError("finite positive durations required")
    if not all(math.isfinite(x) and x > 0 for x in (expected_hz, max_gap_s)):
        raise ValueError("finite positive expected_hz/max_gap_s required")
    if delta_deg is not None and (not math.isfinite(delta_deg) or delta_deg <= 0):
        raise ValueError("finite positive delta_deg required")
    if not labels.get("static") or not labels.get("slow"):
        raise ValueError("static and slow intervals required")
    all_spans = sorted(span for spans in labels.values() for span in spans)
    if any(not 0 <= start < end <= times[-1] for start, end in all_spans):
        raise ValueError("interval outside selected topic recording")
    if any(b[0] <= a[1] for a, b in zip(all_spans, all_spans[1:], strict=False)):
        raise ValueError("labels must not overlap or share endpoints")
    if stop_at_s is not None and (
        not math.isfinite(stop_at_s) or not 0 <= stop_at_s < times[-1] / NS
    ):
        raise ValueError("stop-at must be inside selected topic recording")
    candidates = []
    for duration in durations:
        duration_ns = round(duration * NS)
        if duration_ns < 1 or round(max_gap_s * NS) < 1:
            raise ValueError("duration and max-gap must be at least one nanosecond")
        # Count is supplemental to time span and gap checks, not a heartbeat.
        n_min = max(2, math.ceil(duration * expected_hz * 0.9) + 1)
        groups = {}
        summaries = {}
        for label, spans in labels.items():
            values = []
            rejected = {"boundary": 0, "coverage": 0, "gap": 0}
            counts = []
            for span in spans:
                part, skipped = windows(
                    times, headers, positions, [span], duration_ns, round(max_gap_s * NS), n_min
                )
                values.extend(part)
                counts.append(len(part))
                for reason, count in skipped.items():
                    rejected[reason] += count
            groups[label] = values
            summaries[label] = summarize(values, rejected)
            summaries[label]["per_interval_valid_windows"] = counts
        complete = all(all(summary["per_interval_valid_windows"]) for summary in summaries.values())
        noise = summaries["static"]["range_max_deg"]
        floor = (
            min(summaries[label]["range_min_deg"] for label in labels if label != "static")
            if complete
            else None
        )
        # A missing motion group cannot produce a comparison or a candidate.
        margin = floor - noise if complete else None
        delta = noise + 0.4 * margin if margin is not None and margin > 0 else None
        evaluation_delta = delta_deg if delta_deg is not None else delta
        candidate = {
            "T_stop_s": duration,
            "N_min": n_min,
            "groups": summaries,
            "margin_deg": margin,
            "candidate_delta_deg": delta,
            "candidate_delta_rad": math.radians(delta) if delta is not None else None,
            "status": "candidate" if delta is not None else "overlap" if complete else "no_data",
            "evaluation_delta_deg": evaluation_delta,
            "evaluation_source": "explicit" if delta_deg is not None else "same_data_candidate",
            "motion_windows_at_or_below_delta": {
                label: sum(value <= evaluation_delta for _, value in values)
                if evaluation_delta is not None
                else None
                for label, values in groups.items()
                if label != "static"
            },
            "static_windows_above_delta": sum(
                value > evaluation_delta for _, value in groups["static"]
            )
            if evaluation_delta is not None
            else None,
        }
        # This is an observed stable-window time, not physical stopping time.
        if stop_at_s is not None:
            stop_ns = round(stop_at_s * NS)
            values, rejected = windows(
                times,
                headers,
                positions,
                [(stop_ns, times[-1])],
                duration_ns,
                round(max_gap_s * NS),
                n_min,
            )
            first = next(
                (t for t, v in values if evaluation_delta is not None and v <= evaluation_delta),
                None,
            )
            candidate["post_stop"] = {
                "first_stable_window_after_command_s": (first - stop_ns) / NS
                if first is not None
                else None,
                "valid_windows": len(values),
                "rejected_windows": rejected,
                "meaning": "observed stability only; not physical stop latency or arrival",
            }
        candidates.append(candidate)
    return {
        "metric": "stop_threshold_candidates",
        "arrival_certified": False,
        "time_origin_record_ns": rows[0].record_ns,
        "time_origin_header_ns": rows[0].header_ns,
        "time_basis": "seconds from first selected topic bag record",
        "joint_names": rows[0].names,
        "samples": len(rows),
        "duration_s": times[-1] / NS,
        "observed_record_hz": (len(rows) - 1) * NS / times[-1],
        "max_record_gap_s": max(b - a for a, b in zip(times, times[1:], strict=False)) / NS,
        "max_header_gap_s": max(b - a for a, b in zip(headers, headers[1:], strict=False)) / NS,
        "expected_hz": expected_hz,
        "max_gap_s": max_gap_s,
        "intervals_s": {key: [(a / NS, b / NS) for a, b in val] for key, val in labels.items()},
        "stop_at_s": stop_at_s,
        "candidates": candidates,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bag", type=Path, required=True)
    parser.add_argument("--topic", default="/dsr01/joint_states")
    parser.add_argument("--static", required=True, help="start:end,start:end seconds")
    parser.add_argument("--slow", required=True, help="known-moving intervals at low speed")
    parser.add_argument("--normal", help="optional known-moving intervals at normal speed")
    parser.add_argument("--stop-at", type=float, help="optional stop command offset in seconds")
    parser.add_argument(
        "--delta-deg", type=positive, help="fixed threshold for a separate validation run"
    )
    parser.add_argument("--expected-hz", type=positive, required=True)
    parser.add_argument(
        "--max-gap", type=positive, required=True, help="analysis gap budget, seconds"
    )
    parser.add_argument(
        "--windows", type=positive, nargs="+", default=[0.1, 0.2, 0.3, 0.5, 0.8, 1.0]
    )
    args = parser.parse_args(argv)
    try:
        labels = {"static": intervals(args.static), "slow": intervals(args.slow)}
        if args.normal:
            labels["normal"] = intervals(args.normal)
        report = analyze(
            read_bag(args.bag, args.topic),
            labels,
            args.windows,
            args.expected_hz,
            args.max_gap,
            args.stop_at,
            args.delta_deg,
        )
        report["topic"] = args.topic
        print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        print(f"analysis failed: {error}", file=sys.stderr)
        return 2
    return 0 if any(row["status"] == "candidate" for row in report["candidates"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
