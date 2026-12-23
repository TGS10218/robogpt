#!/usr/bin/env python3
"""PR 파일 목록이 문서뿐인지 판정한다. CI ``changes`` 잡의 SSOT.

``docs/`` · ``inbox/`` · ``*.md`` 만이면 ``code=false`` (frontend·compose-render
건너뜀). 그 외 경로가 하나라도 있거나 목록이 비면 ``code=true`` (전부 돈다).

빈 diff 와 분류 실패는 건너뛰지 않는다. 잘못 도는 것은 분을 쓰지만, 잘못
건너뛰는 것은 검사를 안 한 채 초록을 만든다.

경로 문자열은 이미 디코드된 유니코드여야 한다. ``git -c core.quotePath=false``
없이 넘기면 한글 inbox 가 8진 이스케이프라 이 필터가 노리는 PR 이 전부
코드로 분류된다.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable
from pathlib import Path

DOC_PREFIXES = ("docs/", "inbox/")


def is_docs_path(path: str) -> bool:
    """#186 셸 ``grep -vE '^(docs/|inbox/)|\\.md$'`` 과 같은 집합."""

    # removeprefix: lstrip("./") 는 문자 집합이라 .docs/x.py 가 docs/x.py 가 된다.
    normalized = path.replace("\\", "/").removeprefix("./")
    if normalized.startswith(DOC_PREFIXES):
        return True
    return normalized.endswith(".md")


def code_flag(paths: Iterable[str]) -> str:
    files = [item.strip() for item in paths if item.strip()]
    if not files:
        return "true"
    if all(is_docs_path(item) for item in files):
        return "false"
    return "true"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--github-output",
        type=Path,
        default=None,
        help="있으면 code=true/false 한 줄을 append (GITHUB_OUTPUT)",
    )
    args = parser.parse_args(argv)
    flag = code_flag(sys.stdin)
    line = f"code={flag}"
    print(line)
    if args.github_output is not None:
        with args.github_output.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
