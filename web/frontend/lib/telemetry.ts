import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";
import { FORBIDDEN_BRIDGE_OPS, HEARTBEAT_ON_WIRE } from "@shared/bridge-types";
import {
  GRASP_ERROR_CODES,
  GRASP_QUERY_STATUSES,
  type GraspChosen,
  type GraspErrorCode,
  type GraspObservation,
  type GraspQueryStatus,
  type TelemetryDetection,
  type TelemetryDetections,
  type TelemetryPoint,
} from "@shared/types";

export const TELEMETRY_PATH = "/api/ws/telemetry";

export type { TelemetryDetection, TelemetryDetections, TelemetryPoint };

/**
 * First frame after the socket opens (`TelemetryAuthFrame`).
 *
 * A browser WebSocket cannot carry `X-View-Token`, so the server accepts the
 * socket and checks this frame before pushing anything. Tokens never go in
 * the URL. Empty tokens still send `{type:"auth"}` — silence is not a
 * handshake. Policy-violation close is 1008.
 */
export function authFrame(tokens: { viewToken: string; operatorToken: string }): string {
  return JSON.stringify({
    type: "auth",
    ...(tokens.viewToken ? { view_token: tokens.viewToken } : {}),
    ...(tokens.operatorToken ? { operator_token: tokens.operatorToken } : {}),
  });
}

/** Operator badge when `robot.link` is stale or WS packets have stopped. */
export const TELEMETRY_DELAY_WARNING = "통신 지연 경고";

export const TELEMETRY_AUTH_ERROR = "인증 오류";

export type TelemetryConnectionState = "connecting" | "connected" | "disconnected" | "error";

/**
 * Lock operator motion when the socket is not live, the server marks the
 * link stale/disconnected, or no envelope has arrived for `gapMs`.
 * `emergency_stop` is not decided here. REST poll `link=connected` does not
 * unlock motion while WS is down.
 */
export function operatorTelemetryLock(args: {
  wsState?: TelemetryConnectionState;
  robotLink: string | undefined;
  lastPacketAt: number | null;
  connectedAt: number | null;
  now: number;
  gapMs: number;
}): boolean {
  if (args.wsState !== undefined && args.wsState !== "connected") {
    return true;
  }
  if (args.robotLink === HEARTBEAT_ON_WIRE.staleValue || args.robotLink === "disconnected") {
    return true;
  }
  const last = args.lastPacketAt ?? args.connectedAt;
  if (last === null) {
    return false;
  }
  return args.now - last >= args.gapMs;
}

/**
 * Last envelope stays on screen after close, but `link=connected` must not.
 * WS down → `disconnected`. Already `stale` stays `stale`.
 */
export function overlaySocketLostRobot(
  payload: TelemetryPayload | null,
): TelemetryPayload | null {
  if (payload?.robot == null || payload.robot.link !== "connected") {
    return payload;
  }
  return {
    ...payload,
    robot: { ...payload.robot, link: "disconnected" },
  };
}

export const TELEMETRY_BACKOFF_BASE_MS = 500;
export const TELEMETRY_BACKOFF_MAX_MS = 8_000;

/** Envelope from `TelemetryMessage`: `{revision, runtime, robot, detections, grasp?}`. */
export interface TelemetryPayload {
  revision: number;
  runtime?: RuntimeSnapshot;
  robot?: RobotSnapshot;
  detections?: TelemetryDetections | null;
  grasp?: GraspObservation | null;
}

export function telemetrySocketUrl(
  location: Pick<Location, "protocol" | "host"> = window.location,
): string {
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${location.host}${TELEMETRY_PATH}`;
}

export function reconnectDelayMs(
  failedAttempts: number,
  baseMs: number = TELEMETRY_BACKOFF_BASE_MS,
  maxMs: number = TELEMETRY_BACKOFF_MAX_MS,
): number {
  const attempt = failedAttempts < 0 ? 0 : failedAttempts;
  return Math.min(maxMs, baseMs * 2 ** attempt);
}

export function shouldApplyRevision(lastRevision: number | null, incoming: number): boolean {
  if (!Number.isFinite(incoming) || incoming < 1) {
    return false;
  }
  if (lastRevision === null) {
    return true;
  }
  return incoming > lastRevision;
}

export function parseTelemetryPayload(raw: unknown): TelemetryPayload | null {
  if (raw === null || typeof raw !== "object") {
    return null;
  }
  const record = raw as Record<string, unknown>;
  if (FORBIDDEN_BRIDGE_OPS.some((key) => key in record)) {
    return null;
  }
  if (typeof record.revision !== "number" || !shouldApplyRevision(null, record.revision)) {
    return null;
  }
  const payload: TelemetryPayload = { revision: record.revision };
  if (record.runtime !== undefined) {
    if (!isRuntimeSnapshot(record.runtime)) {
      return null;
    }
    payload.runtime = record.runtime;
  }
  if (record.robot !== undefined) {
    if (!isRobotSnapshot(record.robot)) {
      return null;
    }
    payload.robot = record.robot;
  }
  if (record.detections !== undefined) {
    if (record.detections === null) {
      payload.detections = null;
    } else if (!isTelemetryDetections(record.detections)) {
      return null;
    } else {
      payload.detections = record.detections;
    }
  }
  if (record.grasp === undefined) {
    return payload;
  }
  if (record.grasp === null) {
    payload.grasp = null;
    return payload;
  }
  if (!isGraspObservation(record.grasp)) {
    return null;
  }
  payload.grasp = record.grasp;
  return payload;
}

/** 키 부재와 JSON null 은 둘 다 absent. */
export function graspQueryStatus(
  grasp: GraspObservation | null | undefined,
): GraspQueryStatus {
  if (grasp == null) {
    return "absent";
  }
  return grasp.status;
}

/**
 * WS `GraspObservation` 빈 칸 문구. `describeQuery`(CandidateQuery) 를 쓰지 않는다.
 * 그 함수의 notAsked 와 이 칸의 absent 를 한 말로 합치면 안 된다.
 */
export function describeGraspObservation(
  grasp: GraspObservation | null | undefined,
): string {
  if (graspQueryStatus(grasp) === "empty") {
    return "파지 후보가 없습니다 — 조회했고 서버가 0개를 답했습니다.";
  }
  return "아직 파지 결과가 없습니다.";
}

const GRASP_ERROR_COPY: Record<Exclude<GraspErrorCode, "">, string> = {
  no_feasible_candidate: "파지 후보가 없습니다.",
  missing_detection_id: "후보에 검출 id가 없습니다.",
  attempt_budget_exhausted: "시도 횟수를 모두 썼습니다.",
  empty_gripper_after_lift: "들어올린 뒤 그리퍼가 물건을 쥐고 있지 않습니다.",
  width_mismatch: "계획한 개구폭과 관측한 개구폭이 다릅니다.",
  verify_stale: "들어올린 뒤 관측이 오래되어 판정에 쓰지 않습니다.",
};

/**
 * WS `last_error_code` 배너.
 * `no_feasible_candidate` 만 비전 `last_error_message` 를 보여 준다.
 * 다른 코드는 서버 문장으로 폴백하지 않는다.
 */
export function describeGraspErrorCode(code: string, message?: string): string {
  if (code === "no_feasible_candidate") {
    const detail = message?.trim() ?? "";
    if (detail !== "") {
      return detail;
    }
  }
  for (const known of GRASP_ERROR_CODES) {
    if (known === code) {
      return GRASP_ERROR_COPY[known];
    }
  }
  return code;
}

export function formatObservedDetections(observed: TelemetryDetections | null | undefined): string {
  if (observed == null) {
    return "없음";
  }
  const count = observed.detections.length;
  if (count === 0) {
    return `${observed.source_model} · 0건`;
  }
  const labels = observed.detections.map((item) => item.label).join(", ");
  return `${observed.source_model} · ${count}건 (${labels})`;
}

/**
 * Copy next to the MJPEG frame. Boxes are WS `detections`, never pixels in
 * `/stream/{slug}`. `null` is 미관측, `[]` is a real empty model view.
 */
export function detectionOverlayStatus(
  observed: TelemetryDetections | null | undefined,
  wsState?: TelemetryConnectionState,
): string {
  if (observed != null) {
    if (observed.detections.length === 0) {
      return `${observed.source_model} · 0건`;
    }
    return `${observed.source_model} · ${observed.detections.length}건`;
  }
  if (wsState !== undefined && wsState !== "connected") {
    return "미관측 · 상자는 스트림이 아니라 관측 소켓 — 소켓이 끊김";
  }
  return "미관측 · 상자는 스트림이 아니라 관측 소켓";
}

function isRuntimeSnapshot(value: unknown): value is RuntimeSnapshot {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const runtime = value as Record<string, unknown>;
  return typeof runtime.status === "string" && typeof runtime.revision === "number";
}

function isRobotSnapshot(value: unknown): value is RobotSnapshot {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const robot = value as Record<string, unknown>;
  return (
    typeof robot.link === "string" &&
    typeof robot.motion === "string" &&
    typeof robot.revision === "number" &&
    typeof robot.detail === "string"
  );
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isTelemetryPoint(value: unknown): value is TelemetryPoint {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const point = value as Record<string, unknown>;
  return isFiniteNumber(point.x) && isFiniteNumber(point.y) && isFiniteNumber(point.z);
}

function isTelemetryDetection(value: unknown): value is TelemetryDetection {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const item = value as Record<string, unknown>;
  if (
    typeof item.detection_id !== "string" ||
    item.detection_id.length < 1 ||
    typeof item.label !== "string" ||
    item.label.length < 1 ||
    !isFiniteNumber(item.confidence) ||
    !isFiniteNumber(item.x) ||
    !isFiniteNumber(item.y) ||
    !isFiniteNumber(item.width) ||
    !isFiniteNumber(item.height) ||
    typeof item.has_position !== "boolean"
  ) {
    return false;
  }
  if (item.has_position) {
    return isTelemetryPoint(item.position);
  }
  return true;
}

function isTelemetryHeader(value: unknown): boolean {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const header = value as Record<string, unknown>;
  if (typeof header.frame_id !== "string") {
    return false;
  }
  if (header.stamp === null || typeof header.stamp !== "object") {
    return false;
  }
  const stamp = header.stamp as Record<string, unknown>;
  return isFiniteNumber(stamp.sec) && isFiniteNumber(stamp.nanosec);
}

function isTelemetryDetections(value: unknown): value is TelemetryDetections {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const observed = value as Record<string, unknown>;
  if (
    !isTelemetryHeader(observed.header) ||
    typeof observed.source_model !== "string" ||
    observed.source_model.length < 1 ||
    typeof observed.model_version !== "string" ||
    observed.model_version.length < 1 ||
    !Array.isArray(observed.detections)
  ) {
    return false;
  }
  return observed.detections.every(isTelemetryDetection);
}

const FORBIDDEN_COORDINATE_KEYS = [
  "pose",
  "position",
  "posx",
  "position_m",
  "orientation",
  "x",
  "y",
  "z",
] as const;

function hasForbiddenCoordinateKeys(record: object): boolean {
  return FORBIDDEN_COORDINATE_KEYS.some((key) =>
    Object.prototype.hasOwnProperty.call(record, key),
  );
}

function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function isGraspChosen(value: unknown): value is GraspChosen {
  if (value === null || typeof value !== "object") {
    return false;
  }
  if (hasForbiddenCoordinateKeys(value)) {
    return false;
  }
  if (Object.prototype.hasOwnProperty.call(value, "width")) {
    return false;
  }
  const chosen = value as Record<string, unknown>;
  if (
    typeof chosen.detection_id !== "string" ||
    chosen.detection_id.length < 1 ||
    typeof chosen.label !== "string" ||
    typeof chosen.strategy !== "string" ||
    typeof chosen.semantic_part !== "string" ||
    !isFiniteNumber(chosen.width_m) ||
    chosen.width_m < 0 ||
    !isFiniteNumber(chosen.quality) ||
    chosen.quality < 0 ||
    chosen.quality > 1
  ) {
    return false;
  }
  return true;
}

function isGraspObservation(value: unknown): value is GraspObservation {
  if (value === null || typeof value !== "object") {
    return false;
  }
  if (hasForbiddenCoordinateKeys(value)) {
    return false;
  }
  const grasp = value as Record<string, unknown>;
  if (
    typeof grasp.status !== "string" ||
    !(GRASP_QUERY_STATUSES as readonly string[]).includes(grasp.status) ||
    !isNonNegativeInteger(grasp.attempt) ||
    !isNonNegativeInteger(grasp.attempt_budget) ||
    grasp.force_n === undefined ||
    (grasp.force_n !== null && !isFiniteNumber(grasp.force_n)) ||
    typeof grasp.last_error_code !== "string" ||
    typeof grasp.last_error_message !== "string"
  ) {
    return false;
  }
  if (grasp.chosen === null) {
    return true;
  }
  return isGraspChosen(grasp.chosen);
}
