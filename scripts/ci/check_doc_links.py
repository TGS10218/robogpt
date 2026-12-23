#!/usr/bin/env python3
"""Fail CI when a Markdown file links to a path that is not in the tree.

Why this exists
    `#49` split flat `docs/*.md` into `docs/<kind>/` and left several links
    pointing at the old paths. Nothing failed: git does not resolve links,
    and a moved file is a fresh add, not a conflict. The same restructure
    also left a new runbook at the old flat path. Both were found by hand.

Scope
    Relative targets only. External URLs (`http`, `https`, `mailto`) are not
    fetched — CI has no business depending on the network, and a link check
    that needs it is a flake generator. Anchors (`#section`) are stripped and
    not verified; a wrong anchor is a smaller failure than a wrong file, and
    verifying them means parsing every heading's slug.

    `docs/reference/` is skipped: it is a verbatim archive of course material
    (AGENTS.md operating-asset rule), so its links describe the original site,
    not this tree.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

# Inline links only: `[text](target)`. Reference-style definitions are not used
# in this repo, and adding a second syntax without a case to cover is scaffold.
LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)>\s]+)>?\s*(?:\"[^\"]*\")?\)")
EXTERNAL_SCHEMES = ("http://", "https://", "mailto:", "ftp://", "tel:")
# `reference` is the course-material archive; the rest is tool output —
# .pytest_cache ships its own README.md, and a cache the run itself created is
# not repository content. Dot-directories are NOT skipped wholesale:
# .github/pull_request_template.md is repository content.
SKIP_DIRS = frozenset(
    {
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "__pycache__",
        "node_modules",
        "reference",
    }
)


def is_skipped(parts: tuple[str, ...]) -> bool:
    return bool(SKIP_DIRS & set(parts))


def markdown_files(root: Path) -> list[Path]:
    return sorted(
        path for path in root.rglob("*.md") if not is_skipped(path.relative_to(root).parts)
    )


def broken_links(root: Path) -> list[str]:
    broken = []
    for path in markdown_files(root):
        text = path.read_text(encoding="utf-8")
        for match in LINK.finditer(text):
            target = match.group(1)
            if target.startswith(EXTERNAL_SCHEMES) or target.startswith("#"):
                continue
            # A leading `/` in Markdown is site-absolute, not filesystem-absolute.
            resolved = unquote(target.split("#", 1)[0])
            if not resolved:
                continue
            base = root if resolved.startswith("/") else path.parent
            if not (base / resolved.lstrip("/")).exists():
                line = text.count("\n", 0, match.start()) + 1
                broken.append(f"{path.relative_to(root)}:{line} -> {target}")
    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)

    broken = broken_links(args.root.resolve())
    if broken:
        print("broken relative Markdown links:", file=sys.stderr)
        for entry in broken:
            print(f"  {entry}", file=sys.stderr)
        return 1
    print(f"ok: {len(markdown_files(args.root.resolve()))} markdown files, no broken links")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
