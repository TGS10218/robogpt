"""CI 문서-only skip 판정. #188(게이트·런북 문구)과 다른 파일이다."""

from __future__ import annotations

import importlib.util
import io
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "classify_ci_changes.py"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def load_classify():
    spec = importlib.util.spec_from_file_location("classify_ci_changes", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


classify = load_classify()


def test_korean_inbox_markdown_is_docs_only() -> None:
    path = "inbox/주제/마스터PC-작업기록/2026-09-04_기록.md"
    assert classify.is_docs_path(path) is True
    assert classify.code_flag([path]) == "false"


def test_docs_and_root_readme_are_docs_only() -> None:
    assert classify.code_flag(["docs/operations/phase2-gate.md", "README.md"]) == "false"


def test_docs_prefix_covers_non_markdown() -> None:
    assert classify.code_flag(["docs/reference/DAY0/a.png"]) == "false"
    assert classify.code_flag(["inbox/주제/x.png"]) == "false"


def test_ci_yaml_is_code() -> None:
    assert classify.code_flag([".github/workflows/ci.yml"]) == "true"


def test_python_and_lockfile_are_code() -> None:
    assert classify.code_flag(["src/rokey_p2/api/app.py"]) == "true"
    assert classify.code_flag(["web/frontend/package-lock.json"]) == "true"
    assert classify.code_flag(["tests/fixtures/golden/a.json"]) == "true"


def test_a_docs_file_plus_code_is_code() -> None:
    assert classify.code_flag(["docs/a.md", "src/rokey_p2/api/app.py"]) == "true"


def test_empty_list_is_fail_open_code() -> None:
    assert classify.code_flag([]) == "true"
    assert classify.code_flag(["", "  "]) == "true"


def test_lookalike_docs_prefix_is_code() -> None:
    assert classify.code_flag(["docsomething/x.py"]) == "true"
    assert classify.code_flag(["x.markdown"]) == "true"
    # lstrip("./") 는 접두사가 아니라 '.'/' 문자를 벗겨 .docs 를 docs 로 만든다.
    assert classify.code_flag([".docs/secret.py"]) == "true"
    assert classify.code_flag(["..docs/x.py"]) == "true"
    assert classify.code_flag([".inbox/x.py"]) == "true"
    assert classify.code_flag(["./docs/a.md"]) == "false"


def test_fixtures_readme_is_docs_because_md_suffix() -> None:
    assert classify.code_flag(["tests/fixtures/README.md"]) == "false"


def test_rename_pair_is_code_if_old_path_is_code() -> None:
    """YAML 이 ``--no-renames`` 로 옛 경로를 같이 넘기는 이유."""

    assert classify.code_flag(["src/old.py", "docs/moved.md"]) == "true"
    assert classify.code_flag(["docs/old.md", "docs/new.md"]) == "false"


def test_cli_empty_stdin_is_fail_open(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    output = tmp_path / "github_output"
    assert classify.main(["--github-output", str(output)]) == 0
    assert capsys.readouterr().out.strip() == "code=true"
    assert output.read_text(encoding="utf-8") == "code=true\n"


def test_cli_docs_only_writes_false(tmp_path: Path, capsys, monkeypatch) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO("docs/operations/phase2-gate.md\n"))
    output = tmp_path / "github_output"
    assert classify.main(["--github-output", str(output)]) == 0
    assert capsys.readouterr().out.strip() == "code=false"
    assert output.read_text(encoding="utf-8") == "code=false\n"


def test_workflow_calls_the_classifier_and_skips_only_on_false() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "scripts/ci/classify_ci_changes.py" in text
    assert "core.quotePath=false" in text
    assert "--no-renames" in text
    assert "needs.changes.outputs.code != 'false'" in text
    assert "needs.changes.outputs.code == 'true'" not in text
