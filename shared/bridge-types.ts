/**
 * ROS↔웹 브릿지 와이어. HTTP DTO 정본은 `types.ts` 이다.
 *
 * 이 파일이 정하는 것: 소켓에 무엇이 오고, 무엇이 오지 않는지,
 * 고주파 토픽을 웹에 어떻게 줄이는지, 끊김·E-Stop 이 어느 필드로 보이는지.
 *
 * 이 파일이 정하지 않는 것: rosbridge / Foxglove / WebRTC / gRPC 경로.
 * 저장소 계약은 하이브리드 2평면(제어=FastAPI, 관측=MJPEG 릴레이)이다.
 * 새 브릿지 프로토콜은 ADR 없이 여기 적지 않는다.
 */

import {
  STREAM,
  type TelemetryAuthFrame,
  type TelemetryPayload,
} from "./types";

export {
  API,
  CONTROL_ERROR_CODES,
  GRASP_ERROR_CODES,
  GRASP_QUERY_STATUSES,
  OPERATOR_TOKEN_HEADER,
  ROBOT_COMMAND_KINDS,
  ROBOT_LINK_STATUSES,
  ROBOT_MOTION_STATUSES,
  RUNTIME_STATUSES,
  RUNTIME_STOP_CODES,
  STREAM,
  VIEW_TOKEN_HEADER,
} from "./types";

export type {
  ControlErrorCode,
  GraspObservation,
  RobotLinkStatus,
  RobotMotionStatus,
  RobotSnapshot,
  RuntimeSnapshot,
  RuntimeStatus,
  RuntimeStopCode,
  TelemetryAuthFrame,
  TelemetryPayload,
} from "./types";

/** 브라우저가 헤더를 못 실을 때 첫 프레임. 이 검사 전에는 푸시 0. */
export type TelemetryClientFrame = TelemetryAuthFrame;

/**
 * 서버→클라. 이벤트 `type` 필드가 없다.
 * E-Stop·stale·진행률은 별도 프레임이 아니라 이 봉투의 `robot` / `runtime` 이다.
 */
export type TelemetryServerFrame = TelemetryPayload;

/** 조성 기본 주기(초). DetectionArray 30 Hz 를 소켓에 직결하지 않는다. */
export const TELEMETRY_INTERVAL_SECONDS = 0.5;

/** `1 / TELEMETRY_INTERVAL_SECONDS`. 허용 대역은 1~5 Hz (web-ros §2-3). */
export const TELEMETRY_HZ = 2;

/** 헤더 인증 실패 뒤 첫 auth 프레임을 기다리는 초. 침묵이면 close. */
export const TELEMETRY_AUTH_TIMEOUT_SECONDS = 5;

/** 잘못된 토큰·비-auth 프레임·타임아웃. RFC 6455 policy violation. */
export const TELEMETRY_CLOSE_POLICY_VIOLATION = 1008;

/**
 * 소켓이 닫혀도 서버는 `emergency_stop` 을 보내지 않는다.
 * 정지는 `POST /api/runtime/stop`. 재연결은 클라가 하고, 마지막 명령을 재전송하지 않는다.
 */
export const TELEMETRY_DISCONNECT_POLICY = {
  serverSendsEmergencyStop: false,
  clientMayReconnect: true,
  replayLastCommandOnReconnect: false,
} as const;

/**
 * Heartbeat 타임아웃의 웹 표현.
 * 초 숫자는 계약이 아니다(`ROKEY_SNAPSHOT_STALE_AFTER_SECONDS`, 기본값 없음).
 * 화면이 로컬 시계로 stale 을 지으면 서버 `link` 와 갈린다.
 */
export const HEARTBEAT_ON_WIRE = {
  field: "robot.link",
  staleValue: "stale",
  commandRejectCode: "telemetry_stale",
  commandRejectHttp: 503,
} as const;

/**
 * E-Stop 의 웹 표현. 소켓 이벤트 이름이 아니다.
 * 요청: `POST /api/robot/commands` kind=emergency_stop
 *       또는 `POST /api/runtime/stop` (estop → worker → idle, 실패 시 idle 미전환).
 * 관측: `robot` 스냅샷. HTTP 200 만으로 섰다고 하지 않는다.
 */
export const ESTOP_ON_WIRE = {
  commandKind: "emergency_stop",
  runtimeStopPath: "/api/runtime/stop",
  websocketEvent: null,
} as const;

/**
 * 명령·액션 진행. ROS Action Client 를 브라우저에 열지 않는다.
 * 시작은 REST, 진행은 WS `runtime.step` (STEP_ORDER 인덱스), 결과는 `runtime.status`.
 */
export const COMMAND_DISPATCH = {
  allowlistPath: "/api/robot/commands",
  pickAndPlacePath: "/api/tasks/pick_and_place",
  scan3dMapPath: "/api/tasks/scan_3d_map",
  progressPath: "/api/ws/telemetry",
  rosActionFromBrowser: false,
  serverSentEvents: false,
} as const;

/** 소켓에 실으면 계약 위반. 구현이 이 문자열을 파서로 받으면 프레임을 버린다. */
export const FORBIDDEN_BRIDGE_OPS = [
  "advertise",
  "publish",
  "call_service",
  "subscribe",
  "unsubscribe",
  "op",
  "webrtc-offer",
  "rosbridge",
] as const;

export type ForbiddenBridgeOp = (typeof FORBIDDEN_BRIDGE_OPS)[number];

/** 영상은 MJPEG GET. WS 비디오·WebRTC 는 v1 에 없다 (web-ros §9-2). */
export const VIDEO_BRIDGE = {
  protocol: "mjpeg",
  method: "GET",
  pathPattern: "/stream/{slug}",
  dropPolicy: "oldest",
  queryTicket: false,
  websocketVideo: false,
  webrtc: false,
} as const;

export function topicToStreamSlug(topicName: string): string {
  return topicName.replace(/^\/+|\/+$/g, "").replaceAll("/", ".");
}

export function streamPath(
  topicName: string = STREAM.colorTopic,
): string {
  return `${STREAM.pathPrefix}/${topicToStreamSlug(topicName)}`;
}
