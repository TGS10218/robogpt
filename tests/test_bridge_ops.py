from rokey_p2.api.bridge_ops import payload_carries_forbidden_bridge_ops


def test_forbidden_ops_are_top_level_keys() -> None:
    assert payload_carries_forbidden_bridge_ops({"op": "advertise"}) is True
    assert payload_carries_forbidden_bridge_ops({"advertise": "/t"}) is True
    assert payload_carries_forbidden_bridge_ops({"call_service": "/x"}) is True
    assert payload_carries_forbidden_bridge_ops({"revision": 1, "runtime": {}}) is False
    assert payload_carries_forbidden_bridge_ops({"type": "auth", "view_token": "view"}) is False
    assert payload_carries_forbidden_bridge_ops({"nested": {"op": "publish"}}) is False
    assert payload_carries_forbidden_bridge_ops([{"op": "advertise"}]) is False
