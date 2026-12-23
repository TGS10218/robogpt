#!/usr/bin/env python3
"""P2-G 처리 지연 로그에서 게이트 ③ p95 를 계산한다.

로그 형식의 SSOT 는 ``ros2/rokey_p2_vision/rokey_p2_vision/latency.py`` 다.
이 스크립트는 한 줄을 다시 만들지 않고, 이미 찍힌 줄을 읽어 §③ 식대로
접는다. 값은 실기(A1 bag + 계측이 든 vision 이미지)에서 잰다.

    rokey_latency processing_ms=<소수 3자리> dropped_total=<int> stamp=<sec>.<나노초 9자리>

시계 역행 프레임은 노드가 줄 대신 ``latency log skipped:`` 경고를 남긴다.
그 프레임을 0 으로 채우지 않고 빠진 수만 센다. ``dropped_total`` 은 마지막
발행 줄의 누적 drop 이며, busy drop 표본을 p95 에 넣지 않는다.

워밍업은 앞쪽이 뚜렷이 큰 구간을 **몇 장인지 인자로** 받는다. 미리 30 을
정하지 않는다(§③). ``k = ceil(0.95·n) − 1``, 보간 없음. n=0 이면 숫자가 없다.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

# latency.py LOG_PREFIX / 로그 한 줄 형식과 같아야 한다. 노드를 import 하지 않는다.
LOG_PREFIX = "rokey_latency"
SKIP_MARKER = "latency log skipped:"
LINE_PATTERN = re.compile(
    r"(?:^|\s)rokey_latency processing_ms=(\d+\.\d{3}) dropped_total=(\d+) "
    r"stamp=(\d+)\.(\d{9})(?:\s|$)"
)


def p95_of(samples: Sequence[float]) -> float | None:
    """워밍업 제외 n개 지연의 p95. ``k = ceil(0.95·n) − 1``, 보간 없음."""

    n = len(samples)
    if n == 0:
        return None
    ordered = sorted(samples)
    k = math.ceil(0.95 * n) - 1
    k = max(0, min(k, n - 1))
    return ordered[k]


def parse_latency_log(lines: Iterable[str]) -> tuple[list[float], int, int | None]:
    """발행 프레임 지연, 시계 역행으로 빠진 수, 마지막 ``dropped_total``.

    ``rokey_latency`` 가 첫 토큰이 아닌 ROS 로거 접두가 있어도 페이로드만 본다.
    매칭되지 않는 줄(busy throttle 등)은 무시한다.
    """

    samples: list[float] = []
    skipped_clock = 0
    dropped_total: int | None = None
    for raw in lines:
        line = raw.rstrip("\n")
        if SKIP_MARKER in line:
            skipped_clock += 1
            continue
        match = LINE_PATTERN.search(line)
        if match is None:
            continue
        samples.append(float(match.group(1)))
        dropped_total = int(match.group(2))
    return samples, skipped_clock, dropped_total


def summarize(
    samples: Sequence[float],
    *,
    warmup: int,
    skipped_clock: int,
    dropped_total: int | None,
) -> dict[str, object]:
    if warmup < 0:
        raise ValueError(f"warmup 은 0 이상이어야 합니다: {warmup}")
    discarded = min(warmup, len(samples))
    kept = list(samples[discarded:])
    p95 = p95_of(kept)
    payload: dict[str, object] = {
        "metric": "processing_p95",
        "n": len(kept),
        "warmup_discarded": discarded,
        "skipped_clock": skipped_clock,
        "k": None if not kept else math.ceil(0.95 * len(kept)) - 1,
        "p95_ms": None if p95 is None else round(p95, 3),
        "dropped_total": dropped_total,
    }
    return payload


def emit_json(payload: dict[str, object]) -> None:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "log",
        nargs="?",
        type=Path,
        help="P2-G 로그 파일. 생략하면 stdin",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=0,
        help="앞에서 버릴 발행 프레임 수. 기본 0. 미리 30 을 정하지 않는다",
    )
    args = parser.parse_args(argv)
    if args.log is None:
        text_lines = sys.stdin
        samples, skipped, dropped = parse_latency_log(text_lines)
    else:
        try:
            samples, skipped, dropped = parse_latency_log(
                args.log.read_text(encoding="utf-8").splitlines()
            )
        except OSError as error:
            print(f"cannot read log: {error}", file=sys.stderr)
            return 2
    try:
        payload = summarize(
            samples,
            warmup=args.warmup,
            skipped_clock=skipped,
            dropped_total=dropped,
        )
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    emit_json(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
