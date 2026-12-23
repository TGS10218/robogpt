import { ROBOT_COMMAND_KINDS, type RobotCommandKind } from "../types/control";
import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";
import type { TelemetryConnectionState } from "./telemetry";

export const ROBOT_COMMAND_ALLOWLIST: RobotCommandKind[] = [...ROBOT_COMMAND_KINDS];

/**
 * Mirror of `RobotControlPolicy.validate` — every other button stays off until
 * both snapshots exist.
 *
 * `emergency_stop` is enabled first and unconditionally, because the backend
 * policy returns before any check for it. Missing snapshots mean the browser
 * could not read `/api/robot` or `/api/runtime` — a web-api restart does it —
 * and that is when someone reaches for stop, not when they should be told they
 * cannot. Locking it there would remove one of the three stop tiers exactly
 * while the system looks broken.
 */
export function enabledCommands(
  runtime: RuntimeSnapshot | null,
  robot: RobotSnapshot | null,
  options: {
    teachingUnacked?: boolean;
    telemetryStale?: boolean;
    wsState?: TelemetryConnectionState;
  } = {},
): RobotCommandKind[] {
  const enabled: RobotCommandKind[] = ["emergency_stop"];
  // 콕핏 알람 미확인이면 팔 모션을 보내지 않습니다. 강제 정지와 그리퍼
  // 열기는 남깁니다. 열기는 팔 모션이 아니라서, 연결만 보이면 직접교시
  // 중에도 둡니다. 진행 중인 파지(`running`)만 막습니다.
  if (options.telemetryStale === true) {
    return enabled;
  }
  if (options.wsState !== undefined && options.wsState !== "connected") {
    return enabled;
  }
  if (runtime === null || robot === null) {
    return enabled;
  }
  // `stale` is not split out here: it is `!== "connected"` too, and the button
  // set is the same either way. The backend is what tells them apart, with 503
  // `telemetry_stale` against `robot_unavailable`.
  if (robot.link !== "connected") {
    return enabled;
  }
  if (runtime.status !== "running") {
    enabled.push("gripper_open");
  }
  if (options.teachingUnacked === true) {
    return enabled;
  }
  enabled.push("stop");
  if (runtime.status === "idle" && robot.motion !== "moving") {
    enabled.push("home", "jog");
  }
  return enabled;
}

export function isCommandEnabled(
  runtime: RuntimeSnapshot | null,
  robot: RobotSnapshot | null,
  kind: RobotCommandKind,
  options: {
    sending?: boolean;
    conflictLock?: boolean;
    teachingUnacked?: boolean;
    telemetryStale?: boolean;
    wsState?: TelemetryConnectionState;
  } = {},
): boolean {
  // A home/jog request in flight must not lock the two ways to halt the arm
  // (inbox/주제/robot-stop-미동작/P1대비-원인.md §3, 최소 방향 ⑤).
  if (
    options.sending === true &&
    kind !== "stop" &&
    kind !== "emergency_stop" &&
    kind !== "gripper_open"
  ) {
    return false;
  }
  if (kind !== "emergency_stop" && options.conflictLock === true) {
    return false;
  }
  return enabledCommands(runtime, robot, {
    teachingUnacked: options.teachingUnacked,
    telemetryStale: options.telemetryStale,
    wsState: options.wsState,
  }).includes(kind);
}
