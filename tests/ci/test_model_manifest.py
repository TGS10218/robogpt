"""`models/MANIFEST.md`·`default.yaml`·재학습 데이터 구성이 같은 모델을 가리키는지 검사한다.

가중치는 Git 에 없다. 그래서 "어떤 모델로 만든 결과인가"는 이 파일들이 같은
문자열을 말하는 것으로만 성립한다. 한쪽만 고치면 골든 회귀가 **틀린 모델을
기준이라고 주장**하게 되고, 그건 회귀 검사 자체를 무력화한다.

클래스 순서는 세 곳에 적혀 있고 셋이 서로 다른 시점을 맡는다 — MANIFEST 가
기록, `default.yaml` 이 런타임 필터, `scripts/train/data_tools_wide.yaml` 이
**학습**이다. 학습 쪽이 어긋나면 오류 없이 틀린 인덱스로 학습이 돌고, 그
가중치는 sha256 이 맞아도 다른 물체를 말한다.

`imgsz` 도 같은 종류의 짝이다. MANIFEST 가 학습값을 적고 `letterbox.py` 가
추론값을 정하는데, 둘이 갈라져도 아무 오류가 나지 않는다 — 작은 물체만
조용히 사라진다.

여기서 PyYAML 을 쓰지 않는다. 이 레포는 CI 에 PyYAML 을 전제하지 않고
(`topics.py` 주석 참고) 기존 테스트도 문자열·직접 파서로 읽는다.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "models" / "MANIFEST.md"
DEFAULTS = ROOT / "ros2" / "rokey_p2_bringup" / "config" / "default.yaml"
NODE = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "detection_node.py"
LETTERBOX = ROOT / "ros2" / "rokey_p2_vision" / "rokey_p2_vision" / "letterbox.py"
GOLDEN_DIR = ROOT / "tests" / "fixtures" / "golden"
COMPOSE = ROOT / "compose.yaml"
TRAIN_DATA = ROOT / "scripts" / "train" / "data_tools_wide.yaml"
CHECKER_PATH = ROOT / "scripts" / "ci" / "check_architecture_invariants.py"


def load_checker():
    """Compose YAML 파서를 빌려 온다 (anchor 와 `<<` 병합까지 처리한다)."""
    spec = importlib.util.spec_from_file_location("check_architecture_invariants", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


checker = load_checker()


def manifest_cell(label: str) -> str:
    """`| 항목 | `값` |` 표에서 한 칸을 꺼낸다."""
    pattern = re.compile(rf"^\|\s*{re.escape(label)}\s*\|\s*`([^`]+)`\s*\|", re.MULTILINE)
    found = pattern.search(MANIFEST.read_text(encoding="utf-8"))
    assert found is not None, f"MANIFEST 에 '{label}' 행이 없습니다"
    return found.group(1)


def manifest_class_order() -> list[str]:
    """```0 hammer``` 형태의 인덱스 블록을 순서대로 읽는다."""
    rows = re.findall(r"^(\d+) ([a-z_]+)$", MANIFEST.read_text(encoding="utf-8"), re.MULTILINE)
    assert rows, "MANIFEST 에 클래스 인덱스 블록이 없습니다"
    indices = [int(index) for index, _ in rows]
    assert indices == list(range(len(rows))), f"클래스 인덱스가 0부터 연속이 아닙니다: {indices}"
    return [name for _, name in rows]


def defaults_scalar(key: str) -> str:
    # 후행 주석을 허용한다 — model_path 줄에 TODO 주석이 붙어 있다.
    pattern = re.compile(rf"^\s*{re.escape(key)}:\s*(\S+)\s*(?:#.*)?$", re.MULTILINE)
    found = pattern.search(DEFAULTS.read_text(encoding="utf-8"))
    assert found is not None, f"default.yaml 에 '{key}' 가 없습니다"
    return found.group(1)


def defaults_class_allowlist() -> list[str]:
    text = DEFAULTS.read_text(encoding="utf-8")
    block = text.split("class_allowlist:", 1)
    assert len(block) == 2, "default.yaml 에 class_allowlist 가 없습니다"
    names: list[str] = []
    for line in block[1].splitlines()[1:]:
        item = re.match(r"^\s*- ([a-z_]+)\s*$", line)
        if item is None:
            break
        names.append(item.group(1))
    return names


def test_model_version_matches_the_manifest() -> None:
    """한쪽만 새 모델로 바꾸면 여기서 걸린다."""
    assert defaults_scalar("model_version") == manifest_cell("`model_version`")
    assert defaults_scalar("source_model") == manifest_cell("`source_model`")


def test_model_version_is_built_from_the_recorded_sha_and_export() -> None:
    """학습 run 이름 같은 걸 model_version 에 넣으면 재학습 시 구분이 사라진다."""
    sha = manifest_cell("가중치 sha256 (앞 12자)")
    export = manifest_cell("export 형식")
    assert re.fullmatch(r"[0-9a-f]{12}", sha), f"sha256 앞 12자 형식이 아닙니다: {sha}"
    assert manifest_cell("`model_version`") == f"{sha}+{export}"


def test_class_allowlist_order_matches_the_manifest() -> None:
    """두 문서가 갈라지는 것을 막는다. 런타임 효과가 아니라 문서 파리티다.

    이 순서는 런타임에 아무것도 바꾸지 않는다. `mapper.py` 가 allowlist 를
    `set()` 으로 만들고, 라벨은 `.pt` 에 구워진 `names[class_id]` 로만 붙는다
    (RFC 0001 §2-1: "학습된 모델의 names 로만 인덱스한다. allowlist 는 그
    문자열을 거르는 두 번째 집합이다"). 그래서 여기 순서가 틀려도 박스가
    다른 물체로 바뀌지는 않는다.

    그래도 순서를 보는 이유는 `models/MANIFEST.md` 와 `default.yaml` 이 같은
    목록을 말하는지가 **사람이** 모델의 클래스 순서를 되짚는 유일한 근거이기
    때문이다. 한쪽만 고치면 어느 쪽이 맞는지 알 수 없어진다. 돌고 있는
    가중치를 MANIFEST 에 묶는 것은 이 검사가 아니라 `model_version` 의
    sha256 이고, 적재 시점에 대조한다.
    """
    assert defaults_class_allowlist() == manifest_class_order()


def test_model_path_stays_empty_while_loading_is_unimplemented() -> None:
    """경로를 먼저 켜면 노드가 기동에서 죽는다.

    `__init__` 은 `model_path` 가 비어 있지 않으면 `_load_model` 을 부른다.
    로딩이 `NotImplementedError` 인 동안만 이 검사가 경로를 막는다. 배선이
    끝나면 이 테스트는 통과하고, 경로는 마스터PC(클로드) 실기 확인 뒤 별도 PR 로 켠다.
    """
    if not _load_model_still_raises():
        return
    assert defaults_scalar("model_path") == '""', (
        "_load_model 이 아직 NotImplementedError 인데 model_path 가 채워졌습니다"
    )


def _load_model_still_raises() -> bool:
    """`_load_model` 본문에 raise NotImplementedError 가 남아 있는지.

    문자열 검색이 아니라 AST 로 본다. 주석에 남은 `raise NotImplementedError`
    가 이 가드를 계속 켜 두면, 배선이 끝난 뒤에도 model_path 를 못 켠다.
    """
    tree = ast.parse(NODE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "_load_model":
            continue
        for statement in ast.walk(node):
            if not isinstance(statement, ast.Raise):
                continue
            error = statement.exc
            name = error.func if isinstance(error, ast.Call) else error
            if isinstance(name, ast.Name) and name.id == "NotImplementedError":
                return True
        return False
    raise AssertionError("detection_node 에 _load_model 이 없습니다")


def compose_vision_mount_targets() -> list[str]:
    """compose.yaml 이 `vision` 컨테이너 안에 만들어 주는 경로들.

    짧은 문법 `SOURCE:TARGET[:opts]` 은 파서가 `{SOURCE: "TARGET[:opts]"}` 로
    준다. 컨테이너 쪽은 값이므로 거기서 옵션만 떼어 낸다.
    """
    document = checker.parse_yaml_document(COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(document, dict), "compose.yaml 최상위가 매핑이 아닙니다"
    vision = document["services"]["vision"]
    targets: list[str] = []
    for entry in vision["volumes"]:
        assert isinstance(entry, dict) and len(entry) == 1, f"낯선 volumes 항목: {entry}"
        ((_, target),) = entry.items()
        targets.append(str(target).split(":", 1)[0])
    assert targets, "vision 서비스에 volumes 가 없습니다"
    return targets


def test_model_path_is_a_path_the_vision_container_actually_has() -> None:
    """호스트 경로를 붙여 넣으면 노드가 조용히 구독을 안 한다.

    `_weights_refusal` 이 `cannot read ...` 를 남기기는 하지만, 토픽만 보면
    "아직 가중치가 없다"와 구별되지 않는다. 컨테이너가 보는 경로는
    `compose.yaml` 의 마운트가 정하므로, 두 파일이 갈라지는 것을 여기서 막는다.
    실제 경로 문자열은 박지 않는다 — 파일명이나 마운트 지점은 바뀔 수 있고,
    계약은 "`model_path` 가 마운트 안에 있다"이다.
    """
    model_path = ast.literal_eval(defaults_scalar("model_path"))
    if not model_path:
        return
    mounts = compose_vision_mount_targets()
    assert any(
        model_path == mount or model_path.startswith(mount.rstrip("/") + "/") for mount in mounts
    ), f"model_path {model_path!r} 가 vision 마운트 {mounts} 밖입니다"


def train_data_names() -> list[str]:
    """`names: ['bolt', ...]` 한 줄을 읽는다.

    `default.yaml` 의 블록 문법과 달리 흐름 문법이라 파서를 나눈다. 인용부호가
    붙은 리스트 리터럴이므로 `ast.literal_eval` 로 읽는다 — PyYAML 을 쓰지 않는
    이유는 이 파일 맨 위와 같다.
    """
    found = re.search(
        r"^names:\s*(\[[^\]]*\])\s*$", TRAIN_DATA.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert found is not None, f"{TRAIN_DATA.name} 에 names 줄이 없습니다"
    names = ast.literal_eval(found.group(1))
    assert isinstance(names, list) and all(isinstance(item, str) for item in names), (
        f"{TRAIN_DATA.name} 의 names 가 문자열 리스트가 아닙니다: {names!r}"
    )
    return names


def train_data_nc() -> int:
    found = re.search(r"^nc:\s*(\d+)\s*$", TRAIN_DATA.read_text(encoding="utf-8"), re.MULTILINE)
    assert found is not None, f"{TRAIN_DATA.name} 에 nc 줄이 없습니다"
    return int(found.group(1))


def test_train_data_class_order_matches_the_manifest() -> None:
    """학습이 MANIFEST 와 다른 순서로 돌면 오류 없이 물체 이름이 바뀐다.

    `default.yaml` 의 allowlist 순서와는 다른 이야기다. 그쪽은 필터라 순서에
    런타임 효과가 없다(RFC 0001 §2-1). 여기 순서는 **학습이 실제로 읽는 것**이라
    인덱스가 그대로 계약이다 — `names[3]` 이 바뀌면 그 가중치가 내는 class_id 3
    의 의미가 바뀌고, 그 모델은 sha256 이 맞아도 다른 주장을 한다.

    파일이 없으면 통과시키지 않는다. 없는 것을 건너뛰면 재학습 구성이
    사라졌을 때 이 검사도 조용히 사라진다.
    """
    assert TRAIN_DATA.is_file(), (
        f"{TRAIN_DATA.relative_to(ROOT)} 가 없습니다. 재학습 데이터 구성은 "
        "MANIFEST 와 같은 클래스 순서를 말해야 합니다"
    )
    assert train_data_names() == manifest_class_order()


def test_train_data_nc_matches_the_class_count() -> None:
    """`nc` 와 `names` 가 어긋나면 ultralytics 가 조용히 다른 헤드를 만든다."""
    assert TRAIN_DATA.is_file(), f"{TRAIN_DATA.relative_to(ROOT)} 가 없습니다"
    assert train_data_nc() == len(train_data_names()) == len(manifest_class_order())


def letterbox_default_imgsz() -> str:
    """`letterbox.py` 의 `DEFAULT_IMGSZ` 를 소스에서 읽는다.

    import 하지 않고 정규식으로 본다. 이 파일은 "문서들이 같은 말을 하는가" 를
    보는 자리라 `default.yaml`·MANIFEST 를 읽는 방식과 같게 둔다.
    """
    found = re.search(
        r"^DEFAULT_IMGSZ = (\d+)\s*$", LETTERBOX.read_text(encoding="utf-8"), re.MULTILINE
    )
    assert found is not None, f"{LETTERBOX.name} 에 DEFAULT_IMGSZ 가 없습니다"
    return found.group(1)


def test_inference_imgsz_matches_the_training_imgsz() -> None:
    """학습 960 / 추론 640 은 오류를 내지 않고 작은 물체만 없앤다.

    `letterbox.py` 가 이 값으로 `gain` 과 `pad` 를 만들고 `_infer` 가 같은 값을
    `predict(imgsz=...)` 에 넘긴다. 1280x720 에서 640 은 `gain=0.5`, 960 은
    `gain=0.75` 다. 학습보다 작게 추론하면 물체가 모델 입장에서 더 작아지는데,
    2026-09-03 재학습이 고치려 한 것이 정확히 "작으면 못 잡는다" 였다.

    그래서 MANIFEST 의 학습 `imgsz` 칸과 이 상수를 여기서 묶는다. 한쪽만
    바꾸면 골든도 함께 무효가 된다 — letterbox 기하가 달라지므로 같은 프레임이
    모델에 다른 크기로 들어간다.
    """
    assert letterbox_default_imgsz() == manifest_cell("`imgsz`")


def test_manifest_prose_does_not_contradict_its_own_imgsz_cell() -> None:
    """같은 파일 안에서 갈라지는 것도 막는다.

    `imgsz` 는 「학습 설정」 표 칸과 「letterbox 규약」 산문 두 곳에 있다.
    표만 고치고 산문을 두면 SSOT 가 자기 자신과 모순된다 — 2026-09-03 에
    `phase2-gate.md`·`master-pc-status.md`·RFC 0001 이 정확히 그렇게 낡았다.
    """
    cell = manifest_cell("`imgsz`")
    prose = re.findall(r"imgsz=(\d+)", MANIFEST.read_text(encoding="utf-8"))
    assert prose, "MANIFEST letterbox 규약에 imgsz=<값> 문장이 없습니다"
    assert set(prose) == {cell}, f"표는 {cell} 인데 산문은 {sorted(set(prose))} 입니다"


def test_manifest_records_the_letterbox_geometry_that_imgsz_actually_produces() -> None:
    """골든이 유효한지를 사람이 판단하는 세 숫자다. 손으로 적혀 있다.

    MANIFEST 「letterbox 규약」이 D435i 1280x720 의 `gain`/`pad_x`/`pad_y` 를
    산문으로 적는다. `imgsz` 가 바뀌면 이 셋도 바뀌는데, 표 칸만 고치고 여기를
    두면 **골든이 무효인지 아닌지를 틀린 숫자로 판단하게 된다.**

    그래서 적어 두지 않고 `letterbox_params` 로 계산해 대조한다.
    """
    spec = importlib.util.spec_from_file_location("rokey_p2_vision.letterbox", LETTERBOX)
    assert spec is not None and spec.loader is not None
    letterbox = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(letterbox)
    fitted = letterbox.letterbox_params(1280, 720, letterbox.DEFAULT_IMGSZ)

    text = MANIFEST.read_text(encoding="utf-8")
    found = re.search(
        r"D435i 1280×720은\s*\n?`gain=([\d.]+)`, `pad_x=(\d+)`, `pad_y=(\d+)`",
        text,
    )
    assert found is not None, "MANIFEST 에 D435i 1280×720 기하 문장이 없습니다"
    assert (float(found.group(1)), int(found.group(2)), int(found.group(3))) == (
        fitted.gain,
        fitted.pad_x,
        fitted.pad_y,
    )


def test_inference_imgsz_is_a_multiple_of_the_yolo_stride() -> None:
    """stride 32 의 배수가 아니면 `auto=True` 경로에서 pad 가 0 이 아니게 된다.

    `letterbox.py` docstring 의 "square input still gets pad 0 either way" 가
    그 배수에 기대고 있다. 깨지면 우리 letterbox 좌표계와 ultralytics 내부
    좌표계가 갈라지고, `map_detections` 의 역변환이 조용히 틀린다.
    """
    assert int(letterbox_default_imgsz()) % 32 == 0


def golden_model_identities(directory: Path) -> set[tuple[str, str]]:
    """커밋된 골든 프레임이 주장하는 (source_model, model_version) 집합.

    디렉터리를 인자로 받는다. 골든이 아직 없어서 합성 데이터로 검사 로직을
    시험해야 하기 때문이다 — 실제 디렉터리에 물려 두면 없는 동안 이 함수가
    한 번도 실행되지 않는다.
    """
    identities: set[tuple[str, str]] = set()
    for path in sorted(directory.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        identities.add((payload["source_model"], payload["model_version"]))
    return identities


def golden_identity_problems(directory: Path, expected: tuple[str, str]) -> list[str]:
    """골든 신원 대조. 문제가 없으면 빈 목록.

    디렉터리와 기대값을 **둘 다** 인자로 받는다. 대조 자체를 `tmp_path` 로
    시험하기 위해서다 — 실제 경로와 MANIFEST 에 물려 두면 채집 전까지 이
    분기들이 한 줄도 실행되지 않고, 정작 골든이 들어온 날 처음 돌면서 처음
    깨진다.
    """
    if not directory.is_dir():
        return []  # 아직 채집 전이다. 들어오면 아래 대조가 자동으로 걸린다.
    identities = golden_model_identities(directory)
    if not identities:
        return [
            f"{directory.name} 디렉터리가 있는데 골든 JSON 이 없습니다. "
            "빈 골든 디렉터리는 회귀 검사를 영구히 무력화합니다"
        ]
    if identities != {expected}:
        return [
            f"골든이 주장하는 모델 {sorted(identities)} 가 MANIFEST 의 "
            f"{expected} 와 다릅니다. 모델을 바꿨다면 골든을 다시 뽑아야 "
            "합니다 — 옛 골든과 새 모델의 비교는 회귀가 아니라 무의미한 "
            "비교입니다"
        ]
    return []


def test_committed_golden_was_made_by_the_model_the_manifest_declares() -> None:
    """골든은 그것을 만든 가중치하고만 비교할 수 있다 (MANIFEST 「어디에 있나」).

    런타임은 이 규칙을 지킨다 — `publish_gate.weights_block_reason` 이 `.pt` 의
    sha256 과 `model_version` 을 대조한다. 그러나 **커밋된 골든에는 그 잠금이
    없다.** 모델을 바꾸고 MANIFEST 를 갱신하면 옛 골든이 조용히 무효가 되고,
    회귀는 그것을 "모델이 다르다" 가 아니라 IoU·confidence 회귀로 보고한다.
    원인이 박스 기하인 줄 알고 엉뚱한 데를 파게 된다.

    2026-09-04 현재 볼륨은 `427567a671c3+pt`, 저장소는 `5a99f93d4e9a+pt` 다.
    어느 쪽으로 정해지든 골든은 그 뒤에 뽑히므로 이 검사가 그때 살아난다.
    """
    expected = (manifest_cell("`source_model`"), manifest_cell("`model_version`"))
    assert golden_identity_problems(GOLDEN_DIR, expected) == []


def _write_golden(directory: Path, name: str, source_model: str, version: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(
        json.dumps({"source_model": source_model, "model_version": version}),
        encoding="utf-8",
    )


def test_the_golden_identity_check_actually_catches_a_mismatch(tmp_path: Path) -> None:
    """골든이 아직 없으므로 대조 로직 전체를 합성 데이터로 시험한다.

    `golden_model_identities` 만이 아니라 **`golden_identity_problems` 의 네
    분기를 전부** 돌린다. 집합을 읽는 부분만 시험하면 정작 단언은 골든이 들어온
    날 처음 돌면서 처음 깨진다.
    """
    expected = ("yolo26n", "5a99f93d4e9a+pt")
    golden = tmp_path / "golden"

    # 1. 디렉터리 없음 — 지금 main 의 상태다. 통과해야 한다.
    assert golden_identity_problems(golden, expected) == []

    # 2. 디렉터리는 있는데 비어 있음 — 빈 골든은 회귀를 영구히 무력화한다.
    golden.mkdir()
    problems = golden_identity_problems(golden, expected)
    assert len(problems) == 1
    assert "골든 JSON 이 없습니다" in problems[0]

    # 3. MANIFEST 와 같은 모델 두 개 — 통과.
    _write_golden(golden, "a.json", *expected)
    _write_golden(golden, "b.json", *expected)
    assert golden_model_identities(golden) == {expected}
    assert golden_identity_problems(golden, expected) == []

    # 4. 한 프레임만 다른 모델이어도 잡는다 — 섞인 골든.
    _write_golden(golden, "c.json", "yolo26n", "427567a671c3+pt")
    problems = golden_identity_problems(golden, expected)
    assert len(problems) == 1
    assert "427567a671c3+pt" in problems[0]
    assert "5a99f93d4e9a+pt" in problems[0]
