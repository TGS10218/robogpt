"""Architect contract files exist and name the HTTP surface FE/BE share.

PyYAML 을 의존성에 넣지 않는다. 이 테스트는 경로·식별자 문자열만 확인한다.
스키마 의미는 shared/openapi.yaml 과 FastAPI 구현 리뷰가 맡는다.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TYPES = ROOT / "shared" / "types.ts"
OPENAPI = ROOT / "shared" / "openapi.yaml"

WIRE_PATHS = (
    "/api/health",
    "/api/runtime",
    "/api/robot",
    "/api/robot/commands",
    "/api/runtime/stop",
    "/api/bringup",
    "/api/review-queue",
    "/api/rules",
    "/api/stream-session",
    "/api/ws/telemetry",
    "/api/tasks/pick_and_place",
    "/api/tasks/scan_3d_map",
    "/api/dialog/turns",
    "/api/dialog/conversations",
)


def test_contract_files_exist() -> None:
    assert TYPES.is_file(), "shared/types.ts is the HTTP DTO SSOT"
    assert OPENAPI.is_file(), "shared/openapi.yaml is the HTTP path SSOT"


def test_types_declare_existing_control_and_pick_and_place_dtos() -> None:
    text = TYPES.read_text(encoding="utf-8")
    for name in (
        "export type PickAndPlaceRequest",
        "export interface PickAndPlaceAccepted",
        "export type Scan3dMapRequest",
        "export interface Scan3dMapAccepted",
        "export type RobotCommandKind",
        "export interface RobotCommandRequest",
        "export interface RuntimeSnapshot",
        "export interface TelemetryPayload",
        "export interface GraspObservation",
        "export interface GraspChosen",
        "export const GRASP_ERROR_CODES",
        "export const ROBOT_LINK_STATUSES",
        "export const CONTROL_ERROR_CODES",
        "export const RUNTIME_STOP_CODES",
        "export type DialogTurnRequest",
        "export interface DialogTurnResponse",
        "export type BringupRequest",
        "export interface BringupStatus",
        "export type DialogConversationsDocument",
        "OPERATOR_TOKEN_HEADER",
    ):
        assert name in text, name
    assert "export interface PickAndPlaceRequest" not in text
    request_body = text.split("export type PickAndPlaceRequest", 1)[1].split("export", 1)[0]
    assert "detection_id" in request_body
    assert "motion_profile" in request_body
    assert "label" not in request_body
    assert "chosen_by" not in request_body
    assert "pose" not in request_body
    for path in WIRE_PATHS:
        assert path in text, path
    chosen = text.split("export interface GraspChosen", 1)[1].split("export", 1)[0]
    assert "width_m" in chosen
    assert "pose" not in chosen
    assert "position" not in chosen
    dialog_req = text.split("export type DialogTurnRequest", 1)[1].split("export", 1)[0]
    assert "text" in dialog_req
    assert "detection_id" not in dialog_req
    assert "chosen_by" not in dialog_req
    dialog_res = text.split("export interface DialogTurnResponse", 1)[1].split("export", 1)[0]
    assert "assistant_text" in dialog_res
    codes = text.split("export const GRASP_ERROR_CODES", 1)[1].split("] as const", 1)[0]
    for code in (
        "no_feasible_candidate",
        "empty_gripper_after_lift",
        "width_mismatch",
        "verify_stale",
    ):
        assert code in codes
    assert "/api/grasp/verify" not in text


def test_task_names_four_sessions() -> None:
    text = (ROOT / "TASK.md").read_text(encoding="utf-8")
    for heading in (
        "### 아키텍트 세션",
        "### 백엔드 세션",
        "### 프론트엔드 세션",
        "### QA 세션",
    ):
        assert heading in text, heading
    for marker in ("아키", "백엔", "프론", "QA"):
        assert marker in text, marker


def test_openapi_lists_frozen_paths() -> None:
    text = OPENAPI.read_text(encoding="utf-8")
    assert "openapi: 3.0.3" in text
    assert "additionalProperties: false" in text
    assert "X-Operator-Token" in text
    assert "X-View-Token" in text
    for path in WIRE_PATHS:
        assert f"  {path}:" in text, path
    pnp = text.split("PickAndPlaceRequest:", 1)[1].split("PickAndPlaceAccepted:", 1)[0]
    assert "detection_id" in pnp
    assert "motion_profile" in pnp
    assert "label" not in pnp
    assert "chosen_by" not in pnp
    path_block = text.split("  /api/tasks/pick_and_place:", 1)[1].split("\n  /api/", 1)[0]
    assert '"202":' in path_block
    assert '"200":' not in path_block
    scan_block = text.split("  /api/tasks/scan_3d_map:", 1)[1].split("\n  /api/", 1)[0]
    assert '"202":' in scan_block
    assert '"200":' not in scan_block
    scan_req = text.split("Scan3dMapRequest:", 1)[1].split("Scan3dMapAccepted:", 1)[0]
    assert "properties: {}" in scan_req
    assert "additionalProperties: false" in scan_req
    grasp = text.split("GraspChosen:", 1)[1].split("GraspObservation:", 1)[0]
    assert "width_m" in grasp
    assert "pose" not in grasp
    assert "position" not in grasp
    dialog = text.split("  /api/dialog/turns:", 1)[1].split("components:", 1)[0]
    assert '"200":' in dialog
    req = text.split("DialogTurnRequest:", 1)[1].split("DialogIntentSlot:", 1)[0]
    assert "detection_id" not in req
    assert "chosen_by" not in req
    assert "/api/grasp/verify" not in text


def test_web_practice_execute_motion_stage_lists_grasp_z_offset() -> None:
    """§5-2 표가 .srv 잠금 필드 grasp_z_offset_m 을 빠뜨리면 인덱스가 둘로 갈린다."""

    text = (ROOT / "docs" / "contracts" / "web-practice.md").read_text(encoding="utf-8")
    section = text.split("### 5-2.", 1)[1].split("### 5-3.", 1)[0]
    assert "grasp_z_offset_m" in section
    assert "pre_grasp_offset_m" in section
    assert "has_pad_extension" not in section
    assert "pad_extension_m" not in section


def test_system_interfaces_index_freezes_three_services_without_new_http() -> None:
    """foxglove 경고를 IDL 재설계로 읽지 않게, 잠긴 세 이름만 인덱스에 둔다."""

    path = ROOT / "docs" / "architecture" / "system_interfaces.md"
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    for name in (
        "/rokey/task/execute_motion_stage",
        "/rokey/vision/get_detection_pose",
        "/rokey/vision/get_grasp_candidates",
        "ExecuteMotionStage",
        "GetDetectionPose",
        "GetGraspCandidates",
        "grasp_z_offset_m",
        "package 'rokey_p2_interfaces' not found",
    ):
        assert name in text, name
    assert "새 필드·경로·상태 코드를 만들지 않는다" in text
    assert "/api/tasks/pick_and_place" in text
    assert "/api/grasp/verify" not in text
    for marker in (
        "T-REBUILD",
        "main_ros.py",
        "tcp_handeye.py",
        "TODO(Phase 3)",
        "아직 추가하지 않은 계층",
        "FakeRobotControl",
        "GetDetectionPose",
    ):
        assert marker in text, marker
    assert (
        "동결 전 시급은 재설계가 아니라 T-REBUILD" in text or "제일 시급한 수정은 T-REBUILD" in text
    )
    assert "rosbridge" in text.lower() or "Foxglove" in text
    assert "4인 합의 대기" in text
    types = TYPES.read_text(encoding="utf-8")
    assert "/rokey/task/execute_motion_stage" not in types
    assert "ExecuteMotionStage" not in types


def test_web_practice_rejects_malformed_grasp_as_whole_envelope() -> None:
    text = (ROOT / "docs" / "contracts" / "web-practice.md").read_text(encoding="utf-8")
    section = text.split("### 4-4.", 1)[1].split("### 4-5.", 1)[0]
    assert "parseTelemetryPayload" in section
    assert "봉투 전체를 거절" in section
    assert "직전 스냅샷" in section


def test_bridge_contract_files_name_existing_ws_not_rosbridge() -> None:
    types = TYPES.read_text(encoding="utf-8")
    assert "disconnected" in types
    assert "telemetry_stale" in types
    assert '"rokey_stream"' in types
    bridge = (ROOT / "shared" / "bridge-types.ts").read_text(encoding="utf-8")
    assert "TELEMETRY_INTERVAL_SECONDS" in bridge
    assert "TELEMETRY_CLOSE_POLICY_VIOLATION" in bridge
    assert "serverSendsEmergencyStop: false" in bridge
    assert "webrtc: false" in bridge
    assert "rosActionFromBrowser: false" in bridge
    for forbidden in ("advertise", "publish", "call_service"):
        assert forbidden in bridge
    schema = (ROOT / "shared" / "bridge.schema.json").read_text(encoding="utf-8")
    assert "TelemetryAuthFrame" in schema
    assert '"op"' not in schema
    openapi = OPENAPI.read_text(encoding="utf-8")
    assert "enum: [disconnected, connected, stale, error]" in openapi
    assert "close 1008" in openapi
    assert "rosbridge op" in openapi
    assert "TelemetryDetections" in schema
    assert "GraspObservation" in schema
