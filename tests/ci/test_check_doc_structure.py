"""`scripts/ci/check_doc_structure.py` — the slug rules that cost false positives.

Each case here is one the first run got wrong, or one it would get wrong if the
slug function were "tidied". They are the specification: GitHub's anchors are
what this has to match, not what looks neat.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CI = ROOT / "scripts" / "ci"
if str(CI) not in sys.path:
    sys.path.insert(0, str(CI))

from check_doc_structure import (  # noqa: E402
    anchors_of,
    bad_anchors,
    headings,
    out_of_order_sections,
    slugify,
    survey,
)


class TestSlugMatchesGitHub:
    def test_an_em_dash_leaves_two_hyphens(self) -> None:
        """The first run's five false positives. GitHub does not fold them."""

        assert slugify("4. M14 — 자 실측") == "4-m14--자-실측"

    def test_underscores_survive(self) -> None:
        """`ROS_DOMAIN_ID` is a real anchor; stripping `_` broke five links."""

        assert slugify("4-1. ROS_DOMAIN_ID 배정 (팀 합의, 2026-09-04)") == (
            "4-1-ros_domain_id-배정-팀-합의-2026-09-04"
        )

    def test_the_punctuation_this_repository_writes_is_dropped(self) -> None:
        assert slugify("정지 3단 · 「멈춘다」 ⑴") == "정지-3단--멈춘다-⑴"

    def test_emphasis_markers_do_not_reach_the_anchor(self) -> None:
        assert slugify("**5. 남의 기록**") == "5-남의-기록"

    def test_a_link_in_a_heading_contributes_its_text(self) -> None:
        assert slugify("2. [ADR 0004](../adr/0004.md) 뒤") == "2-adr-0004-뒤"

    def test_repeated_headings_get_github_suffixes(self) -> None:
        text = "## 정리\n\n본문\n\n## 정리\n\n본문\n"
        assert anchors_of(text) == {"정리", "정리-1"}


class TestHeadingsIgnoreCodeBlocks:
    def test_a_shell_comment_is_not_a_heading(self) -> None:
        text = "# 진짜 제목\n\n```bash\n# 이건 주석이다\nros2 bag record\n```\n\n## 둘째\n"
        assert [heading for _, heading in headings(text)] == ["진짜 제목", "둘째"]

    def test_a_tilde_fence_closes_too(self) -> None:
        text = "~~~\n# 안에\n~~~\n\n## 밖에\n"
        assert [heading for _, heading in headings(text)] == ["밖에"]


class TestAnchorsAreResolved:
    def test_a_wrong_anchor_is_reported(self, tmp_path: Path) -> None:
        (tmp_path / "target.md").write_text("## 2-g. 파지 판정\n", encoding="utf-8")
        (tmp_path / "source.md").write_text("[본다](target.md#2-f-없는-절)\n", encoding="utf-8")
        assert len(bad_anchors(tmp_path)) == 1

    def test_a_right_anchor_is_quiet(self, tmp_path: Path) -> None:
        (tmp_path / "target.md").write_text("## 2-g. 파지 판정\n", encoding="utf-8")
        (tmp_path / "source.md").write_text("[본다](target.md#2-g-파지-판정)\n", encoding="utf-8")
        assert bad_anchors(tmp_path) == []

    def test_an_in_file_anchor_is_checked_too(self, tmp_path: Path) -> None:
        """The one real finding on 09-08 was a same-file `#anchor`."""

        (tmp_path / "one.md").write_text("## 5. 지금 제목\n\n[§5](#5-옛-제목)\n", encoding="utf-8")
        assert len(bad_anchors(tmp_path)) == 1

    def test_a_missing_file_is_left_to_the_link_checker(self, tmp_path: Path) -> None:
        (tmp_path / "source.md").write_text("[본다](gone.md#어디)\n", encoding="utf-8")
        assert bad_anchors(tmp_path) == []


class TestSectionOrder:
    def test_a_subsection_number_is_not_a_repeat(self, tmp_path: Path) -> None:
        """`## 6.5` after `## 6.` is ascending; reading it as 6 flagged three files."""

        (tmp_path / "a.md").write_text("## 6. 하나\n\n## 6.5 둘\n\n## 7. 셋\n", encoding="utf-8")
        assert out_of_order_sections(tmp_path) == []

    def test_a_repeated_number_is_reported(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("## 3. 하나\n\n## 3. 둘\n", encoding="utf-8")
        assert len(out_of_order_sections(tmp_path)) == 1

    def test_a_number_that_goes_backwards_is_reported(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("## 10. 열\n\n## 6. 여섯\n", encoding="utf-8")
        assert len(out_of_order_sections(tmp_path)) == 1

    def test_unnumbered_sections_are_ignored(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("## 머리말\n\n## 1. 하나\n\n## 맺음\n", encoding="utf-8")
        assert out_of_order_sections(tmp_path) == []


class TestTheRunReportsItsOwnReach:
    """A check that only reports failures says nothing about what it looked at."""

    def test_it_counts_the_files_it_read(self, tmp_path: Path) -> None:
        (tmp_path / "a.md").write_text("# 하나\n", encoding="utf-8")
        (tmp_path / "b.md").write_text("# 둘\n", encoding="utf-8")
        assert survey(tmp_path).checked == 2

    def test_skipped_files_are_counted_per_directory(self, tmp_path: Path) -> None:
        """One number would hide which omission it was — a local `.venv` and the
        `docs/reference/` archive are not the same thing."""

        (tmp_path / "a.md").write_text("# 하나\n", encoding="utf-8")
        for name in ("reference", "node_modules"):
            (tmp_path / name).mkdir()
            (tmp_path / name / "x.md").write_text("# 건너뜀\n", encoding="utf-8")
        reach = survey(tmp_path)
        assert reach.checked == 1
        assert reach.skipped == {"reference": 1, "node_modules": 1}

    def test_line_citations_are_counted_because_no_link_check_can_see_them(
        self, tmp_path: Path
    ) -> None:
        """The 09-08 drift was `gripper.py:22`, written in backticks.

        It is not a link, so an anchor checker never touches it. Counting is what
        queue 39 needs; verifying is what queue 39 decides.
        """

        (tmp_path / "a.md").write_text(
            "본문 `gripper.py:22` 과 `web/frontend/lib/commandGate.ts:11` 과 "
            "`RobotSnapshot.msg:14` 를 인용한다. 이건 그냥 `gripper.py` 라 아니다.\n",
            encoding="utf-8",
        )
        assert survey(tmp_path).line_citations == 3
