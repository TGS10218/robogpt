"""Contract tests for ROS 2 interface files without a colcon build.

CI does not compile rokey_p2_interfaces (docs/architecture/ros2-workspace.md). These checks
catch a new .msg/.srv that is missing from (or extra in) rosidl_generate_interfaces,
a detection_id / RobotCommand field, type, constant, or default that drifted
from the FastAPI/Pydantic transport models, ADR 0003 RobotCommandResult /
RobotSnapshot field and topic/QoS contracts, and the same class of drift on
GraspCandidate, GripperCommand, GetDetectionPose, GetGraspCandidates,
ExecuteMotionStage, and
CMake DEPENDENCIES vs package.xml.
"""

import re
from enum import StrEnum
from pathlib import Path
from types import UnionType
from typing import Union, get_args, get_origin

import pytest
from pydantic import ValidationError

from rokey_p2.domain.robot import JogAxis, RobotCommand, RobotCommandKind
from rokey_p2.schemas.robot import DetectionResponse, PointResponse

ROOT = Path(__file__).resolve().parents[1]
INTERFACES = ROOT / "ros2" / "rokey_p2_interfaces"


def _strip_comment(line: str) -> str:
    return line.split("#", 1)[0].strip()


def parse_interface(
    text: str,
) -> tuple[list[tuple[str, str, str | None]], list[tuple[str, str, str]]]:
    """Return (fields, constants). Fields are (type, name, default); constants (type, name, value)."""

    fields: list[tuple[str, str, str | None]] = []
    constants: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line or line == "---":
            continue
        if "=" in line:
            left, _, right = line.partition("=")
            parts = left.split()
            if len(parts) >= 2:
                constants.append((parts[0], parts[1], right.strip().strip('"')))
            continue
        parts = line.split()
        if len(parts) >= 2:
            default = parts[2] if len(parts) >= 3 else None
            fields.append((parts[0], parts[1], default))
    return fields, constants


def interface_fields(text: str) -> list[tuple[str, str]]:
    fields, _ = parse_interface(text)
    return [(field_type, name) for field_type, name, _ in fields]


def split_srv(srv_text: str) -> tuple[str, str]:
    request, separator, response = srv_text.partition("---")
    if not separator:
        raise AssertionError("srv file is missing the request/response separator")
    return request, response


def request_fields(srv_text: str) -> list[tuple[str, str]]:
    request, _ = split_srv(srv_text)
    return interface_fields(request)


def response_fields(srv_text: str) -> list[tuple[str, str]]:
    _, response = split_srv(srv_text)
    return interface_fields(response)


def field_types(fields: list[tuple[str, str]]) -> dict[str, str]:
    return {name: field_type for field_type, name in fields}


def cmake_dependencies(cmake_text: str) -> set[str]:
    packages: set[str] = set()
    for raw in cmake_text.splitlines():
        line = _strip_comment(raw)
        if "DEPENDENCIES" not in line:
            continue
        _, _, rest = line.partition("DEPENDENCIES")
        packages.update(rest.split())
    return packages


def package_depends(xml_text: str) -> set[str]:
    return set(re.findall(r"<depend>([^<]+)</depend>", xml_text))


def cmake_interface_entries(cmake_text: str) -> set[str]:
    entries: set[str] = set()
    in_block = False
    for raw in cmake_text.splitlines():
        line = _strip_comment(raw)
        if line.startswith("rosidl_generate_interfaces("):
            in_block = True
            continue
        if in_block and line.startswith(")"):
            break
        if in_block:
            for token in line.replace(")", " ").split():
                if token.startswith('"') and token.endswith('"'):
                    entries.add(token.strip('"'))
    return entries


def ros_type_for_annotation(annotation: object) -> str:
    origin = get_origin(annotation)
    if origin is Union or origin is UnionType:
        non_none = [arg for arg in get_args(annotation) if arg is not type(None)]
        assert len(non_none) == 1, annotation
        annotation = non_none[0]
    if isinstance(annotation, type) and issubclass(annotation, StrEnum):
        return "string"
    if annotation is str:
        return "string"
    if annotation is float:
        return "float32"
    if annotation is bool:
        return "bool"
    if annotation is PointResponse:
        return "geometry_msgs/Point"
    raise AssertionError(f"unmapped annotation {annotation!r}")


def prefixed_constants(constants: list[tuple[str, str, str]], prefix: str) -> dict[str, str]:
    return {name: value for _, name, value in constants if name.startswith(prefix)}


def assert_enum_constants_match(
    constants: dict[str, str], enum: type[StrEnum], prefix: str
) -> None:
    expected_names = {f"{prefix}{member.name}" for member in enum}
    assert set(constants) == expected_names
    for member in enum:
        assert constants[f"{prefix}{member.name}"] == member.value


def test_cmake_registers_every_msg_and_srv_file() -> None:
    cmake = (INTERFACES / "CMakeLists.txt").read_text(encoding="utf-8")
    registered = cmake_interface_entries(cmake)
    on_disk = {
        f"{directory.name}/{path.name}"
        for directory in (INTERFACES / "msg", INTERFACES / "srv")
        for path in directory.glob("*")
        if path.suffix in {".msg", ".srv"}
    }

    assert on_disk == registered
    assert "msg/RobotCommand.msg" in registered
    assert "msg/RobotCommandResult.msg" in registered
    assert "msg/RobotSnapshot.msg" in registered
    assert "srv/GetDetectionPose.srv" in registered
    assert "srv/GetGraspCandidates.srv" in registered
    assert "srv/GripperCommand.srv" in registered
    assert "srv/ExecuteMotionStage.srv" in registered


def test_detection_id_is_a_string_on_detection_and_lookup_services() -> None:
    detection = field_types(
        interface_fields((INTERFACES / "msg" / "Detection.msg").read_text(encoding="utf-8"))
    )
    pose = field_types(
        request_fields((INTERFACES / "srv" / "GetDetectionPose.srv").read_text(encoding="utf-8"))
    )
    grasp = field_types(
        request_fields((INTERFACES / "srv" / "GetGraspCandidates.srv").read_text(encoding="utf-8"))
    )
    candidate = field_types(
        interface_fields((INTERFACES / "msg" / "GraspCandidate.msg").read_text(encoding="utf-8"))
    )

    assert detection["detection_id"] == "string"
    assert pose["detection_id"] == "string"
    assert grasp["detection_id"] == "string"
    assert candidate["detection_id"] == "string"
    assert grasp["label"] == "string"


def test_detection_response_fields_and_types_match_detection_msg() -> None:
    fields, _ = parse_interface((INTERFACES / "msg" / "Detection.msg").read_text(encoding="utf-8"))
    msg_names = [name for _, name, _ in fields]
    schema_names = list(DetectionResponse.model_fields)

    assert msg_names == schema_names
    for ros_type, name, _ in fields:
        assert ros_type == ros_type_for_annotation(DetectionResponse.model_fields[name].annotation)


def test_detection_response_rejects_blank_detection_id() -> None:
    with pytest.raises(ValidationError):
        DetectionResponse(
            detection_id="",
            label="hammer",
            confidence=0.9,
            x=0.1,
            y=0.2,
            width=0.3,
            height=0.4,
            has_position=False,
            position=PointResponse(x=0.0, y=0.0, z=0.0),
        )


def test_robot_command_msg_matches_pydantic_command_contract() -> None:
    fields, constants = parse_interface(
        (INTERFACES / "msg" / "RobotCommand.msg").read_text(encoding="utf-8")
    )
    msg_names = [name for _, name, _ in fields]
    domain_names = list(RobotCommand.model_fields)

    assert msg_names == domain_names
    for ros_type, name, _ in fields:
        assert ros_type == ros_type_for_annotation(RobotCommand.model_fields[name].annotation)

    defaults = {name: default for _, name, default in fields if default is not None}
    assert float(defaults["speed_ratio"]) == RobotCommand.model_fields["speed_ratio"].default

    ros_kinds = prefixed_constants(constants, "KIND_")
    domain_on_msg = {
        f"KIND_{member.name}": member.value
        for member in RobotCommandKind
        if member is not RobotCommandKind.GRIPPER_OPEN
    }
    assert ros_kinds == domain_on_msg
    assert RobotCommandKind.GRIPPER_OPEN.value == "gripper_open"
    assert "KIND_GRIPPER_OPEN" not in ros_kinds
    assert_enum_constants_match(prefixed_constants(constants, "AXIS_"), JogAxis, "AXIS_")


GRASP_CANDIDATE_FIELDS = [
    ("std_msgs/Header", "header"),
    ("string", "detection_id"),
    ("string", "label"),
    ("geometry_msgs/Pose", "pose"),
    ("float32", "width"),
    ("float32", "quality"),
    ("string", "strategy"),
    ("string", "semantic_part"),
    ("bool", "has_support_surface"),
    ("geometry_msgs/Point", "support_surface_point"),
]

DETECTION_POSE_REQUEST = [
    ("string", "detection_id"),
    ("string", "label"),
    ("float32", "max_age_ms"),
]
DETECTION_POSE_RESPONSE = [
    ("bool", "success"),
    ("Detection", "detection"),
    ("builtin_interfaces/Time", "stamp"),
    ("string", "trace"),
]

GRASP_CANDIDATES_REQUEST = [
    ("string", "detection_id"),
    ("string", "label"),
    ("float32", "max_age_ms"),
    ("uint8", "max_candidates"),
]
GRASP_CANDIDATES_RESPONSE = [
    ("bool", "success"),
    ("string", "message"),
    ("GraspCandidate[]", "candidates"),
    ("string", "trace"),
]

GRIPPER_REQUEST = [
    ("string", "mode"),
    ("float32", "width_m"),
    ("float32", "force_n"),
]
GRIPPER_RESPONSE = [
    ("bool", "success"),
    # Planned next to measured, in one reply and one unit: a screen cannot pair
    # two numbers that arrive separately.
    ("float32", "planned_width_m"),
    # Every judgment below carries its own gate. A message cannot omit a field,
    # so `false` would otherwise mean both "we established this is not so" and
    # "we did not establish it" — the shape that read `final_width_m = 0` as
    # "closed to 0 mm" and a `Δ` floor of 0 as "there is no noise" on 09-08.
    ("bool", "has_measured_width"),
    ("float32", "final_width_m"),
    ("bool", "grip_detected"),
    ("bool", "has_width_verdict"),
    ("bool", "width_matches"),
]

# ADR 0003 decisions 2 and 3. Field order and types are the message contract.
# Topic names and QoS live here, not as .msg fields; nodes are not imported.
ROBOT_COMMAND_RESULT_FIELDS = [
    ("string", "command_id"),
    ("bool", "success"),
    ("string", "code"),
    ("string", "detail"),
    ("builtin_interfaces/Time", "completed_at"),
]
ROBOT_SNAPSHOT_FIELDS = [
    ("string", "link"),
    ("string", "motion"),
    ("bool", "has_robot_state"),
    ("int8", "robot_state"),
    ("bool", "has_tcp"),
    ("float64[6]", "tcp_mm_deg"),
    ("bool", "has_joints"),
    ("float64[6]", "joints_deg"),
    ("builtin_interfaces/Time", "observed_at"),
    ("uint64", "revision"),
    ("string", "detail"),
]
ROBOT_COMMAND_RESULT_TOPIC = "/rokey/robot/command_result"
ROBOT_SNAPSHOT_TOPIC = "/rokey/robot/snapshot"
ROBOT_COMMAND_RESULT_QOS = {
    "reliability": "RELIABLE",
    "history": "KEEP_LAST",
    "depth": 10,
    "durability": "VOLATILE",
}
ROBOT_SNAPSHOT_QOS = {
    "reliability": "BEST_EFFORT",
    "history": "KEEP_LAST",
    "depth": 1,
    "durability": "VOLATILE",
}


def test_grasp_candidate_fields_forbid_approach_pose() -> None:
    fields = interface_fields(
        (INTERFACES / "msg" / "GraspCandidate.msg").read_text(encoding="utf-8")
    )
    assert fields == GRASP_CANDIDATE_FIELDS
    assert "approach_pose" not in field_types(fields)


def test_gripper_command_mode_allowlist_and_field_types() -> None:
    request, response = split_srv(
        (INTERFACES / "srv" / "GripperCommand.srv").read_text(encoding="utf-8")
    )
    _, constants = parse_interface(request)
    assert prefixed_constants(constants, "MODE_") == {
        "MODE_OPEN": "open",
        "MODE_CLOSE": "close",
    }
    assert interface_fields(request) == GRIPPER_REQUEST
    assert interface_fields(response) == GRIPPER_RESPONSE


def test_get_detection_pose_request_and_response_types() -> None:
    text = (INTERFACES / "srv" / "GetDetectionPose.srv").read_text(encoding="utf-8")
    assert request_fields(text) == DETECTION_POSE_REQUEST
    assert response_fields(text) == DETECTION_POSE_RESPONSE


EXECUTE_MOTION_STAGE_REQUEST = [
    ("string", "command_id"),
    ("string", "stage"),
    ("string", "frame_id"),
    ("builtin_interfaces/Time", "stamp"),
    ("geometry_msgs/Pose", "pose"),
    ("float32", "speed_ratio"),
    ("float32", "accel_ratio"),
    ("uint32", "timeout_ms"),
    ("float32", "pre_grasp_offset_m"),
    ("float32", "grasp_z_offset_m"),
    ("bool", "has_support_surface"),
    ("geometry_msgs/Point", "support_surface_point"),
]
EXECUTE_MOTION_STAGE_RESPONSE = [
    ("bool", "success"),
    ("string", "message"),
]
MOVE_LINE_REQUEST = [
    ("geometry_msgs/PoseStamped", "target"),
    ("float32", "speed_ratio"),
    ("float32", "accel_ratio"),
    ("uint32", "timeout_ms"),
    ("bool", "has_surface_floor"),
    ("float32", "surface_floor_m"),
]


def test_get_grasp_candidates_request_and_response_types() -> None:
    text = (INTERFACES / "srv" / "GetGraspCandidates.srv").read_text(encoding="utf-8")
    assert request_fields(text) == GRASP_CANDIDATES_REQUEST
    assert response_fields(text) == GRASP_CANDIDATES_RESPONSE


def test_execute_motion_stage_request_and_response_types() -> None:
    text = (INTERFACES / "srv" / "ExecuteMotionStage.srv").read_text(encoding="utf-8")
    assert request_fields(text) == EXECUTE_MOTION_STAGE_REQUEST
    assert response_fields(text) == EXECUTE_MOTION_STAGE_RESPONSE


def test_move_line_request_carries_the_observed_floor() -> None:
    text = (INTERFACES / "srv" / "MoveLine.srv").read_text(encoding="utf-8")
    assert request_fields(text) == MOVE_LINE_REQUEST


def test_cmake_dependencies_are_declared_in_package_xml() -> None:
    cmake = (INTERFACES / "CMakeLists.txt").read_text(encoding="utf-8")
    xml = (INTERFACES / "package.xml").read_text(encoding="utf-8")
    declared = cmake_dependencies(cmake)
    assert declared == {"builtin_interfaces", "std_msgs", "geometry_msgs"}
    assert declared <= package_depends(xml)


def test_robot_command_result_fields_match_adr_0003() -> None:
    fields = interface_fields(
        (INTERFACES / "msg" / "RobotCommandResult.msg").read_text(encoding="utf-8")
    )
    assert fields == ROBOT_COMMAND_RESULT_FIELDS


def test_robot_snapshot_fields_match_adr_0003() -> None:
    fields = interface_fields(
        (INTERFACES / "msg" / "RobotSnapshot.msg").read_text(encoding="utf-8")
    )
    types = field_types(fields)

    assert fields == ROBOT_SNAPSHOT_FIELDS
    assert types["tcp_mm_deg"] == "float64[6]"
    assert types["joints_deg"] == "float64[6]"
    assert types["observed_at"] == "builtin_interfaces/Time"
    assert types["revision"] == "uint64"
    assert types["has_tcp"] == "bool"
    assert types["has_joints"] == "bool"


def test_robot_command_result_and_snapshot_topics_and_qos_match_adr_0003() -> None:
    assert ROBOT_COMMAND_RESULT_TOPIC == "/rokey/robot/command_result"
    assert ROBOT_SNAPSHOT_TOPIC == "/rokey/robot/snapshot"
    assert ROBOT_COMMAND_RESULT_QOS == {
        "reliability": "RELIABLE",
        "history": "KEEP_LAST",
        "depth": 10,
        "durability": "VOLATILE",
    }
    assert ROBOT_SNAPSHOT_QOS == {
        "reliability": "BEST_EFFORT",
        "history": "KEEP_LAST",
        "depth": 1,
        "durability": "VOLATILE",
    }
    assert ROBOT_COMMAND_RESULT_QOS != ROBOT_SNAPSHOT_QOS
