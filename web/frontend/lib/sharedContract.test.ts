/**
 * 아키텍트가 박은 `shared/types.ts` 를 프론트가 그대로 쓰는지 잠근다.
 * 필드를 여기서 발명하지 않는다.
 */

import { describe, expect, it } from "vitest";

import {
  API,
  MOTION_PROFILES,
  ROBOT_COMMAND_KINDS,
  type GraspChosen,
  type PickAndPlaceRequest,
  type TelemetryPayload,
} from "@shared/types";
import {
  COMMAND_DISPATCH,
  TELEMETRY_CLOSE_POLICY_VIOLATION,
  TELEMETRY_DISCONNECT_POLICY,
  TELEMETRY_HZ,
} from "@shared/bridge-types";

import { DIALOG_TURNS_PATH } from "./dialogTurn";
import { PICK_AND_PLACE_PATH } from "./pickPlace";
import { SCAN_3D_MAP_PATH } from "./scan3dMap";
import { TELEMETRY_PATH } from "./telemetry";

describe("shared wire contract (frontend)", () => {
  it("uses the architect path table", () => {
    expect(API.pickAndPlace).toBe("/api/tasks/pick_and_place");
    expect(PICK_AND_PLACE_PATH).toBe(API.pickAndPlace);
    expect(API.telemetryWs).toBe("/api/ws/telemetry");
    expect(TELEMETRY_PATH).toBe(API.telemetryWs);
    expect(API.dialogTurns).toBe("/api/dialog/turns");
    expect(DIALOG_TURNS_PATH).toBe(API.dialogTurns);
    expect(API.dialogConversations).toBe("/api/dialog/conversations");
    expect(API.bringup).toBe("/api/bringup");
    expect(API.scan3dMap).toBe("/api/tasks/scan_3d_map");
    expect(SCAN_3D_MAP_PATH).toBe(API.scan3dMap);
    expect(COMMAND_DISPATCH.scan3dMapPath).toBe(API.scan3dMap);
    expect(API).not.toHaveProperty("chatAgent");
    expect(API).not.toHaveProperty("snapshots");
    expect(Object.values(API)).not.toContain("/api/chat/agent");
    expect(Object.values(API)).not.toContain("/api/snapshots");
  });

  it("does not invent command kinds", () => {
    expect(ROBOT_COMMAND_KINDS).toEqual([
      "home",
      "jog",
      "stop",
      "gripper_open",
      "emergency_stop",
    ]);
  });

  it("follows the ROS-web bridge disconnect and compose contract", () => {
    expect(TELEMETRY_HZ).toBe(2);
    expect(TELEMETRY_CLOSE_POLICY_VIOLATION).toBe(1008);
    expect(TELEMETRY_DISCONNECT_POLICY.replayLastCommandOnReconnect).toBe(false);
    expect(TELEMETRY_DISCONNECT_POLICY.serverSendsEmergencyStop).toBe(false);
    expect(API.telemetryWs).not.toContain("8765");
  });

  it("PickAndPlaceRequest may omit motion_profile (safe default)", () => {
    const request: PickAndPlaceRequest = { detection_id: "17.000000005:0" };
    expect(Object.keys(request)).toEqual(["detection_id"]);
    expect(MOTION_PROFILES).toEqual(["safe", "fly_in"]);
  });

  it("GraspChosen uses width_m and has no pose", () => {
    const chosen: GraspChosen = {
      detection_id: "17.000000005:0",
      label: "pliers",
      strategy: "geometry-1d-pca-rg2",
      width_m: 0.0201,
      quality: 1,
      semantic_part: "",
    };
    expect(Object.keys(chosen).sort()).toEqual(
      ["detection_id", "label", "quality", "semantic_part", "strategy", "width_m"].sort(),
    );
    expect(chosen).not.toHaveProperty("pose");
    expect(chosen).not.toHaveProperty("posx");
    expect(chosen).not.toHaveProperty("width");
  });

  it("TelemetryPayload detections null is 미관측, not an empty array", () => {
    const payload: TelemetryPayload = {
      revision: 1,
      runtime: { status: "idle", task_id: null, step: null, message: "", revision: 1 },
      robot: {
        link: "connected",
        motion: "idle",
        robot_state: 1,
        tcp_mm_deg: null,
        joints_deg: null,
        observed_at: null,
        revision: 1,
        detail: "",
      },
      detections: null,
    };
    expect(payload.detections).toBeNull();
    expect(Array.isArray(payload.detections)).toBe(false);
  });
});
