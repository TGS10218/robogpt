"""처리 지연 계측의 값 계산과 로그 한 줄. rclpy 를 import 하지 않는다.

`detection_node` 가 재는 것은 [`phase2-gate.md`](../../../docs/operations/phase2-gate.md)
§③ 이 정의한 **처리 지연**이다. 시작은 콜백이 `_busy` 검사를 통과해 추론에
들어간 순간, 끝은 `publish` 직전이고 **둘 다 노드 시계**다.

노드 시계여야 하는 이유가 있다. `DetectionArray.header.stamp` 는 카메라 stamp 의
복사이므로(같은 §③) 발행된 메시지의 두 필드를 빼서 이 값을 만들 수 없고,
`now − header.stamp` 는 신선도이지 처리 지연이 아니다 — bag 재생에서 그것은
녹화 시각과 벽시계의 차이가 된다.

p95 는 여기서 계산하지 않는다. 이 모듈은 한 프레임의 숫자만 만들고, 워밍업
제외와 `k = ceil(0.95·n) − 1` 은 로그를 읽는 측정 스크립트(P3-S)의 몫이다.

**시계가 거꾸로 가면 숫자를 만들지 않고 `ValueError` 를 낸다.** 음수 지연을
0 이나 절댓값으로 바꾸면 표본에 조용히 섞여 p95 를 낮춘다.
"""

from __future__ import annotations

import math

LOG_PREFIX = "rokey_latency"
"""로그 한 줄의 첫 토큰. 측정 스크립트가 이것으로 줄을 고른다."""

MS_DECIMALS = 3
"""밀리초 소수 자릿수. 노드 시계가 나노초라 마이크로초까지 남는다."""

NANOSEC_MAX = 999_999_999


def processing_ms(start_ns: int, end_ns: int) -> float:
    """노드 시계 두 값의 차이를 밀리초로.

    `end_ns` 가 `start_ns` 보다 앞서면 `ValueError`. 같은 콜백 안의 두 시각이라
    정상 동작에서는 일어나지 않고, 일어났다면 시계가 바뀐 것이라 그 프레임의
    지연은 알 수 없다.
    """

    if not isinstance(start_ns, int) or not isinstance(end_ns, int):
        raise ValueError(f"시각은 나노초 정수여야 합니다: start={start_ns!r} end={end_ns!r}")
    if end_ns < start_ns:
        raise ValueError(
            f"끝이 시작보다 앞섭니다 — 시계가 거꾸로 갔습니다: start={start_ns} end={end_ns}"
        )
    return (end_ns - start_ns) / 1_000_000


def latency_log_line(
    *,
    processing_ms: float,
    dropped_total: int,
    stamp_sec: int,
    stamp_nanosec: int,
) -> str:
    """발행된 프레임 하나의 고정 형식 로그 한 줄.

        rokey_latency processing_ms=<float> dropped_total=<int> stamp=<sec>.<nanosec>

    `stamp` 은 그 프레임의 **카메라 stamp**(`Image.header.stamp`)다. 지연 계산에는
    쓰지 않고, 로그 줄을 bag 의 프레임에 다시 붙이기 위한 식별자다.

    `stamp_nanosec` 은 9자리로 채운다. 채우지 않으면 `1.5` 가 1.5초인지 5나노초인지
    갈리지 않아 줄을 시각으로 되읽을 수 없다.

    `dropped_total` 은 `_busy` 로 버린 프레임의 **누적** 수다. 이 줄이 있는 프레임은
    발행된 프레임이므로 그 수에 들어가지 않는다.
    """

    if not math.isfinite(processing_ms):
        raise ValueError(f"지연이 유한한 수가 아닙니다: {processing_ms!r}")
    if processing_ms < 0:
        raise ValueError(f"지연이 음수입니다: {processing_ms!r}")
    if not isinstance(dropped_total, int) or dropped_total < 0:
        raise ValueError(f"drop 수는 0 이상 정수여야 합니다: {dropped_total!r}")
    if not isinstance(stamp_sec, int) or not isinstance(stamp_nanosec, int):
        raise ValueError(f"stamp 은 정수여야 합니다: {stamp_sec!r}.{stamp_nanosec!r}")
    if not 0 <= stamp_nanosec <= NANOSEC_MAX:
        raise ValueError(f"stamp 나노초가 범위를 벗어납니다: {stamp_nanosec}")
    return (
        f"{LOG_PREFIX} "
        f"processing_ms={processing_ms:.{MS_DECIMALS}f} "
        f"dropped_total={dropped_total} "
        f"stamp={stamp_sec}.{stamp_nanosec:09d}"
    )
