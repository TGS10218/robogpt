import { describe, expect, it } from "vitest";

import type { RobotSnapshot } from "../types/control";
import {
  ROBOT_STATE_TEACHING,
  acknowledgedAfterObservation,
  anyTeaching,
  isTeaching,
  teachingBlocksMotion,
} from "./teachingGate";

const base: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 1,
  detail: "",
};

describe("isTeaching", () => {
  it("robot_state 4 만 교시로 본다", () => {
    expect(isTeaching({ ...base, robot_state: ROBOT_STATE_TEACHING })).toBe(true);
    expect(isTeaching({ ...base, robot_state: 1 })).toBe(false);
    expect(isTeaching({ ...base, robot_state: 0 })).toBe(false);
    expect(isTeaching({ ...base, robot_state: 6 })).toBe(false);
  });

  it("못 읽은 값과 스냅샷 없음을 교시로 승격하지 않는다", () => {
    expect(isTeaching(null)).toBe(false);
    expect(isTeaching(undefined)).toBe(false);
    expect(isTeaching({ ...base, robot_state: null })).toBe(false);
  });
});

describe("anyTeaching", () => {
  it("한쪽만 4 여도 교시이다 — 폴링본과 푸시본을 평균내지 않는다", () => {
    expect(anyTeaching({ ...base, robot_state: 1 }, { ...base, robot_state: 4 })).toBe(true);
    expect(anyTeaching({ ...base, robot_state: 1 }, { ...base, robot_state: 1 })).toBe(false);
    expect(anyTeaching(null, undefined, { ...base, robot_state: 4 })).toBe(true);
  });
});

describe("acknowledgedAfterObservation", () => {
  it("교시가 끝나면 확인을 버린다", () => {
    expect(acknowledgedAfterObservation(false, true)).toBe(false);
    expect(acknowledgedAfterObservation(true, true)).toBe(true);
    expect(acknowledgedAfterObservation(true, false)).toBe(false);
  });
});

describe("teachingBlocksMotion", () => {
  it("확인 전에만 모션을 잠근다", () => {
    expect(teachingBlocksMotion(true, false)).toBe(true);
    expect(teachingBlocksMotion(true, true)).toBe(false);
    expect(teachingBlocksMotion(false, false)).toBe(false);
    expect(teachingBlocksMotion(false, true)).toBe(false);
  });
});
