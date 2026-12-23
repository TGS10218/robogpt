"""Topic allowlist for the observation plane — one file, no runtime mutation.

`config/stream_topics.yaml` is the single source (docs/architecture/web-ros.md
§2-1). Both the relay and the gateway read it, so validation lives here and is
held to the gateway's stricter AST rules.

Parsing is PyYAML's job and happens in `load_topics`; everything below takes an
already-parsed mapping so the checks are testable without a YAML dependency.
"""

from dataclasses import dataclass

# Image types only. A service, command or state topic must never reach the
# observation domain — the relay is the single link between the two planes and
# widening it is how the write path gets duplicated (§1-4).
ALLOWED_TYPES = frozenset(
    {
        "sensor_msgs/msg/CompressedImage",
    }
)


class TopicAllowlistError(ValueError):
    """The allowlist file is unusable. Callers must refuse to start, not guess."""


@dataclass(frozen=True, slots=True)
class StreamTopic:
    name: str
    type: str

    @property
    def slug(self) -> str:
        """URL path segment for this topic: `/a/b/c` -> `a.b.c`.

        A slug never contains `/`, so a request path cannot address anything the
        allowlist does not name.
        """
        return self.name.strip("/").replace("/", ".")


def parse_topics(document: object) -> tuple[StreamTopic, ...]:
    """Validate a parsed allowlist document. Fail closed on anything unexpected."""

    if not isinstance(document, dict):
        raise TopicAllowlistError("allowlist root must be a mapping")
    entries = document.get("topics")
    if not isinstance(entries, list) or not entries:
        raise TopicAllowlistError("allowlist needs a non-empty 'topics' list")

    topics: list[StreamTopic] = []
    seen: set[str] = set()
    slugs: dict[str, str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise TopicAllowlistError(f"topics[{index}] must be a mapping")
        name = entry.get("name")
        type_name = entry.get("type")
        if not isinstance(name, str) or not name.startswith("/"):
            raise TopicAllowlistError(f"topics[{index}].name must be an absolute topic path")
        # A trailing slash is not a legal ROS topic name, and it makes the slug
        # ambiguous: `strip("/")` drops it, a leading-only strip keeps it as a
        # trailing dot. Reject it here so both ends derive the same slug from the
        # same file instead of agreeing by accident (#56).
        if name.endswith("/") or "//" in name:
            raise TopicAllowlistError(
                f"topics[{index}].name {name!r} must not end with '/' or contain '//'"
            )
        if not isinstance(type_name, str) or type_name not in ALLOWED_TYPES:
            raise TopicAllowlistError(
                f"topics[{index}].type {type_name!r} is not an allowed image type; "
                f"allowed: {sorted(ALLOWED_TYPES)}"
            )
        topic = StreamTopic(name=name, type=type_name)
        if name in seen:
            raise TopicAllowlistError(f"topics[{index}].name {name!r} is listed twice")
        # `/a/b` and `/a.b` are different topics with the same slug, so one would
        # shadow the other in the URL space. Refuse instead of serving whichever
        # came last.
        if topic.slug in slugs:
            raise TopicAllowlistError(
                f"topics[{index}].name {name!r} collides with {slugs[topic.slug]!r} "
                f"on slug {topic.slug!r}"
            )
        seen.add(name)
        slugs[topic.slug] = name
        topics.append(topic)
    return tuple(topics)


def load_topics(path: str) -> tuple[StreamTopic, ...]:
    """Read and validate the allowlist file. Only called from a real container."""

    import yaml  # ros:jazzy ships PyYAML; CI never reaches this line.

    with open(path, encoding="utf-8") as handle:
        return parse_topics(yaml.safe_load(handle))
