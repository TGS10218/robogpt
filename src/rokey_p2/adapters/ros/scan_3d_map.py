"""3D map scan over ROS. rclpy is imported only inside the loader.

The task worker (T-ROBOT-4POINT-SCAN) advertises this service. Until it does,
``service_is_ready`` is false and the use case fails closed — it does not
publish a completed map or invent an object count.

The request is ``std_srvs/Trigger`` so this path does not add a field to the
locked ``rokey_p2_interfaces`` package. A later custom ``.srv`` would replace
the type here, not grow HTTP.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any

from rokey_p2.adapters.ros.pick_and_place import call_service
from rokey_p2.ports.scan_3d_map import Scan3dMapOutcome

SCAN_3D_MAP_SERVICE = "/rokey/task/scan_3d_map"


@dataclass(slots=True)
class ScanRuntime:
    node: Any
    trigger_type: type[Any]
    call_timeout_s: float


def load_scan_runtime(node: Any, *, call_timeout_s: float) -> ScanRuntime:
    """Import ``std_srvs`` only here so CI without ROS can still import the module."""

    if not (call_timeout_s > 0.0):
        raise ValueError("call_timeout_s must be positive")
    std_srvs = importlib.import_module("std_srvs.srv")
    return ScanRuntime(node=node, trigger_type=std_srvs.Trigger, call_timeout_s=call_timeout_s)


@dataclass(slots=True)
class RosScan3dMap:
    """Calls ``/rokey/task/scan_3d_map``. Does not command MoveLine."""

    runtime: ScanRuntime
    _client: Any | None = field(default=None, init=False)

    async def run(self) -> Scan3dMapOutcome:
        client = self._client_handle()
        if not client.service_is_ready():
            # `call_service` folds "no server" and "no reply" into None on
            # purpose. Here the two differ in one way that matters: with no
            # server the request never left, so the arm got nothing and the
            # runtime must not latch (`Scan3dMapOutcome.started`).
            return Scan3dMapOutcome(
                ok=False,
                started=False,
                message=f"{SCAN_3D_MAP_SERVICE} has no server; nothing was started",
            )
        request = self.runtime.trigger_type.Request()
        response = await call_service(client, request, self.runtime.call_timeout_s)
        if response is None:
            return Scan3dMapOutcome(ok=False, message="scan_3d_map service did not answer")
        message = str(getattr(response, "message", "") or "").strip()
        if not bool(getattr(response, "success", False)):
            return Scan3dMapOutcome(
                ok=False,
                message=message or "scan_3d_map refused",
            )
        return Scan3dMapOutcome(ok=True, message=message)

    def _client_handle(self) -> Any:
        if self._client is None:
            self._client = self.runtime.node.create_client(
                self.runtime.trigger_type, SCAN_3D_MAP_SERVICE
            )
        return self._client
