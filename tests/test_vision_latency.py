"""처리 지연 계측 — 숫자를 만들지 못할 때 만들지 않는가.

detection_node.py 는 rclpy 를 import 하므로, tests/test_vision_publish_gate.py 와
같은 방식으로 latency.py 를 경로로 읽어들인다.

여기서 지키는 것은 하나다 — **잰 값을 못 믿으면 줄을 만들지 않는다.** 음수 지연을
0 으로 바꾸거나 절댓값을 취하면 그 프레임이 표본에 조용히 섞여 p95 를 낮춘다.
숫자가 없는 것은 눈에 띄지만 낮아진 p95 는 안 띈다.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LATENCY_PATH = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "latency.py"
NODE_PATH = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
SPEC = importlib.util.spec_from_file_location("rokey_p2_vision.latency", LATENCY_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load latency from {LATENCY_PATH}")
LATENCY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LATENCY)
latency_log_line = LATENCY.latency_log_line
processing_ms = LATENCY.processing_ms
LOG_PREFIX = LATENCY.LOG_PREFIX

# 측정 스크립트(P3-S)가 이 줄을 읽는다. 형식이 바뀌면 여기서 먼저 깨진다.
LINE_PATTERN = re.compile(
    r"^rokey_latency processing_ms=(\d+\.\d{3}) dropped_total=(\d+) stamp=(\d+)\.(\d{9})$"
)


class TestProcessingMs:
    def test_converts_a_nanosecond_span_to_milliseconds(self):
        assert processing_ms(1_000_000_000, 1_033_400_000) == pytest.approx(33.4)

    def test_a_zero_length_span_is_zero_not_an_error(self):
        # 같은 나노초에 시작하고 끝나는 것은 시계 해상도의 문제이지 오류가 아니다.
        assert processing_ms(5_000_000_000, 5_000_000_000) == 0.0

    def test_keeps_sub_millisecond_resolution(self):
        assert processing_ms(0, 1_500) == pytest.approx(0.0015)

    def test_a_backwards_clock_raises_instead_of_returning_a_number(self):
        with pytest.raises(ValueError, match="시계가 거꾸로"):
            processing_ms(2_000_000_000, 1_999_999_999)

    @pytest.mark.parametrize(
        ("start", "end"),
        [(1.0, 2.0), (1, 2.0), ("1", 2), (1, None)],
    )
    def test_non_integer_nanoseconds_raise(self, start, end):
        # 노드 시계는 `Time.nanoseconds` 정수다. float 이 들어왔다면 다른 시계다.
        with pytest.raises(ValueError, match="나노초 정수"):
            processing_ms(start, end)


class TestLatencyLogLine:
    def test_renders_the_documented_format(self):
        line = latency_log_line(
            processing_ms=33.4,
            dropped_total=7,
            stamp_sec=1788344170,
            stamp_nanosec=123456789,
        )
        assert line == (
            "rokey_latency processing_ms=33.400 dropped_total=7 stamp=1788344170.123456789"
        )

    def test_the_line_matches_the_pattern_a_reader_would_use(self):
        line = latency_log_line(
            processing_ms=processing_ms(1_000_000_000, 1_033_400_000),
            dropped_total=0,
            stamp_sec=42,
            stamp_nanosec=0,
        )
        match = LINE_PATTERN.match(line)
        assert match is not None, line
        assert float(match.group(1)) == pytest.approx(33.4)
        assert int(match.group(2)) == 0

    def test_pads_the_nanosecond_field_to_nine_digits(self):
        # 채우지 않으면 `42.5` 가 42.5초인지 5나노초인지 갈리지 않는다.
        line = latency_log_line(processing_ms=1.0, dropped_total=0, stamp_sec=42, stamp_nanosec=5)
        assert "stamp=42.000000005" in line
        stamp = line.split("stamp=")[1]
        assert float(stamp) == pytest.approx(42.000000005)

    def test_always_prints_three_decimals_so_the_field_width_is_stable(self):
        line = latency_log_line(processing_ms=7.0, dropped_total=0, stamp_sec=1, stamp_nanosec=1)
        assert "processing_ms=7.000 " in line

    def test_starts_with_the_prefix_the_reader_filters_on(self):
        line = latency_log_line(processing_ms=1.0, dropped_total=0, stamp_sec=1, stamp_nanosec=1)
        assert line.startswith(f"{LOG_PREFIX} ")

    @pytest.mark.parametrize("bad", [-0.001, float("nan"), float("inf")])
    def test_a_latency_that_is_not_a_real_duration_raises(self, bad):
        with pytest.raises(ValueError):
            latency_log_line(processing_ms=bad, dropped_total=0, stamp_sec=1, stamp_nanosec=1)

    @pytest.mark.parametrize("bad", [-1, 1.0, "3"])
    def test_a_drop_count_that_is_not_a_count_raises(self, bad):
        with pytest.raises(ValueError, match="drop 수"):
            latency_log_line(processing_ms=1.0, dropped_total=bad, stamp_sec=1, stamp_nanosec=1)

    @pytest.mark.parametrize("bad", [-1, 1_000_000_000])
    def test_a_nanosecond_field_outside_one_second_raises(self, bad):
        with pytest.raises(ValueError, match="나노초가 범위"):
            latency_log_line(processing_ms=1.0, dropped_total=0, stamp_sec=1, stamp_nanosec=bad)

    def test_a_non_integer_stamp_raises(self):
        with pytest.raises(ValueError, match="stamp 은 정수"):
            latency_log_line(processing_ms=1.0, dropped_total=0, stamp_sec=1.5, stamp_nanosec=0)


class TestNodeWiring:
    """노드가 §③ 의 시작·끝점을 실제로 그 자리에서 잡는가 (AST 로만 확인).

    rclpy 가 없어 노드를 띄울 수 없으므로 소스를 읽는다. 이 검사가 잡는 것은
    "시각을 재긴 하는데 다른 자리에서 잰다" 는 조용한 오류다.
    """

    @staticmethod
    def _callback() -> ast.FunctionDef:
        tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_on_image":
                return node
        raise AssertionError("detection_node.py 에 _on_image 가 없습니다")

    def test_the_node_imports_the_pure_helpers_rather_than_inlining_them(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "from rokey_p2_vision.latency import latency_log_line, processing_ms" in source

    def test_the_clock_is_read_exactly_twice_in_the_callback(self):
        # 시작과 끝. 세 번째가 생기면 어느 쌍을 뺀 것인지 알 수 없다.
        reads = [
            node
            for node in ast.walk(self._callback())
            if isinstance(node, ast.Attribute) and node.attr == "nanoseconds"
        ]
        assert len(reads) == 2

    def test_the_drop_counter_only_moves_on_the_busy_path(self):
        source = NODE_PATH.read_text(encoding="utf-8")
        # `_busy` drop 한 곳에서만 올린다. 추론 실패·예외는 다른 사건이라
        # 같은 수에 섞지 않는다 — 섞으면 이 수가 두 가지를 뜻하게 된다.
        assert source.count("self._dropped_total += 1") == 1

    def test_the_latency_log_is_not_throttled(self):
        # throttle 이 붙으면 발행 프레임마다 한 줄이 아니게 되고 p95 표본이 깨진다.
        emit = [
            node
            for node in ast.walk(self._callback())
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "info"
        ]
        assert len(emit) == 1
        assert not emit[0].keywords, "지연 로그에 throttle 을 붙이면 표본이 빕니다"

    def test_the_gate_definition_files_are_untouched_by_this_change(self):
        # §③ 정의·min_confidence·QoS·conf=0.0 은 이 작업의 범위가 아니다.
        source = NODE_PATH.read_text(encoding="utf-8")
        assert "conf=0.0" in source
        assert 'self.declare_parameter("min_confidence", 0.5)' in source


def test_a_span_measured_at_thirty_hertz_lands_where_the_budget_expects():
    """29.9 Hz 발행에서 한 프레임의 처리 지연이 예산과 같은 자로 읽히는가.

    예산은 신선도 150~200ms 이고 이 값은 처리 지연이라 **같은 숫자가 아니다**
    (§③). 여기서 확인하는 것은 단위뿐이다 — ms 로 나와야 예산과 비교할 수 있다.
    """

    frame_ns = round(1e9 / 29.9)
    value = processing_ms(0, frame_ns)
    assert 33.0 < value < 34.0
    assert math.isfinite(value)
