"""T-IFACE 이후 — 인덱스 §5에 안 적힌 구멍, 아직 QA가 안 잠근 계약.

구현을 고치지 않는다. 실기·live API·ros2 service call 없음.
새 HTTP 경로를 발명하지 않는다.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from harness import ROOT, make_client

from rokey_p2.adapters.fake import FakeRobotControl
from rokey_p2.domain.pick_and_place import MotionStage, PickAndPlaceStep
from rokey_p2.schemas.pick_and_place import PickAndPlaceRequest

INDEX = ROOT / "docs" / "architecture" / "system_interfaces.md"
PRACTICE = ROOT / "docs" / "contracts" / "web-practice.md"
ADAPTER = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "pick_and_place.py"
WORKER = ROOT / "ros2" / "rokey_p2_task" / "rokey_p2_task" / "worker.py"
POSE_SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "GetDetectionPose.srv"
CANDIDATE_MSG = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "GraspCandidate.msg"
DETECTION_MSG = ROOT / "ros2" / "rokey_p2_interfaces" / "msg" / "Detection.msg"
GRIPPER_SRV = ROOT / "ros2" / "rokey_p2_interfaces" / "srv" / "GripperCommand.srv"
VISION_CACHE = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_pose.py"
REGISTRY = ROOT / "src" / "rokey_p2" / "application" / "detection_registry.py"
PICK_PLACE_TS = ROOT / "web" / "frontend" / "lib" / "pickPlace.ts"

DETECTION_POSE = "/rokey/vision/get_detection_pose"
GRASP_CANDIDATES = "/rokey/vision/get_grasp_candidates"
DETECTION_ID = "17.000000005:0"


def _index() -> str:
    if not INDEX.is_file():
        pytest.fail("docs/architecture/system_interfaces.md 가 없다")
    return INDEX.read_text(encoding="utf-8")


def _practice() -> str:
    return PRACTICE.read_text(encoding="utf-8")


def _h2(markdown: str, title_prefix: str) -> str:
    """`## {title_prefix}…` 절 본문. 다음 `## ` 앞에서 자른다."""

    needle = f"## {title_prefix}"
    start = markdown.find(needle)
    if start < 0:
        pytest.fail(f"없는 절: {needle!r}")
    body = markdown[start:]
    nxt = body.find("\n## ", 1)
    return body if nxt < 0 else body[:nxt]


def test_index_section_5_names_the_two_click_windows() -> None:
    """클릭 신선도는 창이 둘이다. 인덱스가 한쪽만 닫으면 202 뒤 grasp 거절이 계약 밖이다.

    웹 `DetectionRegistry`(TTL, 프레임 수)와 비전 `FrameCache`(CLICK_LOOKBACK_FRAMES=90)
    는 다른 프로세스·다른 용량이다. 코드에 둘 다 있다. 인덱스 §5 에도 둘 다
    없거나 한쪽만 있으면 설계 구멍이다 — 아키 세션이 §5 한 줄로 닫는다.
    """

    index = _index()
    section5 = _h2(index, "5.")
    vision_named = any(
        token in index for token in ("FrameCache", "CLICK_LOOKBACK", "CLICK_LOOKBACK_FRAMES")
    )
    registry_named = any(
        token in index for token in ("DetectionRegistry", "ROKEY_DETECTION_TTL", "DETECTION_TTL")
    )
    gap_listed = any(
        token in section5
        for token in (
            "FrameCache",
            "CLICK_LOOKBACK",
            "DetectionRegistry",
            "원형 버퍼",
            "클릭 창",
        )
    )
    if (vision_named and registry_named) or gap_listed:
        return
    pytest.fail(
        "인덱스 §5가 비전 깊이 캐시(FrameCache / 90장)와 웹 DetectionRegistry TTL을 "
        "닫힌 계약으로도, 닫지 않는 문항으로도 안 적는다. 코드는 둘 다 있다 "
        f"(CLICK_LOOKBACK_FRAMES in {VISION_CACHE.relative_to(ROOT)}, "
        f"ttl_s in {REGISTRY.relative_to(ROOT)})."
    )


def test_index_section_5_names_grasp_point_selection() -> None:
    """폭 게이트만 계약이면 장축 PCA 점이 옮겨도 통과한다 (레슨런 0909 §6·§7).

    `strategy` 문자열 geometry-1d-pca-rg2 는 알고리즘 이름이지 반복성 게이트가
    아니다. 좌표 편차 상한이 인덱스 본문에도 §5에도 없으면 설계 구멍이다.
    """

    index = _index()
    section5 = _h2(index, "5.")
    practice = _practice()
    joined = index + "\n" + practice
    closed = any(token in joined for token in ("좌표 편차", "장축", "파지점 반복", "axis scatter"))
    listed = any(token in section5 for token in ("PCA", "파지점", "장축", "편차 상한", "폭 게이트"))
    if closed or listed:
        return
    pytest.fail(
        "인덱스·web-practice 가 파지점 선택(장축 PCA) 반복성을 닫지도, "
        "§5 미결로 적지도 않는다. 폭 범위만 잠그면 허공 닫힘을 통과시킨다."
    )


def test_pick_http_calls_grasp_candidates_not_detection_pose() -> None:
    """자로 잰 GetDetectionPose(bbox 중심)가 픽 경로가 아니다. 인덱스는 변환을 worker에 둔다."""

    adapter = ADAPTER.read_text(encoding="utf-8")
    index = _index()
    assert f'GRASP_CANDIDATES_SERVICE = "{GRASP_CANDIDATES}"' in adapter
    assert "DETECTION_POSE" not in adapter
    assert DETECTION_POSE not in adapter
    assert GRASP_CANDIDATES in index
    assert "GetDetectionPose" in _h2(index, "5.") or "카메라 프레임" in index


def test_click_is_detection_id_not_a_snapshot() -> None:
    """웹 클릭은 셔터가 아니다. 사진·스냅샷 필드는 없는 필드 → 422."""

    ts = PICK_PLACE_TS.read_text(encoding="utf-8")
    assert "detectionStartRequest" in ts
    assert "return { detection_id: detectionId }" in ts
    fields = set(PickAndPlaceRequest.model_fields)
    assert fields == {"detection_id", "motion_profile"}
    web = make_client(robot=FakeRobotControl())
    for extra in (
        {"image": "data:image/jpeg;base64,QQ=="},
        {"snapshot": True},
        {"jpeg": ""},
        {"frame": {"stamp": {"sec": 1, "nanosec": 0}}},
    ):
        reply = web.post(
            "/api/tasks/pick_and_place",
            json={"detection_id": DETECTION_ID, **extra},
        )
        assert reply.status_code == 422, extra
        body = reply.json()
        assert "detail" in body
        assert "code" not in body


def test_detection_box_width_is_not_gripper_width() -> None:
    """같은 이름 width — 박스는 정규화, 후보는 RG2 m, 명령은 시킬 개방."""

    practice = _practice()
    index = _index()
    detection = DETECTION_MSG.read_text(encoding="utf-8")
    candidate = CANDIDATE_MSG.read_text(encoding="utf-8")
    gripper = GRIPPER_SRV.read_text(encoding="utf-8")
    assert "정규화" in detection or "0~1" in detection
    assert "normalized bounding-box" in candidate or "not\n# Detection" in candidate
    assert "width is the required opening in meters" in candidate
    assert "float32 width_m" in gripper
    blob = practice + "\n" + index
    assert "GripperCommand.width_m" in blob
    assert "GraspCandidate.width_m" in blob or "GraspCandidate.width" in blob
    assert "역할이 다릅니다" in practice or "같은 역할이 아니다" in index


def test_handle_radius_must_not_ride_grasp_z_offset() -> None:
    """큐 56 · 0909 §11. 자루 15 mm 는 후퇴 칸이 아니다."""

    index = _index()
    practice = _practice()
    assert "자루 반지름 15 mm" in index or "자루 15 mm" in index
    assert "자루 15 mm 를 여기 더하지 않음" in practice
    execute = Path(ROOT / "src" / "rokey_p2" / "application" / "pick_and_place.py").read_text(
        encoding="utf-8"
    )
    block = execute.split("async def _execute", 1)[1].split("async def _move", 1)[0]
    assert "grasp_z_offset_m=0.0" in block
    assert "0.015" not in block


def test_pre_close_is_a_step_not_a_motion_stage() -> None:
    """인덱스 2-1. PRE_CLOSE 는 그리퍼 경로. ExecuteMotionStage.stage 값이 아니다."""

    index = _index()
    assert "PRE_CLOSE" in index
    assert "MotionStage" in index
    assert PickAndPlaceStep.PRE_CLOSE.value == "pre_close"
    assert "pre_close" not in {stage.value for stage in MotionStage}


def test_worker_freezes_capture_posx_not_tf_stamp() -> None:
    """카메라→base 는 촬영 posx×YAML. stamp TF 캐시가 아니다."""

    worker = WORKER.read_text(encoding="utf-8")
    assert "camera_pose_to_base" in worker
    assert "FrozenPosx" in worker
    assert "lookup_transform" not in worker
    assert "TF_CACHE_S" not in worker
    assert "handeye_yaml" in worker


def test_get_detection_pose_response_stays_camera_frame() -> None:
    """인덱스 §5·§6-3. 응답에 pose_camera / 베이스 필드를 보태지 않는다."""

    srv = POSE_SRV.read_text(encoding="utf-8")
    assert "pose_camera" not in srv
    assert "base_link" not in srv
    section5 = _h2(_index(), "5.")
    assert "GetDetectionPose" in section5
    assert "카메라 프레임" in section5


def test_undecided_place_and_verify_are_not_http_fields() -> None:
    """§5 / web-practice §9. 기본값을 지어 스키마에 넣지 않는다."""

    practice9 = _h2(_practice(), "9.")
    assert "4인 합의 대기" in practice9
    assert "place_pose_mm" in practice9
    names = set(PickAndPlaceRequest.model_fields)
    for forbidden in (
        "place_pose_mm",
        "place_pose",
        "verify_grasp",
        "pose_camera",
        "chosen_by",
        "grasp_z_offset_m",
    ):
        assert forbidden not in names, forbidden
