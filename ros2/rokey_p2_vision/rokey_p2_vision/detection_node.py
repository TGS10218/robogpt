"""YOLO detection node: color frames in, DetectionArray out.

QoS (RFC 0001 §2-3). Subscription and publication both use
BEST_EFFORT + KeepLast(1) + VOLATILE, matching the camera. This is coupled to
`src/rokey_p2/adapters/ros/gateway.py`, which subscribes to the same topic: a
RELIABLE subscriber never matches a BEST_EFFORT publisher, and the mismatch is
silent — the gateway's cache would simply stay empty forever. The two files are
changed together, and `tests/test_vision_qos.py` fails if either goes back to a
bare integer depth.

Silence over invention. With no `model_path`, or with empty `source_model` /
`model_version`, the node subscribes to nothing and publishes nothing rather
than emitting fabricated detections. Those fields are launch parameters, not
per-frame values: the check runs once at init. A frame whose inference fails
is dropped rather than published empty — an empty DetectionArray means "the
model saw nothing", which is a claim.
"""

import os

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSDurabilityPolicy, QoSHistoryPolicy, QoSProfile, QoSReliabilityPolicy
from rokey_p2_interfaces.msg import Detection, DetectionArray, GraspCandidate
from rokey_p2_interfaces.srv import GetDetectionPose, GetGraspCandidates
from sensor_msgs.msg import CameraInfo, Image

from rokey_p2_vision.detection_pose import (
    CLICK_LOOKBACK_FRAMES,
    DetectionHistory,
    FrameCache,
    Stamp,
    array_for_grasp_request,
    array_for_snap_grasp,
    bbox_of,
    freshness_problem,
    intrinsics_from_camera_info,
    positioned_copy,
    select_detection,
    snap_select_id,
)
from rokey_p2_vision.grasp.table_remove import (
    apply_table_removal,
    project_point_onto_support,
    punches_through_support,
    sequential_support_planes,
)
from rokey_p2_vision.grasp_service import (
    fill_candidate,
    no_candidate_message,
    plan,
    region_for,
    truncation_trace,
)
from rokey_p2_vision.latency import latency_log_line, processing_ms
from rokey_p2_vision.letterbox import DEFAULT_IMGSZ, LETTERBOX_PAD_VALUE, letterbox_params
from rokey_p2_vision.mapper import map_detections
from rokey_p2_vision.mapping.workcell_mapper import geometry_detection_fields
from rokey_p2_vision.pose import deproject_detection_pose
from rokey_p2_vision.publish_gate import (
    allowlist_labels,
    startup_warnings,
    trace_block_reason,
    unreachable_labels,
    weights_block_reason,
    weights_digest,
)

DETECTIONS_TOPIC = "/rokey/detections"
ALIGNED_DEPTH_TOPIC = "/camera/camera/aligned_depth_to_color/image_raw"
COLOR_CAMERA_INFO_TOPIC = "/camera/camera/color/camera_info"
DETECTION_POSE_SERVICE = "/rokey/vision/get_detection_pose"
GRASP_CANDIDATES_SERVICE = "/rokey/vision/get_grasp_candidates"


def sensor_qos() -> QoSProfile:
    """The camera's profile. Both ends of `/rokey/detections` use it (§2-3)."""

    return QoSProfile(
        reliability=QoSReliabilityPolicy.BEST_EFFORT,
        history=QoSHistoryPolicy.KEEP_LAST,
        depth=1,
        durability=QoSDurabilityPolicy.VOLATILE,
    )


class DetectionNode(Node):
    def __init__(self) -> None:
        super().__init__("detection_node")
        self.declare_parameter("camera_topic", "/camera/camera/color/image_raw")
        self.declare_parameter("model_path", "")
        self.declare_parameter("min_confidence", 0.5)
        # Empty string means unset. Do not default to a model name; the
        # MANIFEST supplies source_model / model_version when weights exist.
        self.declare_parameter("class_allowlist", [""])
        self.declare_parameter("source_model", "")
        self.declare_parameter("model_version", "")
        self.declare_parameter("aligned_depth_topic", ALIGNED_DEPTH_TOPIC)
        self.declare_parameter("color_camera_info_topic", COLOR_CAMERA_INFO_TOPIC)
        # No default. `depth_scale` is not in CameraInfo and 0.001 must not be
        # assumed (RFC 0001) — a wrong scale moves every point by a factor of a
        # thousand and still looks like a pose. 0.0 means "unset": the service
        # refuses rather than guessing.
        self.declare_parameter("depth_scale", 0.0)
        # Snap & Solve: plan on the latest matched capture, not the 3 s history.
        # Default off — the named-frame lookback stays the safe path.
        self.declare_parameter("snap_solve", False)

        self._model = None
        self._cv_bridge = None
        self._busy = False
        # `_busy` 로 버린 프레임의 누적 수. 지연 표본에는 안 들어가고
        # (발행이 없다) 로그 줄에 같이 실려 나간다 — phase2-gate.md §③.
        self._dropped_total = 0
        # The last published detections, and depth/CameraInfo keyed by stamp.
        # GetDetectionPose answers from one capture or not at all.
        self._frames = FrameCache(size=CLICK_LOOKBACK_FRAMES)
        self._detection_history = DetectionHistory(size=CLICK_LOOKBACK_FRAMES)
        self._last_detections: DetectionArray | None = None
        # Full-frame support planes, one stamp at a time. RANSAC is the
        # expensive half of table removal; every detection in that capture
        # reuses the same planes. A different stamp drops the old fit.
        self._support_planes_stamp: Stamp | None = None
        self._support_planes: tuple = ()
        model_path = str(self.get_parameter("model_path").value)
        labels = allowlist_labels(self.get_parameter("class_allowlist").value)
        for note in startup_warnings(
            model_path=model_path,
            source_model=str(self.get_parameter("source_model").value),
            model_version=str(self.get_parameter("model_version").value),
            labels=labels,
        ):
            self.get_logger().warn(note)
        if model_path:
            refusal = self._weights_refusal(model_path)
            if refusal is not None:
                self.get_logger().error(f"refusing the weights: {refusal}")
            else:
                self._model = self._load_model(model_path)
        if self._model is not None:
            for label in unreachable_labels(model_names=self._model.names, allowlist=labels):
                self.get_logger().warn(
                    f"class_allowlist has {label!r}, which this model never emits; "
                    "every box of that class would be dropped silently"
                )

        camera_topic = str(self.get_parameter("camera_topic").value)
        qos = sensor_qos()
        self._detections_pub = self.create_publisher(DetectionArray, DETECTIONS_TOPIC, qos)
        self._image_sub = None
        blocked = trace_block_reason(
            str(self.get_parameter("source_model").value),
            str(self.get_parameter("model_version").value),
        )
        if blocked is not None:
            self.get_logger().warn(f"not subscribing: {blocked}")
        elif self._model is not None:
            self._image_sub = self.create_subscription(Image, camera_topic, self._on_image, qos)
            # Depth and CameraInfo ride the camera's profile like the colour
            # stream does; a RELIABLE end here would silently never match.
            self.create_subscription(
                Image,
                str(self.get_parameter("aligned_depth_topic").value),
                self._on_depth,
                qos,
            )
            self.create_subscription(
                CameraInfo,
                str(self.get_parameter("color_camera_info_topic").value),
                self._on_camera_info,
                qos,
            )
            self.create_service(
                GetDetectionPose, DETECTION_POSE_SERVICE, self._on_get_detection_pose
            )
            self.create_service(
                GetGraspCandidates, GRASP_CANDIDATES_SERVICE, self._on_get_grasp_candidates
            )

    # -- 3D sampling ---------------------------------------------------------

    def _on_depth(self, msg: Image) -> None:
        if self._cv_bridge is None:
            # Build it here rather than skipping the frame. The bridge was only
            # ever built inside `_infer`, so until the first *colour* frame had
            # been inferred this callback returned early — and every depth frame
            # in that window was dropped with no log line and no counter. Not a
            # refusal, just gone.
            #
            # Imported here, not at module scope: the fail-closed path (blocked
            # weights, no subscriptions) must still run without cv_bridge, which
            # is why `_infer` imports it this way too.
            from cv_bridge import CvBridge

            self._cv_bridge = CvBridge()
        try:
            depth = self._cv_bridge.imgmsg_to_cv2(msg, desired_encoding="passthrough")
        except Exception as error:  # noqa: BLE001 - one bad frame must not kill the node
            self.get_logger().error(f"dropping depth frame: {error}", throttle_duration_sec=5.0)
            return
        self._frames.put_depth(Stamp(msg.header.stamp.sec, msg.header.stamp.nanosec), depth)

    def _on_camera_info(self, msg: CameraInfo) -> None:
        self._frames.put_camera_info(
            Stamp(msg.header.stamp.sec, msg.header.stamp.nanosec),
            intrinsics_from_camera_info(msg),
        )

    def _refuse(self, trace: str) -> GetDetectionPose.Response:
        """Every failure carries its reason. `success=false` is never bare.

        The caller is a robot control plane deciding where to send a gripper;
        "no" with a reason is actionable, "no" alone sends someone to read
        node logs while the arm waits.
        """

        response = GetDetectionPose.Response()
        response.success = False
        response.trace = trace
        return response

    def _on_get_detection_pose(
        self, request: GetDetectionPose.Request, response: GetDetectionPose.Response
    ) -> GetDetectionPose.Response:
        """One 3D sample from the latest published frame, or a reason why not.

        Never a fabricated point: every path that cannot produce a measured
        position returns `success=false`, and `response.detection.position`
        stays at its zero default with `has_position` false.
        """

        del response  # rclpy hands one in; `_refuse` and the success path build it

        latest = self._last_detections
        if latest is None:
            return self._refuse("no DetectionArray has been published yet")

        scale = float(self.get_parameter("depth_scale").value)
        if scale <= 0.0:
            return self._refuse(
                "depth_scale parameter is unset; it is not in CameraInfo and "
                "must not be assumed (RFC 0001)"
            )

        stamp = Stamp(latest.header.stamp.sec, latest.header.stamp.nanosec)
        stale = freshness_problem(
            frame=stamp,
            now_nanoseconds=self.get_clock().now().nanoseconds,
            max_age_ms=float(request.max_age_ms),
        )
        if stale is not None:
            return self._refuse(stale)

        detection, why = select_detection(
            latest.detections,
            detection_id=str(request.detection_id),
            label=str(request.label),
        )
        if detection is None:
            return self._refuse(why)

        frame = self._frames.get(stamp)
        if frame is None:
            return self._refuse(
                f"no aligned depth and CameraInfo stamped {stamp.sec}.{stamp.nanosec:09d}; "
                "depth from another instant would not describe this detection"
            )

        try:
            point = deproject_detection_pose(
                bbox_of(detection), frame.depth, frame.intrinsics, depth_scale=scale
            )
        except (ValueError, AttributeError, TypeError) as error:
            # ValueError is the deprojection's own refusal. The other two mean
            # the message did not have the shape this code expects; letting
            # them escape would answer a service call with a stack trace
            # instead of `success=false`, and the node would keep serving.
            return self._refuse(f"deprojection failed: {error}")

        answer = GetDetectionPose.Response()
        answer.success = True
        # A copy: `detection` is still in the cache and already published.
        answer.detection = positioned_copy(detection, point)
        answer.stamp = latest.header.stamp
        answer.trace = f"depth_scale={scale}"
        return answer

    def _refuse_grasp(self, message: str) -> GetGraspCandidates.Response:
        answer = GetGraspCandidates.Response()
        answer.success = False
        answer.message = message
        answer.trace = ""
        return answer

    def _on_get_grasp_candidates(
        self, request: GetGraspCandidates.Request, response: GetGraspCandidates.Response
    ) -> GetGraspCandidates.Response:
        """Grasp hypotheses for one detection, or a reason why none.

        The gates are the pose service's, for the same reasons: the depth has to
        be the capture the bbox came from, the frame has to be fresh enough for
        the caller's budget, and a label that matches two detections is a
        refusal rather than a pick (`GetGraspCandidates.srv`).

        **This runs on the executor thread that also runs inference.** The node
        spins single-threaded with no callback groups and `propose_grasps` is
        pure Python, so while it runs `_on_image` is not called — and those
        frames are missed *without* `dropped_total` moving, because that counter
        only increments inside `_on_image`. Measured 09-08 on this machine at
        1280x720, `max_candidates=5`, median of five:

            ROI px    clean slab      noisy depth     frames missed @29.99 Hz
             8,836       9.9 ms          26.6 ms          0.3  /  0.8
            20,736      26.2 ms          77.5 ms          0.8  /  2.3
            57,600     128.7 ms         379.5 ms          3.9  / 11.4

        The noisy column is +-4 raw units with 3% holes, and it is the one to
        plan against: a flat synthetic object segments the same way in every
        column and reads three times cheaper than depth from a real camera.
        The per-call cost is in `trace` so a caller sees its own, and splitting
        the executor is queue 48.

        Table removal runs here, after the gates and before `region_for`.
        Planes are fit on the full frame once per `header.stamp`. No overlapping
        support plane is not a refusal: `plan` sees the original depth.
        """

        del response  # rclpy hands one in; the refusal and success paths build it

        started_ns = self.get_clock().now().nanoseconds
        snap = bool(self.get_parameter("snap_solve").value) or _env_flag("ROKEY_SNAP_SOLVE")

        if snap:
            array, why_array = array_for_snap_grasp(
                detection_id=str(request.detection_id),
                last=self._last_detections,
                history=self._detection_history,
            )
        else:
            array, why_array = array_for_grasp_request(
                detection_id=str(request.detection_id),
                last=self._last_detections,
                history=self._detection_history,
            )
        if array is None:
            return self._refuse_grasp(why_array)

        scale = float(self.get_parameter("depth_scale").value)
        if scale <= 0.0:
            return self._refuse_grasp(
                "depth_scale parameter is unset; it is not in CameraInfo and "
                "must not be assumed (RFC 0001)"
            )

        stamp = Stamp(array.header.stamp.sec, array.header.stamp.nanosec)
        stale = freshness_problem(
            frame=stamp,
            now_nanoseconds=started_ns,
            max_age_ms=float(request.max_age_ms),
        )
        if stale is not None:
            return self._refuse_grasp(stale)

        frame_desc = f"the frame stamped {stamp.sec}.{stamp.nanosec:09d}"
        wanted_id = str(request.detection_id)
        if snap:
            wanted_id, why_snap = snap_select_id(wanted_id, array, self._detection_history)
            if why_snap:
                return self._refuse_grasp(why_snap)
        detection, why = select_detection(
            array.detections,
            detection_id=wanted_id,
            label=str(request.label),
            frame_desc=frame_desc,
        )
        if detection is None:
            return self._refuse_grasp(why)

        frame = self._frames.lock_stamp(stamp) if snap else self._frames.get(stamp)
        if frame is None:
            return self._refuse_grasp(
                f"no aligned depth and CameraInfo stamped {stamp.sec}.{stamp.nanosec:09d}; "
                "depth from another instant would not describe this detection"
            )

        fx = float(frame.intrinsics["fx"])
        fy = float(frame.intrinsics["fy"])
        cx = float(frame.intrinsics["cx"])
        cy = float(frame.intrinsics["cy"])
        image_width = int(frame.intrinsics["width"])
        image_height = int(frame.intrinsics["height"])
        if self._support_planes_stamp != stamp:
            # Same capture, same planes. A second label on this stamp must
            # not rerun full-frame RANSAC on the executor thread.
            self._support_planes = tuple(
                sequential_support_planes(
                    frame.depth,
                    depth_scale=scale,
                    fx=fx,
                    fy=fy,
                    cx=cx,
                    cy=cy,
                )
            )
            self._support_planes_stamp = stamp
        removal = apply_table_removal(
            frame.depth,
            detection,
            depth_scale=scale,
            fx=fx,
            fy=fy,
            cx=cx,
            cy=cy,
            image_width=image_width,
            image_height=image_height,
            planes=self._support_planes,
        )
        # Missing support is not a refusal: plan on the original depth.
        work_depth = removal.depth if removal.support is not None else frame.depth
        region = region_for(
            detection, depth=work_depth, intrinsics=frame.intrinsics, depth_scale=scale
        )
        try:
            planned = plan(region, max_candidates=int(request.max_candidates))
        except (ValueError, AttributeError, TypeError) as error:
            # Same reasoning as the pose service: a shape this code did not
            # expect must become `success=false`, not a stack trace on the wire
            # with the node still serving.
            return self._refuse_grasp(f"grasp planning failed: {error}")

        if not planned.candidates:
            return self._refuse_grasp(no_candidate_message(detection, region))

        # Insert depth is geometry's: half a finger along the inward lid
        # normal. Seating or a second half-thickness drop would overshoot.
        # A hypothesis through the table is dropped; missing support is not
        # a refusal — those candidates keep the original-depth pose.
        kept = []
        for hypothesis in planned.candidates:
            if removal.support is not None and punches_through_support(
                hypothesis.xyz, removal.support
            ):
                continue
            kept.append(hypothesis)
        if not kept:
            return self._refuse_grasp(no_candidate_message(detection, region))

        answer = GetGraspCandidates.Response()
        answer.success = True
        answer.message = ""
        answer.candidates = [
            fill_candidate(
                GraspCandidate(),
                hypothesis,
                header=array.header,
                detection=detection,
                support_surface_point=(
                    project_point_onto_support(hypothesis.xyz, removal.support)
                    if removal.support is not None
                    else None
                ),
            )
            for hypothesis in kept
        ]
        elapsed_ms = (self.get_clock().now().nanoseconds - started_ns) / 1e6
        table_bit = "table=ok" if removal.support is not None else "table=none"
        answer.trace = (
            truncation_trace(planned.found, len(answer.candidates), request.max_candidates)
            + f" {table_bit} depth_scale={scale} planning_ms={elapsed_ms:.1f}"
        )
        return answer

    def _weights_refusal(self, model_path: str) -> str | None:
        """Why these weights must not be loaded, or None. Never raises."""

        try:
            digest = weights_digest(model_path)
        except OSError as error:
            return f"cannot read {model_path}: {error}"
        return weights_block_reason(
            digest=digest,
            model_version=str(self.get_parameter("model_version").value),
        )

    def _load_model(self, model_path: str):
        """Load YOLO weights. ultralytics stays a lazy import so CI can start."""

        from ultralytics import YOLO

        return YOLO(model_path)

    def _infer(self, msg: Image):
        """Run one frame. Returns (rows, gain, pad_x, pad_y) or None.

        `rows` is the raw `(N, 6)` export (xyxy, conf, class_id) in letterbox
        coordinates. gain/pad are the values this preprocessing step computed —
        the mapper undoes them. Do not re-derive gain/pad from the frame size
        here (§2-1). An empty row list is "the model saw nothing". None is a
        failed frame and must not be published as an empty DetectionArray.
        """

        import cv2
        from cv_bridge import CvBridge

        if self._cv_bridge is None:
            self._cv_bridge = CvBridge()
        bgr = self._cv_bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
        height, width = bgr.shape[:2]
        if width != msg.width or height != msg.height:
            raise ValueError(
                f"cv_bridge image {width}x{height} does not match Image "
                f"header {msg.width}x{msg.height}"
            )

        fitted = letterbox_params(width, height, DEFAULT_IMGSZ)
        if (width, height) != (fitted.unpadded_width, fitted.unpadded_height):
            resized = cv2.resize(
                bgr,
                (fitted.unpadded_width, fitted.unpadded_height),
                interpolation=cv2.INTER_LINEAR,
            )
        else:
            resized = bgr
        if fitted.pad_x or fitted.pad_y or fitted.pad_right or fitted.pad_bottom:
            letterboxed = cv2.copyMakeBorder(
                resized,
                fitted.pad_y,
                fitted.pad_bottom,
                fitted.pad_x,
                fitted.pad_right,
                cv2.BORDER_CONSTANT,
                value=(LETTERBOX_PAD_VALUE,) * 3,
            )
        else:
            letterboxed = resized

        results = self._model.predict(letterboxed, imgsz=DEFAULT_IMGSZ, verbose=False, conf=0.0)
        if not results:
            return None
        return (
            _rows_from_result(results[0]),
            fitted.gain,
            float(fitted.pad_x),
            float(fitted.pad_y),
        )

    def _on_image(self, msg: Image) -> None:
        if self._model is None:
            return
        if self._busy:
            # Explicit drop, not a queue (§2-3). A frame that arrives mid-inference
            # is discarded so latency stays bounded instead of growing a backlog.
            # Throttled: this is the intended steady state under load, not an error.
            self._dropped_total += 1
            self.get_logger().warn("dropping frame: busy", throttle_duration_sec=5.0)
            return
        self._busy = True
        # §③ 의 시작점 — `_busy` 검사를 통과해 추론에 들어가는 순간, 노드 시계.
        started_ns = self.get_clock().now().nanoseconds
        try:
            inferred = self._infer(msg)
            if inferred is None:
                self.get_logger().error(
                    "dropping frame: inference returned None", throttle_duration_sec=5.0
                )
                return
            rows, gain, pad_x, pad_y = inferred
            fields = map_detections(
                rows,
                gain=gain,
                pad_x=pad_x,
                pad_y=pad_y,
                frame_width=msg.width,
                frame_height=msg.height,
                names=self._model.names,
                allowlist=allowlist_labels(self.get_parameter("class_allowlist").value),
                min_confidence=float(self.get_parameter("min_confidence").value),
                stamp_sec=msg.header.stamp.sec,
                stamp_nanosec=msg.header.stamp.nanosec,
            )
            stamp = Stamp(msg.header.stamp.sec, msg.header.stamp.nanosec)
            frame = self._frames.get(stamp)
            scale = float(self.get_parameter("depth_scale").value)
            if frame is not None and scale > 0.0:
                try:
                    fields.extend(
                        geometry_detection_fields(
                            frame.depth,
                            depth_scale=scale,
                            fx=float(frame.intrinsics["fx"]),
                            fy=float(frame.intrinsics["fy"]),
                            cx=float(frame.intrinsics["cx"]),
                            cy=float(frame.intrinsics["cy"]),
                            image_width=int(frame.intrinsics["width"]),
                            image_height=int(frame.intrinsics["height"]),
                            stamp_sec=stamp.sec,
                            stamp_nanosec=stamp.nanosec,
                            start_index=len(fields),
                            skip_boxes=fields,
                        )
                    )
                except (TypeError, ValueError, KeyError) as error:
                    self.get_logger().warn(
                        f"geometry blobs skipped: {error}", throttle_duration_sec=5.0
                    )
        except Exception as error:  # noqa: BLE001 - one bad frame must not kill the node
            self.get_logger().error(f"dropping frame: {error}")
            return
        finally:
            self._busy = False

        array = DetectionArray()
        # The color frame's stamp, copied. Not the inference time — freshness is
        # measured against when the picture was taken (§2-4).
        array.header = msg.header
        array.source_model = str(self.get_parameter("source_model").value)
        array.model_version = str(self.get_parameter("model_version").value)
        array.detections = [_to_message(item) for item in fields]
        # §③ 의 끝점 — `publish` 직전, 시작과 같은 시계. 로그는 발행 뒤에 남긴다:
        # 로그를 만드는 비용이 잰 값에 들어가지 않고, 발행되지 않은 프레임의 줄도
        # 남지 않는다.
        ended_ns = self.get_clock().now().nanoseconds
        self._detections_pub.publish(array)
        self._last_detections = array
        self._detection_history.put(
            Stamp(array.header.stamp.sec, array.header.stamp.nanosec), array
        )
        try:
            line = latency_log_line(
                processing_ms=processing_ms(started_ns, ended_ns),
                dropped_total=self._dropped_total,
                stamp_sec=msg.header.stamp.sec,
                stamp_nanosec=msg.header.stamp.nanosec,
            )
        except ValueError as error:
            # 잰 값을 못 믿는 경우다. 0 이나 절댓값으로 바꿔 표본에 섞지 않고,
            # 줄을 빼되 왜 뺐는지는 남긴다. throttle 없음 — 이건 정상 상태가 아니다.
            self.get_logger().warn(f"latency log skipped: {error}")
        else:
            # throttle 없음: 발행 프레임마다 한 줄이어야 p95 표본이 된다.
            self.get_logger().info(line)


def _rows_from_result(result) -> list[list[float]]:
    """Turn one ultralytics `Results` into mapper rows. Empty means saw nothing."""

    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []
    xyxy = boxes.xyxy.tolist() if hasattr(boxes.xyxy, "tolist") else list(boxes.xyxy)
    confs = boxes.conf.tolist() if hasattr(boxes.conf, "tolist") else list(boxes.conf)
    classes = boxes.cls.tolist() if hasattr(boxes.cls, "tolist") else list(boxes.cls)
    return [
        [float(x1), float(y1), float(x2), float(y2), float(conf), float(cls)]
        for (x1, y1, x2, y2), conf, cls in zip(xyxy, confs, classes, strict=True)
    ]


def _to_message(fields: dict) -> Detection:
    """One mapper or geometry-blob record to one Detection.

    YOLO rows omit ``position`` and keep ``has_position`` false. Geometry
    blobs already have a camera-frame centroid; copying it is not a guess.
    ``GetDetectionPose`` still fills YOLO boxes that arrived without 3D.
    """
    message = Detection()
    message.detection_id = fields["detection_id"]
    message.label = fields["label"]
    message.confidence = fields["confidence"]
    message.x = fields["x"]
    message.y = fields["y"]
    message.width = fields["width"]
    message.height = fields["height"]
    message.has_position = fields["has_position"]
    if message.has_position:
        point = fields.get("position")
        if point is not None:
            message.position.x = float(point[0])
            message.position.y = float(point[1])
            message.position.z = float(point[2])
    return message


def _env_flag(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    rclpy.init()
    node = DetectionNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
