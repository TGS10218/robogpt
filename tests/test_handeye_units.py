"""`scripts/handeye_npy_to_yaml.py` 의 단위 라벨 계약.

변환기는 회전을 det(R) 로 검사하면서 평행이동 단위는 사람이 적는 대로 믿었다.
2026-09-02 실측(#64)에서 밀리미터 행렬에 `translation: meter` 가 찍혀 나갔다 —
회전은 통과하고 숫자도 그럴듯해 눈으로 잡히지 않았다. 그 값을 미터로 믿고 로봇
베이스로 옮기면 좌표가 1000배 어긋난다.

여기 테스트는 numpy 를 쓰지 않는다(CI 에 없다). 검사 함수가 평범한 실수 목록을
받도록 되어 있어 그대로 부를 수 있다.
"""

from __future__ import annotations

import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_converter():
    path = ROOT / "scripts" / "handeye_npy_to_yaml.py"
    spec = importlib.util.spec_from_file_location("rokey_handeye_npy_to_yaml", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


handeye = load_converter()

# 2026-09-02 실측 gripper->camera 평행이동 (mm). 크기 22.9cm.
MEASURED_MM = [32.429811751, 77.169499275, -212.829098763]
MEASURED_M = [value / 1000.0 for value in MEASURED_MM]


def test_millimeter_values_labelled_meter_are_refused() -> None:
    """#64 에서 실제로 나온 경우. 228m 짜리 hand-eye 배치는 없다."""
    reason = handeye.implausible_translation("meter", MEASURED_MM)
    assert reason is not None
    assert "millimeter" in reason


def test_meter_values_labelled_millimeter_are_refused() -> None:
    """반대 방향 실수. 1mm 도 안 되는 그리퍼-카메라 오프셋은 없다."""
    reason = handeye.implausible_translation("millimeter", MEASURED_M)
    assert reason is not None
    assert "meter" in reason


def test_correctly_labelled_translations_pass() -> None:
    assert handeye.implausible_translation("millimeter", MEASURED_MM) is None
    assert handeye.implausible_translation("meter", MEASURED_M) is None


def test_eye_to_hand_distances_still_pass_in_meters() -> None:
    """작업 공간에 고정한 카메라는 몇 미터까지 떨어질 수 있다. 그건 막지 않는다."""
    assert handeye.implausible_translation("meter", [1.2, -0.8, 2.5]) is None


def test_zero_translation_is_not_flagged_as_a_unit_error() -> None:
    """0 은 단위와 무관하다. 여기서 판단할 문제가 아니다."""
    assert handeye.implausible_translation("meter", [0.0, 0.0, 0.0]) is None
    assert handeye.implausible_translation("millimeter", [0.0, 0.0, 0.0]) is None


def test_translation_units_has_no_default() -> None:
    """기본값을 되살리면 이 테스트가 먼저 깨진다.

    단위를 추측하는 기본값은 이 스크립트가 막으려는 실수를 그대로 되돌린다.
    """
    source = (ROOT / "scripts" / "handeye_npy_to_yaml.py").read_text(encoding="utf-8")
    assert '"--translation-units",' in source
    assert "required=True" in source
    assert 'choices=("millimeter", "meter")' in source
    # 하드코딩된 단위 문자열이 되살아나지 않았는지.
    assert '"    translation: meter"' not in source


def test_guard_takes_a_plain_sequence_so_ci_can_run_it() -> None:
    """numpy 배열을 요구하면 CI 에서 이 계약이 통째로 빠진다."""
    signature = inspect.signature(handeye.implausible_translation)
    assert list(signature.parameters) == ["units", "translation"]
    assert handeye.implausible_translation("meter", (32.4, 77.2, -212.8)) is not None
    with pytest.raises(TypeError):
        handeye.implausible_translation("meter")  # type: ignore[call-arg]
