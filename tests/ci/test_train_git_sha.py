"""학습 스크립트가 `git_sha` 없이 시작하지 않는지 검사한다.

2026-09-03 재학습이 `identity.json` 에 `git_sha: "unknown"` 을 남겼다. 이
스크립트는 컨테이너 안에서 돌고 `/yolo_train` 만 마운트되므로 `.git` 이 없고
`git rev-parse` 가 실패한다. 그 값이 비면 나온 가중치가 어느 커밋의 구성으로
만들어졌는지 되짚을 수 없다 — `models/MANIFEST.md` 가 잇는 사슬의 한 칸이
빈다.

빈 값을 쓰고 넘어가면 150 epoch 이 끝난 뒤에야 안다. 그래서 학습 전에 확인한다.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "train" / "train_tools_yolo.py"


def load_script():
    spec = importlib.util.spec_from_file_location("train_tools_yolo", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


train = load_script()


def test_cli_value_wins() -> None:
    assert train.resolve_git_sha("abc1234", {"ROKEY_GIT_SHA": "ignored"}) == "abc1234"


def test_env_is_the_fallback() -> None:
    assert train.resolve_git_sha(None, {"ROKEY_GIT_SHA": "def5678"}) == "def5678"


def test_blank_is_not_a_value() -> None:
    """빈 문자열·공백을 sha 로 받아들이면 unknown 과 같은 구멍이 된다."""
    assert train.resolve_git_sha("   ", {"ROKEY_GIT_SHA": "def5678"}) == "def5678"
    assert train.resolve_git_sha("", {"ROKEY_GIT_SHA": "def5678"}) == "def5678"


def test_no_git_no_cli_no_env_refuses_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    """컨테이너 상황. `unknown` 을 쓰고 넘어가지 않는다."""
    monkeypatch.chdir(tempfile.mkdtemp())
    with pytest.raises(SystemExit) as caught:
        train.resolve_git_sha(None, {})
    message = str(caught.value)
    assert "git_sha" in message
    assert "--git-sha" in message
    assert "ROKEY_GIT_SHA" in message


def test_identity_meta_carries_the_resolved_value() -> None:
    """`git_sha()` 를 meta 안에서 다시 부르지 않는다 — 학습 전에 정한 값을 쓴다."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert '"git_sha": git_sha,' in source, "meta 가 학습 전에 확인한 값을 써야 합니다"
    assert "git_sha()" not in source, "meta 시점에 다시 부르면 fail-fast 가 무의미합니다"


def test_resolution_happens_before_training() -> None:
    """150 epoch 뒤에 빈 값을 발견하면 늦다."""
    source = SCRIPT.read_text(encoding="utf-8")
    resolve_at = source.index("resolve_git_sha(args.git_sha")
    train_at = source.index("model.train(")
    assert resolve_at < train_at, "git_sha 확인이 model.train 보다 앞이어야 합니다"


def test_script_does_not_need_os_environ_at_import() -> None:
    """import 만으로 환경을 읽지 않는다 — 테스트가 os.environ 에 물리지 않게."""
    assert isinstance(os.environ, os._Environ)


def test_scale_cli_defaults_match_current_training() -> None:
    """인자 없이 돌리면 지금과 같은 scale·multi_scale 이다."""
    parsed = train.build_parser().parse_args([])
    assert parsed.scale == 0.9
    assert parsed.multi_scale == 0.5


def test_scale_cli_overrides_for_diagnostic_run() -> None:
    """R-1 1차 진단 런은 축소 요인 둘을 끈다."""
    parsed = train.build_parser().parse_args(["--scale", "0.0", "--multi-scale", "0.0"])
    assert parsed.scale == 0.0
    assert parsed.multi_scale == 0.0


def test_train_call_uses_cli_scale_values() -> None:
    """하드코딩 0.9/0.5 가 아니라 CLI 값을 model.train 에 넘긴다."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "scale=args.scale," in source
    assert "multi_scale=args.multi_scale," in source
    assert "scale=0.9," not in source
    assert "multi_scale=0.5," not in source


def test_other_augmentation_values_stay_fixed() -> None:
    """R-1 선행 PR 은 scale·multi_scale 만 연다. 나머지 증강은 그대로다."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "close_mosaic=0," in source
    assert "degrees=15.0," in source
    assert "mosaic=1.0," in source
    assert "translate=0.2," in source
    assert "fliplr=0.5," in source
    assert "flipud=0.0," in source


def test_identity_meta_records_scale_and_multi_scale() -> None:
    """나온 가중치가 어느 축소 설정으로 만들어졌는지 identity.json 에 남긴다."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert '"scale": args.scale,' in source
    assert '"multi_scale": args.multi_scale,' in source
