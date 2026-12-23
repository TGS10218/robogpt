"""Camera-frame pose to robot base — the lookup and what it refuses.

The arm carries the camera. That one fact produces every rule here:

- **the instant matters.** `base_link -> camera_color_optical_frame` is a
  different transform at every moment, so a pose without its stamp cannot be
  transformed correctly, only plausibly. Asking tf2 with a zero stamp gets the
  *latest* transform, which resolves a pose measured at T against wherever the
  arm is now.
- **a missing transform is a refusal.** Substituting the newest one produces a
  coordinate that looks exactly like a correct one and sends the arm elsewhere.
- **the frame check reads names, not meanings.** Recorded here as a known
  limitation with a test that demonstrates it, because on 09-08 a 3.2x
  discrepancy had every frame name right and the reference frame wrong.

`tf2_ros` is not a project dependency — it ships with ROS and is absent from
the virtualenv. Everything below either is pure or drives a fake runtime.
"""

from __future__ import annotations

import ast
import asyncio
import functools
import math
from pathlib import Path

import pytest

from rokey_p2.adapters.ros import transform as tf
from rokey_p2.domain.errors import PipelineError, PipelineErrorCode
from rokey_p2.ports.transform import PoseInFrame, Transform

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "src" / "rokey_p2" / "adapters" / "ros" / "transform.py"
HALF = math.sqrt(0.5)
IDENTITY = (0.0, 0.0, 0.0, 1.0)


def asyncio_test(func):
    """The repository's async runner (`test_main_ros.py:54`), not a plugin mode."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        return asyncio.run(func(*args, **kwargs))

    return wrapper


def pose(**overrides) -> PoseInFrame:
    fields = {
        "frame_id": tf.CAMERA_FRAME,
        "stamp_sec": 1788,
        "stamp_nanosec": 500,
        "position_m": (0.10, -0.02, 0.40),
        "orientation_xyzw": IDENTITY,
    }
    return PoseInFrame(**{**fields, **overrides})


def transform(**overrides) -> Transform:
    fields = {
        "frame_id": tf.BASE_FRAME,
        "child_frame_id": tf.CAMERA_FRAME,
        "translation_m": (0.30, 0.00, 0.50),
        "rotation_xyzw": IDENTITY,
    }
    return Transform(**{**fields, **overrides})


class TestRotation:
    @pytest.mark.parametrize("seed", range(20))
    def test_rotating_back_returns_the_point(self, seed):
        import random

        rng = random.Random(seed)
        raw = [rng.gauss(0.0, 1.0) for _ in range(4)]
        norm = math.sqrt(sum(v * v for v in raw))
        quat = tuple(v / norm for v in raw)
        inverse = (-quat[0], -quat[1], -quat[2], quat[3])
        point = (rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0))
        assert tf.rotate(inverse, tf.rotate(quat, point)) == pytest.approx(point, abs=1e-12)

    def test_a_quarter_turn_about_z_sends_x_to_y(self):
        assert tf.rotate((0.0, 0.0, HALF, HALF), (1.0, 0.0, 0.0)) == pytest.approx(
            (0.0, 1.0, 0.0), abs=1e-12
        )

    def test_the_quaternion_order_is_xyzw_not_wxyz(self):
        """The same four numbers, read in the two orders, rotate differently.

        `(0, 0, .7071, .7071)` is a quarter turn about Z as ROS writes it. Read
        as `(w, x, y, z)` the same tuple is a quarter turn about Y. Both are
        unit quaternions and both rotate something; only one is what arrived on
        the wire, and no downstream assertion can tell them apart.
        """

        numbers = (0.0, 0.0, HALF, HALF)
        as_xyzw = tf.rotate(numbers, (1.0, 0.0, 0.0))
        as_wxyz = tf.rotate((numbers[1], numbers[2], numbers[3], numbers[0]), (1.0, 0.0, 0.0))
        assert as_xyzw == pytest.approx((0.0, 1.0, 0.0), abs=1e-12)
        assert as_wxyz != pytest.approx(as_xyzw, abs=1e-9)

    def test_composing_equals_applying_in_turn(self):
        first = (HALF, 0.0, 0.0, HALF)
        second = (0.0, 0.0, HALF, HALF)
        point = (1.0, 2.0, 3.0)
        assert tf.rotate(tf.multiply(second, first), point) == pytest.approx(
            tf.rotate(second, tf.rotate(first, point)), abs=1e-12
        )


class TestApply:
    def test_a_pure_translation_moves_the_point(self):
        result = tf.apply(transform(), pose())
        assert result.position_m == pytest.approx((0.40, -0.02, 0.90))
        assert result.frame_id == tf.BASE_FRAME

    def test_the_stamp_survives_the_transform(self):
        # It is the instant the pose was *measured*; transforming it does not
        # make it newer, and `MoveLine.srv` carries it on as provenance.
        result = tf.apply(transform(), pose(stamp_sec=17, stamp_nanosec=42))
        assert (result.stamp_sec, result.stamp_nanosec) == (17, 42)

    def test_rotation_is_applied_to_the_position_not_only_the_orientation(self):
        turned = transform(rotation_xyzw=(0.0, 0.0, HALF, HALF), translation_m=(0.0, 0.0, 0.0))
        result = tf.apply(turned, pose(position_m=(1.0, 0.0, 0.0)))
        assert result.position_m == pytest.approx((0.0, 1.0, 0.0), abs=1e-12)

    def test_the_orientation_is_composed_not_replaced(self):
        turned = transform(rotation_xyzw=(0.0, 0.0, HALF, HALF))
        result = tf.apply(turned, pose(orientation_xyzw=(HALF, 0.0, 0.0, HALF)))
        assert result.orientation_xyzw != (HALF, 0.0, 0.0, HALF)
        assert result.orientation_xyzw == pytest.approx(
            tf.multiply((0.0, 0.0, HALF, HALF), (HALF, 0.0, 0.0, HALF))
        )

    def test_a_transform_for_another_frame_is_refused(self):
        with pytest.raises(PipelineError) as raised:
            tf.apply(transform(child_frame_id="tool0"), pose())
        assert raised.value.code is PipelineErrorCode.INVALID_OUTPUT

    def test_an_unstamped_pose_is_refused(self):
        with pytest.raises(PipelineError):
            tf.apply(transform(), pose(stamp_sec=0, stamp_nanosec=0))

    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf")])
    def test_a_non_finite_value_is_refused(self, bad):
        with pytest.raises(PipelineError):
            tf.apply(transform(), pose(position_m=(0.1, bad, 0.4)))
        with pytest.raises(PipelineError):
            tf.apply(transform(translation_m=(bad, 0.0, 0.0)), pose())

    def test_a_quaternion_that_is_not_a_rotation_is_refused_not_scaled(self):
        with pytest.raises(PipelineError) as raised:
            tf.apply(transform(), pose(orientation_xyzw=(0.0, 0.0, 0.0, 4.0)))
        assert "unit quaternion" in raised.value.detail

    def test_a_slightly_off_quaternion_still_passes(self):
        assert tf.apply(transform(), pose(orientation_xyzw=(0.0, 0.0, 0.02, 0.9998))) is not None


class TestTheArmMovesTheCamera:
    """Why the stamp is not decoration."""

    def test_the_same_camera_pose_lands_elsewhere_when_the_arm_has_moved(self):
        # One observation, two instants of the arm. If the lookup used "the
        # latest" transform, this is the error it would introduce — and the
        # result would be an ordinary-looking coordinate.
        seen = pose()
        at_measurement = tf.apply(transform(translation_m=(0.30, 0.0, 0.50)), seen)
        a_moment_later = tf.apply(transform(translation_m=(0.30, 0.12, 0.50)), seen)
        assert at_measurement.position_m != a_moment_later.position_m
        drift = a_moment_later.position_m[1] - at_measurement.position_m[1]
        assert drift == pytest.approx(0.12)


class TestTheFrameCheckHasALimit:
    def test_a_correctly_named_frame_with_a_different_reference_passes(self):
        """Recorded, not fixed — the check reads names.

        On 09-08 a 3.2x discrepancy had every frame name right and the
        reference wrong (Doosan TCP against the URDF flange, 240 mm apart).
        Nothing here can tell that a frame means what it is called, and a test
        that pretended otherwise would be the more dangerous artifact.
        """

        honest = tf.apply(transform(translation_m=(0.30, 0.0, 0.50)), pose())
        off_by_the_tcp = tf.apply(transform(translation_m=(0.30, 0.0, 0.74)), pose())
        assert honest.position_m != off_by_the_tcp.position_m
        assert off_by_the_tcp.position_m[2] - honest.position_m[2] == pytest.approx(0.24)


class FakeBuffer:
    def __init__(self, message=None, error=None):
        self.message, self.error = message, error
        self.calls: list[tuple] = []

    def lookup_transform(self, target, source, stamp, timeout=None):
        self.calls.append((target, source, stamp, timeout))
        if self.error is not None:
            raise self.error
        return self.message


class FakeStamp:
    def __init__(self, seconds=0, nanoseconds=0):
        self.seconds, self.nanoseconds = seconds, nanoseconds


class FakeDuration:
    def __init__(self, seconds=0.0):
        self.seconds = seconds


class LookupFailed(Exception):
    pass


def message(frame=tf.BASE_FRAME, child=tf.CAMERA_FRAME):
    class Vec:
        x, y, z = 0.30, 0.00, 0.50

    class Quat:
        x, y, z, w = 0.0, 0.0, 0.0, 1.0

    class Inner:
        translation, rotation = Vec(), Quat()

    class Header:
        frame_id = frame

    class Msg:
        header, child_frame_id, transform = Header(), child, Inner()

    return Msg()


def transformer(buffer) -> tf.RosPoseTransformer:
    runtime = tf.TransformRuntime(
        buffer=buffer,
        listener=object(),
        time_type=FakeStamp,
        duration_type=FakeDuration,
        exceptions=(LookupFailed,),
    )
    return tf.RosPoseTransformer(runtime=runtime)


class TestTheLookup:
    @asyncio_test
    async def test_it_asks_for_the_observation_instant(self):
        buffer = FakeBuffer(message=message())
        await transformer(buffer).to_base_frame(pose(stamp_sec=17, stamp_nanosec=42))
        target, source, stamp, _timeout = buffer.calls[0]
        assert (target, source) == (tf.BASE_FRAME, tf.CAMERA_FRAME)
        assert (stamp.seconds, stamp.nanoseconds) == (17, 42)

    @asyncio_test
    async def test_a_zero_stamp_never_reaches_tf2(self):
        # tf2 reads a zero stamp as "give me the latest", which is the one
        # answer that must not come back for an arm-mounted camera.
        buffer = FakeBuffer(message=message())
        with pytest.raises(PipelineError):
            await transformer(buffer).to_base_frame(pose(stamp_sec=0, stamp_nanosec=0))
        assert buffer.calls == []

    @asyncio_test
    async def test_a_missing_transform_is_a_refusal_not_a_substitution(self):
        buffer = FakeBuffer(error=LookupFailed("no such transform"))
        with pytest.raises(PipelineError) as raised:
            await transformer(buffer).to_base_frame(pose())
        assert raised.value.code is PipelineErrorCode.INPUT_UNAVAILABLE
        assert "no transform" in raised.value.detail

    @asyncio_test
    async def test_the_answer_is_in_the_base_frame(self):
        result = await transformer(FakeBuffer(message=message())).to_base_frame(pose())
        assert result.frame_id == tf.BASE_FRAME
        assert result.position_m == pytest.approx((0.40, -0.02, 0.90))

    def test_the_message_is_read_flat(self):
        built = tf.transform_from_message(message())
        assert built.frame_id == tf.BASE_FRAME
        assert built.child_frame_id == tf.CAMERA_FRAME
        assert built.translation_m == pytest.approx((0.30, 0.0, 0.50))


class TestTheModuleBoundary:
    def test_tf2_is_imported_lazily_not_at_module_scope(self):
        # `tf2_ros` ships with ROS and is not in the virtualenv; a module-level
        # import would make this file unimportable in CI.
        tree = ast.parse(ADAPTER.read_text(encoding="utf-8"))
        top_level = {
            alias.name.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.Import)
            for alias in node.names
        } | {
            node.module.split(".")[0]
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and node.module
        }
        assert not top_level & {"tf2_ros", "rclpy", "geometry_msgs"}

    def test_the_hand_eye_yaml_is_not_read_on_this_path(self):
        """The YAML describes gripper(TCP)->camera; `/tf` answers base->camera.

        Composing both would apply the 240 mm TCP offset twice. Read from the
        AST, not the text: the module docstring *names* that file to explain
        why it is not used, and a text search finds the explanation and calls
        it the violation — the third time today that a rule's own statement
        matched a search for breaking it.
        """

        tree = ast.parse(ADAPTER.read_text(encoding="utf-8"))
        prose = set()
        for node in ast.walk(tree):
            body = getattr(node, "body", None)
            if isinstance(body, list) and body:
                first = body[0]
                if (
                    isinstance(first, ast.Expr)
                    and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)
                ):
                    prose.add(id(first.value))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                if id(node) not in prose:
                    assert "handeye" not in node.value
                    assert not node.value.endswith((".yaml", ".yml"))
            if isinstance(node, ast.Name | ast.Attribute):
                assert "handeye" not in getattr(node, "id", getattr(node, "attr", ""))

    def test_the_frame_names_are_the_measured_ones(self):
        assert (tf.BASE_FRAME, tf.CAMERA_FRAME) == ("base_link", "camera_color_optical_frame")
