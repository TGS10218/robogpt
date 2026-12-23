"""`detection_id` stays resolvable for one click's worth of time — and no longer.

The case this exists for: an id is a stamp plus a row number, it is replaced
about every 34 ms, and a click reaching `POST` takes hundreds. Without the
window a request naming an id fails for **every** object, every time.

The case it must not answer: an id that has expired, or one nobody published.
Handing back the nearest detection would make "the operator picked this" false,
and that claim is what skips the approval queue.
"""

from __future__ import annotations

import contextlib
import threading

import pytest

from rokey_p2.application.detection_registry import (
    CODE_EXPIRED,
    CODE_UNKNOWN,
    DetectionLookupError,
    DetectionRegistry,
    frames_to_cover_ttl,
)
from rokey_p2.schemas.robot import DetectionArrayResponse


class FakeClock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def array(*ids: str, label: str = "hammer", stamp: tuple[int, int] = (1_788_344_170, 0)):
    sec, nanosec = stamp
    return DetectionArrayResponse.model_validate(
        {
            "header": {
                "frame_id": "camera_color_optical_frame",
                "stamp": {"sec": sec, "nanosec": nanosec},
            },
            "source_model": "yolo11n",
            "model_version": "v0.4.0",
            "detections": [
                {
                    "detection_id": detection_id,
                    "label": label,
                    "confidence": 0.9,
                    "x": 0.1,
                    "y": 0.2,
                    "width": 0.3,
                    "height": 0.4,
                    "has_position": False,
                    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
                }
                for detection_id in ids
            ],
        }
    )


def registry(clock: FakeClock, *, ttl_s: float = 1.5, capacity: int = 90) -> DetectionRegistry:
    return DetectionRegistry(ttl_s=ttl_s, capacity=capacity, clock=clock)


class TestAClickArrivesLater:
    def test_an_id_survives_the_frames_that_follow_it(self) -> None:
        """The frame is replaced ~34 ms later; the click has not arrived yet."""

        clock = FakeClock()
        store = registry(clock)
        store.remember(array("1788344170.000000000:0"))
        for step in range(1, 10):
            clock.advance(0.034)
            store.remember(array(f"1788344170.{step:09d}:0"))

        resolved = store.resolve("1788344170.000000000:0")

        assert resolved.detection.label == "hammer"
        assert resolved.age_s == pytest.approx(0.306)

    def test_two_detections_in_one_frame_stay_apart(self) -> None:
        """`hammer` comes in at 1.70 boxes per frame — the id is what tells them apart."""

        clock = FakeClock()
        store = registry(clock)
        store.remember(array("f:0", "f:1"))

        assert store.resolve("f:0").detection.detection_id == "f:0"
        assert store.resolve("f:1").detection.detection_id == "f:1"


class TestExpiryIsRefusal:
    def test_past_the_window_is_refused_not_replaced(self) -> None:
        clock = FakeClock()
        store = registry(clock, ttl_s=1.5)
        store.remember(array("old:0"))
        clock.advance(1.6)
        store.remember(array("new:0"))

        with pytest.raises(DetectionLookupError) as caught:
            store.resolve("old:0")

        assert caught.value.code == CODE_EXPIRED
        assert "1.600s" in caught.value.detail

    def test_an_id_nobody_published_is_refused(self) -> None:
        store = registry(FakeClock())
        store.remember(array("f:0"))

        with pytest.raises(DetectionLookupError) as caught:
            store.resolve("f:9")

        assert caught.value.code == CODE_UNKNOWN

    def test_the_two_refusals_are_told_apart(self) -> None:
        """Expired is worth clicking again; unknown is not. The caller decides."""

        assert CODE_EXPIRED != CODE_UNKNOWN

    def test_nothing_is_substituted_when_the_pick_expires(self) -> None:
        """The newest detection is right there. It must not be handed over."""

        clock = FakeClock()
        store = registry(clock, ttl_s=0.5)
        store.remember(array("old:0", label="hammer"))
        clock.advance(0.6)
        store.remember(array("new:0", label="hammer"))

        with pytest.raises(DetectionLookupError):
            store.resolve("old:0")
        assert store.resolve("new:0").detection.detection_id == "new:0"


class TestTheWindowIsStated:
    def test_ttl_has_no_default(self) -> None:
        """How long a click takes is measured, not chosen here."""

        with pytest.raises(TypeError):
            DetectionRegistry()  # type: ignore[call-arg]

    def test_the_clock_is_ours_end_to_end(self) -> None:
        """Age never mixes the camera's stamp with our clock.

        Two frames with the same header stamp but different arrival times age
        differently — which is the question being asked ("did the click come
        soon after the frame arrived"), and both ends of it are ours.
        """

        clock = FakeClock()
        store = registry(clock, ttl_s=1.0)
        same_stamp = (1_788_344_170, 0)
        store.remember(array("first:0", stamp=same_stamp))
        clock.advance(1.5)
        store.remember(array("second:0", stamp=same_stamp))

        with pytest.raises(DetectionLookupError):
            store.resolve("first:0")
        assert store.resolve("second:0").age_s == pytest.approx(0.0)


class TestItDoesNotGrowForever:
    def test_capacity_evicts_the_oldest_frame(self) -> None:
        clock = FakeClock()
        store = registry(clock, ttl_s=1000.0, capacity=3)
        for index in range(5):
            store.remember(array(f"f:{index}"))

        with pytest.raises(DetectionLookupError):
            store.resolve("f:0")
        assert store.resolve("f:4").detection.detection_id == "f:4"

    def test_forget_expired_counts_frames(self) -> None:
        clock = FakeClock()
        store = registry(clock, ttl_s=0.5)
        store.remember(array("a:0", "a:1"))
        clock.advance(0.6)
        store.remember(array("b:0"))

        assert store.forget_expired() == 1, "one frame went, carrying two ids"
        assert store.resolve("b:0").detection.detection_id == "b:0"

    @pytest.mark.parametrize("per_frame", [1, 2, 4, 8])
    def test_the_window_does_not_shrink_with_the_number_of_objects(self, per_frame: int) -> None:
        """`capacity` counts frames. Counting ids would make it `capacity / k`.

        Measured on 09-08: `hammer` alone arrives at 1.70 boxes per frame, and
        three objects on the desk put k near 3.7. With an id-counted capacity a
        three-second window became under one, and the click that a person had
        just made came back `detection_unknown` — the code that means "nobody
        published that", not "you were a moment late".
        """

        clock = FakeClock()
        store = registry(clock, ttl_s=2.0)
        first = [f"frame0:{n}" for n in range(per_frame)]
        store.remember(array(*first))
        for step in range(1, 50):  # ~1.7 s at 29 Hz
            clock.advance(1 / 29)
            store.remember(array(*[f"frame{step}:{n}" for n in range(per_frame)]))

        resolved = store.resolve(first[0])

        assert resolved.age_s < 2.0
        assert resolved.detection.detection_id == first[0]

    @pytest.mark.parametrize("per_frame", [1, 4])
    def test_inside_the_window_the_only_refusal_is_expiry(self, per_frame: int) -> None:
        """Whatever else changes, a live id never comes back as `unknown`."""

        clock = FakeClock()
        store = registry(clock, ttl_s=2.0)
        watched = "frame0:0"
        store.remember(array(*[f"frame0:{n}" for n in range(per_frame)]))
        for step in range(1, 90):
            clock.advance(1 / 29)
            store.remember(array(*[f"frame{step}:{n}" for n in range(per_frame)]))
            try:
                store.resolve(watched)
            except DetectionLookupError as error:
                assert error.code == CODE_EXPIRED, (
                    f"a {clock.now - 100.0:.3f}s-old id was refused as {error.code}"
                )
                assert clock.now - 100.0 > 2.0
                return
        raise AssertionError("the id never expired; the window is longer than the run")


class TestCapacityFollowsTtl:
    def test_default_capacity_covers_a_sixty_second_ttl(self) -> None:
        """09-09: env TTL 60 s, default 90 frames ≈ 3 s, click → detection_unknown."""

        assert frames_to_cover_ttl(60.0) >= 1800
        clock = FakeClock()
        store = DetectionRegistry(ttl_s=60.0, clock=clock)
        store.remember(array("keep:0"))
        for step in range(1, 200):
            clock.advance(1 / 30)
            store.remember(array(f"n{step}:0"))
        got = store.resolve("keep:0")
        assert got.detection.detection_id == "keep:0"
        assert got.age_s < 60.0

    def test_an_explicit_capacity_still_evicts(self) -> None:
        clock = FakeClock()
        store = DetectionRegistry(ttl_s=60.0, capacity=3, clock=clock)
        for index in range(5):
            store.remember(array(f"f:{index}"))
        with pytest.raises(DetectionLookupError) as raised:
            store.resolve("f:0")
        assert raised.value.code == CODE_UNKNOWN


class TestTwoThreads:
    def test_remembering_while_sweeping_does_not_blow_up(self) -> None:
        """`remember` is on the ROS executor thread, the rest on an API thread.

        `forget_expired` walks the frames; a frame arriving mid-walk used to be
        `RuntimeError: dictionary changed size during iteration`. Nothing calls
        both today — the route that will is what makes this reachable.
        """

        store = DetectionRegistry(ttl_s=0.05)
        stop = threading.Event()
        failures: list[BaseException] = []

        def publish() -> None:
            try:
                for step in range(2_000):
                    store.remember(array(f"t{step}:0", f"t{step}:1"))
                    if stop.is_set():
                        return
            except BaseException as error:  # noqa: BLE001 - reported to the test
                failures.append(error)

        writer = threading.Thread(target=publish)
        writer.start()
        try:
            for _ in range(2_000):
                store.forget_expired()
                with contextlib.suppress(DetectionLookupError):
                    store.resolve("t0:0")
        except BaseException as error:  # noqa: BLE001 - reported below
            failures.append(error)
        finally:
            stop.set()
            writer.join(timeout=5.0)

        assert failures == []
