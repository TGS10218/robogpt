"""GET/PUT /api/dialog/conversations — master PC file, not browser localStorage."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from rokey_p2.adapters.fake import (
    FakeProcessSupervisor,
    FakeReviewQueueRepository,
    FakeRobotControl,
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
from rokey_p2.storage.dialog_conversations import DialogConversationStore

PATH = "/api/dialog/conversations"


def _client(store: DialogConversationStore) -> TestClient:
    state = RuntimeStateStore()
    control = RobotControlService(
        runtime=state,
        robot=FakeRobotControl(),
        policy=RobotControlPolicy(),
    )
    authenticator = OperatorAuthenticator(enabled=False, token=None)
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
        view_authenticator=ViewAuthenticator(enabled=False, token=None, operator=authenticator),
        review_queue=ReviewQueueService(repository=FakeReviewQueueRepository(), control=control),
        rules=RulesService(repository=FakeRulesRepository()),
        stream_sessions=StreamSessionIssuer(secret="stream-secret"),
        dialog_store=store,
    )
    return TestClient(app)


def test_put_then_get_round_trips_on_disk(tmp_path: Path) -> None:
    store = DialogConversationStore(tmp_path / "dialog.json")
    web = _client(store)
    document = {
        "conversations": [
            {
                "id": "gpt:1",
                "title": "망치",
                "updated_at": 1,
                "lines": [{"id": "operator:1", "role": "operator", "text": "망치 잡아"}],
            }
        ]
    }
    put = web.put(PATH, json=document)
    assert put.status_code == 200
    got = web.get(PATH)
    assert got.status_code == 200
    assert got.json() == document


def test_extra_keys_on_put_are_422(tmp_path: Path) -> None:
    web = _client(DialogConversationStore(tmp_path / "dialog.json"))
    reply = web.put(PATH, json={"conversations": [], "kind": "bringup"})
    assert reply.status_code == 422
