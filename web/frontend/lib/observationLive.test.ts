import { describe, expect, it } from "vitest";

import { observationLiveRows, type HealthProbe } from "./observationLive";
import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";
import type { TelemetryDetections } from "./telemetry";

const robot: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  robot_state: 1,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: "2026-09-10T08:00:00.000Z",
  revision: 1,
  detail: "",
};

const runtime: RuntimeSnapshot = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 1,
};

const detections: TelemetryDetections = {
  header: { stamp: { sec: 17, nanosec: 5 }, frame_id: "camera" },
  source_model: "yolo26n",
  model_version: "test",
  detections: [],
};

function rows(over: Partial<Parameters<typeof observationLiveRows>[0]> = {}) {
  return observationLiveRows({
    health: { status: "up" },
    wsState: "connected",
    detections,
    robot,
    runtime,
    hasEnvelope: true,
    ...over,
  });
}

function byId(health: HealthProbe = { status: "up" }) {
  return Object.fromEntries(rows({ health }).map((row) => [row.id, row]));
}

describe("observationLiveRows", () => {
  it("클릭 잡기 토픽을 적되 발행자 수·노드 이름을 지어내지 않는다", () => {
    const ids = rows().map((row) => row.id);
    expect(ids).toEqual([
      "web-api",
      "bringup",
      "telemetry",
      "detections",
      "joints",
      "robot",
      "runtime",
      "onrobot-status",
      "onrobot-joints",
      "gripper-joints",
      "color-raw",
      "aligned-depth",
      "depth-rect",
      "camera-info",
      "tf",
    ]);
    expect(ids.join(" ")).not.toContain("detection_node");
    expect(byId()["detections"]?.label).toBe("/rokey/detections");
    expect(byId()["onrobot-status"]?.kind).toBe("unwired");
    expect(byId()["onrobot-status"]?.detail).toContain("웹 계약 없음");
    expect(byId()["web-api"]?.source).toBe("GET /api/health");
    expect(byId()["bringup"]?.kind).toBe("unread");
    expect(byId()["bringup"]?.source).toBe("GET /api/bringup");
  });

  it("detections null 은 미관측이지 노드 끊김이 아니다", () => {
    const detectionsRow = rows({ detections: null }).find((row) => row.id === "detections");
    expect(detectionsRow?.kind).toBe("absent");
    expect(detectionsRow?.detail).toBe("미관측");
    expect(detectionsRow?.kind).not.toBe("down");
  });

  it("joints_deg null 은 미관측이고 발행자 0으로 읽지 않는다", () => {
    const joints = rows().find((row) => row.id === "joints");
    expect(joints?.kind).toBe("absent");
    expect(joints?.detail).toBe("joints_deg null");
    const live = rows({
      robot: { ...robot, joints_deg: [0, 0, 0, 0, 0, 0] },
    }).find((row) => row.id === "joints");
    expect(live?.kind).toBe("up");
    expect(live?.detail).toBe("6축 수신");
  });

  it("robot.link stale 을 연결됨과 같은 칸에 두지 않는다", () => {
    expect(rows({ robot: { ...robot, link: "stale" } }).find((row) => row.id === "robot")?.kind).toBe(
      "stale",
    );
  });

  it("봉투가 없으면 검출·관절·로봇·런타임을 확인 전으로 둔다", () => {
    const empty = rows({
      health: { status: "unread" },
      wsState: "connecting",
      detections: undefined,
      robot: undefined,
      runtime: undefined,
      hasEnvelope: false,
    });
    expect(empty.find((row) => row.id === "web-api")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "telemetry")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "detections")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "joints")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "robot")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "runtime")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "bringup")?.kind).toBe("unread");
    expect(empty.find((row) => row.id === "tf")?.kind).toBe("unwired");
  });

  it("런타임 failed 만 끊김으로 읽고 idle 은 수신이다", () => {
    expect(byId()["runtime"]?.kind).toBe("up");
    expect(byId()["runtime"]?.detail).toBe("idle");
    expect(rows({ runtime: { ...runtime, status: "failed" } }).find((row) => row.id === "runtime")?.kind).toBe(
      "down",
    );
  });

  it("GET /api/bringup 관측을 칸에 두고 last POST로 올리지 않는다", () => {
    const host = rows({
      bringup: {
        status: "ok",
        snapshot: {
          running: true,
          managed: false,
          container_running: null,
          detail: "host bringup is answering",
        },
      },
    }).find((row) => row.id === "bringup");
    expect(host?.kind).toBe("up");
    expect(host?.detail).toContain("호스트");
    const stopped = rows({
      bringup: {
        status: "ok",
        snapshot: {
          running: false,
          managed: true,
          container_running: false,
          detail: "compose robot-driver is stopped",
        },
      },
    }).find((row) => row.id === "bringup");
    expect(stopped?.kind).toBe("down");
    expect(stopped?.detail).toContain("정지");
  });
});
