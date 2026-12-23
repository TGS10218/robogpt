#!/usr/bin/env python3
"""하네스 「토픽 수신 요약」과 vision ``rokey_latency`` 줄을 JSON 한 줄로 접는다.

M4d·M4e·화요일 라이브에서 손으로 세지 않기 위한 것이다. 값은 세고,
임계값·합격/불합격을 붙이지 않는다. ``lost_in_node`` 가 음수여도 0 으로
바꾸지 않는다.

토픽 이름은 ``scripts/replay_bag.py`` ``COUNT_TOPICS`` 와 같아야 한다.
``camera_info_received`` 는 color·aligned 두 camera_info 를 더한 값이다.
노드가 구독하는 color camera_info 만 보려면 요약 블록의 해당 줄을 보면 된다.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path

# replay_bag.COUNT_TOPICS. 이 스크립트는 ROS 클라이언트를 import 하지 않는다.
COLOR_IMAGE_TOPIC = "/camera/camera/color/image_raw"
ALIGNED_DEPTH_TOPIC = "/camera/camera/aligned_depth_to_color/image_raw"
COLOR_INFO_TOPIC = "/camera/camera/color/camera_info"
ALIGNED_INFO_TOPIC = "/camera/camera/aligned_depth_to_color/camera_info"
DETECTIONS_TOPIC = "/rokey/detections"

TOPIC_TO_FIELD: dict[str, str] = {
    COLOR_IMAGE_TOPIC: "color_received",
    ALIGNED_DEPTH_TOPIC: "depth_received",
    COLOR_INFO_TOPIC: "camera_info_received",
    ALIGNED_INFO_TOPIC: "camera_info_received",
    DETECTIONS_TOPIC: "detections",
}

SUMMARY_HEADING = "토픽 수신 요약"
TOPIC_LINE = re.compile(r"^\s*(/\S+):\s*(-?\d+)\s*$")

# processing_p95.py / latency.py 와 같아야 한다. 노드를 import 하지 않는다.
LOG_PREFIX = "rokey_latency"
SKIP_MARKER = "latency log skipped:"
LINE_PATTERN = re.compile(
    r"(?:^|\s)rokey_latency processing_ms=(\d+\.\d{3}) dropped_total=(\d+) "
    r"stamp=(\d+)\.(\d{9})(?:\s|$)"
)

ZERO_COUNTS: dict[str, int] = {
    "color_received": 0,
    "depth_received": 0,
    "camera_info_received": 0,
    "detections": 0,
}


def parse_topic_summary(text: str) -> dict[str, int]:
    """마지막 「토픽 수신 요약」 블록만 본다. 없는 토픽은 0."""

    counts = dict(ZERO_COUNTS)
    in_block = False
    for line in text.splitlines():
        if line.strip() == SUMMARY_HEADING:
            in_block = True
            counts = dict(ZERO_COUNTS)
            continue
        if not in_block:
            continue
        match = TOPIC_LINE.match(line)
        if match is None:
            if line.strip() == "":
                continue
            in_block = False
            continue
        field = TOPIC_TO_FIELD.get(match.group(1))
        if field is not None:
            counts[field] += int(match.group(2))
    return counts


def count_latency_lines(text: str) -> int:
    """``rokey_latency`` 페이로드 줄만. ``latency log skipped:`` 는 세지 않는다."""

    n = 0
    for raw in text.splitlines():
        if SKIP_MARKER in raw:
            continue
        if LINE_PATTERN.search(raw) is not None:
            n += 1
    return n


def report(summary_text: str, latency_text: str) -> dict[str, int]:
    counts = parse_topic_summary(summary_text)
    payload = {
        "color_received": counts["color_received"],
        "depth_received": counts["depth_received"],
        "camera_info_received": counts["camera_info_received"],
        "detections": counts["detections"],
        "latency_lines": count_latency_lines(latency_text),
        "lost_in_node": counts["color_received"] - counts["detections"],
    }
    return payload


def emit_json(payload: Mapping[str, int]) -> None:
    print(json.dumps(dict(payload), ensure_ascii=False, separators=(",", ":")))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "summary",
        type=Path,
        help="하네스가 찍은 「토픽 수신 요약」 블록이 들어 있는 텍스트",
    )
    parser.add_argument(
        "logs",
        type=Path,
        help="docker logs vision 등 rokey_latency 줄이 들어 있는 텍스트",
    )
    args = parser.parse_args(argv)
    try:
        summary_text = args.summary.read_text(encoding="utf-8")
        latency_text = args.logs.read_text(encoding="utf-8")
    except OSError as error:
        print(f"cannot read: {error}", file=sys.stderr)
        return 2
    emit_json(report(summary_text, latency_text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
