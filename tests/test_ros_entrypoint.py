"""ros-entrypoint.sh fail-closed 가드 계약 테스트.

진입점의 두 가드는 compose가 표현하지 못하는 fail-closed를 맡는다:
cyclonedds.xml 부재(부재 시 CycloneDDS가 전 NIC로 fail-open)와 robot-driver의
빈 ROBOT_IP(compose는 profile 제외 전에 전체를 보간하므로 ':?'를 못 쓴다 — PR #25).
가드가 검사하는 경로는 CycloneDDS가 실제로 읽는 CYCLONEDDS_URI에서 유도되므로,
테스트도 같은 변수로 구동한다 — 별도 테스트 전용 override는 없다.
ROS 설치가 없는 호스트에서도 가드 구간은 소싱 전에 실행되므로 그대로 검증한다.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "docker" / "ros-entrypoint.sh"

GUARD_MESSAGE = "refusing to start"


def run_entrypoint(
    uri: str | None, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("ROBOT_IP", None)
    for key in ("CYCLONEDDS_URI", "ROS_DOMAIN_BASE", "OBSERVE_DOMAIN_OFFSET"):
        env.pop(key, None)
    if uri is not None:
        env["CYCLONEDDS_URI"] = uri
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        ["sh", str(SCRIPT), "true"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def test_missing_xml_refuses_with_exit_3(tmp_path: Path) -> None:
    result = run_entrypoint(f"file://{tmp_path}/cyclonedds.xml")
    assert result.returncode == 3
    assert GUARD_MESSAGE in result.stderr


def test_empty_xml_refuses_with_exit_3(tmp_path: Path) -> None:
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("", encoding="utf-8")
    result = run_entrypoint(f"file://{xml}")
    assert result.returncode == 3
    assert GUARD_MESSAGE in result.stderr


def test_directory_at_xml_path_refuses_with_exit_3(tmp_path: Path) -> None:
    # 호스트 파일 부재 시 docker가 바인드 지점을 디렉토리로 만든다 — 디렉토리는
    # -s(크기>0)를 통과하므로 -f 검사가 이 구멍을 막는다.
    xml = tmp_path / "cyclonedds.xml"
    xml.mkdir()
    result = run_entrypoint(f"file://{xml}")
    assert result.returncode == 3
    assert GUARD_MESSAGE in result.stderr


def test_non_file_uri_refuses_with_exit_3(tmp_path: Path) -> None:
    # file:// 외 형태(인라인 XML 등)는 이 저장소 compose 계약 밖 — fail-closed.
    del tmp_path
    result = run_entrypoint("<CycloneDDS/>")
    assert result.returncode == 3
    assert GUARD_MESSAGE in result.stderr


def test_unset_uri_refuses_with_exit_3() -> None:
    # URI 미설정이면 CycloneDDS는 컴파일 기본값(전 NIC)으로 fail-open한다 —
    # 가드는 기본 경로 검사로 대체하지 않고 즉시 거부해야 한다.
    result = run_entrypoint(None)
    assert result.returncode == 3
    assert "CYCLONEDDS_URI" in result.stderr
    assert GUARD_MESSAGE in result.stderr


def test_empty_uri_refuses_with_exit_3() -> None:
    result = run_entrypoint("")
    assert result.returncode == 3
    assert "CYCLONEDDS_URI" in result.stderr


def test_empty_robot_ip_refuses_with_exit_4(tmp_path: Path) -> None:
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(f"file://{xml}", extra_env={"ROBOT_IP": ""})
    assert result.returncode == 4
    assert "ROBOT_IP is empty" in result.stderr


def test_zero_observe_offset_refuses_with_exit_5(tmp_path: Path) -> None:
    # 오프셋 0이면 관측 도메인 = 제어 도메인 — 토폴로지 격리가 조용히 사라진다.
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(
        f"file://{xml}",
        extra_env={"ROS_DOMAIN_BASE": "63", "OBSERVE_DOMAIN_OFFSET": "0"},
    )
    assert result.returncode == 5
    assert "OBSERVE_DOMAIN_OFFSET" in result.stderr


def test_non_numeric_observe_offset_refuses_with_exit_5(tmp_path: Path) -> None:
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(
        f"file://{xml}",
        extra_env={"ROS_DOMAIN_BASE": "63", "OBSERVE_DOMAIN_OFFSET": "abc"},
    )
    assert result.returncode == 5
    assert "OBSERVE_DOMAIN_OFFSET" in result.stderr


def test_zero_observe_offset_without_base_refuses_with_exit_5(tmp_path: Path) -> None:
    # stream-relay 경로: BASE 없이 OFFSET만 받는다 — OFFSET=0이면 relay가 제어 도메인에
    # 그대로 발행하므로 게이트웨이 경로와 똑같이 거부해야 한다.
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(f"file://{xml}", extra_env={"OBSERVE_DOMAIN_OFFSET": "0"})
    assert result.returncode == 5
    assert "OBSERVE_DOMAIN_OFFSET" in result.stderr


def test_valid_observe_offset_passes_domain_guard(tmp_path: Path) -> None:
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(
        f"file://{xml}",
        extra_env={"ROS_DOMAIN_BASE": "63", "OBSERVE_DOMAIN_OFFSET": "100"},
    )
    assert result.returncode not in (3, 4, 5)
    assert GUARD_MESSAGE not in result.stderr


def test_unset_robot_ip_passes_both_guards(tmp_path: Path) -> None:
    # ROBOT_IP 미설정(robot-driver 외 서비스)은 가드를 통과해야 한다. 이 호스트에는
    # ROS가 없어 이후 소싱에서 실패하지만, 가드 종료 코드(3·4)와 가드 메시지가
    # 아니어야 한다는 것이 계약이다.
    xml = tmp_path / "cyclonedds.xml"
    xml.write_text("<CycloneDDS/>\n", encoding="utf-8")
    result = run_entrypoint(f"file://{xml}")
    assert result.returncode not in (3, 4)
    assert GUARD_MESSAGE not in result.stderr
