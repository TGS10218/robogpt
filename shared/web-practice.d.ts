/**
 * 웹 실습 1단계 와이어 타입. 정본은 docs/contracts/web-practice.md.
 * 이 파일과 문서가 갈리면 문서를 고칩니다. 런타임에서 import 하지 않습니다.
 */

export type DetectionId = string;
export type PickAndPlaceTaskId = string;

/** POST /api/tasks/pick_and_place 요청. 여기 없는 키를 두면 422. */
export interface PickAndPlaceRequest {
  detection_id: DetectionId;
  /** 생략 시 safe (SAFE_STEP). fly_in = CONTINUOUS_FLY_IN. */
  motion_profile?: "safe" | "fly_in";
}

/** HTTP 202. `ok` 필드 없음. 집힘이 아님. */
export interface PickAndPlaceAccepted {
  task_id: PickAndPlaceTaskId;
}

export type PickAndPlaceErrorCode =
  | "pnp_unwired"
  | "detection_unknown"
  | "detection_expired"
  | "pnp_busy";

export interface PickAndPlaceErrorBody {
  ok: false;
  code: PickAndPlaceErrorCode;
  message: string;
}

export type AuthKind = "required" | "unconfigured";

/** 401/503 인증 실패. `code` 없음. */
export interface AuthErrorBody {
  ok: false;
  auth: AuthKind;
  message: string;
}

export type RuntimeStatusJson = "idle" | "running" | "stopping" | "failed";

/**
 * STEP_ORDER 인덱스.
 * 0 plan, 1 approach, 2 descend, 3 grip, 4 lift,
 * 5 transfer, 6 release, 7 retract, 8 done.
 * 1단계는 0..4 와 8 만 성공 경로에서 보고한다.
 */
export type PickAndPlaceStepIndex = 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

export interface RuntimeSnapshotJson {
  status: RuntimeStatusJson;
  task_id: string | null;
  step: number | null;
  message: string;
  revision: number;
}

export type RobotLinkJson = "disconnected" | "connected" | "stale" | "error";
export type RobotMotionJson = "unknown" | "idle" | "moving" | "stopped";

export interface RobotSnapshotJson {
  link: RobotLinkJson;
  motion: RobotMotionJson;
  robot_state: number | null;
  tcp_mm_deg: [number, number, number, number, number, number] | null;
  joints_deg: [number, number, number, number, number, number] | null;
  observed_at: string | null;
  revision: number;
  detail: string;
}

export interface TelemetryPointJson {
  x: number;
  y: number;
  z: number;
}

export interface TelemetryDetectionJson {
  detection_id: DetectionId;
  label: string;
  confidence: number;
  x: number;
  y: number;
  width: number;
  height: number;
  has_position: boolean;
  /** has_position=false 이면 JSON 키 자체가 없다. */
  position?: TelemetryPointJson;
}

export interface TelemetryDetectionsJson {
  header: {
    stamp: { sec: number; nanosec: number };
    frame_id: string;
  };
  source_model: string;
  model_version: string;
  detections: TelemetryDetectionJson[];
}

export interface TelemetryMessageJson {
  revision: number;
  runtime: RuntimeSnapshotJson;
  robot: RobotSnapshotJson;
  detections: TelemetryDetectionsJson | null;
  /** 키 부재 또는 JSON null = absent. */
  grasp?: GraspObservationJson | null;
}

export type GraspQueryStatusJson = "absent" | "empty" | "ready";

export interface GraspChosenJson {
  detection_id: DetectionId;
  label: string;
  strategy: string;
  width_m: number;
  quality: number;
  semantic_part: string;
}

export interface GraspObservationJson {
  status: GraspQueryStatusJson;
  attempt: number;
  attempt_budget: number;
  force_n: number | null;
  last_error_code: string;
  last_error_message: string;
  chosen: GraspChosenJson | null;
}

export type RuntimeStopCode =
  | "stopped"
  | "already_idle"
  | "emergency_stop_failed"
  | "unmanaged_worker"
  | "worker_stop_failed"
  | "stop_timeout";

export interface RuntimeStopResponse {
  ok: boolean;
  code: RuntimeStopCode;
  message: string;
  worker_stopped: boolean;
  task_id: string | null;
  step: number | null;
}

export interface TelemetryAuthFrame {
  type: "auth";
  view_token?: string;
  operator_token?: string;
}
