import { describe, expect, it } from "vitest";

import { enabledCommands, isCommandEnabled, ROBOT_COMMAND_ALLOWLIST } from "./commandGate";
import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";

const idle: RuntimeSnapshot = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 0,
};

const connected: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 1,
  detail: "",
};

describe("isCommandEnabled", () => {
  it("locks every other command until both snapshots exist", () => {
    expect(isCommandEnabled(null, null, "home")).toBe(false);
    expect(isCommandEnabled(idle, null, "stop")).toBe(false);
    expect(isCommandEnabled(null, connected, "jog")).toBe(false);
  });

  it("keeps the estop live when the snapshots are missing", () => {
    // Missing snapshots mean /api/robot or /api/runtime did not answer — a
    // web-api restart looks exactly like this. The backend policy returns
    // before any check for emergency_stop, so the button must not be the one
    // thing that disagrees; that would drop a stop tier while the system looks
    // broken. Before this, `enabledCommands(null, null)` returned [].
    expect(enabledCommands(null, null)).toEqual(["emergency_stop"]);
    expect(isCommandEnabled(null, null, "emergency_stop")).toBe(true);
    expect(isCommandEnabled(idle, null, "emergency_stop")).toBe(true);
    expect(isCommandEnabled(null, connected, "emergency_stop")).toBe(true);
  });

  it.each(["stale", "disconnected", "error"] as const)(
    "leaves only the estop when the link is %s",
    (link) => {
      expect(enabledCommands(idle, { ...connected, link })).toEqual(["emergency_stop"]);
    },
  );

  it("follows RobotControlPolicy: estop always, stop when connected, home/jog when idle", () => {
    expect(enabledCommands(idle, connected).sort()).toEqual([...ROBOT_COMMAND_ALLOWLIST].sort());
    expect(isCommandEnabled(idle, connected, "home")).toBe(true);
    expect(isCommandEnabled(idle, connected, "gripper_open")).toBe(true);
    expect(isCommandEnabled(idle, { ...connected, link: "disconnected" }, "home")).toBe(false);
    expect(isCommandEnabled(idle, { ...connected, link: "disconnected" }, "emergency_stop")).toBe(
      true,
    );
    expect(isCommandEnabled({ ...idle, status: "running" }, connected, "home")).toBe(false);
    expect(isCommandEnabled({ ...idle, status: "running" }, connected, "gripper_open")).toBe(false);
    expect(isCommandEnabled({ ...idle, status: "failed" }, connected, "gripper_open")).toBe(true);
    expect(isCommandEnabled({ ...idle, status: "running" }, connected, "stop")).toBe(true);
    expect(isCommandEnabled(idle, { ...connected, motion: "moving" }, "jog")).toBe(false);
    expect(isCommandEnabled(idle, { ...connected, motion: "moving" }, "gripper_open")).toBe(true);
    expect(isCommandEnabled(idle, connected, "home", { conflictLock: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "emergency_stop", { conflictLock: true })).toBe(true);
  });

  it("locks home, jog, and stop while teaching is unacked, and keeps emergency_stop and gripper open", () => {
    expect(enabledCommands(idle, connected, { teachingUnacked: true })).toEqual([
      "emergency_stop",
      "gripper_open",
    ]);
    expect(isCommandEnabled(idle, connected, "home", { teachingUnacked: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "jog", { teachingUnacked: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "stop", { teachingUnacked: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "gripper_open", { teachingUnacked: true })).toBe(true);
    expect(isCommandEnabled(idle, connected, "emergency_stop", { teachingUnacked: true })).toBe(
      true,
    );
    expect(isCommandEnabled(idle, connected, "home", { teachingUnacked: false })).toBe(true);
  });

  it("locks home, jog, and stop when telemetry is stale, and keeps emergency_stop", () => {
    expect(enabledCommands(idle, connected, { telemetryStale: true })).toEqual(["emergency_stop"]);
    expect(isCommandEnabled(idle, connected, "home", { telemetryStale: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "stop", { telemetryStale: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "gripper_open", { telemetryStale: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "emergency_stop", { telemetryStale: true })).toBe(
      true,
    );
  });

  it("locks motion when WS is down even if REST link is still connected", () => {
    expect(enabledCommands(idle, connected, { wsState: "disconnected" })).toEqual([
      "emergency_stop",
    ]);
    expect(isCommandEnabled(idle, connected, "home", { wsState: "disconnected" })).toBe(false);
    expect(isCommandEnabled(idle, connected, "jog", { wsState: "disconnected" })).toBe(false);
    expect(isCommandEnabled(idle, connected, "stop", { wsState: "disconnected" })).toBe(false);
    expect(isCommandEnabled(idle, connected, "emergency_stop", { wsState: "disconnected" })).toBe(
      true,
    );
    expect(isCommandEnabled(idle, connected, "home", { wsState: "error" })).toBe(false);
    expect(isCommandEnabled(idle, connected, "home", { wsState: "connected" })).toBe(true);
  });

  it("keeps stop and emergency_stop clickable while another request is in flight", () => {
    expect(isCommandEnabled(idle, connected, "home", { sending: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "jog", { sending: true })).toBe(false);
    expect(isCommandEnabled(idle, connected, "stop", { sending: true })).toBe(true);
    expect(isCommandEnabled(idle, connected, "gripper_open", { sending: true })).toBe(true);
    expect(isCommandEnabled(idle, connected, "emergency_stop", { sending: true })).toBe(true);
    expect(
      isCommandEnabled(idle, { ...connected, link: "disconnected" }, "stop", { sending: true }),
    ).toBe(false);
    expect(
      isCommandEnabled(idle, { ...connected, link: "disconnected" }, "emergency_stop", {
        sending: true,
      }),
    ).toBe(true);
  });
});
