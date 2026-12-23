#!/usr/bin/env python3
"""블로킹 모션 in-flight 중 estop 진입 지연과 동시 모션 409 를 HTTP 로 잰다.

ADR 0002 결정 4·5. 진입점은 둘이다.

- ``POST /api/runtime/stop``
- ``POST /api/robot/commands`` ``{kind: emergency_stop}``

동시 모션 2건 중 하나는 **즉시** 409 여야 하고, 대기 후 성공은 계약 실패다.
손으로 두 번 눌러 본 409 는 근거가 아니다. 이 스크립트가 재현한다.

블로킹 명령은 ``--blocking-kind`` 로 고른다. 기본은 ``jog`` 이고 기존 기록이
그대로 재현된다. ``home`` 은 겹침 창이 더 두꺼울 때 쓴다 — jog 가 86ms 만에
끝나 estop(51.5ms) 과의 겹침이 35ms 였던 실측 때문이다. 둘 다 allowlist 안
``RobotCommandKind`` 이고 ``SERIALIZED_KINDS`` 로 같은 모션 슬롯을 잡는다.
allowlist 는 이 스크립트가 늘리지 않는다(ADR 0003 결정 4).

**``home`` 의 200 은 완료가 아니라 접수다.** T8 에서 확인됐듯 ``home`` 은 로봇이
멈추기를 기다리지 않고 반환한다. 이 스크립트는 상태·소요만 기록하고 응답으로
완료를 판정하지 않는다.

먼저 ``ROKEY_COMPOSITION=main`` fake 구성에서 돈다. 모션 슬롯은 있다
(``MotionSlot``, ADR 0002 결정 5). ``FakeRobotControl.execute`` 가 즉시
반환하면 두 모션이 슬롯을 동시에 점유하지 못해 둘 다 200 이다. 그 경우
숫자를 지어내지 않고 JSON 에 실제 status·소요를 남긴다. 겹침은 블로킹
모션(실기·가상 로봇, 또는 단위 테스트의 지연 fake)에서만 생긴다.

어댑터 estop 예산 2s 와 runtime 정지 시퀀스 30s(SIGTERM 이 그 안에 들어와야
한다)는 JSON 에 ADR 숫자로 남긴다. HTTP 왕복이 그 숫자보다 짧다고 어댑터
브리징이 된 것은 아니다 — 별도 스레드 Future 는
``tests/test_ros_robot_adapter.py`` 의 fake 가 잠근다. 값은 실기에서 잰다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

# api/auth.py HEADER 와 같아야 한다. 계약 테스트가 둘을 맞춘다.
OPERATOR_HEADER = "X-Operator-Token"
# ports.robot / runtime_lifecycle 과 같아야 한다. 계약 테스트가 맞춘다.
ADAPTER_ESTOP_BUDGET_S = 2.0
RUNTIME_STOP_BUDGET_S = 30.0
# domain.robot 의 SERIALIZED_KINDS 와 같은 둘. allowlist 를 늘리지 않는다.
# 계약 테스트가 이 튜플과 SERIALIZED_KINDS 를 맞춘다.
BLOCKING_KINDS = ("jog", "home")
DEFAULT_BLOCKING_KIND = "jog"


def emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def jog_command(command_id: str) -> dict[str, Any]:
    return {
        "command_id": command_id,
        "kind": "jog",
        "axis": "x",
        "distance": 1.0,
    }


def home_command(command_id: str) -> dict[str, Any]:
    # home 은 axis·distance 를 받지 않는다 (domain.RobotCommand.validate_shape).
    return {"command_id": command_id, "kind": "home"}


def blocking_command(kind: str, command_id: str) -> dict[str, Any]:
    """슬롯을 잡는 명령 본문. 종류만 갈아끼우고 새 kind 를 만들지 않는다."""

    if kind == "jog":
        return jog_command(command_id)
    if kind == "home":
        return home_command(command_id)
    raise ValueError(f"blocking kind must be one of {BLOCKING_KINDS}: {kind!r}")


def emergency_stop_command(command_id: str = "estop-measure") -> dict[str, Any]:
    return {"command_id": command_id, "kind": "emergency_stop"}


def _headers(operator_token: str | None) -> dict[str, str]:
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if operator_token:
        headers[OPERATOR_HEADER] = operator_token
    return headers


def http_post(
    url: str,
    body: dict[str, Any] | None,
    *,
    headers: dict[str, str],
    timeout: float,
) -> tuple[int, float, bytes]:
    """상태 코드, 왕복 ms, 응답 본문. 실패를 성공으로 바꾸지 않는다."""

    payload = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            elapsed_ms = (time.perf_counter() - started) * 1000
            return int(response.status), elapsed_ms, raw
    except urllib.error.HTTPError as error:
        raw = error.read()
        elapsed_ms = (time.perf_counter() - started) * 1000
        return int(error.code), elapsed_ms, raw
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        elapsed_ms = (time.perf_counter() - started) * 1000
        raise RuntimeError(f"POST {url} failed after {elapsed_ms:.3f}ms: {error}") from error


def response_code(raw: bytes) -> str | None:
    """JSON 본문의 ``code`` 필드. 없거나 형식이 아니면 None. 성공을 지어내지 않는다."""

    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    code = payload.get("code")
    return code if isinstance(code, str) else None


def immediate_409(statuses: list[int], elapsed_ms: list[float]) -> bool:
    """409 가 블로킹 200 보다 먼저 돌아왔는가. 대기 후 200 은 False."""

    if 409 not in statuses:
        return False
    blocked = [ms for status, ms in zip(statuses, elapsed_ms, strict=True) if status == 200]
    rejected = [ms for status, ms in zip(statuses, elapsed_ms, strict=True) if status == 409]
    if not rejected:
        return False
    if not blocked:
        return True
    return min(rejected) < min(blocked)


def measure(
    base_url: str,
    *,
    operator_token: str | None,
    timeout: float,
    blocking_kind: str = DEFAULT_BLOCKING_KIND,
) -> dict[str, Any]:
    if blocking_kind not in BLOCKING_KINDS:
        raise ValueError(f"blocking kind must be one of {BLOCKING_KINDS}: {blocking_kind!r}")
    root = base_url.rstrip("/")
    headers = _headers(operator_token)
    commands = f"{root}/api/robot/commands"
    stop_url = f"{root}/api/runtime/stop"

    origin_lock = threading.Lock()
    origin: float | None = None

    def issued_at_ms() -> float:
        """첫 jog 송신 시각을 0 으로 둔다. 왕복 ms 가 아니라 보낸 시각이다."""

        nonlocal origin
        now = time.perf_counter()
        with origin_lock:
            if origin is None:
                origin = now
                return 0.0
            return (now - origin) * 1000

    def blocking(command_id: str) -> tuple[str, int, float, float, str | None]:
        issued = issued_at_ms()
        status, ms, raw = http_post(
            commands,
            blocking_command(blocking_kind, command_id),
            headers=headers,
            timeout=timeout,
        )
        return command_id, status, ms, issued, response_code(raw)

    def emergency() -> tuple[int, float, float]:
        issued = issued_at_ms()
        status, ms, _ = http_post(
            commands,
            emergency_stop_command(),
            headers=headers,
            timeout=timeout,
        )
        return status, ms, issued

    def runtime_stop() -> tuple[int, float, float]:
        # runtime/stop 은 본문이 없다. Content-Type 만 있는 빈 POST 도 허용한다.
        issued = issued_at_ms()
        empty_headers = {key: value for key, value in headers.items() if key != "Content-Type"}
        status, ms, _ = http_post(stop_url, None, headers=empty_headers, timeout=timeout)
        return status, ms, issued

    with ThreadPoolExecutor(max_workers=4) as pool:
        jog_futures = [pool.submit(blocking, f"{blocking_kind}-{index}") for index in range(2)]
        # 블로킹 모션이 서버에 걸린 뒤에 진입점을 두드린다. 대기는 하지 않는다.
        time.sleep(0.05)
        stop_future = pool.submit(runtime_stop)
        estop_future = pool.submit(emergency)
        jog_results = [future.result() for future in as_completed(jog_futures)]
        stop_status, stop_ms, stop_issued = stop_future.result()
        estop_status, estop_ms, estop_issued = estop_future.result()

    jog_results.sort(key=lambda item: item[0])
    statuses = [item[1] for item in jog_results]
    jog_ms = [round(item[2], 3) for item in jog_results]
    jog_issued = [round(item[3], 3) for item in jog_results]
    jog_codes = [item[4] for item in jog_results]
    return {
        "metric": "estop_entry",
        # jog_* 키는 어떤 kind 로 쟀든 이름을 바꾸지 않는다 — 기록 문서가 인용한다.
        # 어떤 kind 였는지는 이 키 하나로만 판별한다.
        "blocking_kind": blocking_kind,
        "runtime_stop_ms": round(stop_ms, 3),
        "runtime_stop_status": stop_status,
        "runtime_stop_issued_at_ms": round(stop_issued, 3),
        "emergency_stop_ms": round(estop_ms, 3),
        "emergency_stop_status": estop_status,
        "emergency_stop_issued_at_ms": round(estop_issued, 3),
        "jog_statuses": statuses,
        "jog_ms": jog_ms,
        "jog_issued_at_ms": jog_issued,
        "jog_codes": jog_codes,
        "immediate_409": immediate_409(statuses, [item[2] for item in jog_results]),
        "adapter_estop_budget_s": ADAPTER_ESTOP_BUDGET_S,
        "runtime_stop_budget_s": RUNTIME_STOP_BUDGET_S,
        "emergency_stop_within_adapter_budget": estop_ms <= ADAPTER_ESTOP_BUDGET_S * 1000,
        "runtime_stop_within_sequence_budget": stop_ms <= RUNTIME_STOP_BUDGET_S * 1000,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default=os.environ.get("ROKEY_API_BASE_URL", "http://172.17.0.1:8000"),
        help="web-api base URL. compose.yaml:138 이 --host ${API_BIND_HOST:-172.17.0.1} 로 "
        "띄우므로 127.0.0.1:8000 은 연결되지 않는다. 그때 이 스크립트는 RuntimeError 를 "
        "stderr 에 적고 exit 2 로 끝난다 — JSON 을 내지 않으므로 실패가 값으로 남지는 않는다. "
        "같은 주소를 curl 로 치면 코드 000 이다(런북 5-13). ROKEY_API_BASE_URL 로 덮어쓸 수 있다.",
    )
    parser.add_argument(
        "--operator-token",
        default=os.environ.get("ROKEY_OPERATOR_TOKEN"),
        help="인증이 켜져 있으면 X-Operator-Token. 기본은 환경 변수",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="개별 HTTP 호출 상한(초). 블로킹 모션이 이보다 길면 URLError",
    )
    parser.add_argument(
        "--blocking-kind",
        choices=BLOCKING_KINDS,
        default=DEFAULT_BLOCKING_KIND,
        help="슬롯을 잡는 명령. 기본 jog. home 은 겹침 창이 두꺼울 때",
    )
    args = parser.parse_args(argv)
    try:
        payload = measure(
            args.base_url,
            operator_token=args.operator_token or None,
            timeout=args.timeout,
            blocking_kind=args.blocking_kind,
        )
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2
    emit_json(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
