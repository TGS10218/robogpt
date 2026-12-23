#!/usr/bin/env python3
"""스트림 프레임 워터마크 시각과 수신 시각의 차(glass-to-glass).

워터마크는 JPEG COM 세그먼트 ``rokey_g2g stamp=<sec>.<나노초 9자리>`` 다.
카메라 ``header.stamp`` 를 빼서 신선도를 만들지 않는다 — 그건 게이트 ③
처리 지연이 아니고, bag 재생에서는 녹화 시각과 벽시계의 차다.

합성 입력은 JSONL (``watermark`` / ``received`` 가 같은 stamp 형식) 이다.
실기는 MJPEG 바이트에서 COM 을 읽고, 그 프레임을 받은 시각을 기록한다.
워터마크가 없으면 0 으로 채우지 않고 빠진 수를 센다. 시계 역행도 같다.

결과는 JSON 한 줄. 값은 실기에서 잰다(M15).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

STAMP_PATTERN = re.compile(r"^(\d+)\.(\d{9})$")
WATERMARK_PATTERN = re.compile(r"rokey_g2g stamp=(\d+)\.(\d{9})")
COM_MARKER = b"\xff\xfe"
SOI = b"\xff\xd8"
# Same boundary as services/stream_gateway/.../frames.py. Do not import that
# package from this script — CI measure tests stay free of the stream image.
MJPEG_BOUNDARY = b"rokeyframe"
COLOR_STREAM_PATH = "/stream/camera.camera.color.image_raw.compressed"
OPERATOR_HEADER = "X-Operator-Token"
STANDALONE_MARKERS = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9})
SOS_MARKER = 0xDA
EOI_MARKER = 0xD9
COM_CODE = 0xFE


def p95_of(samples: Sequence[float]) -> float | None:
    n = len(samples)
    if n == 0:
        return None
    ordered = sorted(samples)
    k = math.ceil(0.95 * n) - 1
    k = max(0, min(k, n - 1))
    return ordered[k]


def stamp_to_ns(text: str) -> int:
    match = STAMP_PATTERN.fullmatch(text.strip())
    if match is None:
        raise ValueError(f"stamp 형식이 <sec>.<나노초 9자리>가 아닙니다: {text!r}")
    return int(match.group(1)) * 1_000_000_000 + int(match.group(2))


def delay_ms(watermark_ns: int, received_ns: int) -> float:
    if received_ns < watermark_ns:
        raise ValueError(
            f"수신이 워터마크보다 앞섭니다: watermark={watermark_ns} received={received_ns}"
        )
    return (received_ns - watermark_ns) / 1_000_000


def jpeg_com_texts(data: bytes) -> list[str]:
    """Walk JPEG marker segments from SOI. Do not byte-search FF FE in entropy."""

    if not data.startswith(SOI):
        return []
    texts: list[str] = []
    index = 2
    length = len(data)
    while index < length:
        if data[index] != 0xFF:
            index += 1
            continue
        while index < length and data[index] == 0xFF:
            index += 1
        if index >= length:
            break
        marker = data[index]
        index += 1
        if marker in {EOI_MARKER, SOS_MARKER}:
            break
        if marker in STANDALONE_MARKERS:
            continue
        if index + 2 > length:
            break
        size = int.from_bytes(data[index : index + 2], "big")
        if size < 2 or index + size > length:
            break
        payload = data[index + 2 : index + size]
        if marker == COM_CODE:
            texts.append(payload.decode("ascii", errors="replace"))
        index += size
    return texts


def watermark_ns_from_jpeg(data: bytes) -> int | None:
    for text in jpeg_com_texts(data):
        match = WATERMARK_PATTERN.search(text)
        if match is not None:
            return int(match.group(1)) * 1_000_000_000 + int(match.group(2))
    return None


def encode_watermark_jpeg(stamp: str) -> bytes:
    """합성 프레임. COM 한 칸에 워터마크만 넣고 이미지는 디코드하지 않는다."""

    stamp_to_ns(stamp)
    comment = f"rokey_g2g stamp={stamp}".encode("ascii")
    length = len(comment) + 2
    return b"\xff\xd8" + COM_MARKER + length.to_bytes(2, "big") + comment + b"\xff\xd9"


def delays_from_jpegs(frames: Sequence[tuple[bytes, int]]) -> tuple[list[float], int, int]:
    """(jpeg, received_ns) 쌍. 워터마크 없음·시계 역행은 0 으로 채우지 않는다."""

    delays: list[float] = []
    skipped_clock = 0
    missing_watermark = 0
    for data, received_ns in frames:
        watermark = watermark_ns_from_jpeg(data)
        if watermark is None:
            missing_watermark += 1
            continue
        try:
            delays.append(delay_ms(watermark, received_ns))
        except ValueError:
            skipped_clock += 1
    return delays, skipped_clock, missing_watermark


def parse_events(lines: Iterable[str]) -> tuple[list[float], int, int]:
    """JSONL 합성 입력. 시계 역행·형식 오류는 0 으로 채우지 않는다."""

    delays: list[float] = []
    skipped_clock = 0
    skipped_format = 0
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
            watermark = stamp_to_ns(str(event["watermark"]))
            received = stamp_to_ns(str(event["received"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            skipped_format += 1
            continue
        try:
            delays.append(delay_ms(watermark, received))
        except ValueError:
            skipped_clock += 1
    return delays, skipped_clock, skipped_format


def summarize(
    delays: Sequence[float],
    *,
    skipped_clock: int,
    skipped_format: int,
    missing_watermark: int = 0,
) -> dict[str, object]:
    p95 = p95_of(delays)
    return {
        "metric": "glass_to_glass",
        "n": len(delays),
        "skipped_clock": skipped_clock,
        "skipped_format": skipped_format,
        "missing_watermark": missing_watermark,
        "k": None if not delays else math.ceil(0.95 * len(delays)) - 1,
        "p95_ms": None if p95 is None else round(p95, 3),
        "min_ms": None if not delays else round(min(delays), 3),
        "max_ms": None if not delays else round(max(delays), 3),
    }


def emit_json(payload: dict[str, object]) -> None:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def jpeg_from_mjpeg_part(part: bytes) -> bytes | None:
    header_end = part.find(b"\r\n\r\n")
    if header_end < 0:
        return None
    headers = part[:header_end].decode("latin-1", errors="replace")
    body = part[header_end + 4 :]
    if body.endswith(b"\r\n"):
        body = body[:-2]
    for line in headers.split("\r\n"):
        if line.lower().startswith("content-length:"):
            try:
                size = int(line.split(":", 1)[1].strip())
            except ValueError:
                return None
            return body[:size]
    start = body.find(SOI)
    if start < 0:
        return None
    return body[start:]


def iter_mjpeg_jpegs(stream: Iterable[bytes]) -> Iterator[bytes]:
    """Yield JPEG payloads from a multipart/x-mixed-replace body."""

    buffer = b""
    token = b"--" + MJPEG_BOUNDARY
    for chunk in stream:
        if not chunk:
            continue
        buffer += chunk
        while True:
            first = buffer.find(token)
            if first < 0:
                if len(buffer) > 1_048_576:
                    buffer = buffer[-len(token) :]
                break
            second = buffer.find(token, first + len(token))
            if second < 0:
                break
            frame = jpeg_from_mjpeg_part(buffer[first:second])
            buffer = buffer[second:]
            if frame is not None:
                yield frame
    frame = jpeg_from_mjpeg_part(buffer)
    if frame is not None:
        yield frame


def _cookie_pair(set_cookie: str) -> str:
    return set_cookie.split(";", 1)[0].strip()


def collect_live_jpegs(
    base_url: str,
    *,
    operator_token: str | None,
    stream_path: str,
    max_frames: int,
    timeout: float,
) -> list[tuple[bytes, int]]:
    """POST /api/stream-session then read multipart MJPEG. Records receive time_ns."""

    root = base_url.rstrip("/")
    headers = {"Accept": "application/json"}
    if operator_token:
        headers[OPERATOR_HEADER] = operator_token
    session = urllib.request.Request(
        f"{root}/api/stream-session",
        data=b"",
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(session, timeout=timeout) as response:
            cookie = response.headers.get("Set-Cookie") or response.headers.get("set-cookie") or ""
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"POST /api/stream-session failed: HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise RuntimeError(f"POST /api/stream-session failed: {error}") from error
    pair = _cookie_pair(cookie)
    if not pair or "=" not in pair:
        raise RuntimeError("stream-session did not return a Set-Cookie")

    stream_req = urllib.request.Request(
        f"{root}{stream_path}",
        headers={"Cookie": pair, "Accept": "multipart/x-mixed-replace"},
    )
    frames: list[tuple[bytes, int]] = []

    def _chunks(response: object) -> Iterator[bytes]:
        while True:
            chunk = response.read(8192)  # type: ignore[attr-defined]
            if not chunk:
                return
            yield chunk

    try:
        with urllib.request.urlopen(stream_req, timeout=timeout) as response:
            for jpeg in iter_mjpeg_jpegs(_chunks(response)):
                frames.append((jpeg, time.time_ns()))
                if max_frames > 0 and len(frames) >= max_frames:
                    break
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"GET {stream_path} failed: HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise RuntimeError(f"GET {stream_path} failed: {error}") from error
    return frames


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "events",
        nargs="?",
        type=Path,
        help="합성 JSONL. 생략하면 stdin. --url 과 같이 쓰지 않는다",
    )
    parser.add_argument(
        "--url",
        default=None,
        help="라이브: POST /api/stream-session 후 same-origin MJPEG. 프론트 origin",
    )
    parser.add_argument(
        "--operator-token",
        default=os.environ.get("ROKEY_OPERATOR_TOKEN"),
        help="인증이 켜져 있으면 X-Operator-Token",
    )
    parser.add_argument(
        "--stream-path",
        default=COLOR_STREAM_PATH,
        help="MJPEG 경로. 기본은 컬러 compressed slug",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=0,
        help="라이브에서 받을 프레임 수. 0 이면 스트림이 끝날 때까지",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="개별 HTTP 호출 상한(초)",
    )
    args = parser.parse_args(argv)
    if args.url and args.events is not None:
        print("use --url or a JSONL path, not both", file=sys.stderr)
        return 2
    skipped_format = 0
    missing_watermark = 0
    if args.url:
        try:
            pairs = collect_live_jpegs(
                args.url,
                operator_token=args.operator_token or None,
                stream_path=args.stream_path,
                max_frames=args.max_frames,
                timeout=args.timeout,
            )
        except RuntimeError as error:
            print(error, file=sys.stderr)
            return 2
        delays, skipped_clock, missing_watermark = delays_from_jpegs(pairs)
    elif args.events is None:
        delays, skipped_clock, skipped_format = parse_events(sys.stdin)
    else:
        try:
            delays, skipped_clock, skipped_format = parse_events(
                args.events.read_text(encoding="utf-8").splitlines()
            )
        except OSError as error:
            print(f"cannot read events: {error}", file=sys.stderr)
            return 2
    emit_json(
        summarize(
            delays,
            skipped_clock=skipped_clock,
            skipped_format=skipped_format,
            missing_watermark=missing_watermark,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
