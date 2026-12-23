import { describe, expect, it } from "vitest";

import {
  TELEMETRY_DELAY_WARNING,
  authFrame,
  describeGraspErrorCode,
  describeGraspObservation,
  detectionOverlayStatus,
  formatObservedDetections,
  graspQueryStatus,
  operatorTelemetryLock,
  overlaySocketLostRobot,
  parseTelemetryPayload,
  reconnectDelayMs,
  shouldApplyRevision,
  telemetrySocketUrl,
} from "./telemetry";
import { describeQuery, NOT_ASKED } from "./graspCandidates";

const runtime = {
  status: "idle" as const,
  task_id: null,
  step: null,
  message: "ready",
  revision: 0,
};

const robot = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 9,
  detail: "",
};

describe("shouldApplyRevision", () => {
  it("drops stale, duplicate, or non-positive revisions", () => {
    expect(shouldApplyRevision(null, 0)).toBe(false);
    expect(shouldApplyRevision(null, 1)).toBe(true);
    expect(shouldApplyRevision(4, 5)).toBe(true);
    expect(shouldApplyRevision(5, 5)).toBe(false);
    expect(shouldApplyRevision(5, 4)).toBe(false);
    expect(shouldApplyRevision(1, Number.NaN)).toBe(false);
  });
});

describe("reconnectDelayMs", () => {
  it("doubles until the cap", () => {
    expect(reconnectDelayMs(0)).toBe(500);
    expect(reconnectDelayMs(1)).toBe(1000);
    expect(reconnectDelayMs(2)).toBe(2000);
    expect(reconnectDelayMs(3)).toBe(4000);
    expect(reconnectDelayMs(4)).toBe(8000);
    expect(reconnectDelayMs(8)).toBe(8000);
  });
});

describe("parseTelemetryPayload", () => {
    it("requires a revision of at least 1 and Claude's runtime/robot envelope", () => {
    expect(parseTelemetryPayload({ revision: 3, runtime })).toEqual({
      revision: 3,
      runtime,
    });
    expect(parseTelemetryPayload({ revision: 0 })).toBeNull();
    expect(parseTelemetryPayload({ revision: -1 })).toBeNull();
    expect(parseTelemetryPayload("nope")).toBeNull();
  });

  it("drops frames that carry forbidden rosbridge or WebRTC keys", () => {
    expect(parseTelemetryPayload({ revision: 3, runtime, op: "advertise" })).toBeNull();
    expect(
      parseTelemetryPayload({ revision: 3, runtime, robot, advertise: "/cmd" }),
    ).toBeNull();
    expect(
      parseTelemetryPayload({ revision: 3, runtime, "webrtc-offer": {} }),
    ).toBeNull();
  });

  it("accepts the backend WS envelope and ignores a stale envelope revision", () => {
    const envelope = {
      revision: 2,
      runtime,
      robot,
    };
    expect(parseTelemetryPayload(envelope)).toEqual(envelope);
    expect(shouldApplyRevision(2, envelope.revision)).toBe(false);
    expect(shouldApplyRevision(1, envelope.revision)).toBe(true);
  });

  it("keeps detections null as no observation, distinct from an empty array", () => {
    const envelope = {
      revision: 1,
      runtime,
      robot,
      detections: null,
    };
    expect(parseTelemetryPayload(envelope)).toEqual(envelope);
    const empty = {
      revision: 1,
      runtime,
      robot,
      detections: {
        header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
        source_model: "yolo26n",
        model_version: "deadbeef0123+onnx",
        detections: [],
      },
    };
    expect(parseTelemetryPayload(empty)).toEqual(empty);
  });

  it("accepts a detection that omits position when has_position is false", () => {
    const envelope = {
      revision: 1,
      runtime,
      robot,
      detections: {
        header: { stamp: { sec: 12, nanosec: 34 }, frame_id: "camera_color_optical_frame" },
        source_model: "yolo26n",
        model_version: "deadbeef0123+onnx",
        detections: [
          {
            detection_id: "12.000000034:0",
            label: "hammer",
            confidence: 0.91,
            x: 0.1,
            y: 0.2,
            width: 0.3,
            height: 0.4,
            has_position: false,
          },
        ],
      },
    };
    expect(parseTelemetryPayload(envelope)).toEqual(envelope);
  });

  it("rejects a detections object that omits the declared header", () => {
    expect(
      parseTelemetryPayload({
        revision: 1,
        runtime,
        robot,
        detections: {
          source_model: "yolo26n",
          model_version: "deadbeef0123+onnx",
          detections: [],
        },
      }),
    ).toBeNull();
  });

  it("rejects has_position true without a point, and does not keep a partial envelope", () => {
    expect(
      parseTelemetryPayload({
        revision: 1,
        runtime,
        robot,
        detections: {
          header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
          source_model: "yolo26n",
          model_version: "deadbeef0123+onnx",
          detections: [
            {
              detection_id: "1.0:0",
              label: "hammer",
              confidence: 0.9,
              x: 0.1,
              y: 0.2,
              width: 0.3,
              height: 0.4,
              has_position: true,
            },
          ],
        },
      }),
    ).toBeNull();
  });
});

describe("formatObservedDetections", () => {
  it("distinguishes no observation from a real empty array", () => {
    expect(formatObservedDetections(undefined)).toBe("없음");
    expect(formatObservedDetections(null)).toBe("없음");
    expect(
      formatObservedDetections({
        header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
        source_model: "yolo26n",
        model_version: "deadbeef0123+onnx",
        detections: [],
      }),
    ).toBe("yolo26n · 0건");
    expect(
      formatObservedDetections({
        header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
        source_model: "yolo26n",
        model_version: "deadbeef0123+onnx",
        detections: [
          {
            detection_id: "1.0:0",
            label: "hammer",
            confidence: 0.9,
            x: 0.1,
            y: 0.2,
            width: 0.3,
            height: 0.4,
            has_position: false,
          },
        ],
      }),
    ).toBe("yolo26n · 1건 (hammer)");
  });
});

describe("detectionOverlayStatus", () => {
  it("does not treat a live stream as a missing model when detections are null", () => {
    expect(detectionOverlayStatus(null)).toBe("미관측 · 상자는 스트림이 아니라 관측 소켓");
    expect(detectionOverlayStatus(null, "disconnected")).toBe(
      "미관측 · 상자는 스트림이 아니라 관측 소켓 — 소켓이 끊김",
    );
    expect(
      detectionOverlayStatus({
        header: { stamp: { sec: 1, nanosec: 0 }, frame_id: "camera_color_optical_frame" },
        source_model: "yolo26n",
        model_version: "deadbeef0123+onnx",
        detections: [],
      }),
    ).toBe("yolo26n · 0건");
  });
});

describe("telemetrySocketUrl", () => {
  it("uses same-origin ws without query tickets", () => {
    expect(telemetrySocketUrl({ protocol: "http:", host: "localhost:3000" })).toBe(
      "ws://localhost:3000/api/ws/telemetry",
    );
    expect(telemetrySocketUrl({ protocol: "https:", host: "example.ts.net" })).toBe(
      "wss://example.ts.net/api/ws/telemetry",
    );
  });
});

describe("authFrame", () => {
  it("always sends type auth; tokens are optional fields", () => {
    expect(JSON.parse(authFrame({ viewToken: "", operatorToken: "" }))).toEqual({
      type: "auth",
    });
    expect(JSON.parse(authFrame({ viewToken: "v", operatorToken: "" }))).toEqual({
      type: "auth",
      view_token: "v",
    });
    expect(JSON.parse(authFrame({ viewToken: "", operatorToken: "o" }))).toEqual({
      type: "auth",
      operator_token: "o",
    });
    expect(JSON.parse(authFrame({ viewToken: "v", operatorToken: "o" }))).toEqual({
      type: "auth",
      view_token: "v",
      operator_token: "o",
    });
  });
});

describe("operatorTelemetryLock", () => {
  const gapMs = 3_000;

  it("locks when robot.link is stale even if packets are fresh", () => {
    expect(
      operatorTelemetryLock({
        robotLink: "stale",
        lastPacketAt: 10_000,
        connectedAt: 10_000,
        now: 10_100,
        gapMs,
      }),
    ).toBe(true);
  });

  it("locks when no envelope has arrived for the warning gap", () => {
    expect(
      operatorTelemetryLock({
        robotLink: "connected",
        lastPacketAt: 1_000,
        connectedAt: 1_000,
        now: 4_000,
        gapMs,
      }),
    ).toBe(true);
    expect(
      operatorTelemetryLock({
        robotLink: "connected",
        lastPacketAt: 1_000,
        connectedAt: 1_000,
        now: 3_999,
        gapMs,
      }),
    ).toBe(false);
  });

  it("uses connectedAt when no payload has arrived yet", () => {
    expect(
      operatorTelemetryLock({
        robotLink: "connected",
        lastPacketAt: null,
        connectedAt: 0,
        now: 3_000,
        gapMs,
      }),
    ).toBe(true);
    expect(
      operatorTelemetryLock({
        robotLink: "connected",
        lastPacketAt: null,
        connectedAt: null,
        now: 9_000,
        gapMs,
      }),
    ).toBe(false);
  });

  it("locks while WS is down even if the last link was connected", () => {
    expect(
      operatorTelemetryLock({
        wsState: "disconnected",
        robotLink: "connected",
        lastPacketAt: 10_000,
        connectedAt: 10_000,
        now: 10_100,
        gapMs,
      }),
    ).toBe(true);
    expect(
      operatorTelemetryLock({
        wsState: "connected",
        robotLink: "connected",
        lastPacketAt: 10_000,
        connectedAt: 10_000,
        now: 10_100,
        gapMs,
      }),
    ).toBe(false);
  });

  it("keeps the delay badge copy frozen", () => {
    expect(TELEMETRY_DELAY_WARNING).toBe("통신 지연 경고");
  });
});

describe("overlaySocketLostRobot", () => {
  it("flips leftover connected link to disconnected and leaves stale alone", () => {
    const connectedPayload = {
      revision: 1,
      runtime,
      robot: {
        link: "connected" as const,
        motion: "idle" as const,
        robot_state: null,
        tcp_mm_deg: null,
        joints_deg: null,
        observed_at: null,
        revision: 1,
        detail: "",
      },
    };
    expect(overlaySocketLostRobot(connectedPayload)?.robot?.link).toBe("disconnected");
    expect(
      overlaySocketLostRobot({
        ...connectedPayload,
        robot: { ...connectedPayload.robot, link: "stale" },
      })?.robot?.link,
    ).toBe("stale");
    expect(overlaySocketLostRobot(null)).toBeNull();
  });
});

const emptyGrasp = {
  status: "empty" as const,
  attempt: 0,
  attempt_budget: 3,
  force_n: null,
  last_error_code: "no_feasible_candidate",
  last_error_message: "no candidate",
  chosen: null,
};

const readyChosen = {
  detection_id: "12.000000034:0",
  label: "hammer",
  strategy: "handle",
  width_m: 0.0325,
  quality: 0.86,
  semantic_part: "handle",
};

const readyGrasp = {
  status: "ready" as const,
  attempt: 1,
  attempt_budget: 3,
  force_n: 20,
  last_error_code: "",
  last_error_message: "",
  chosen: readyChosen,
};

describe("parseTelemetryPayload grasp", () => {
  it("a) grasp 키 없음은 absent 이고 runtime/robot 을 유지한다", () => {
    const payload = parseTelemetryPayload({ revision: 1, runtime, robot });
    expect(graspQueryStatus(payload?.grasp)).toBe("absent");
    expect(payload?.runtime).toEqual(runtime);
    expect(payload?.robot).toEqual(robot);
    expect(payload).not.toHaveProperty("grasp");
  });

  it("b) grasp: null 도 absent", () => {
    const payload = parseTelemetryPayload({ revision: 1, runtime, robot, grasp: null });
    expect(payload?.grasp).toBeNull();
    expect(graspQueryStatus(payload?.grasp)).toBe("absent");
  });

  it("c) empty 와 chosen null, last_error_code 를 살린다", () => {
    const payload = parseTelemetryPayload({ revision: 1, runtime, robot, grasp: emptyGrasp });
    expect(payload?.grasp?.status).toBe("empty");
    expect(payload?.grasp?.chosen).toBeNull();
    expect(payload?.grasp?.last_error_code).toBe("no_feasible_candidate");
    expect(graspQueryStatus(payload?.grasp)).toBe("empty");
  });

  it("d) ready chosen.width_m 을 살린다", () => {
    const payload = parseTelemetryPayload({ revision: 1, runtime, robot, grasp: readyGrasp });
    expect(payload?.grasp?.chosen?.width_m).toBe(0.0325);
    expect(graspQueryStatus(payload?.grasp)).toBe("ready");
  });

  it("e) chosen 에 pose 가 있으면 봉투 전체를 거절한다", () => {
    const payload = parseTelemetryPayload({
      revision: 1,
      runtime,
      robot,
      grasp: { ...readyGrasp, chosen: { ...readyChosen, pose: { x: 1 } } },
    });
    expect(payload).toBeNull();
  });

  it("f) chosen 에 width (width_m 아님) 가 있으면 봉투 전체를 거절한다", () => {
    const payload = parseTelemetryPayload({
      revision: 1,
      runtime,
      robot,
      grasp: { ...readyGrasp, chosen: { ...readyChosen, width: 0.2 } },
    });
    expect(payload).toBeNull();
  });

  it("g) grasp 추가가 revision 역행을 허용하지 않는다", () => {
    expect(shouldApplyRevision(5, 4)).toBe(false);
    expect(parseTelemetryPayload({ revision: 4, runtime, robot, grasp: readyGrasp })).not.toBeNull();
    expect(shouldApplyRevision(4, 4)).toBe(false);
  });

  it("h) attempt: 1.5 는 봉투 전체를 거절한다", () => {
    const payload = parseTelemetryPayload({
      revision: 1,
      runtime,
      robot,
      grasp: { ...readyGrasp, attempt: 1.5 },
    });
    expect(payload).toBeNull();
  });

  it("i) 최상위 position_m 이 있으면 봉투 전체를 거절한다", () => {
    const payload = parseTelemetryPayload({
      revision: 1,
      runtime,
      robot,
      grasp: { ...readyGrasp, position_m: [1, 2, 3] },
    });
    expect(payload).toBeNull();
  });
});

describe("describeGraspObservation", () => {
  it("absent 와 empty 를 CandidateQuery 문구와 섞지 않는다", () => {
    expect(describeGraspObservation(undefined)).toBe("아직 파지 결과가 없습니다.");
    expect(describeGraspObservation(null)).toBe("아직 파지 결과가 없습니다.");
    expect(describeGraspObservation(emptyGrasp)).toBe(
      "파지 후보가 없습니다 — 조회했고 서버가 0개를 답했습니다.",
    );
    expect(describeGraspObservation(undefined)).not.toBe(describeQuery(NOT_ASKED));
    expect(describeGraspObservation(emptyGrasp)).not.toBe(describeQuery(NOT_ASKED));
    expect(describeGraspObservation(undefined)).toContain("없습니다");
    expect(describeQuery(NOT_ASKED)).not.toContain("없습니다");
  });
});

describe("describeGraspErrorCode", () => {
  it("닫힌 코드만 한국어로 고르고 서버 문장으로 폴백하지 않는다", () => {
    expect(describeGraspErrorCode("no_feasible_candidate")).toBe("파지 후보가 없습니다.");
    expect(describeGraspErrorCode("no_feasible_candidate")).not.toBe(
      describeGraspObservation(emptyGrasp),
    );
    expect(describeGraspErrorCode("missing_detection_id")).toBe("후보에 검출 id가 없습니다.");
    expect(describeGraspErrorCode("attempt_budget_exhausted")).toBe("시도 횟수를 모두 썼습니다.");
    expect(describeGraspErrorCode("empty_gripper_after_lift")).toBe(
      "들어올린 뒤 그리퍼가 물건을 쥐고 있지 않습니다.",
    );
    expect(describeGraspErrorCode("width_mismatch")).toBe(
      "계획한 개구폭과 관측한 개구폭이 다릅니다.",
    );
    expect(describeGraspErrorCode("verify_stale")).toBe(
      "들어올린 뒤 관측이 오래되어 판정에 쓰지 않습니다.",
    );
    expect(describeGraspErrorCode("not_a_real_code")).toBe("not_a_real_code");
    expect(describeGraspErrorCode("not_a_real_code")).not.toContain("잡힘");
  });

  it("no_feasible_candidate 만 비전 거절 문장을 보여 준다", () => {
    expect(describeGraspErrorCode("no_feasible_candidate", "depth 품질 부족")).toBe(
      "depth 품질 부족",
    );
    expect(
      describeGraspErrorCode("width_mismatch", "grip held success"),
    ).toBe("계획한 개구폭과 관측한 개구폭이 다릅니다.");
    expect(describeGraspErrorCode("not_a_real_code", "held")).toBe("not_a_real_code");
  });
});
