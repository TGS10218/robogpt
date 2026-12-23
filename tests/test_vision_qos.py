"""The two ends of `/rokey/detections` must be changed together.

RFC 0001 §2-3: the node publishes and the FastAPI gateway subscribes on the same
topic. A RELIABLE subscriber never matches a BEST_EFFORT publisher, and rclpy
reports nothing — the gateway's cache just stays empty forever, which reads
exactly like a camera that stopped. Phase 1.5 lost three recordings to the same
mismatch on `ros2 bag record`.

Neither file can be imported here (rclpy is not a CI dependency), so this reads
their source. It is a lint, not proof of a live match: two profiles that both
parse can still disagree on the wire. It exists to stop the one-sided edit.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
GATEWAY = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "gateway.py"
REQUIRED_POLICIES = ("BEST_EFFORT", "KEEP_LAST", "VOLATILE")


def qos_argument(source: str, topic_constant: str) -> ast.expr | None:
    """The QoS argument of the create_* call for one topic — always the last one.

    create_publisher takes (type, topic, qos); create_subscription takes
    (type, topic, callback, qos). Both put QoS last.
    """
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        if node.func.attr not in {"create_subscription", "create_publisher"}:
            continue
        names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)} | {
            child.attr for child in ast.walk(node) if isinstance(child, ast.Attribute)
        }
        if topic_constant in names and len(node.args) >= 3:
            return node.args[-1]
    return None


def test_node_publishes_and_subscribes_with_a_profile_not_a_depth() -> None:
    source = NODE.read_text(encoding="utf-8")
    argument = qos_argument(source, "DETECTIONS_TOPIC")

    assert argument is not None, "detection_node no longer publishes DETECTIONS_TOPIC"
    assert not isinstance(argument, ast.Constant), (
        "detection_node passes a bare depth for /rokey/detections; it must pass the "
        "camera's QoS profile (RFC 0001 §2-3)"
    )


def test_gateway_subscribes_with_a_profile_not_a_depth() -> None:
    source = GATEWAY.read_text(encoding="utf-8")
    argument = qos_argument(source, "DETECTIONS_TOPIC")

    assert argument is not None, "the gateway no longer subscribes to DETECTIONS_TOPIC"
    assert not isinstance(argument, ast.Constant), (
        "adapters/ros/gateway.py passes a bare depth for /rokey/detections; a RELIABLE "
        "subscriber never matches the node's BEST_EFFORT publisher and the cache stays "
        "empty with no error"
    )


def test_both_files_name_the_same_three_policies() -> None:
    # Not a wire-level check — it catches "BEST_EFFORT on one side only".
    for path in (NODE, GATEWAY):
        source = path.read_text(encoding="utf-8")
        missing = [policy for policy in REQUIRED_POLICIES if policy not in source]
        assert missing == [], f"{path.name} does not set {missing}"
