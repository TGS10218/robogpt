"""RosScan3dMap fails closed when the worker service is not up."""

from __future__ import annotations

import asyncio

from rokey_p2.adapters.ros.scan_3d_map import (
    SCAN_3D_MAP_SERVICE,
    RosScan3dMap,
    ScanRuntime,
)


class _NotReadyClient:
    def service_is_ready(self) -> bool:
        return False


class _Node:
    def __init__(self) -> None:
        self.names: list[str] = []

    def create_client(self, typ, name: str) -> _NotReadyClient:
        del typ
        self.names.append(name)
        return _NotReadyClient()


class _Trigger:
    class Request:
        pass


def test_missing_service_is_not_a_completed_map() -> None:
    node = _Node()
    scanner = RosScan3dMap(
        runtime=ScanRuntime(node=node, trigger_type=_Trigger, call_timeout_s=1.0)
    )
    outcome = asyncio.run(scanner.run())
    assert node.names == [SCAN_3D_MAP_SERVICE]
    assert outcome.ok is False
    assert outcome.object_count is None
    # No server means the request never left, so nothing moved. The use case
    # needs that apart from "no reply" — one may have moved the arm.
    assert outcome.started is False
    assert SCAN_3D_MAP_SERVICE in outcome.message
    assert "no server" in outcome.message


class _SilentClient:
    """Advertised, then says nothing. The arm may already be moving."""

    def service_is_ready(self) -> bool:
        return True

    def call_async(self, request):
        del request
        return _NeverDone()


class _NeverDone:
    def done(self) -> bool:
        return False

    def add_done_callback(self, callback) -> None:
        del callback

    def cancel(self) -> None:
        pass


class _SilentNode(_Node):
    def create_client(self, typ, name: str) -> _SilentClient:
        del typ
        self.names.append(name)
        return _SilentClient()


def test_a_service_that_answers_nothing_stays_unknown() -> None:
    node = _SilentNode()
    scanner = RosScan3dMap(
        runtime=ScanRuntime(node=node, trigger_type=_Trigger, call_timeout_s=0.05)
    )
    outcome = asyncio.run(scanner.run())
    assert outcome.ok is False
    # The opposite of the case above: the request left, so the runtime must
    # latch and let a person say the cell is safe.
    assert outcome.started is True
    assert "did not answer" in outcome.message
