"""Synthetic observations only; no robot, ROS installation, or recorded field data."""

import importlib.util
import json
import math
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/measure/analyze_stop_threshold.py"
spec = importlib.util.spec_from_file_location("analyze_stop_threshold", SCRIPT)
stop = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = stop
spec.loader.exec_module(stop)
NAMES = tuple(f"joint_{i}" for i in range(6))
ORIGIN = 1_780_000_000 * stop.NS


def sample(t, degrees=0.0):
    return stop.Sample(
        ORIGIN + round(t * stop.NS),
        ORIGIN + 2 * stop.NS + round(t * stop.NS),
        NAMES,
        (math.radians(degrees), 0.0, 0.0, 0.0, 0.0, 0.0),
    )


def trajectory():
    # Stationary 0..1 s, low-speed 1..3 s, stationary 3..4 s.
    return [sample(i / 100, max(0, min(i / 100 - 1, 2)) * 0.1) for i in range(401)]


def report(rows=None, **kwargs):
    return stop.analyze(
        trajectory() if rows is None else rows,
        kwargs.pop("labels", {"static": stop.intervals("0:1"), "slow": stop.intervals("1.1:2.9")}),
        kwargs.pop("durations", [0.5]),
        kwargs.pop("expected_hz", 100),
        kwargs.pop("max_gap_s", 0.03),
        **kwargs,
    )


def test_candidates_use_position_ranges_and_do_not_certify_arrival():
    result = report(stop_at_s=3)
    candidate = result["candidates"][0]
    assert result["arrival_certified"] is False
    assert result["time_origin_record_ns"] == ORIGIN
    assert result["time_origin_header_ns"] == ORIGIN + 2 * stop.NS
    assert candidate["margin_deg"] == pytest.approx(0.05)
    assert candidate["candidate_delta_deg"] == pytest.approx(0.02)
    assert candidate["motion_windows_at_or_below_delta"]["slow"] == 0
    assert candidate["post_stop"]["first_stable_window_after_command_s"] == 0.5


def test_entire_window_must_be_within_one_label():
    times, headers, positions = stop.prepare(trajectory())
    values, rejected = stop.windows(
        times, headers, positions, stop.intervals("1.1:2"), 500_000_000, 30_000_000, 46
    )
    assert values[0][0] == 1_600_000_000
    assert rejected["boundary"] == 50


def test_no_interpolation_or_one_sample_stability_after_gap():
    rows = [sample(i / 100) for i in range(101)] + [sample(3), sample(3.01)]
    times, headers, positions = stop.prepare(rows)
    values, rejected = stop.windows(
        times, headers, positions, stop.intervals("2:3.01"), 500_000_000, 30_000_000, 2
    )
    assert values == []
    assert sum(rejected.values()) == 2


def test_enough_samples_does_not_hide_a_gap():
    rows = [sample(i / 1000) for i in range(51)] + [sample(0.5)]
    times, headers, positions = stop.prepare(rows)
    values, rejected = stop.windows(
        times, headers, positions, [(0, 500_000_000)], 500_000_000, 30_000_000, 46
    )
    assert values == []
    assert rejected["gap"] == 1


def test_no_invented_post_stop_result_when_publication_ends():
    rows = trajectory()[:306]
    candidate = report(rows, stop_at_s=3)["candidates"][0]
    assert candidate["status"] == "candidate"
    assert candidate["post_stop"]["first_stable_window_after_command_s"] is None
    assert candidate["post_stop"]["valid_windows"] == 0


@pytest.mark.parametrize("field", ["header_ns", "record_ns"])
@pytest.mark.parametrize("offset", [0, -1])
def test_duplicate_and_backward_clocks_are_not_sorted_away(field, offset):
    rows = trajectory()
    rows[10] = replace(rows[10], **{field: getattr(rows[9], field) + offset})
    with pytest.raises(ValueError, match="duplicate/regressing"):
        report(rows)


def test_name_order_is_normalized():
    rows = trajectory()
    rows[50] = replace(rows[50], names=NAMES[::-1], position=rows[50].position[::-1])
    assert report(rows) == report()


@pytest.mark.parametrize(
    "change",
    [
        {"names": NAMES[:-1]},
        {"names": ("joint_0",) * 6},
        {"position": (0.0,) * 5},
        {"position": (math.nan,) * 6},
        {"position": (math.inf,) * 6},
        {"header_ns": 0},
    ],
)
def test_bad_samples_fail_visibly(change):
    rows = trajectory()
    rows[5] = replace(rows[5], **change)
    with pytest.raises(ValueError):
        report(rows)


def test_every_static_posture_needs_a_complete_window():
    result = report(
        labels={"static": stop.intervals("0:0.1,3:4"), "slow": stop.intervals("1.1:2.9")}
    )
    assert result["candidates"][0]["status"] == "no_data"
    assert result["candidates"][0]["candidate_delta_deg"] is None


def test_all_motion_windows_missing_does_not_crash_or_emit_candidate():
    result = report(labels={"static": stop.intervals("0:1"), "slow": stop.intervals("1.1:1.2")})
    assert result["candidates"][0]["status"] == "no_data"


def test_constant_motion_label_yields_overlap_not_a_threshold():
    result = report([sample(i / 100) for i in range(401)])
    assert result["candidates"][0]["status"] == "overlap"
    assert result["candidates"][0]["candidate_delta_deg"] is None


def test_fixed_threshold_exposes_false_stability_on_validation_data():
    result = report(delta_deg=0.1)["candidates"][0]
    assert result["evaluation_source"] == "explicit"
    assert result["evaluation_delta_deg"] == 0.1
    assert result["motion_windows_at_or_below_delta"]["slow"] > 0
    assert result["static_windows_above_delta"] == 0


def test_minimum_is_preserved_even_if_p01_hides_an_outlier():
    result = stop.summarize([(i, 0 if i == 0 else 1) for i in range(1000)], {})
    assert result["range_min_deg"] == 0
    assert result["range_p01_deg"] == 1


def test_fifty_hz_and_irregular_samples_are_supported_with_explicit_budgets():
    rows = trajectory()[::2]
    rows = [row for i, row in enumerate(rows) if i % 13 != 5]
    result = report(rows, expected_hz=50, max_gap_s=0.05)
    assert result["candidates"][0]["status"] == "candidate"


@pytest.mark.parametrize("value", ["nan:1", "0:inf", "-1:2", "2:1", "0:1,0.5:2"])
def test_invalid_intervals(value):
    with pytest.raises(ValueError):
        stop.intervals(value)


def test_overlapping_labels_fail():
    with pytest.raises(ValueError, match="overlap"):
        report(labels={"static": stop.intervals("0:2"), "slow": stop.intervals("1:3")})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 0, -1])
def test_invalid_analysis_settings(value):
    with pytest.raises(ValueError):
        report(expected_hz=value)


def test_cli_json_and_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(stop, "read_bag", lambda *_: trajectory())
    args = [
        "--bag",
        "synthetic",
        "--static",
        "0:1",
        "--slow",
        "1.1:2.9",
        "--expected-hz",
        "100",
        "--max-gap",
        "0.03",
    ]
    assert stop.main(args) == 0
    assert json.loads(capsys.readouterr().out)["arrival_certified"] is False
    monkeypatch.setattr(stop, "read_bag", lambda *_: [sample(i / 100) for i in range(401)])
    assert stop.main(args) == 1
    assert json.loads(capsys.readouterr().out)["candidates"][0]["status"] == "overlap"
    monkeypatch.setattr(stop, "read_bag", lambda *_: [])
    assert stop.main(args) == 2
    assert "analysis failed" in capsys.readouterr().err


def test_reader_wiring_uses_record_and_header_without_ros_runtime(monkeypatch, tmp_path):
    calls = {}

    class Reader:
        def open(self, storage, converter):
            calls["uri"] = storage.uri

        def get_all_topics_and_types(self):
            return [SimpleNamespace(name="/dsr01/joint_states", type="sensor_msgs/msg/JointState")]

        def set_filter(self, topic_filter):
            calls["topics"] = topic_filter.topics

        def has_next(self):
            return not calls.get("read")

        def read_next(self):
            calls["read"] = True
            return "/dsr01/joint_states", b"fake", ORIGIN

    msg = SimpleNamespace(
        header=SimpleNamespace(stamp=SimpleNamespace(sec=123, nanosec=456)),
        name=NAMES,
        position=[0.0] * 6,
    )
    monkeypatch.setitem(
        sys.modules,
        "rosbag2_py",
        SimpleNamespace(
            SequentialReader=Reader,
            StorageOptions=SimpleNamespace,
            ConverterOptions=lambda *_: None,
            StorageFilter=SimpleNamespace,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "rclpy.serialization",
        SimpleNamespace(
            deserialize_message=lambda *_: msg,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "rosidl_runtime_py.utilities",
        SimpleNamespace(
            get_message=lambda _: object,
        ),
    )
    rows = stop.read_bag(tmp_path / "metadata.yaml", "/dsr01/joint_states")
    assert calls["uri"] == str(tmp_path)
    assert calls["topics"] == ["/dsr01/joint_states"]
    assert rows[0].record_ns == ORIGIN
    assert rows[0].header_ns == 123 * stop.NS + 456
