#!/usr/bin/env python3
"""Check what `check_doc_links.py` deliberately does not: anchors and section order.

Separate entry point, on purpose
    `check_doc_links.py:13-15` says anchors are stripped and not verified —
    "a wrong anchor is a smaller failure than a wrong file, and verifying them
    means parsing every heading's slug". **That judgment still holds**, and this
    script does not overturn it: the fast check stays fast and stays free of a
    slug parser. This one is opt-in, and CI can run it as its own step.

Why it exists anyway
    On 09-08 a document on `main` cited `§2-f` and `§2-h` of a file that had
    neither. The link check was green the whole time, because the file existed
    and only the anchor was wrong. That is the gap this closes.

What it checks
    1. Anchors — every `](path#anchor)` and `](#anchor)` resolves to a heading
       in the target file, by GitHub's slug rules.
    2. Section order — `## N.` headings inside one file ascend. Three PRs
       collided on the same section number on 09-07 (merge window §3-2); the
       numbers were only ever checked by eye.

Verified against GitHub, not only against these tests
    On 09-08 the slug function was compared with GitHub's own rendering of two
    files in this repository — `README.md` (10 headings) and
    `docs/architecture/web-ros.md` (27) — and matched all 37, including
    `ros_domain_id` (underscores kept) and `a-데이터-흐름--보는-쪽` (the em dash's
    two hyphens). Redo it when the slug rules change; it is not a test because
    CI must not depend on the network:

        gh api "repos/<owner>/<repo>/contents/<path>.md" \
          -H "Accept: application/vnd.github.html" |
          grep -o 'id="user-content-[^"]*"'

**A new check's first result should be doubted before the documents are.**
That sentence is here because on 09-08 three sessions each hit it within hours:
this checker's first run flagged five healthy files (the slug function folded
the two spaces around an em dash into one hyphen, where GitHub makes two); an
audit's `endswith("robot.py")` also matched `onrobot.py`; and a `head` on a long
output turned present lines into "not there". If this script reports a finding,
reproduce the anchor on GitHub before editing a document.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_doc_links import (  # noqa: E402
    EXTERNAL_SCHEMES,
    LINK,
    SKIP_DIRS,
    is_skipped,
    markdown_files,
)

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$", re.MULTILINE)
SECTION_NUMBER = re.compile(r"^(\d+(?:\.\d+)*)\.?(?=\s|$)")
FENCE = re.compile(r"^\s*(```|~~~)")
# `<a name="x">` / `<a id="x">` — hand-written anchors are targets too.
HTML_ANCHOR = re.compile(r"<a\s+[^>]*\b(?:name|id)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)


def slugify(heading: str) -> str:
    """GitHub's heading anchor, closely enough for this repository's documents.

    The rule that cost five false positives: **every space becomes its own
    hyphen.** GitHub strips punctuation first and does not collapse what is left,
    so `A — B` (space, em dash, space) is `a--b`, not `a-b`. Do not "tidy" the
    repeated hyphen away.

    Kept: letters, digits (Hangul and CJK included), `-`, `_`, and combining
    marks. Dropped: everything else — this repository writes `·`, `「」`, `⑴`,
    `—` in headings, and GitHub drops them all.
    """

    text = heading.strip().lower()
    # Link syntax in a heading contributes its text, not its target.
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    # Emphasis markers only. `_` is NOT stripped: GitHub keeps underscores, so
    # `ROS_DOMAIN_ID` slugs to `ros_domain_id`. Removing it here made five
    # healthy links look broken on the first run.
    text = re.sub(r"[`*~]", "", text)
    kept = []
    for char in text:
        if char.isalnum() or char in "-_" or unicodedata.category(char).startswith("M"):
            kept.append(char)
        elif char.isspace():
            kept.append(" ")
    return "".join(kept).replace(" ", "-")


def anchors_of(text: str) -> set[str]:
    """Every anchor a reader can jump to in one file.

    Repeated headings get GitHub's `-1`, `-2` suffixes, so a document with two
    `## 정리` sections offers `정리` and `정리-1`.
    """

    found: set[str] = set()
    seen: dict[str, int] = {}
    for _, heading in headings(text):
        slug = slugify(heading)
        if not slug:
            continue
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(slug if count == 0 else f"{slug}-{count}")
    found.update(HTML_ANCHOR.findall(text))
    return found


def headings(text: str) -> list[tuple[int, str]]:
    """`(level, text)` for headings outside fenced code blocks.

    A `# comment` line inside a shell block is not a heading, and this repository
    is full of shell blocks.
    """

    out: list[tuple[int, str]] = []
    fence: str | None = None
    for line in text.splitlines():
        opener = FENCE.match(line)
        if opener is not None:
            marker = opener.group(1)
            if fence is None:
                fence = marker
            elif line.strip().startswith(fence):
                fence = None
            continue
        if fence is not None:
            continue
        match = HEADING.match(line)
        if match is not None:
            out.append((len(match.group(1)), match.group(2)))
    return out


@dataclass(frozen=True)
class Survey:
    """What the run looked at, and what it did not.

    A check that reports only failures says nothing about its own reach. This
    one is skipped over: `docs/reference/` is a verbatim archive and the caches
    are not repository content — reasons live in `check_doc_links`'s SKIP_DIRS —
    but a reason is not a count. Without the count, that archive could grow and
    nobody would see the checked share shrink.

    `line_citations` is the other silence, and it is the one that matters. The
    drift found on 09-08 was a `gripper.py:22` citation whose lines moved under
    it — **and those are written in backticks, not as links**, so no link-shaped
    check will ever see them. This counts them so queue 39 decides with a number
    instead of an impression. It does **not** verify them: whether a line
    citation must carry a symbol is that decision, not this file's.
    """

    checked: int
    skipped: dict[str, int]
    line_citations: int


LINE_CITATION = re.compile(r"`[^`\n]*\.(?:py|ts|tsx|msg|srv|yaml|yml|md):\d+")


def survey(root: Path) -> Survey:
    """Count the reach, per skipped directory.

    One number for "skipped" would hide which directory it came from — a local
    `.venv` and the `docs/reference/` archive are not the same omission, and only
    the second is repository content.
    """

    checked = markdown_files(root)
    skipped: dict[str, int] = {}
    for path in root.rglob("*.md"):
        parts = path.relative_to(root).parts
        if not is_skipped(parts):
            continue
        for name in parts:
            if name in SKIP_DIRS:
                skipped[name] = skipped.get(name, 0) + 1
                break
    citations = 0
    for path in checked:
        citations += len(LINE_CITATION.findall(path.read_text(encoding="utf-8")))
    return Survey(checked=len(checked), skipped=skipped, line_citations=citations)


def bad_anchors(root: Path) -> list[str]:
    cache: dict[Path, set[str]] = {}
    problems: list[str] = []
    for path in markdown_files(root):
        text = path.read_text(encoding="utf-8")
        for match in LINK.finditer(text):
            target = match.group(1)
            if target.startswith(EXTERNAL_SCHEMES):
                continue
            file_part, _, anchor = target.partition("#")
            if not anchor:
                continue
            anchor = unquote(anchor).lower()
            if file_part:
                resolved = unquote(file_part)
                base = root if resolved.startswith("/") else path.parent
                destination = (base / resolved.lstrip("/")).resolve()
            else:
                destination = path
            if destination.suffix != ".md" or not destination.exists():
                # A missing file is the other checker's finding, not this one's.
                continue
            if destination not in cache:
                cache[destination] = anchors_of(destination.read_text(encoding="utf-8"))
            if anchor not in cache[destination]:
                line = text.count("\n", 0, match.start()) + 1
                problems.append(f"{path.relative_to(root)}:{line} -> {target}")
    return problems


def out_of_order_sections(root: Path) -> list[str]:
    """`## N.` numbers that go backwards inside one file.

    Dotted numbers are read as they are written: `## 6.5` is 6.5 and follows
    `## 6.` legitimately. Reading it as a bare 6 made three healthy documents
    look broken on the first run — `6.5`, `8.5`, `8.7` are subsections, not
    repeats. Equal numbers still count as backwards: two `## 3.` sections are
    the collision this is looking for (merge window §3-2, three PRs on 09-07).

    Only `##`. Deeper levels are numbered `N-M` by hand and their order is a
    different argument.
    """

    problems: list[str] = []
    for path in markdown_files(root):
        text = path.read_text(encoding="utf-8")
        previous: tuple[int, ...] | None = None
        for level, heading in headings(text):
            if level != 2:
                continue
            match = SECTION_NUMBER.match(heading.strip())
            if match is None:
                continue
            number = tuple(int(part) for part in match.group(1).split("."))
            if previous is not None and number <= previous:
                shown = ".".join(str(part) for part in number)
                before = ".".join(str(part) for part in previous)
                problems.append(
                    f"{path.relative_to(root)}: section {shown} follows {before} ({heading!r})"
                )
            previous = number
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--anchors-only", action="store_true")
    parser.add_argument("--sections-only", action="store_true")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    reach = survey(root)
    failures: list[str] = []
    if not args.sections_only:
        anchor_problems = bad_anchors(root)
        failures.extend(f"anchor not found: {item}" for item in anchor_problems)
    if not args.anchors_only:
        failures.extend(f"section order: {item}" for item in out_of_order_sections(root))

    skipped = ", ".join(f"{name} {count}" for name, count in sorted(reach.skipped.items()))
    print(
        f"looked at {reach.checked} markdown files"
        + (f"; skipped {skipped}" if skipped else "")
        + f"; {reach.line_citations} `file:line` citations were counted, not checked"
    )
    if failures:
        print("document structure problems:", file=sys.stderr)
        for entry in failures:
            print(f"  {entry}", file=sys.stderr)
        print(
            "\nDoubt this checker before the documents: reproduce one anchor on "
            "GitHub first (see this file's docstring).",
            file=sys.stderr,
        )
        return 1
    print("ok: anchors and section order")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
