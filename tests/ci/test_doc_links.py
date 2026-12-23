from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKER_PATH = ROOT / "scripts" / "ci" / "check_doc_links.py"


def load_checker():
    spec = importlib.util.spec_from_file_location("check_doc_links", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def test_current_repo_has_no_broken_relative_links() -> None:
    assert checker.broken_links(ROOT) == []


def test_a_stale_path_is_reported_with_its_line(tmp_path: Path) -> None:
    # The #49 failure mode: a doc moved, the link kept the old flat path.
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "planning").mkdir()
    (tmp_path / "docs" / "planning" / "roadmap.md").write_text("# roadmap\n", encoding="utf-8")
    (tmp_path / "docs" / "note.md").write_text(
        "intro\n[moved](roadmap.md)\n[ok](planning/roadmap.md)\n", encoding="utf-8"
    )

    assert checker.broken_links(tmp_path) == ["docs/note.md:2 -> roadmap.md"]


def test_external_urls_and_anchors_are_not_resolved(tmp_path: Path) -> None:
    (tmp_path / "note.md").write_text(
        "[url](https://example.com/missing.md)\n[anchor](#section)\n[mail](mailto:a@b.c)\n",
        encoding="utf-8",
    )

    assert checker.broken_links(tmp_path) == []


def test_reference_archive_is_skipped(tmp_path: Path) -> None:
    # docs/reference/ is a verbatim course-material archive; its links point at
    # the original site's tree, not ours (AGENTS.md operating-asset rule).
    archive = tmp_path / "docs" / "reference" / "DAY0"
    archive.mkdir(parents=True)
    (archive / "README.md").write_text("[orig](../../../elsewhere.md)\n", encoding="utf-8")

    assert checker.broken_links(tmp_path) == []


def test_site_absolute_target_resolves_from_the_root(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "note.md").write_text(
        "[root](/AGENTS.md)\n[missing](/NOPE.md)\n", encoding="utf-8"
    )

    assert checker.broken_links(tmp_path) == ["docs/note.md:2 -> /NOPE.md"]


def test_dot_directories_that_are_repo_content_are_still_scanned(tmp_path: Path) -> None:
    # .github/pull_request_template.md is tracked content, not tool output.
    github = tmp_path / ".github"
    github.mkdir()
    (github / "pull_request_template.md").write_text("[gone](../NOPE.md)\n", encoding="utf-8")

    assert checker.broken_links(tmp_path) == [".github/pull_request_template.md:1 -> ../NOPE.md"]
