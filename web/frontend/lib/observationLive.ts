import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";
import { STREAM } from "@shared/types";
import {
  formatContainerRunning,
  formatLinkRunning,
  formatManaged,
  type BringupProbe,
} from "./bringup";
import { formatObservedDetections, type TelemetryConnectionState, type TelemetryDetections } from "./telemetry";

export const OBSERVATION_LIVE_KINDS = [
  "up",
  "down",
  "stale",
  "absent",
  "unread",
  "unwired",
] as const;
export type ObservationLiveKind = (typeof OBSERVATION_LIVE_KINDS)[number];

export interface ObservationLiveRow {
  id: string;
  label: string;
  kind: ObservationLiveKind;
  detail: string;
  source: string;
}

export type HealthProbe =
  | { status: "unread" }
  | { status: "up" }
  | { status: "down"; detail: string };

const WS_KIND: Record<TelemetryConnectionState, ObservationLiveKind> = {
  connected: "up",
  connecting: "unread",
  disconnected: "down",
  error: "down",
};

const LINK_KIND: Record<string, ObservationLiveKind> = {
  connected: "up",
  stale: "stale",
  disconnected: "down",
  error: "down",
};

/**
 * 클릭 잡기에 필요한 토픽. 웹 DTO 가 없는 것은 kind=unwired.
 * 발행자 수·Hz 는 호스트 `ros2 topic` 이지 이 표가 아니다.
 */
const UNWIRED_TOPICS: readonly ObservationLiveRow[] = [
  {
    id: "onrobot-status",
    label: "/onrobot/status",
    kind: "unwired",
    detail: "웹 계약 없음 · 그리퍼 판정 구멍",
    source: "없음. 호스트 발행자 0이면 웹이 아니라 노드가 안 뜬 것",
  },
  {
    id: "onrobot-joints",
    label: "/onrobot_joint_states",
    kind: "unwired",
    detail: "웹 계약 없음",
    source: "없음",
  },
  {
    id: "gripper-joints",
    label: "/gripper_joint_states",
    kind: "unwired",
    detail: "웹 계약 없음",
    source: "없음",
  },
  {
    id: "color-raw",
    label: "/camera/.../color/image_raw",
    kind: "unwired",
    detail: `웹은 ${STREAM.colorTopic} MJPEG`,
    source: "GET /stream · Hz 없음",
  },
  {
    id: "aligned-depth",
    label: "/camera/.../aligned_depth_to_color/image_raw",
    kind: "unwired",
    detail: "비전 노드만 · 웹 DTO 없음",
    source: "없음",
  },
  {
    id: "depth-rect",
    label: "/camera/.../depth/image_rect_raw",
    kind: "unwired",
    detail: "웹 계약 없음",
    source: "없음",
  },
  {
    id: "camera-info",
    label: "camera_info",
    kind: "unwired",
    detail: "웹 계약 없음",
    source: "없음",
  },
  {
    id: "tf",
    label: "/tf",
    kind: "unwired",
    detail: "worker 가 stamp 로 조회 · 웹 DTO 없음",
    source: "없음",
  },
];

/**
 * WS·HTTP 관측으로 생존 칸을 만든다. `ros2 node list`·토픽 Hz 가 아니다.
 * 브링업 칸은 GET /api/bringup 이지 last POST가 아니다.
 */
export function observationLiveRows(input: {
  health: HealthProbe;
  bringup?: BringupProbe;
  wsState: TelemetryConnectionState;
  detections: TelemetryDetections | null | undefined;
  robot: RobotSnapshot | null | undefined;
  runtime: RuntimeSnapshot | null | undefined;
  hasEnvelope: boolean;
}): ObservationLiveRow[] {
  return [
    healthRow(input.health),
    bringupRow(input.bringup ?? { status: "unread" }),
    {
      id: "telemetry",
      label: "관측 소켓",
      kind: WS_KIND[input.wsState],
      detail: input.wsState,
      source: "WS /api/ws/telemetry",
    },
    detectionsRow(input.hasEnvelope, input.detections),
    jointsRow(input.hasEnvelope, input.robot),
    robotRow(input.hasEnvelope, input.robot),
    runtimeRow(input.hasEnvelope, input.runtime),
    ...UNWIRED_TOPICS,
  ];
}

function bringupRow(probe: BringupProbe): ObservationLiveRow {
  if (probe.status === "unread") {
    return {
      id: "bringup",
      label: "브링업",
      kind: "unread",
      detail: "확인 전",
      source: "GET /api/bringup",
    };
  }
  if (probe.status === "error") {
    return {
      id: "bringup",
      label: "브링업",
      kind: "down",
      detail: probe.detail,
      source: "GET /api/bringup",
    };
  }
  const { snapshot } = probe;
  const kind = snapshot.running ? "up" : snapshot.managed ? "down" : "down";
  return {
    id: "bringup",
    label: "브링업",
    kind,
    detail: `${formatLinkRunning(snapshot.running)} · ${formatManaged(snapshot.managed)} · robot-driver ${formatContainerRunning(snapshot.container_running)}`,
    source: "GET /api/bringup",
  };
}

function healthRow(health: HealthProbe): ObservationLiveRow {
  if (health.status === "unread") {
    return {
      id: "web-api",
      label: "웹 API",
      kind: "unread",
      detail: "확인 전",
      source: "GET /api/health",
    };
  }
  if (health.status === "up") {
    return {
      id: "web-api",
      label: "웹 API",
      kind: "up",
      detail: "ok",
      source: "GET /api/health",
    };
  }
  return {
    id: "web-api",
    label: "웹 API",
    kind: "down",
    detail: health.detail,
    source: "GET /api/health",
  };
}

function detectionsRow(
  hasEnvelope: boolean,
  detections: TelemetryDetections | null | undefined,
): ObservationLiveRow {
  if (!hasEnvelope) {
    return {
      id: "detections",
      label: "/rokey/detections",
      kind: "unread",
      detail: "봉투 없음",
      source: "WS detections · 발행자 수가 아님",
    };
  }
  if (detections == null) {
    return {
      id: "detections",
      label: "/rokey/detections",
      kind: "absent",
      detail: "미관측",
      source: "WS detections · 발행자 수가 아님",
    };
  }
  return {
    id: "detections",
    label: "/rokey/detections",
    kind: "up",
    detail: formatObservedDetections(detections),
    source: "WS detections · 발행자 수가 아님",
  };
}

function jointsRow(
  hasEnvelope: boolean,
  robot: RobotSnapshot | null | undefined,
): ObservationLiveRow {
  if (!hasEnvelope || robot == null) {
    return {
      id: "joints",
      label: "/dsr01/joint_states",
      kind: "unread",
      detail: "봉투 없음",
      source: "WS robot.joints_deg · 발행자 수가 아님",
    };
  }
  if (robot.joints_deg == null) {
    return {
      id: "joints",
      label: "/dsr01/joint_states",
      kind: robot.link === "stale" ? "stale" : "absent",
      detail: "joints_deg null",
      source: "WS robot.joints_deg · 발행자 수가 아님",
    };
  }
  return {
    id: "joints",
    label: "/dsr01/joint_states",
    kind: LINK_KIND[robot.link] ?? "up",
    detail: robot.link === "connected" ? "6축 수신" : robot.link,
    source: "WS robot.joints_deg · 발행자 수가 아님",
  };
}

function robotRow(hasEnvelope: boolean, robot: RobotSnapshot | null | undefined): ObservationLiveRow {
  if (!hasEnvelope || robot == null) {
    return {
      id: "robot",
      label: "로봇 링크",
      kind: "unread",
      detail: "봉투 없음",
      source: "WS robot.link",
    };
  }
  return {
    id: "robot",
    label: "로봇 링크",
    kind: LINK_KIND[robot.link] ?? "unread",
    detail: robot.link,
    source: "WS robot.link",
  };
}

function runtimeRow(
  hasEnvelope: boolean,
  runtime: RuntimeSnapshot | null | undefined,
): ObservationLiveRow {
  if (!hasEnvelope || runtime == null) {
    return {
      id: "runtime",
      label: "런타임",
      kind: "unread",
      detail: "봉투 없음",
      source: "WS runtime.status",
    };
  }
  return {
    id: "runtime",
    label: "런타임",
    kind: runtime.status === "failed" ? "down" : "up",
    detail: runtime.status,
    source: "WS runtime.status",
  };
}
