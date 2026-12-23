"""Publish-gate helpers: empty trace fields must not become a DetectionArray.

detection_node.py imports rclpy, so this loads publish_gate.py by path the same
way tests/test_vision_mapper.py loads mapper.py.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GATE_PATH = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "publish_gate.py"
NODE_PATH = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
SPEC = importlib.util.spec_from_file_location("rokey_p2_vision.publish_gate", GATE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load publish_gate from {GATE_PATH}")
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)
allowlist_labels = GATE.allowlist_labels
startup_warnings = GATE.startup_warnings
trace_block_reason = GATE.trace_block_reason
unreachable_labels = GATE.unreachable_labels
weights_block_reason = GATE.weights_block_reason
weights_digest = GATE.weights_digest

MANIFEST_ORDER = [
    "bolt",
    "hammer",
    "monkeyspanner",
    "nail",
    "pliers",
    "screwdriver",
    "wrench",
]


def test_allowlist_drops_the_empty_ros_placeholder() -> None:
    assert allowlist_labels(["", "hammer", ""]) == ["hammer"]
    assert allowlist_labels([""]) == []
    assert allowlist_labels([]) == []


def test_empty_or_whitespace_trace_fields_block_publish() -> None:
    assert trace_block_reason("", "deadbeef+onnx") == "source_model is empty"
    assert trace_block_reason("   ", "deadbeef+onnx") == "source_model is empty"
    assert trace_block_reason("yolo26n", "") == "model_version is empty"
    assert trace_block_reason("yolo26n", "  ") == "model_version is empty"
    assert trace_block_reason("yolo26n", "deadbeef+onnx") is None


def test_trace_block_does_not_invent_a_placeholder_name() -> None:
    reason = trace_block_reason("", "")
    assert reason == "source_model is empty"
    assert "stub" not in reason
    assert "unknown" not in reason
    assert "unwired" not in reason


def test_startup_warnings_cover_empty_model_trace_and_allowlist() -> None:
    notes = startup_warnings(
        model_path="",
        source_model="",
        model_version="",
        labels=[],
    )
    assert notes == (
        "model_path is empty; running without a model and publishing nothing",
        "source_model is empty; DetectionArray would be dropped by the web-api gateway",
        "model_version is empty; DetectionArray would be dropped by the web-api gateway",
        "class_allowlist is empty; every detection box would be dropped",
    )


def test_startup_warnings_are_silent_when_launch_fields_are_set() -> None:
    assert (
        startup_warnings(
            model_path="/models/weights.onnx",
            source_model="yolo26n",
            model_version="deadbeef0123+onnx",
            labels=["hammer"],
        )
        == ()
    )


def _function(tree: ast.AST, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(f"missing function {name}")


def _called_names(node: ast.AST) -> set[str]:
    names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
    names.update(child.attr for child in ast.walk(node) if isinstance(child, ast.Attribute))
    return names


def test_detection_node_calls_the_gate_and_does_not_fill_placeholders() -> None:
    source = NODE_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "rokey_p2_vision.publish_gate"
        for alias in node.names
    }
    assert imported == {
        "allowlist_labels",
        "startup_warnings",
        "trace_block_reason",
        "unreachable_labels",
        "weights_block_reason",
        "weights_digest",
    }
    assert "not subscribing:" in source
    assert "dropping frame: busy" in source
    assert "dropping frame: inference returned None" in source


def test_trace_block_runs_at_init_and_skips_the_subscription() -> None:
    tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
    init = _function(tree, "__init__")
    on_image = _function(tree, "_on_image")
    assert "trace_block_reason" in _called_names(init)
    assert "trace_block_reason" not in _called_names(on_image)
    assert "create_subscription" in _called_names(init)
    assert "create_subscription" not in _called_names(on_image)


def test_busy_and_none_drop_logs_are_throttled() -> None:
    on_image = _function(ast.parse(NODE_PATH.read_text(encoding="utf-8")), "_on_image")
    throttled: list[str] = []
    for call in ast.walk(on_image):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
            continue
        if call.func.attr not in {"warn", "error"}:
            continue
        keywords = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        if "throttle_duration_sec" not in keywords:
            continue
        duration = keywords["throttle_duration_sec"]
        assert isinstance(duration, ast.Constant) and duration.value == 5.0
        message = call.args[0] if call.args else None
        if isinstance(message, ast.Constant) and isinstance(message.value, str):
            throttled.append(message.value)
    assert "dropping frame: busy" in throttled
    assert "dropping frame: inference returned None" in throttled


def test_weights_digest_is_the_files_sha256(tmp_path: Path) -> None:
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"not really a torch checkpoint")
    assert weights_digest(weights) == hashlib.sha256(weights.read_bytes()).hexdigest()


def test_weights_matching_the_model_version_prefix_load() -> None:
    digest = "427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db"
    assert weights_block_reason(digest=digest, model_version="427567a671c3+pt") is None


def test_a_different_pt_at_the_same_path_is_refused() -> None:
    """The swap `model_path` cannot catch: same path, different weights.

    Golden fixtures are only comparable against the weights that made them, so
    a mismatch is refused rather than warned about.
    """

    reason = weights_block_reason(
        digest="ffffffffffffb123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db",
        model_version="427567a671c3+pt",
    )
    assert reason is not None
    assert "ffffffffffff" in reason
    assert "427567a671c3" in reason
    assert "MANIFEST" in reason


@pytest.mark.parametrize(
    "model_version",
    [
        "",
        "tools_yolo26n",
        "427567a671c3",
        "427567a671c3+",
        "427567A671C3+pt",
        "427567a671c+pt",
        "+pt",
        "427567a671c3+pt+onnx",
        " 427567a671c3+pt",
    ],
)
def test_a_model_version_that_is_not_sha_plus_export_is_refused(model_version: str) -> None:
    """A run name loses retraining history; a bare sha loses pt-vs-onnx."""

    digest = "427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db"
    reason = weights_block_reason(digest=digest, model_version=model_version)
    assert reason is not None
    assert "sha256 prefix" in reason


def test_export_format_does_not_change_the_identity_check() -> None:
    digest = "427567a671c3b123824ae1ab7f3d9f5327981f9688b1afd8e24bda598af934db"
    assert weights_block_reason(digest=digest, model_version="427567a671c3+onnx") is None


def test_every_manifest_label_is_reachable_in_the_trained_model() -> None:
    names = dict(enumerate(MANIFEST_ORDER))
    assert unreachable_labels(model_names=names, allowlist=MANIFEST_ORDER) == ()


def test_a_subset_allowlist_stays_legal() -> None:
    """Publishing only some classes is a choice, not a misconfiguration."""

    names = dict(enumerate(MANIFEST_ORDER))
    assert unreachable_labels(model_names=names, allowlist=["hammer", "wrench"]) == ()


def test_a_misspelled_allowlist_label_is_reported_before_it_drops_boxes() -> None:
    """`monkey_spanner` would drop every box of that class with no error."""

    names = dict(enumerate(MANIFEST_ORDER))
    unreachable = unreachable_labels(
        model_names=names,
        allowlist=["hammer", "monkey_spanner", "wrench"],
    )
    assert unreachable == ("monkey_spanner",)


def test_unreachable_labels_accepts_a_plain_sequence_of_names() -> None:
    assert unreachable_labels(model_names=MANIFEST_ORDER, allowlist=["bolt", "chisel"]) == (
        "chisel",
    )


def test_weights_are_checked_at_init_and_refusal_skips_the_subscription() -> None:
    tree = ast.parse(NODE_PATH.read_text(encoding="utf-8"))
    init = _function(tree, "__init__")
    refusal = _function(tree, "_weights_refusal")
    on_image = _function(tree, "_on_image")

    assert "_weights_refusal" in _called_names(init)
    assert "weights_block_reason" in _called_names(refusal)
    assert "weights_digest" in _called_names(refusal)
    # Per frame is the wrong altitude: the file does not change mid-run.
    assert "weights_block_reason" not in _called_names(on_image)
    assert "refusing the weights:" in NODE_PATH.read_text(encoding="utf-8")


def test_the_subscription_follows_the_loaded_model_not_the_path() -> None:
    """A refused path must not leave the node subscribed and silently dropping.

    `elif model_path:` would subscribe on a path that failed the identity
    check, and every frame would then fall out of `_on_image` on `self._model
    is None` with no log at all.
    """

    init = _function(ast.parse(NODE_PATH.read_text(encoding="utf-8")), "__init__")
    for node in ast.walk(init):
        if not isinstance(node, ast.If):
            continue
        subscribes = any(
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr == "create_subscription"
            for call in ast.walk(node)
            if node.body and isinstance(node.body[0], ast.Assign)
        )
        if not subscribes:
            continue
        assert "_model" in _called_names(node.test), (
            "구독 조건이 model_path 가 아니라 실제 적재된 모델을 봐야 한다"
        )
        return
    raise AssertionError("__init__ 에 create_subscription 분기가 없습니다")
