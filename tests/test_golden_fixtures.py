"""커밋된 골든이 비교기 스키마를 만족하는지 본다.

심판(`scripts/compare_detections.py`)은 고치지 않는다. `parse_frame` 을
import 해서 입력 규격을 미리 통과시켜 보는 것이다. 신원 대조
(`model_version` ↔ MANIFEST)는 `tests/ci/test_model_manifest.py` (#118) 가
본다 — 여기는 스키마다.

디렉터리가 아직 없으면 검사 본문이 한 줄도 안 돈다. 그래서 헬퍼가
디렉터리를 인자로 받고, 네 분기를 `tmp_path` 로 전부 돌린다.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "tests" / "fixtures" / "golden"


def load_script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"rokey_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


dump = load_script("dump_golden")
cmp = load_script("compare_detections")


def _valid_payload() -> dict:
    record = {
        "stamp": {"sec": 1756800000, "nanosec": 123456789},
        "image_size": {"width": 1280, "height": 720},
        "source_model": "yolo26n",
        "model_version": "deadbeef0123+onnx",
        "detections": [
            {
                "detection_id": "1756800000.123456789:0",
                "label": "hammer",
                "confidence": 0.91,
                "x": 0.312,
                "y": 0.455,
                "width": 0.104,
                "height": 0.207,
                "has_position": False,
            }
        ],
    }
    payload, reason = dump.to_golden_frame(record)
    assert reason is None
    assert payload is not None
    return payload


def golden_schema_problems(directory: Path) -> list[str]:
    """골든 스키마·파일명 문제. 없으면 빈 목록(채집 전 통과).

    디렉터리를 인자로 받는다. 실제 경로에 물려 두면 채집 전까지 단언이
    한 줄도 실행되지 않는다.
    """
    if not directory.is_dir():
        return []
    paths = sorted(directory.glob("*.json"))
    if not paths:
        return [
            f"{directory.name} 디렉터리가 있는데 골든 JSON 이 없습니다. "
            "빈 골든 디렉터리는 회귀 검사를 영구히 무력화합니다"
        ]
    problems: list[str] = []
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"{path.name}: JSON 이 아닙니다 ({exc.msg})")
            continue
        try:
            cmp.parse_frame(payload, path.name)
        except cmp.ContractError as exc:
            problems.append(str(exc))
            continue
        expected_name = dump.golden_filename(payload)
        if path.name != expected_name:
            problems.append(
                f"{path.name} 은 stamp 파일명이 {expected_name} 이어야 합니다. "
                "이름이 어긋나면 회귀가 '프레임 파일이 없습니다' 로 나옵니다"
            )
    return problems


def test_committed_golden_fixtures_satisfy_the_comparator_schema() -> None:
    """없으면 통과한다. skip 이 아니다. 있으면 parse_frame 과 파일명을 본다."""
    if not GOLDEN_DIR.is_dir():
        print(
            f"{GOLDEN_DIR.relative_to(ROOT)} 가 없어 스키마 검사를 통과합니다. "
            "아직 채집 전입니다 — skip 이 아닙니다."
        )
        assert golden_schema_problems(GOLDEN_DIR) == []
        return
    problems = golden_schema_problems(GOLDEN_DIR)
    assert problems == [], problems


def test_golden_schema_check_covers_all_four_branches(tmp_path: Path) -> None:
    """없음 / 빈 디렉터리 / 정상 파일 / 깨진 파일을 전부 돈다."""
    missing = tmp_path / "absent"
    assert golden_schema_problems(missing) == []

    empty = tmp_path / "empty"
    empty.mkdir()
    empty_problems = golden_schema_problems(empty)
    assert len(empty_problems) == 1
    assert "골든 JSON 이 없습니다" in empty_problems[0]

    valid = tmp_path / "valid"
    valid.mkdir()
    payload = _valid_payload()
    name = dump.golden_filename(payload)
    (valid / name).write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    cmp.parse_frame(json.loads((valid / name).read_text(encoding="utf-8")), name)
    assert golden_schema_problems(valid) == []

    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "replay_1_000000001.json").write_text(
        json.dumps({"not": "a frame"}), encoding="utf-8"
    )
    broken_problems = golden_schema_problems(broken)
    assert broken_problems
    assert any("스키마" in item or "없습니다" in item for item in broken_problems)

    wrong_name = tmp_path / "wrong_name"
    wrong_name.mkdir()
    (wrong_name / "not_the_stamp_name.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    name_problems = golden_schema_problems(wrong_name)
    assert any("stamp 파일명" in item for item in name_problems)
    assert dump.golden_filename(payload) in name_problems[0]
