"""Deterministic tool lexicon: STT text -> canonical detector labels.

No model runs here. `망치` and `해머` name the same object as far as this task
is concerned, and deciding that needs a table, not a network call — a table is
free, identical on every run, and testable in CI. The LLM extractor keeps what
a table cannot do: open-ended paraphrases such as `못 내리찍는 거` are
deliberately **not** in the table.

Canonical labels are the detector's class names (`class_allowlist` in
`rokey_p2_bringup/config/default.yaml`). An alias pointing anywhere else names
an object the vision stage can never produce, so `unknown_alias_labels` reports
it the way `rokey_p2_vision.publish_gate.unreachable_labels` does.

Two traps in our own vocabulary that this module exists to keep closed:

- `몽키스패너` contains `스패너`. Shortest-match would label a monkey wrench
  `wrench` and send the gripper at the wrong tool, with full deterministic
  confidence and no LLM to blame. Matching is longest-first and non-overlapping.
- `못`(nail) is also the Korean negation adverb, and `못 내리찍는 거` — a
  paraphrase we *want* to end up at `hammer` — contains it. A one-syllable
  alias would answer `nail` to a sentence that says nothing about a nail, so
  `parse_aliases` refuses aliases shorter than `MIN_ALIAS_LENGTH`. The spoken
  forms that are safe are the ones carrying a case particle (`못을`, `못이`,
  `못은`): 못 as an adverb is never followed by one. `못 줘` still produces no
  hit, and that is the intended outcome — silence here hands the sentence to
  the extractor instead of answering it wrongly.

`tests/test_voice_lexicon.py` holds both.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from typing import NamedTuple

# One syllable is never enough. See the module docstring: `못` is the case that
# forced this, and a numeric floor is the only form of that rule a future alias
# list cannot forget to apply.
MIN_ALIAS_LENGTH = 2


class LexiconHit(NamedTuple):
    """One alias found in the transcript, with where it was found."""

    label: str
    surface: str
    index: int


def normalize(text: str) -> str:
    """Casefold, drop whitespace, and settle Hangul to a single code-point form.

    Whitespace is removed rather than collapsed so `몽키 스패너` and
    `몽키스패너` are the same key — Korean speech has no reliable spacing and
    the STT provider guesses it differently between runs.

    NFC matters for Hangul specifically: the same syllable can arrive composed
    or as separate jamo depending on who typed the alias list and what the
    provider returned, and the two never compare equal as strings.
    """

    folded = unicodedata.normalize("NFC", text).casefold()
    return "".join(folded.split())


def parse_aliases(entries: Sequence[str]) -> dict[str, str]:
    """Parse `surface=label` parameter entries into a normalized alias table.

    Blank entries are skipped so the ROS parameter can keep its `[""]` default
    (the same convention `class_allowlist` uses). Everything else is a hard
    error: a malformed or too-short alias silently dropped at startup is a
    lexicon that quietly stops resolving a tool halfway through a demo.
    """

    aliases: dict[str, str] = {}
    for entry in entries:
        text = str(entry).strip()
        if not text:
            continue
        surface, separator, label = text.partition("=")
        if not separator:
            raise ValueError(f"alias entry {entry!r} is not 'surface=label'")
        key = normalize(surface)
        value = label.strip()
        if not key or not value:
            raise ValueError(f"alias entry {entry!r} has an empty surface or label")
        if len(key) < MIN_ALIAS_LENGTH:
            raise ValueError(
                f"alias {surface!r} is shorter than {MIN_ALIAS_LENGTH} characters; "
                "one-syllable aliases match inside unrelated words "
                "(`못` is also the negation adverb, so `못 내리찍는 거` would resolve to nail)"
            )
        if key in aliases and aliases[key] != value:
            raise ValueError(
                f"alias {surface!r} maps to both {aliases[key]!r} and {value!r}; "
                "one surface form cannot name two objects"
            )
        aliases[key] = value
    return aliases


def unknown_alias_labels(aliases: dict[str, str], labels: Iterable[str]) -> tuple[str, ...]:
    """Alias targets the detector never emits, sorted. Empty when all are reachable.

    Not an exception: the caller logs these. An alias for a class the model was
    not trained on resolves happily and then every downstream lookup finds
    nothing, which reads like a vision failure rather than a vocabulary typo.
    """

    known = {label for label in labels if label}
    return tuple(sorted({label for label in aliases.values() if label not in known}))


def resolve(text: str, aliases: dict[str, str]) -> tuple[LexiconHit, ...]:
    """Every alias occurrence in `text`, in order, longest-first, non-overlapping.

    Order is kept because it carries meaning: `hammer 는 pos2 에, wrench 는
    pos1 에` is a different instruction from the reverse. Repeats are kept too —
    de-duplicating is the caller's decision, and `labels_in_order` does it.

    `index` is an offset into the *normalized* text, not the raw transcript. It
    orders hits; it does not point at a place a human can highlight.
    """

    if not aliases:
        return ()
    haystack = normalize(text)
    # Longest first: `몽키스패너` has to win over the `스패너` inside it.
    ordered = sorted(aliases, key=len, reverse=True)
    hits: list[LexiconHit] = []
    index = 0
    while index < len(haystack):
        for surface in ordered:
            if haystack.startswith(surface, index):
                hits.append(LexiconHit(aliases[surface], surface, index))
                index += len(surface)
                break
        else:
            index += 1
    return tuple(hits)


def labels_in_order(hits: Sequence[LexiconHit]) -> tuple[str, ...]:
    """Distinct labels in first-mention order."""

    seen: dict[str, None] = {}
    for hit in hits:
        seen.setdefault(hit.label, None)
    return tuple(seen)


def speech_prompt(aliases: dict[str, str], *, max_chars: int) -> str:
    """A vocabulary hint for the STT provider's `prompt`, or "" when there is none.

    Providers bias decoding toward words that appear in `prompt`, which is the
    only lever this stage has over how `몽키스패너` comes back spelled. It is a
    hint, not a constraint: nothing here can make the provider return one of
    these words, and nothing downstream may assume it did.

    `max_chars` is a parameter because the documented cap is in tokens, not
    characters, and Korean tokenizes at roughly one token per syllable — the
    character cut is a deliberate under-approximation. **확인 필요**: the exact
    upstream limit for the model we settle on.
    """

    if not aliases or max_chars <= 0:
        return ""
    prompt = ""
    for surface in sorted(aliases):
        candidate = f"{prompt}, {surface}" if prompt else surface
        if len(candidate) > max_chars:
            break
        prompt = candidate
    return prompt
