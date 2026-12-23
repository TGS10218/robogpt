"""Contract tests for the ROS-independent tool lexicon.

The two matching tests are not style checks. Each one locks a way the
deterministic layer could answer a robot command **wrongly and confidently**,
which is worse than not answering: a lexicon hit carries no model uncertainty
for a downstream policy to catch.

The shipped alias table in `rokey_p2_bringup/config/default.yaml` is exercised
here too, so a well-meant edit to it (adding `못`, say) fails in CI rather than
at the desk.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LEXICON_PATH = ROOT / "ros2" / "rokey_p2_voice" / "rokey_p2_voice" / "lexicon.py"
DEFAULTS = ROOT / "ros2" / "rokey_p2_bringup" / "config" / "default.yaml"

SPEC = importlib.util.spec_from_file_location("rokey_p2_voice.lexicon", LEXICON_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load lexicon module from {LEXICON_PATH}")
LEXICON = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LEXICON)

CLASS_LABELS = ("bolt", "hammer", "monkeyspanner", "nail", "pliers", "screwdriver", "wrench")


def shipped_alias_entries() -> list[str]:
    """The `aliases:` list from the stt_node block of default.yaml.

    Parsed with a regex rather than a YAML library on purpose: the core test
    dependencies are pytest and pydantic only (`pyproject.toml`), and
    `tests/ci/test_model_manifest.py` reads the same file the same way.
    """

    text = DEFAULTS.read_text(encoding="utf-8")
    block = text.split("aliases:", 1)
    assert len(block) == 2, "default.yaml 에 stt_node 의 aliases 가 없습니다"
    entries: list[str] = []
    for line in block[1].splitlines()[1:]:
        # Comments sit between entries and explain why a form is or is not
        # there; skipping them rather than stopping keeps the whole list in
        # view. Anything else that is not an entry ends the block.
        if line.lstrip().startswith("#"):
            continue
        item = re.match(r"^\s*- (\S+)\s*(?:#.*)?$", line)
        if item is None:
            break
        entries.append(item.group(1))
    return entries


def table(*entries: str) -> dict[str, str]:
    return LEXICON.parse_aliases(entries)


# -- the two traps -----------------------------------------------------------


def test_longest_alias_wins_so_a_monkey_wrench_is_not_a_wrench() -> None:
    """`몽키스패너` contains `스패너`.

    Shortest-match would send the gripper at a different tool on the bench and
    report success while doing it.
    """

    aliases = table("몽키스패너=monkeyspanner", "스패너=wrench")

    assert LEXICON.labels_in_order(LEXICON.resolve("몽키스패너 좀 줘", aliases)) == (
        "monkeyspanner",
    )
    assert LEXICON.labels_in_order(LEXICON.resolve("스패너 좀 줘", aliases)) == ("wrench",)


def test_a_paraphrase_about_a_hammer_does_not_resolve_to_nail() -> None:
    """`못 내리찍는 거` is a hammer, and it contains `못`.

    The table stays silent so the sentence reaches the intent extractor. A hit
    here would be a wrong answer with nothing downstream to doubt it, because
    the policy gate checks confidence and the allowlist, not grounding.
    """

    aliases = LEXICON.parse_aliases(shipped_alias_entries())

    assert LEXICON.resolve("못 내리찍는 거 하나 줘", aliases) == ()
    assert LEXICON.resolve("못 박는 것 좀 집어줘", aliases) == ()
    # The case-marked forms are still reachable: 못 as an adverb never takes one.
    assert LEXICON.labels_in_order(LEXICON.resolve("못을 하나 집어줘", aliases)) == ("nail",)


def test_one_syllable_aliases_are_refused_at_parse_time() -> None:
    with pytest.raises(ValueError, match="shorter than"):
        table("못=nail")


# -- normalization -----------------------------------------------------------


def test_spacing_and_case_do_not_change_the_result() -> None:
    aliases = table("몽키스패너=monkeyspanner", "hammer=hammer")

    assert LEXICON.labels_in_order(LEXICON.resolve("몽키 스패너 줘", aliases)) == ("monkeyspanner",)
    assert LEXICON.labels_in_order(LEXICON.resolve("HAMMER 줘", aliases)) == ("hammer",)


def test_decomposed_hangul_matches_composed_aliases() -> None:
    """NFD input (what some keyboards and copy-paste produce) still matches."""

    import unicodedata

    aliases = table("망치=hammer")
    decomposed = unicodedata.normalize("NFD", "망치 좀 줘")

    assert decomposed != "망치 좀 줘"
    assert LEXICON.labels_in_order(LEXICON.resolve(decomposed, aliases)) == ("hammer",)


# -- order and multiplicity --------------------------------------------------


def test_mention_order_is_preserved_because_it_carries_the_instruction() -> None:
    aliases = table("망치=hammer", "렌치=wrench")

    hits = LEXICON.resolve("망치는 pos2 에 두고 렌치는 pos1 에 둬", aliases)

    assert [hit.label for hit in hits] == ["hammer", "wrench"]
    assert LEXICON.labels_in_order(hits) == ("hammer", "wrench")


def test_repeated_mentions_are_kept_as_hits_and_collapsed_only_by_the_caller() -> None:
    aliases = table("망치=hammer")

    hits = LEXICON.resolve("망치 말고 저 망치", aliases)

    assert len(hits) == 2
    assert LEXICON.labels_in_order(hits) == ("hammer",)


def test_an_empty_table_resolves_nothing_rather_than_guessing() -> None:
    assert LEXICON.resolve("망치 줘", {}) == ()


# -- parameter parsing -------------------------------------------------------


def test_blank_entries_are_skipped_so_the_ros_default_parses() -> None:
    assert LEXICON.parse_aliases([""]) == {}


def test_a_malformed_entry_fails_instead_of_being_dropped() -> None:
    with pytest.raises(ValueError, match="not 'surface=label'"):
        table("망치 hammer")


def test_one_surface_cannot_name_two_objects() -> None:
    with pytest.raises(ValueError, match="cannot name two"):
        table("렌치=wrench", "렌치=monkeyspanner")


def test_an_alias_the_detector_can_never_return_is_reported() -> None:
    aliases = table("망치=hammer", "쇠톱=saw")

    assert LEXICON.unknown_alias_labels(aliases, CLASS_LABELS) == ("saw",)
    assert LEXICON.unknown_alias_labels(table("망치=hammer"), CLASS_LABELS) == ()


# -- the shipped table -------------------------------------------------------


def test_shipped_aliases_parse_and_stay_inside_the_detector_vocabulary() -> None:
    aliases = LEXICON.parse_aliases(shipped_alias_entries())

    assert LEXICON.unknown_alias_labels(aliases, CLASS_LABELS) == ()
    assert set(aliases.values()) <= set(CLASS_LABELS)


def test_shipped_aliases_cover_the_spoken_forms_of_hammer() -> None:
    """해머 / 햄머 / 망치 / hammer all name the same detector class."""

    aliases = LEXICON.parse_aliases(shipped_alias_entries())

    for said in ("해머 줘", "햄머 좀", "망치 하나", "hammer 줘"):
        assert LEXICON.labels_in_order(LEXICON.resolve(said, aliases)) == ("hammer",), said


# -- the provider prompt -----------------------------------------------------


def test_speech_prompt_lists_surfaces_and_respects_the_cap() -> None:
    aliases = table("망치=hammer", "몽키스패너=monkeyspanner")

    assert LEXICON.speech_prompt(aliases, max_chars=200) == "망치, 몽키스패너"
    assert LEXICON.speech_prompt(aliases, max_chars=2) == "망치"
    assert LEXICON.speech_prompt(aliases, max_chars=0) == ""
    assert LEXICON.speech_prompt({}, max_chars=200) == ""
