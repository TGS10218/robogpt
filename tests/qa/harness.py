"""QA TestClient 더블. 제품 코드가 아니다."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

from fastapi.testclient import TestClient

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotSafety,
    FakeRulesRepository,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotCommand, RobotSnapshot
from rokey_p2.ports.robot import CommandResult

ROOT = Path(__file__).resolve().parents[2]
_QA = Path(__file__).resolve().parent
_TESTS = _QA.parent
for _path in (_QA, _TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from jsonschema_lite import SchemaError, validate  # noqa: E402

BRIDGE_SCHEMA = json.loads((ROOT / "shared" / "bridge.schema.json").read_text(encoding="utf-8"))
FORBIDDEN_OPS = ("advertise", "publish", "call_service", "subscribe", "op", "webrtc-offer")


def make_client(
    *,
    robot: object,
    auth: bool = False,
    telemetry_interval_seconds: float = 0.01,
) -> TestClient:
    state = RuntimeStateStore()
    control = RobotControlService(runtime=state, robot=robot, policy=RobotControlPolicy())
    authenticator = OperatorAuthenticator(enabled=auth, token="secret")
    app = create_app(
        state=state,
        lifecycle=RuntimeLifecycle(
            state=state,
            robot=FakeRobotSafety(),
            supervisor=FakeProcessSupervisor(),
            robot_mode_getter=lambda: False,
        ),
        control=control,
        authenticator=authenticator,
        view_authenticator=ViewAuthenticator(enabled=auth, token="view", operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        telemetry_interval_seconds=telemetry_interval_seconds,
    )
    return TestClient(app)


def assert_payload(frame: dict) -> None:
    for key in FORBIDDEN_OPS:
        assert key not in frame
    try:
        validate(frame, BRIDGE_SCHEMA)
    except SchemaError as error:
        raise AssertionError(f"bridge.schema.json rejected {frame!r}: {error}") from error
    payload = BRIDGE_SCHEMA["$defs"]["TelemetryPayload"]
    validate(frame, payload, root=BRIDGE_SCHEMA)


@dataclass
class LinkBackedRobot:
    """테스트 더블. snapshot 은 RosRobotLink 캐시다."""

    link: object
    commands: list[RobotCommand] = field(default_factory=list)

    async def snapshot(self) -> RobotSnapshot:
        return self.link.snapshot()

    async def execute(self, command: RobotCommand) -> CommandResult:
        self.commands.append(command)
        return CommandResult(True, "loopback accepted")


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now
