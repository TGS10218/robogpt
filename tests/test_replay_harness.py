"""bag 재생 하네스의 순수 부분 (`scripts/replay_bag.py`, `scripts/dump_golden.py`).

rclpy 는 CI 에 없다. ROS 를 부르는 `run_replay` 는 여기서 호출하지 않는다.
실제 bag 재생은 이 테스트가 대체하지 않는다 — bag 이 마스터 PC 에 복사된 뒤가
첫 실행이다.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COMPARE_SCRIPT = ROOT / "scripts" / "compare_detections.py"


def load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"rokey_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dump = load_script("dump_golden")
replay = load_script("replay_bag")


def load_compare():
    spec = importlib.util.spec_from_file_location("compare_detections", COMPARE_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cmp = load_compare()


def sample_detection(**overrides: object) -> dict:
    body: dict = {
        "detection_id": "1756800000.123456789:0",
        "label": "hammer",
        "confidence": 0.91,
        "x": 0.312,
        "y": 0.455,
        "width": 0.104,
        "height": 0.207,
        "has_position": False,
        # ROS Point 기본값. has_position=false 이면 골든에 복사하면 안 된다.
        "position_x": 0.0,
        "position_y": 0.0,
        "position_z": 0.0,
    }
    body.update(overrides)
    return body


def sample_record(*detections: dict, **overrides: object) -> dict:
    body: dict = {
        "stamp": {"sec": 1756800000, "nanosec": 123456789},
        "image_size": {"width": 1280, "height": 720},
        "source_model": "yolo26n",
        "model_version": "deadbeef0123+onnx",
        "detections": list(detections) if detections else [sample_detection()],
    }
    body.update(overrides)
    return body


def test_qos_override_marks_image_topics_best_effort() -> None:
    mapping = replay.qos_override_mapping()
    text = replay.qos_override_yaml()
    for topic in replay.IMAGE_TOPICS:
        assert mapping[topic]["reliability"] == "best_effort"
        assert mapping[topic]["history"] == "keep_last"
        assert f"{topic}:" in text
    assert text.count("reliability: best_effort") == 2
    assert replay.COLOR_INFO_TOPIC not in mapping
    assert replay.ALIGNED_INFO_TOPIC not in mapping
    assert replay.COLOR_INFO_TOPIC not in text
    assert replay.ALIGNED_INFO_TOPIC not in text


def test_max_frames_help_says_actual_dump_uses_zero() -> None:
    """Golden default stays 10. Actual dump must be wider or directory compare lies."""
    source = (ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8")
    assert "default=10" in source
    assert "실측 dump 는 0" in source


def test_play_command_always_includes_qos_override_path() -> None:
    qos = Path("/tmp/qos_override.yaml")
    command = replay.play_command(Path("/tmp/bag"), qos)
    assert "--qos-profile-overrides-path" in command
    index = command.index("--qos-profile-overrides-path")
    assert command[index + 1] == str(qos)
    signature = inspect.signature(replay.play_command)
    assert signature.parameters["qos_path"].default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        replay.play_command(Path("/tmp/bag"))


def test_zero_detections_is_failure_and_writes_no_files(tmp_path: Path) -> None:
    dump.require_detections(1)
    with pytest.raises(SystemExit, match="0건"):
        dump.require_detections(0)

    out_dir = tmp_path / "golden"
    with pytest.raises(SystemExit, match="0건"):
        dump.write_golden_dir([], out_dir)
    with pytest.raises(SystemExit, match="0건"):
        dump.write_golden_dir([{"detections": []}], out_dir)
    assert not list(tmp_path.rglob("*.json"))


def test_empty_detection_array_is_written_as_golden_not_skipped(tmp_path: Path) -> None:
    """A published empty array is 'the model saw nothing'. Skipping it false-passes later.

    Collection-day replay that starts hallucinating on those frames would have
    nothing to compare against if dump_golden dropped them.
    """
    empty_stamp = {"sec": 1756800000, "nanosec": 100000000}
    boxed_stamp = {"sec": 1756800000, "nanosec": 200000000}
    records = [
        sample_record(detections=[], stamp=empty_stamp),
        sample_record(sample_detection(), stamp=boxed_stamp),
    ]
    written, skipped = dump.write_golden_dir(records, tmp_path)
    assert skipped == []
    names = sorted(path.name for path in written)
    assert names == [
        "replay_1756800000_100000000.json",
        "replay_1756800000_200000000.json",
    ]
    empty_payload = json.loads((tmp_path / names[0]).read_text(encoding="utf-8"))
    boxed_payload = json.loads((tmp_path / names[1]).read_text(encoding="utf-8"))
    assert empty_payload["detections"] == []
    assert set(empty_payload) == cmp.FRAME_KEYS
    assert len(boxed_payload["detections"]) == 1
    empty_frame = cmp.parse_frame(empty_payload, names[0])
    assert empty_frame.detections == ()


def test_blank_and_duplicate_detection_ids_skip_the_frame() -> None:
    blank, blank_reason = dump.to_golden_frame(sample_record(sample_detection(detection_id="   ")))
    assert blank is None
    assert blank_reason is not None
    assert "공백" in blank_reason or "빈 값" in blank_reason

    empty, empty_reason = dump.to_golden_frame(sample_record(sample_detection(detection_id="")))
    assert empty is None
    assert empty_reason is not None
    assert "detection_id" in empty_reason

    duplicate, duplicate_reason = dump.to_golden_frame(
        sample_record(
            sample_detection(detection_id="dup"),
            sample_detection(detection_id="dup", x=0.60),
        )
    )
    assert duplicate is None
    assert duplicate_reason is not None
    assert "중복" in duplicate_reason
    assert "dup" in duplicate_reason


def test_invalid_detection_ids_helper() -> None:
    assert dump.invalid_detection_ids(["a", "b"]) is None
    assert "공백" in dump.invalid_detection_ids(["a", "  "])
    assert "중복" in dump.invalid_detection_ids(["same", "same"])


def test_has_position_false_omits_position_key() -> None:
    payload, reason = dump.to_golden_frame(sample_record())
    assert reason is None
    assert payload is not None
    detection = payload["detections"][0]
    assert detection["has_position"] is False
    assert "position" not in detection
    assert None not in detection.values()
    assert "null" not in json.dumps(payload, allow_nan=False)


def test_has_position_true_includes_xyz() -> None:
    payload, reason = dump.to_golden_frame(
        sample_record(
            sample_detection(
                has_position=True,
                position={"x": 0.021, "y": -0.004, "z": 0.412},
            )
        )
    )
    assert reason is None
    assert payload is not None
    assert payload["detections"][0]["position"] == {"x": 0.021, "y": -0.004, "z": 0.412}


def test_stamp_is_copied_from_record_not_inference_time() -> None:
    payload, reason = dump.to_golden_frame(sample_record(stamp={"sec": 111, "nanosec": 222}))
    assert reason is None
    assert payload is not None
    assert payload["stamp"] == {"sec": 111, "nanosec": 222}


def test_image_size_is_original_color_frame_not_letterbox() -> None:
    payload, reason = dump.to_golden_frame(sample_record(image_size={"width": 1280, "height": 720}))
    assert reason is None
    assert payload is not None
    assert payload["image_size"] == {"width": 1280, "height": 720}

    record = sample_record()
    del record["image_size"]
    missing, missing_reason = dump.to_golden_frame(record)
    assert missing is None
    assert missing_reason is not None
    assert "image_size" in missing_reason


def test_collector_uses_color_frame_size_and_does_not_invent_it() -> None:
    state = replay.CollectionState()
    state.note_color(10, 20, 1280, 720)
    paired: dict = {"stamp": {"sec": 10, "nanosec": 20}, "detections": [{}]}
    state.note_detections(paired, 10, 20)
    assert paired["image_size"] == {"width": 1280, "height": 720}

    empty = replay.CollectionState()
    unknown: dict = {"detections": [{}]}
    empty.note_detections(unknown, 1, 0)
    assert "image_size" not in unknown


def test_resolve_domain_id_sources() -> None:
    assert replay.resolve_domain_id(60, {}) == ("60", "CLI --ros-domain-id")
    value, source = replay.resolve_domain_id(None, {"ROS_DOMAIN_ID": "63"})
    assert value == "63"
    assert "환경 변수" in source
    value, source = replay.resolve_domain_id(None, {})
    assert value == "0"
    assert "환경 변수 없음" in source
    assert replay.resolve_domain_id(7, {"ROS_DOMAIN_ID": "63"})[0] == "7"


def test_topic_count_summary_lists_required_topics() -> None:
    text = replay.format_topic_counts({})
    assert "토픽 수신 요약" in text
    for topic in replay.COUNT_TOPICS:
        assert topic in text
        assert f"{topic}: 0" in text


def test_dump_golden_roundtrip_is_accepted_by_compare_parse_frame() -> None:
    """두 스크립트 계약이 갈라지면 이 테스트가 잡는다."""
    record = sample_record(
        sample_detection(),
        sample_detection(
            detection_id="1756800000.123456789:1",
            label="wrench",
            x=0.60,
            has_position=True,
            position={"x": 0.01, "y": 0.02, "z": 0.40},
        ),
    )
    payload, reason = dump.to_golden_frame(record)
    assert reason is None
    assert payload is not None
    frame = cmp.parse_frame(payload, "roundtrip")
    assert len(frame.detections) == 2
    assert frame.detections[0].position is None
    assert frame.detections[1].position == (0.01, 0.02, 0.40)


def test_written_json_is_loadable_by_comparator(tmp_path: Path) -> None:
    written, skipped = dump.write_golden_dir([sample_record()], tmp_path)
    assert skipped == []
    assert len(written) == 1
    loaded = cmp.load_frame(written[0])
    assert loaded.detections[0].label == "hammer"
    raw = json.loads(written[0].read_text(encoding="utf-8"))
    assert "position" not in raw["detections"][0]


def test_golden_filenames_survive_a_late_subscription(tmp_path: Path) -> None:
    """골든과 actual 을 이름으로 짝지을 수 있어야 한다.

    이미지 토픽이 BEST_EFFORT 라 재생 2회차에서 첫 프레임을 놓치는 일이 흔하다.
    파일명에 수집 순번이 들어가면 그때 이름이 통째로 밀려 짝이 하나도 안 남는다.
    stamp 는 bag 헤더 값이라 재생 간 같다.
    """
    frames = [
        sample_record(sample_detection(), stamp={"sec": 1756800000, "nanosec": 100000000}),
        sample_record(sample_detection(), stamp={"sec": 1756800000, "nanosec": 200000000}),
        sample_record(sample_detection(), stamp={"sec": 1756800000, "nanosec": 300000000}),
    ]
    golden, _ = dump.write_golden_dir(frames, tmp_path / "golden")
    # 2회차: 구독이 늦게 붙어 첫 프레임을 놓쳤다.
    actual, _ = dump.write_golden_dir(frames[1:], tmp_path / "actual")

    golden_names = [path.name for path in golden]
    actual_names = [path.name for path in actual]
    assert golden_names == [
        "replay_1756800000_100000000.json",
        "replay_1756800000_200000000.json",
        "replay_1756800000_300000000.json",
    ]
    assert actual_names == golden_names[1:]
    assert set(actual_names) <= set(golden_names)
    for name in actual_names:
        assert (tmp_path / "golden" / name).is_file()


def test_duplicate_stamp_fails_and_writes_nothing(tmp_path: Path) -> None:
    """같은 stamp 두 개를 조용히 덮어쓰지 않는다. 반쯤 쓴 디렉터리도 남기지 않는다."""
    stamp = {"sec": 1756800000, "nanosec": 100000000}
    records = [
        sample_record(sample_detection(detection_id="a"), stamp=stamp),
        sample_record(
            sample_detection(detection_id="b"), stamp={"sec": 1756800000, "nanosec": 200000000}
        ),
        sample_record(sample_detection(detection_id="c"), stamp=dict(stamp)),
    ]
    out_dir = tmp_path / "golden"
    with pytest.raises(SystemExit, match="같은 stamp"):
        dump.write_golden_dir(records, out_dir)
    assert list(tmp_path.rglob("*.json")) == []

    assert dump.duplicate_filenames(["a.json", "b.json"]) == []
    assert dump.duplicate_filenames(["a.json", "b.json", "a.json"]) == ["a.json"]


def test_golden_filename_takes_no_sequence_number() -> None:
    """순번 인자를 되살리면 이 테스트가 먼저 깨진다."""
    payload, reason = dump.to_golden_frame(
        sample_record(stamp={"sec": 7, "nanosec": 42}),
    )
    assert reason is None
    assert payload is not None
    assert dump.golden_filename(payload) == "replay_7_000000042.json"
    assert list(inspect.signature(dump.golden_filename).parameters) == ["payload"]


def test_all_skipped_frames_fail_without_writing(tmp_path: Path) -> None:
    records = [
        sample_record(sample_detection(detection_id="dup"), sample_detection(detection_id="dup"))
    ]
    with pytest.raises(SystemExit, match="0개"):
        dump.write_golden_dir(records, tmp_path)
    assert list(tmp_path.glob("*.json")) == []


def test_replay_bag_does_not_import_rclpy_at_module_level() -> None:
    source = (ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Import):
            names = {alias.name.split(".", 1)[0] for alias in node.names}
            assert "rclpy" not in names
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".", 1)[0] != "rclpy"


def _msg_field_names(path: Path) -> list[str]:
    names: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        names.append(stripped.split()[-1].removesuffix("[]"))
    return names


def test_replay_copies_every_detection_msg_field() -> None:
    """#87 노드가 발행하는 Detection 필드와 수집 dict 가 갈라지면 채집 당일에 터진다."""
    msg_path = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "Detection.msg"
    names = _msg_field_names(msg_path)
    assert names == [
        "detection_id",
        "label",
        "confidence",
        "x",
        "y",
        "width",
        "height",
        "has_position",
        "position",
    ]

    class Point:
        x = 0.021
        y = -0.004
        z = 0.412

    class Message:
        detection_id = "1756800000.123456789:0"
        label = "hammer"
        confidence = 0.91
        x = 0.312
        y = 0.455
        width = 0.104
        height = 0.207
        has_position = True
        position = Point()

    copied = replay._detection_fields(Message())
    assert set(copied) == set(names)
    Message.has_position = False
    omitted = replay._detection_fields(Message())
    assert "position" not in omitted
    assert set(omitted) == set(names) - {"position"}


def test_replay_on_detections_reads_detection_array_msg_fields() -> None:
    array_names = _msg_field_names(
        ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "DetectionArray.msg"
    )
    assert array_names == ["header", "source_model", "model_version", "detections"]
    tree = ast.parse((ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8"))
    callback = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "on_detections":
            callback = node
            break
    assert callback is not None
    attrs = {child.attr for child in ast.walk(callback) if isinstance(child, ast.Attribute)}
    for name in ("source_model", "model_version", "detections", "stamp"):
        assert name in attrs
    assert replay.DETECTIONS_TOPIC == "/rokey/detections"


# --skip -------------------------------------------------------------------


def _feed_detections(state: replay.CollectionState, n: int) -> None:
    """state 에 n개 DetectionArray 를 먹인다."""
    for i in range(n):
        record: dict = {
            "stamp": {"sec": 1756800000, "nanosec": i * 100_000_000},
            "source_model": "yolo26n",
            "model_version": "deadbeef0123+onnx",
            "detections": [sample_detection(detection_id=f"1756800000.{i}:0")],
        }
        state.note_color(1756800000, i * 100_000_000, 1280, 720)
        state.note_detections(record, 1756800000, i * 100_000_000)


def test_skip_zero_default_is_same_as_before() -> None:
    """--skip 0 (기본) 이 기존과 동일한 결과를 낸다."""
    baseline = replay.CollectionState()
    skipped = replay.CollectionState(skip=0)
    _feed_detections(baseline, 5)
    _feed_detections(skipped, 5)
    assert len(baseline.records) == len(skipped.records) == 5
    assert baseline.skipped_by_skip == skipped.skipped_by_skip == 0


def test_skip_n_drops_first_n_then_collects() -> None:
    """--skip N 이 앞 N개를 버리고 그다음부터 수집한다."""
    state = replay.CollectionState(skip=3)
    _feed_detections(state, 7)
    assert state.skipped_by_skip == 3
    assert len(state.records) == 4
    first_stamp = state.records[0]["stamp"]["nanosec"]
    assert first_stamp == 300_000_000


def test_skip_and_max_frames_together() -> None:
    """--skip 과 --max-frames 가 함께 올 때 상한이 skip 이후 기준이다.

    skip 은 max-frames 상한에 포함되지 않는다.
    --skip 3 --max-frames 2 → 앞 3개 버리고 그다음 2개 수집.
    """
    state = replay.CollectionState(skip=3)
    max_frames = 2
    for i in range(10):
        record: dict = {
            "stamp": {"sec": 1756800000, "nanosec": i * 100_000_000},
            "source_model": "yolo26n",
            "model_version": "deadbeef0123+onnx",
            "detections": [sample_detection(detection_id=f"1756800000.{i}:0")],
        }
        state.note_color(1756800000, i * 100_000_000, 1280, 720)
        state.note_detections(record, 1756800000, i * 100_000_000)
        if max_frames > 0 and len(state.records) >= max_frames:
            break
    assert state.skipped_by_skip == 3
    assert len(state.records) == 2
    assert state.records[0]["stamp"]["nanosec"] == 300_000_000
    assert state.records[1]["stamp"]["nanosec"] == 400_000_000


def test_skip_too_large_yields_zero_records() -> None:
    """--skip 이 과하면 0건 — run_replay 가 실패 코드를 돌려야 한다."""
    state = replay.CollectionState(skip=20)
    _feed_detections(state, 5)
    assert len(state.records) == 0
    assert state.skipped_by_skip == 5


# --expect-model-version -------------------------------------------------


def test_expect_matching_model_version_writes_like_before(tmp_path: Path) -> None:
    records = [
        sample_record(stamp={"sec": 1, "nanosec": 1}),
        sample_record(
            sample_detection(detection_id="1756800000.123456789:1"),
            stamp={"sec": 1, "nanosec": 2},
        ),
    ]
    expected = records[0]["model_version"]
    written, skipped = dump.write_golden_dir(records, tmp_path, expect_model_version=expected)
    assert skipped == []
    assert len(written) == 2
    assert sorted(path.name for path in written) == [
        "replay_1_000000001.json",
        "replay_1_000000002.json",
    ]


def test_one_mismatched_model_version_writes_no_files(tmp_path: Path) -> None:
    """한 프레임만 달라도 반쯤 쓴 디렉터리를 남기지 않는다."""
    records = [
        sample_record(stamp={"sec": 1, "nanosec": 1}, model_version="5a99f93d4e9a+pt"),
        sample_record(
            sample_detection(detection_id="1756800000.123456789:1"),
            stamp={"sec": 1, "nanosec": 2},
            model_version="427567a671c3+pt",
        ),
    ]
    out_dir = tmp_path / "golden"
    with pytest.raises(SystemExit) as caught:
        dump.write_golden_dir(records, out_dir, expect_model_version="5a99f93d4e9a+pt")
    message = str(caught.value)
    assert "5a99f93d4e9a+pt" in message
    assert "427567a671c3+pt" in message
    assert "볼륨" in message
    assert list(tmp_path.rglob("*.json")) == []
    assert not out_dir.exists()


def test_expect_none_writes_mixed_model_versions(tmp_path: Path) -> None:
    records = [
        sample_record(stamp={"sec": 1, "nanosec": 1}, model_version="5a99f93d4e9a+pt"),
        sample_record(
            sample_detection(detection_id="1756800000.123456789:1"),
            stamp={"sec": 1, "nanosec": 2},
            model_version="427567a671c3+pt",
        ),
    ]
    written, skipped = dump.write_golden_dir(records, tmp_path)
    assert skipped == []
    assert len(written) == 2


def test_expect_model_version_reaches_write_via_main(tmp_path: Path) -> None:
    records_path = tmp_path / "records.json"
    records_path.write_text(
        json.dumps([sample_record(stamp={"sec": 1, "nanosec": 1}, model_version="wrong+pt")]),
        encoding="utf-8",
    )
    out_dir = tmp_path / "golden"
    code = dump.main(
        [
            str(records_path),
            "--out-dir",
            str(out_dir),
            "--expect-model-version",
            "5a99f93d4e9a+pt",
        ]
    )
    assert code == 1
    assert list(out_dir.glob("*.json")) == []
    assert not out_dir.exists()


def test_replay_cli_forwards_expect_model_version() -> None:
    source = (ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8")
    assert "--expect-model-version" in source
    assert "expect_model_version=args.expect_model_version" in source
    assert "expect_model_version=expect_model_version" in source
    signature = inspect.signature(replay.run_replay)
    assert signature.parameters["expect_model_version"].default is None


# --- M4·M4' 의 camera_info 0건 -----------------------------------------------


class TestCameraInfoSubscriptionMatchesTheBag:
    """A1 bag 은 camera_info 두 토픽을 각 589건 담고 있는데 요약은 0이었다.

    구독을 안 한 것이 아니다(`run_replay` 가 두 토픽을 구독하고 센다).
    `metadata.yaml` 실측 offer 는 **reliable / volatile / keep_last 10** 인데
    하네스가 TRANSIENT_LOCAL 로 요청했다. DDS 요청/제공 규칙에서 구독자는
    발행자보다 엄할 수 없으므로 매칭이 안 됐고, 그 실패는 **조용하다** —
    에러도 경고도 없이 카운터만 0이라 "bag 에 없다" 로 읽힌다.
    """

    def test_the_durability_is_volatile(self):
        assert replay.INFO_SUBSCRIPTION_QOS["durability"] == "volatile"

    def test_the_reliability_stays_reliable(self):
        """offer 가 reliable 이라 호환이고, 세는 쪽은 흘리지 않는 편이 낫다."""

        assert replay.INFO_SUBSCRIPTION_QOS["reliability"] == "reliable"

    def test_the_profile_is_the_single_source_the_node_builds_from(self):
        """인라인 `QoSProfile` 이 상수와 갈라지면 상수만 고쳐도 0건이 남는다.

        문자열 검색이 아니라 AST 로 본다 — 주석에 `TRANSIENT_LOCAL` 이라는
        말이 (그때의 오해를 적느라) 그대로 남아 있기 때문이다.
        """

        source = (ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        info_assignments = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "info_qos" for target in node.targets
            )
        ]
        assert len(info_assignments) == 1, "info_qos 대입이 하나가 아니다"
        names = {
            child.value.id
            for child in ast.walk(info_assignments[0])
            if isinstance(child, ast.Subscript) and isinstance(child.value, ast.Name)
        }
        assert "INFO_SUBSCRIPTION_QOS" in names, "인라인 값이 상수에서 오지 않는다"

    def test_both_camera_info_topics_are_still_subscribed_and_counted(self):
        """0건의 다른 설명(구독 자체가 없다)을 배제한 채로 둔다."""

        source = (ROOT / "scripts" / "replay_bag.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        subscribed = {
            node.args[1].id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "create_subscription"
            and len(node.args) == 4
            and isinstance(node.args[1], ast.Name)
        }
        assert {"COLOR_INFO_TOPIC", "ALIGNED_INFO_TOPIC"} <= subscribed
        assert replay.COLOR_INFO_TOPIC in replay.COUNT_TOPICS
        assert replay.ALIGNED_INFO_TOPIC in replay.COUNT_TOPICS
