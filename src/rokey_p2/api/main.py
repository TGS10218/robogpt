"""Safe fake composition root used until real robot adapters are selected."""

import os
from pathlib import Path

from rokey_p2.adapters.fake import (
    FakeGripper,
    FakeProcessSupervisor,
    FakeRobotControl,
    FakeRobotSafety,
)
from rokey_p2.api.app import create_app
from rokey_p2.api.auth import OperatorAuthenticator, ViewAuthenticator
from rokey_p2.api.stream_session import StreamSessionIssuer
from rokey_p2.application.review_queue import ReviewQueueService, RulesService
from rokey_p2.application.robot_control import RobotControlPolicy, RobotControlService
from rokey_p2.application.runtime_lifecycle import RuntimeLifecycle
from rokey_p2.application.runtime_state import RuntimeStateStore
from rokey_p2.domain.robot import RobotLinkStatus, RobotMotionStatus, RobotSnapshot
from rokey_p2.storage.dialog_conversations import DialogConversationStore
from rokey_p2.storage.sqlite import SqliteReviewQueueRepository, SqliteRulesRepository, SqliteStore


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# A fake robot that reports DISCONNECTED can never accept home/jog/stop, so the
# gate refuses every command with 503 and this composition root cannot demonstrate
# the approval path it exists for. The snapshot is a fixed observation the fake
# adapter reports; it is never derived from the last command sent (ADR 0001).
FAKE_OBSERVED = RobotSnapshot(
    link=RobotLinkStatus.CONNECTED,
    motion=RobotMotionStatus.IDLE,
    detail="fake robot: fixed observation, no hardware behind it",
)

state = RuntimeStateStore()
robot = FakeRobotSafety()
supervisor = FakeProcessSupervisor()
control = RobotControlService(
    runtime=state,
    robot=FakeRobotControl(observed=FAKE_OBSERVED),
    policy=RobotControlPolicy(),
    gripper=FakeGripper(),
)
lifecycle = RuntimeLifecycle(
    state=state,
    robot=robot,
    supervisor=supervisor,
    robot_mode_getter=lambda: False,
)
auth_enabled = env_flag("ROKEY_OPERATOR_AUTH_ENABLED")
authenticator = OperatorAuthenticator(
    enabled=auth_enabled,
    token=os.getenv("ROKEY_OPERATOR_TOKEN"),
)
view_authenticator = ViewAuthenticator(
    enabled=auth_enabled,
    token=os.getenv("ROKEY_VIEW_TOKEN"),
    operator=authenticator,
)

# Approval queue and rule store: stdlib sqlite3 + WAL in this process (§9-3).
# The file is opened in the lifespan, never at import time.
store = SqliteStore(os.getenv("ROKEY_DB_PATH", "data/rokey_p2.db"))
review_queue = ReviewQueueService(repository=SqliteReviewQueueRepository(store), control=control)
rules = RulesService(repository=SqliteRulesRepository(store))
stream_sessions = StreamSessionIssuer(
    secret=os.getenv("STREAM_COOKIE_SECRET"),
    secure=env_flag("STREAM_COOKIE_SECURE", default=True),
)
dialog_store = DialogConversationStore(
    Path(os.getenv("ROKEY_DIALOG_STORE", "data/dialog-conversations.json"))
)

app = create_app(
    state=state,
    lifecycle=lifecycle,
    control=control,
    authenticator=authenticator,
    view_authenticator=view_authenticator,
    review_queue=review_queue,
    rules=rules,
    stream_sessions=stream_sessions,
    dialog_store=dialog_store,
)
