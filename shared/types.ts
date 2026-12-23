/**
 * HTTP 관제 계약 — FE와 BE의 공통 SSOT.
 *
 * 여기 없는 필드·경로를 세션이 만들지 않습니다. 바꿔야 하면 이 파일과
 * `shared/openapi.yaml`을 고치자는 제안을 먼저 합니다.
 *
 * 출처: 기존 웹 관제 타입과 ADR 0004 결정 3. Prisma 스키마는 이 저장소의
 * 계약이 아닙니다.
 */

export const OPERATOR_TOKEN_HEADER = "X-Operator-Token";
export const VIEW_TOKEN_HEADER = "X-View-Token";

export const ROBOT_COMMAND_KINDS = [
  "home",
  "jog",
  "stop",
  "gripper_open",
  "emergency_stop",
] as const;

export type RobotCommandKind = (typeof ROBOT_COMMAND_KINDS)[number];

export const JOG_AXES = ["x", "y", "z", "rx", "ry", "rz"] as const;

export type JogAxis = (typeof JOG_AXES)[number];

export interface RobotCommandRequest {
  command_id: string;
  kind: RobotCommandKind;
  axis?: JogAxis;
  distance?: number;
  speed_ratio?: number;
}

export interface RobotCommandResponse {
  ok: true;
  command_id: string;
  message: string;
}

export const ROBOT_LINK_STATUSES = [
  "disconnected",
  "connected",
  "stale",
  "error",
] as const;

export type RobotLinkStatus = (typeof ROBOT_LINK_STATUSES)[number];

export const ROBOT_MOTION_STATUSES = [
  "unknown",
  "idle",
  "moving",
  "stopped",
] as const;

export type RobotMotionStatus = (typeof ROBOT_MOTION_STATUSES)[number];

export const RUNTIME_STATUSES = [
  "idle",
  "running",
  "stopping",
  "failed",
] as const;

export type RuntimeStatus = (typeof RUNTIME_STATUSES)[number];

export interface RobotSnapshot {
  link: RobotLinkStatus;
  motion: RobotMotionStatus;
  robot_state: number | null;
  tcp_mm_deg: [number, number, number, number, number, number] | null;
  joints_deg: [number, number, number, number, number, number] | null;
  observed_at: string | null;
  revision: number;
  detail: string;
}

export interface RuntimeSnapshot {
  status: RuntimeStatus;
  task_id: string | null;
  step: number | null;
  message: string;
  revision: number;
}

/** POST /api/runtime/stop `code`. HTTP 200 은 팔이 선 증거가 아님(ADR 0005). */
export const RUNTIME_STOP_CODES = [
  "stopped",
  "already_idle",
  "emergency_stop_failed",
  "unmanaged_worker",
  "worker_stop_failed",
  "stop_timeout",
] as const;

export type RuntimeStopCode = (typeof RUNTIME_STOP_CODES)[number];

/**
 * POST /api/robot/commands 거절 `code`.
 * `telemetry_stale` = 관측 캐시가 운영 한도를 넘김. 초 숫자는 이 파일이 정하지 않음
 * (`ROKEY_SNAPSHOT_STALE_AFTER_SECONDS`, 기본값 없음).
 */
export const CONTROL_ERROR_CODES = [
  "robot_unavailable",
  "telemetry_stale",
  "runtime_busy",
  "robot_moving",
  "command_failed",
  "motion_in_flight",
] as const;

export type ControlErrorCode = (typeof CONTROL_ERROR_CODES)[number];

export const PICK_AND_PLACE_ERROR_CODES = [
  "pnp_unwired",
  "detection_unknown",
  "detection_expired",
  "pnp_busy",
] as const;

export type PickAndPlaceErrorCode = (typeof PICK_AND_PLACE_ERROR_CODES)[number];

export type ReviewItemStatus =
  | "needs_review"
  | "needs_reconfirm"
  | "accepted"
  | "executed"
  | "rejected";

export type ReviewDecision = "approve" | "reject";

export interface ReviewQueueItem {
  item_id: string;
  status: ReviewItemStatus;
  command: RobotCommandRequest;
  source: string;
  summary: string;
  reasons: string[];
  created_at: string;
  updated_at: string;
  last_error: string | null;
  execution_message: string | null;
}

export interface ReviewQueueResponse {
  items: ReviewQueueItem[];
}

/** POST /api/review-queue. `source`는 클라이언트가 보내지 않습니다. */
export interface ReviewSubmitRequest {
  command: RobotCommandRequest;
  summary: string;
  reasons?: string[];
}

export interface ReviewSubmitResponse {
  ok: true;
  item: ReviewQueueItem;
}

export interface ReviewDecisionRequest {
  decision: ReviewDecision;
}

export interface ReviewDecisionResponse {
  ok: true;
  item: ReviewQueueItem;
}

export interface StoredRule {
  rule_id: string;
  kind: string;
  content: string;
  source: string;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface RulesResponse {
  rules: StoredRule[];
}

export interface StreamSessionResponse {
  ok: true;
  cookie: string;
  expires_at: string;
  max_age_seconds: number;
}

export interface HealthResponse {
  ok: true;
}

export interface ApiErrorBody {
  ok?: false;
  code?: string;
  message?: string;
  auth?: string;
  detail?: unknown;
}

export interface RuntimeStopResponse {
  ok: boolean;
  code: RuntimeStopCode;
  message: string;
  worker_stopped: boolean;
  task_id: string | null;
  step: number | null;
}

/**
 * POST /api/tasks/pick_and_place.
 * 좌표 없음. `chosen_by` 없음(서버가 OPERATOR를 박음).
 * `detection_id` 필수. `motion_profile` 생략 시 `"safe"` (SAFE_STEP).
 * `"fly_in"` 은 CONTINUOUS_FLY_IN — PRE_CLOSE 를 APPROACH 비행과 겹친다.
 */
export const MOTION_PROFILES = ["safe", "fly_in"] as const;

export type MotionProfile = (typeof MOTION_PROFILES)[number];

export type PickAndPlaceRequest = {
  detection_id: string;
  motion_profile?: MotionProfile;
};

export interface PickAndPlaceAccepted {
  task_id: string;
}

/**
 * POST /api/tasks/scan_3d_map.
 * Empty body. Extra keys 422. Progress is WS runtime, not this body.
 * `RuntimeSnapshot.step` stays a number (P&P STEP_ORDER). Scan progress is
 * `status` + `task_id` prefix `scan_3d_map:` + `message`.
 * In progress `message` is `scanning_3d_map`. Complete is
 * `3D 맵핑 완료 (N개 오브제 발견)` with observed N, not a guessed count.
 */
export type Scan3dMapRequest = Record<string, never>;

export interface Scan3dMapAccepted {
  task_id: string;
}

export interface TelemetryPoint {
  x: number;
  y: number;
  z: number;
}

export interface TelemetryDetection {
  detection_id: string;
  label: string;
  confidence: number;
  x: number;
  y: number;
  width: number;
  height: number;
  has_position: boolean;
  position?: TelemetryPoint;
}

export interface TelemetryDetections {
  header: { stamp: { sec: number; nanosec: number }; frame_id: string };
  source_model: string;
  model_version: string;
  detections: TelemetryDetection[];
}

export interface TelemetryAuthFrame {
  type: "auth";
  view_token?: string;
  operator_token?: string;
}

/**
 * WS 파지 근거. 좌표·pose·posx 없음.
 * `absent` = 아직 PLAN 전(키 부재와 같음). `empty` = PLAN 했고 후보 0.
 * `ready` = 이번 시도의 후보가 `chosen`에 있다.
 */
export const GRASP_QUERY_STATUSES = ["absent", "empty", "ready"] as const;
export type GraspQueryStatus = (typeof GRASP_QUERY_STATUSES)[number];

/**
 * `GraspObservation.last_error_code`. 빈 문자열은 오류 없음.
 * 새 HTTP 경로가 아니다. 장면·open-vocab 코드가 아니다.
 */
export const GRASP_ERROR_CODES = [
  "no_feasible_candidate",
  "missing_detection_id",
  "attempt_budget_exhausted",
  "empty_gripper_after_lift",
  "width_mismatch",
  "verify_stale",
] as const;
export type GraspErrorCode = (typeof GRASP_ERROR_CODES)[number] | "";

export interface GraspChosen {
  detection_id: string;
  label: string;
  strategy: string;
  /** RG2 필요 개구폭(m). Detection 박스 폭이 아님. */
  width_m: number;
  quality: number;
  /** 빈 문자열이면 화면은 행을 숨긴다. 프론트가 부위를 추론하지 않는다. */
  semantic_part: string;
}

export interface GraspObservation {
  status: GraspQueryStatus;
  /** 1부터. `absent`이면 0. */
  attempt: number;
  attempt_budget: number;
  /** 설정값. 유스케이스 미연결이면 null. */
  force_n: number | null;
  /** 없으면 "". FE는 message가 아니라 이 코드로 가른다. 분기는 GRASP_ERROR_CODES. */
  last_error_code: string;
  last_error_message: string;
  chosen: GraspChosen | null;
}

/** WS `/api/ws/telemetry` 푸시. 서버는 runtime·robot을 항상 넣습니다. */
export interface TelemetryPayload {
  revision: number;
  runtime: RuntimeSnapshot;
  robot: RobotSnapshot;
  detections: TelemetryDetections | null;
  /** 키 부재 또는 null = absent. 구 서버와 호환. */
  grasp?: GraspObservation | null;
}

/**
 * POST /api/dialog/turns.
 * 텍스트 한 턴. 오디오·detection_id·chosen_by·좌표 없음.
 * 이 응답으로 팔을 움직이지 않는다.
 */
export type DialogTurnRequest = { text: string };

export interface DialogIntentSlot {
  name: string;
  value: string;
}

export interface DialogTurnResponse {
  turn_id: string;
  transcript_id: string;
  text: string;
  intent_status: "accepted" | "needs_review";
  action: string;
  slots: DialogIntentSlot[];
  reasons: string[];
  confidence: number;
  review_item_id: string | null;
  assistant_text?: string;
}

export type BringupAction = "on" | "off";

export type BringupRequest = { action: BringupAction };

export interface BringupResponse {
  ok: true;
  action: BringupAction;
  message: string;
}

export interface BringupStatus {
  running: boolean;
  managed: boolean;
  container_running: boolean | null;
  detail: string;
}

export const BRINGUP_ERROR_CODES = [
  "bringup_not_managed",
  "bringup_host_owned",
  "bringup_already_up",
  "bringup_already_down",
  "runtime_busy",
  "robot_moving",
  "bringup_failed",
] as const;

export type BringupErrorCode = (typeof BRINGUP_ERROR_CODES)[number];

export type DialogLineRole = "operator" | "assistant";

export interface DialogConversationLine {
  id: string;
  role: DialogLineRole;
  text: string;
}

export interface DialogConversationItem {
  id: string;
  title: string;
  updated_at: number;
  lines: DialogConversationLine[];
}

export type DialogConversationsDocument = { conversations: DialogConversationItem[] };

export const API = {
  health: "/api/health",
  runtime: "/api/runtime",
  robot: "/api/robot",
  robotCommands: "/api/robot/commands",
  runtimeStop: "/api/runtime/stop",
  reviewQueue: "/api/review-queue",
  reviewDecision: "/api/review-queue/{item_id}/decision",
  rules: "/api/rules",
  streamSession: "/api/stream-session",
  telemetryWs: "/api/ws/telemetry",
  pickAndPlace: "/api/tasks/pick_and_place",
  scan3dMap: "/api/tasks/scan_3d_map",
  dialogTurns: "/api/dialog/turns",
  dialogConversations: "/api/dialog/conversations",
  bringup: "/api/bringup",
  deliveryStart: "/api/delivery/start",
  deliveryStatus: "/api/delivery/status",
} as const;

export interface DeliveryStartRequest {
  target_item: string;
}

export interface DeliveryStartResponse {
  ok: true;
  task_id: string;
  target_item: string;
  status: string;
}

export interface DeliveryStatusResponse {
  status: string;
  step: string;
  target_item: string;
  error_message?: string | null;
}

/**
 * 관측 평면 MJPEG. web-api 가 아니라 stream-gateway.
 * 쿼리 티켓 금지. 쿠키 Path=/stream.
 */
export const STREAM = {
  pathPrefix: "/stream",
  colorTopic: "/camera/camera/color/image_raw/compressed",
  cookieName: "rokey_stream",
  cookiePath: "/stream",
  healthz: "/healthz",
} as const;
