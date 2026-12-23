import importlib.util
from pathlib import Path

import pytest
from rokey_p2_stream.topics import ALLOWED_TYPES, StreamTopic, TopicAllowlistError, parse_topics

ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = ROOT / "scripts" / "ci" / "check_architecture_invariants.py"


def load_checker():
    spec = importlib.util.spec_from_file_location("check_architecture_invariants", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repo_allowlist_file_is_valid() -> None:
    # Parsed with the CI checker's stdlib YAML subset parser so this test needs
    # no PyYAML; the container uses PyYAML through topics.load_topics.
    checker = load_checker()
    document = checker.parse_yaml_document(
        (ROOT / "config" / "stream_topics.yaml").read_text(encoding="utf-8")
    )
    topics = parse_topics(document)

    assert topics == (
        StreamTopic(
            name="/camera/camera/color/image_raw/compressed",
            type="sensor_msgs/msg/CompressedImage",
        ),
    )


def test_slug_never_contains_a_path_separator() -> None:
    topic = StreamTopic(name="/camera/camera/color/image_raw/compressed", type="x")

    assert topic.slug == "camera.camera.color.image_raw.compressed"
    assert "/" not in topic.slug


def test_non_image_types_are_refused() -> None:
    # The relay is the only link between the planes; a service or command topic
    # listed here would widen it into a second write path.
    document = {
        "topics": [{"name": "/rokey/detections", "type": "rokey_p2_interfaces/msg/DetectionArray"}]
    }

    with pytest.raises(TopicAllowlistError, match="not an allowed image type"):
        parse_topics(document)

    assert "rokey_p2_interfaces/msg/DetectionArray" not in ALLOWED_TYPES


@pytest.mark.parametrize(
    ("document", "message"),
    [
        ([], "must be a mapping"),
        ({}, "non-empty 'topics' list"),
        ({"topics": []}, "non-empty 'topics' list"),
        ({"topics": ["/camera"]}, "must be a mapping"),
        ({"topics": [{"type": "sensor_msgs/msg/CompressedImage"}]}, "absolute topic path"),
        (
            {"topics": [{"name": "camera/relative", "type": "sensor_msgs/msg/CompressedImage"}]},
            "absolute topic path",
        ),
    ],
)
def test_malformed_allowlists_fail_closed(document: object, message: str) -> None:
    with pytest.raises(TopicAllowlistError, match=message):
        parse_topics(document)


@pytest.mark.parametrize("name", ["/camera/x/", "/camera//x", "/"])
def test_names_that_make_the_slug_ambiguous_are_refused(name: str) -> None:
    # The frontend derives the same slug from this file (#56). Python's
    # strip("/") and a leading-only strip disagree on a trailing slash, so the
    # allowlist refuses the shapes that would let them drift apart.
    document = {"topics": [{"name": name, "type": "sensor_msgs/msg/CompressedImage"}]}

    with pytest.raises(TopicAllowlistError, match="must not end with|absolute topic path"):
        parse_topics(document)


def test_duplicate_topic_names_are_refused() -> None:
    entry = {"name": "/camera/x/compressed", "type": "sensor_msgs/msg/CompressedImage"}

    with pytest.raises(TopicAllowlistError, match="listed twice"):
        parse_topics({"topics": [entry, dict(entry)]})


def test_two_topics_with_the_same_slug_are_refused() -> None:
    # `/a/b` and `/a.b` are different topics that would share one URL segment.
    document = {
        "topics": [
            {"name": "/a/b", "type": "sensor_msgs/msg/CompressedImage"},
            {"name": "/a.b", "type": "sensor_msgs/msg/CompressedImage"},
        ]
    }

    with pytest.raises(TopicAllowlistError, match="collides with"):
        parse_topics(document)
