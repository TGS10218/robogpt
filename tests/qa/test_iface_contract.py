"""T-IFACE-QA — 인덱스 §4 · web-practice §2·§5. 구현을 고치지 않는다.

실기·live API·ros2 service call 없음. stamp 0 거절은 명세 문자열로 잠근다.
Foxglove WARN 0건은 마스터 로그가 있을 때만 주장한다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import ROOT, make_client

from rokey_p2.adapters.fake import FakeRobotControl

INDEX = ROOT / "docs" / "architecture" / "system_interfaces.md"
PRACTICE = ROOT / "docs" / "contracts" / "web-practice.md"
SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "ExecuteMotionStage.srv"
WORKER = ROOT / "ros2" / "rokey_p2_task" / "rokey_p2_task" / "worker.py"
TOPICS = ROOT / "ros2" / "rokey_p2_task" / "rokey_p2_task" / "topics.py"
DETECTION_NODE = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
ADAPTER = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "pick_and_place.py"
FRONTEND = ROOT / "web" / "frontend"
INBOX_LOGS = ROOT / "inbox" / "주제" / "마스터PC-작업기록"

DETECTION_POSE = "/rokey/vision/get_detection_pose"
GRASP_CANDIDATES = "/rokey/vision/get_grasp_candidates"
EXECUTE_MOTION_STAGE = "/rokey/task/execute_motion_stage"
THREE_SERVICES = (DETECTION_POSE, GRASP_CANDIDATES, EXECUTE_MOTION_STAGE)

DETECTION_ID = "17.000000005:0"


def _index() -> str:
    if not INDEX.is_file():
        pytest.fail(
            "docs/architecture/system_interfaces.md 가 없다 — 인덱스 §4 세 이름 잠금의 정본이다."
        )
    return INDEX.read_text(encoding="utf-8")


def test_three_service_names_match_the_index_and_callers() -> None:
    """인덱스 §0·§4 와 web-api/비전/워커가 같은 세 문자열을 쓴다.

    HTTP 문서(`web-practice.md`)는 워커 서비스 이름만 적는다.
    `GetDetectionPose`/`GetGraspCandidates` 경로는 인덱스와 노드 상수.
    """

    index = _index()
    adapter = ADAPTER.read_text(encoding="utf-8")
    node = DETECTION_NODE.read_text(encoding="utf-8")
    topics = TOPICS.read_text(encoding="utf-8")
    for name in THREE_SERVICES:
        assert name in index, name
        assert f"ros2 service type {name}" in index, name
    practice = PRACTICE.read_text(encoding="utf-8")
    assert EXECUTE_MOTION_STAGE in practice
    assert f'GRASP_CANDIDATES_SERVICE = "{GRASP_CANDIDATES}"' in adapter
    assert f'EXECUTE_MOTION_STAGE_SERVICE = "{EXECUTE_MOTION_STAGE}"' in adapter
    assert f'DETECTION_POSE_SERVICE = "{DETECTION_POSE}"' in node
    assert f'GRASP_CANDIDATES_SERVICE = "{GRASP_CANDIDATES}"' in node
    assert f'EXECUTE_MOTION_STAGE_SERVICE = "{EXECUTE_MOTION_STAGE}"' in topics


def test_execute_motion_stage_stamp_zero_is_specified_refusal() -> None:
    """호출하지 않는다. `(0,0)` 거절이 계약·IDL 주석·워커 분기에 있어야 한다."""

    index = _index()
    practice = PRACTICE.read_text(encoding="utf-8")
    srv = SRV.read_text(encoding="utf-8")
    worker = WORKER.read_text(encoding="utf-8")
    assert "stamp: {sec: 0, nanosec: 0}" in index
    assert "stamp 0 은 거절이 정답" in index
    assert "| `stamp` | Time | 불가 | `(0,0)` 거절 |" in practice
    assert "stamp (0, 0) is refused" in srv
    assert "request.stamp.sec == 0 and request.stamp.nanosec == 0" in worker


def test_pick_and_place_body_with_pose_is_422() -> None:
    """web-practice §2-2. pose 는 없는 필드. 새 HTTP 경로 없음."""

    web = make_client(robot=FakeRobotControl())
    reply = web.post(
        "/api/tasks/pick_and_place",
        json={
            "detection_id": DETECTION_ID,
            "pose": {
                "position": {"x": 0.2, "y": -0.05, "z": 0.4},
                "orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
            },
        },
    )
    assert reply.status_code == 422
    body = reply.json()
    assert "detail" in body
    assert "code" not in body


def test_frontend_must_not_call_execute_motion_stage() -> None:
    """인덱스 층 1. 브라우저가 ROS 서비스 이름을 적으면 계약 위반."""

    hits: list[str] = []
    for path in FRONTEND.rglob("*"):
        if not path.is_file() or path.suffix not in {".ts", ".tsx", ".js", ".jsx"}:
            continue
        if ".test." in path.name or path.parent.name == "test":
            continue
        text = path.read_text(encoding="utf-8")
        if EXECUTE_MOTION_STAGE in text or "call_service" in text:
            hits.append(str(path.relative_to(ROOT)))
    assert hits == [], hits


def test_foxglove_warn_zero_is_unobserved_without_master_log() -> None:
    """티어 2. 이 세션은 foxglove_bridge 로그를 안 본다."""

    evidence: list[Path] = []
    if INBOX_LOGS.is_dir():
        for path in INBOX_LOGS.glob("*"):
            if path.suffix.lower() not in {".md", ".txt", ".log"}:
                continue
            named = "foxglove" in path.name.lower()
            text = path.read_text(encoding="utf-8", errors="replace")
            if named or "foxglove_bridge" in text:
                evidence.append(path)
    if not evidence:
        pytest.skip("미관측 — 마스터 foxglove_bridge 로그가 이 트리에 없다")
    joined = "\n".join(path.read_text(encoding="utf-8", errors="replace") for path in evidence)
    assert "Failed to add service" not in joined
    assert "package 'rokey_p2_interfaces' not found" not in joined
