"""골든 검출 비교기 계약 (`tests/fixtures/README.md` §2·§3).

픽스처는 전부 합성이다. 실측 골든 JSON 을 대체하지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "compare_detections.py"


def load_compare():
    spec = importlib.util.spec_from_file_location("compare_detections", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cmp = load_compare()


def detection(
    *,
    detection_id: str = "1756800000.123456789:0",
    label: str = "hammer",
    confidence: float = 0.91,
    x: float = 0.30,
    y: float = 0.40,
    width: float = 0.20,
    height: float = 0.20,
    has_position: bool = False,
    position: dict[str, float] | None = None,
) -> dict:
    body: dict = {
        "detection_id": detection_id,
        "label": label,
        "confidence": confidence,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "has_position": has_position,
    }
    if position is not None:
        body["position"] = position
    elif has_position:
        body["position"] = {"x": 0.021, "y": -0.004, "z": 0.412}
    return body


def frame(*detections: dict, frame_id: str = "scene-a:1", **extra) -> dict:
    body = {
        "frame_id": frame_id,
        "stamp": {"sec": 1756800000, "nanosec": 123456789},
        "image_size": {"width": 1280, "height": 720},
        "source_model": "yolo26n",
        "model_version": "deadbeef0123+onnx",
        "detections": list(detections),
    }
    body.update(extra)
    return body


def write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def run_files(tmp_path: Path, golden: dict, actual: dict) -> tuple[int, str]:
    golden_path = write(tmp_path / "golden.json", golden)
    actual_path = write(tmp_path / "actual.json", actual)
    code, lines = cmp.compare_files(golden_path, actual_path)
    return code, "\n".join(lines)


def parsed(*detections: dict):
    return cmp.parse_frame(frame(*detections), "golden")


def test_identical_frames_pass(tmp_path: Path) -> None:
    payload = frame(detection(has_position=True))
    code, text = run_files(tmp_path, payload, payload)
    assert code == cmp.EXIT_PASS
    assert "pass:" in text


def test_stamp_and_detection_id_are_not_compared(tmp_path: Path) -> None:
    golden = frame(detection(detection_id="g:0"))
    actual = frame(
        detection(detection_id="a:99"),
        stamp={"sec": 1, "nanosec": 0},
        frame_id="other-frame",
    )
    code, _ = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_PASS


def test_empty_detection_array_passes_and_a_box_on_one_side_is_regression(
    tmp_path: Path,
) -> None:
    """0 boxes is a claim ('the model saw nothing'). It must not look like a missing file."""
    empty = frame()
    boxed = frame(detection())
    code_both_empty, _ = run_files(tmp_path, empty, empty)
    code_new_box, text_new = run_files(tmp_path, empty, boxed)
    code_lost_box, text_lost = run_files(tmp_path, boxed, empty)
    assert code_both_empty == cmp.EXIT_PASS
    assert code_new_box == cmp.EXIT_REGRESSION
    assert "라벨 추가" in text_new
    assert code_lost_box == cmp.EXIT_REGRESSION
    assert "라벨 누락" in text_lost


def test_missing_actual_file_is_not_an_empty_detection_array(tmp_path: Path) -> None:
    """No JSON at all is a dropped frame, not detections=[]. File mode: typo → exit 2."""
    golden_path = write(tmp_path / "golden.json", frame())
    actual_path = tmp_path / "actual.json"
    code, lines = cmp.compare_files(golden_path, actual_path)
    text = "\n".join(lines)
    assert actual_path.exists() is False
    assert code == cmp.EXIT_CONTRACT
    assert "프레임 파일이 없습니다" in text
    assert "[]" in text or "detections" in text
    assert code != cmp.EXIT_PASS
    assert code != cmp.EXIT_REGRESSION


def test_iou_0_96_passes_and_0_94_is_regression(tmp_path: Path) -> None:
    golden_box = detection()
    gold = parsed(golden_box)
    pass_actual = detection(x=0.30 + 1 / 245)
    fail_actual = detection(x=0.30 + 3 / 485)
    assert cmp.box_iou(gold.detections[0], parsed(pass_actual).detections[0]) == pytest.approx(
        0.96, abs=1e-12
    )
    assert cmp.box_iou(gold.detections[0], parsed(fail_actual).detections[0]) == pytest.approx(
        0.94, abs=1e-12
    )

    code_pass, _ = run_files(tmp_path, frame(golden_box), frame(pass_actual))
    code_fail, fail_text = run_files(tmp_path, frame(golden_box), frame(fail_actual))
    assert code_pass == cmp.EXIT_PASS
    assert code_fail == cmp.EXIT_REGRESSION
    assert "IoU=0.9400 < 0.95" in fail_text
    assert "hammer" in fail_text
    assert "FAILED" != fail_text


def test_confidence_delta_0_019_passes_and_0_021_is_regression(tmp_path: Path) -> None:
    golden = frame(detection(confidence=0.91))
    code_pass, _ = run_files(tmp_path, golden, frame(detection(confidence=0.929)))
    code_fail, fail_text = run_files(tmp_path, golden, frame(detection(confidence=0.931)))
    assert abs(0.929 - 0.91) == pytest.approx(0.019)
    assert abs(0.931 - 0.91) == pytest.approx(0.021)
    assert code_pass == cmp.EXIT_PASS
    assert code_fail == cmp.EXIT_REGRESSION
    assert "|Δconfidence|=0.0210 > 0.02" in fail_text
    assert "hammer" in fail_text


def test_missing_label_is_regression(tmp_path: Path) -> None:
    golden = frame(detection(), detection(detection_id="g:1", label="wrench", x=0.60))
    actual = frame(detection())
    code, text = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_REGRESSION
    assert "라벨 누락 ['wrench']" in text


def test_extra_label_is_regression(tmp_path: Path) -> None:
    golden = frame(detection())
    actual = frame(detection(), detection(detection_id="a:1", label="person", x=0.60))
    code, text = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_REGRESSION
    assert "라벨 추가 ['person']" in text


def test_two_boxes_of_the_same_label_match_by_iou(tmp_path: Path) -> None:
    golden = frame(
        detection(detection_id="g:left", x=0.10, y=0.10, width=0.10, height=0.10),
        detection(detection_id="g:right", x=0.70, y=0.10, width=0.10, height=0.10),
    )
    actual = frame(
        detection(detection_id="a:right", x=0.70 + 1 / 490, y=0.10, width=0.10, height=0.10),
        detection(detection_id="a:left", x=0.10 + 1 / 490, y=0.10, width=0.10, height=0.10),
    )
    code, _ = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_PASS


def test_duplicate_detection_id_is_contract_exit_2(tmp_path: Path) -> None:
    golden = frame(
        detection(detection_id="dup"),
        detection(detection_id="dup", x=0.60),
    )
    actual = frame(detection())
    code, text = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_CONTRACT
    assert "detection_id 가 중복입니다" in text
    assert "dup" in text


def test_blank_detection_id_is_contract_exit_2(tmp_path: Path) -> None:
    code, text = run_files(tmp_path, frame(detection(detection_id="   ")), frame(detection()))
    assert code == cmp.EXIT_CONTRACT
    assert "detection_id" in text


def test_schema_break_is_contract_exit_2(tmp_path: Path) -> None:
    golden = frame(detection())
    broken = frame(detection())
    del broken["image_size"]
    code, text = run_files(tmp_path, golden, broken)
    assert code == cmp.EXIT_CONTRACT
    assert "image_size" in text


def test_has_position_dropped_on_actual_is_regression(tmp_path: Path) -> None:
    golden = frame(detection(has_position=True))
    actual = frame(detection(has_position=False))
    code, text = run_files(tmp_path, golden, actual)
    assert code == cmp.EXIT_REGRESSION
    assert "has_position=true" in text


def test_cli_exit_codes_and_readable_stderr(tmp_path: Path) -> None:
    golden = write(tmp_path / "g.json", frame(detection()))
    actual = write(tmp_path / "a.json", frame(detection(x=0.30 + 3 / 485)))
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(golden), str(actual)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == cmp.EXIT_REGRESSION
    assert result.stdout == ""
    assert "IoU=0.9400 < 0.95" in result.stderr
    assert "hammer" in result.stderr
    assert "FAILED" not in result.stderr


def test_cli_pass_is_exit_0(tmp_path: Path) -> None:
    payload = frame(detection())
    golden = write(tmp_path / "g.json", payload)
    actual = write(tmp_path / "a.json", payload)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(golden), str(actual)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == cmp.EXIT_PASS
    assert result.stderr == ""
    assert "pass:" in result.stdout


def _dir_pair(tmp_path: Path) -> tuple[Path, Path]:
    golden = tmp_path / "golden"
    actual = tmp_path / "actual"
    golden.mkdir()
    actual.mkdir()
    return golden, actual


def test_directory_mode_walks_golden_so_a_missing_actual_is_regression(
    tmp_path: Path,
) -> None:
    """The gate walks the golden dir. Walking actual would hide this frame."""
    golden_dir, actual_dir = _dir_pair(tmp_path)
    present = "replay_1756800000_200000000.json"
    missing = "replay_1756800000_100000000.json"
    payload = frame(detection())
    write(golden_dir / missing, payload)
    write(golden_dir / present, payload)
    write(actual_dir / present, payload)

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_REGRESSION
    assert missing in text
    assert "프레임 파일이 없습니다" in text
    assert "요약:" in text
    assert "비교 2" in text
    assert "통과 1" in text
    assert "회귀 1" in text
    assert "누락 1" in text


def test_directory_mode_reports_actual_only_frames_but_does_not_fail_on_them(
    tmp_path: Path,
) -> None:
    """README §2 golden is a 5–10 frame subset. Extra actual stamps are expected."""
    golden_dir, actual_dir = _dir_pair(tmp_path)
    payload = frame(detection())
    write(golden_dir / "replay_1756800000_100000000.json", payload)
    write(actual_dir / "replay_1756800000_100000000.json", payload)
    write(actual_dir / "replay_1756800000_200000000.json", payload)

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_PASS
    assert "replay_1756800000_200000000.json" in text
    assert "실측만" in text
    assert "비교 1" in text
    assert "통과 1" in text
    assert "누락 0" in text


def test_directory_mode_one_iou_failure_fails_the_run(tmp_path: Path) -> None:
    golden_dir, actual_dir = _dir_pair(tmp_path)
    good = frame(detection())
    write(golden_dir / "replay_1_000000001.json", good)
    write(actual_dir / "replay_1_000000001.json", good)
    write(golden_dir / "replay_1_000000002.json", good)
    write(actual_dir / "replay_1_000000002.json", frame(detection(x=0.30 + 3 / 485)))

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_REGRESSION
    assert "IoU=" in text
    assert "비교 2" in text
    assert "통과 1" in text
    assert "회귀 1" in text


def test_directory_cli_walks_golden_and_keeps_file_cli(tmp_path: Path) -> None:
    golden_dir, actual_dir = _dir_pair(tmp_path)
    payload = frame(detection())
    write(golden_dir / "replay_1_000000001.json", payload)
    write(golden_dir / "replay_1_000000002.json", payload)
    write(actual_dir / "replay_1_000000002.json", payload)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(golden_dir), str(actual_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == cmp.EXIT_REGRESSION
    assert "replay_1_000000001.json" in result.stderr
    assert "요약:" in result.stderr
    assert "누락 1" in result.stderr

    file_result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            str(golden_dir / "replay_1_000000002.json"),
            str(actual_dir / "replay_1_000000002.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert file_result.returncode == cmp.EXIT_PASS
    assert "pass:" in file_result.stdout


def test_empty_golden_directory_is_contract_not_a_vacuous_pass(tmp_path: Path) -> None:
    golden_dir, actual_dir = _dir_pair(tmp_path)
    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    assert code == cmp.EXIT_CONTRACT
    assert "골든 JSON" in "\n".join(lines)


def test_all_empty_golden_frames_are_contract_not_a_vacuous_pass(tmp_path: Path) -> None:
    """Frames exist but none have boxes. Same hole as an empty dir, one step deeper.

    dump_golden.require_detections already refuses to write this set. The
    comparator is the gate, so a hand-copied empty collection must not exit 0.
    """
    golden_dir, actual_dir = _dir_pair(tmp_path)
    for index, name in enumerate(
        (
            "replay_1756800000_100000000.json",
            "replay_1756800000_200000000.json",
            "replay_1756800000_300000000.json",
        )
    ):
        payload = frame(frame_id=f"empty:{index}")
        write(golden_dir / name, payload)
        write(actual_dir / name, payload)

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_CONTRACT
    assert "검출이 하나도 없습니다" in text
    assert "require_detections" in text
    assert code != cmp.EXIT_PASS
    assert "요약:" not in text


def test_all_empty_goldens_are_contract_even_when_actual_has_boxes(
    tmp_path: Path,
) -> None:
    """The collection gate reads the golden set. Boxed actuals must not rescue it."""
    golden_dir, actual_dir = _dir_pair(tmp_path)
    empty = frame()
    boxed = frame(detection())
    write(golden_dir / "replay_1756800000_100000000.json", empty)
    write(actual_dir / "replay_1756800000_100000000.json", boxed)

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_CONTRACT
    assert "검출이 하나도 없습니다" in text
    assert "라벨 추가" not in text
    assert code != cmp.EXIT_REGRESSION


def test_one_empty_frame_among_boxed_goldens_still_compares(tmp_path: Path) -> None:
    """A single empty DetectionArray is a real claim. The collection still has boxes."""
    golden_dir, actual_dir = _dir_pair(tmp_path)
    empty = frame(frame_id="empty")
    boxed = frame(detection())
    write(golden_dir / "replay_1756800000_100000000.json", empty)
    write(actual_dir / "replay_1756800000_100000000.json", empty)
    write(golden_dir / "replay_1756800000_200000000.json", boxed)
    write(actual_dir / "replay_1756800000_200000000.json", boxed)

    code, lines = cmp.compare_directories(golden_dir, actual_dir)
    text = "\n".join(lines)
    assert code == cmp.EXIT_PASS
    assert "비교 2" in text
    assert "통과 2" in text


def test_readme_says_actual_replay_is_wider_than_golden() -> None:
    """Collection-day window: golden walk + a short actual dump looks like a miss."""
    text = (ROOT / "tests" / "fixtures" / "README.md").read_text(encoding="utf-8")
    assert "--max-frames 0" in text
    assert "맨 앞" in text
