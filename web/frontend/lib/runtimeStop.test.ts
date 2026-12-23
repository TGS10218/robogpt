import { describe, expect, it } from "vitest";

import {
  describeStopOutcome,
  observedIdle,
  outcomeAfterRequest,
  outcomeFromObservation,
} from "./runtimeStop";
import type { RuntimeSnapshot } from "../types/control";

const T = { agingMs: 2_000, staleMs: 10_000 };
const NOW = Date.parse("2026-09-08T12:00:00.000Z");
const FRESH = "2026-09-08T11:59:59.000Z";
const FROZEN = "2026-09-07T21:36:00.000Z";

function runtime(status: string): RuntimeSnapshot {
  return { status, task_id: null, step: null, message: "", revision: 1 };
}

describe("observedIdle", () => {
  it("관측이 없으면 판정하지 않는다", () => {
    expect(observedIdle(null, FRESH, NOW, T)).toBeNull();
  });

  it("관측 시각을 못 읽으면 fresh 로 치지 않는다", () => {
    expect(observedIdle(runtime("idle"), null, NOW, T)).toBeNull();
  });

  it("stale 관측으로 idle 을 주장하지 않는다 — already_idle 과 갈리는 자리다", () => {
    expect(observedIdle(runtime("idle"), FROZEN, NOW, T)).toBeNull();
  });

  it("신선한 관측만 판정한다", () => {
    expect(observedIdle(runtime("idle"), FRESH, NOW, T)).toBe(true);
    expect(observedIdle(runtime("running"), FRESH, NOW, T)).toBe(false);
  });
});

describe("outcomeAfterRequest", () => {
  it("요청이 실패하면 failed", () => {
    expect(outcomeAfterRequest(false, true)).toBe("failed");
  });

  it("이미 idle 로 관측됐으면 성공(멱등)", () => {
    expect(outcomeAfterRequest(true, true)).toBe("already_idle");
  });

  it("응답 200 만으로 stopped 를 주지 않는다 — home 이 0.013초에 ok 를 낸 적이 있다", () => {
    expect(outcomeAfterRequest(true, false)).toBe("pending");
  });

  it("관측이 불명이면 already_idle 이 아니라 제어 상태 불명", () => {
    expect(outcomeAfterRequest(true, null)).toBe("unknown_control_state");
  });
});

describe("outcomeFromObservation", () => {
  it("관측이 idle 로 바뀌어야 stopped 가 된다", () => {
    expect(outcomeFromObservation("pending", true)).toBe("stopped");
    expect(outcomeFromObservation("pending", false)).toBe("pending");
  });

  it("pending 중 관측을 잃으면 제어 상태 불명으로 간다", () => {
    expect(outcomeFromObservation("pending", null)).toBe("unknown_control_state");
  });

  it("이미 확정된 결과는 덮어쓰지 않는다", () => {
    expect(outcomeFromObservation("failed", true)).toBe("failed");
    expect(outcomeFromObservation("already_idle", false)).toBe("already_idle");
  });
});

describe("describeStopOutcome", () => {
  it("성공 둘만 settled 다", () => {
    expect(describeStopOutcome("stopped").settled).toBe(true);
    expect(describeStopOutcome("already_idle").settled).toBe(true);
  });

  it("실패와 불명은 화면을 평상 상태로 되돌리지 않는다", () => {
    for (const outcome of ["failed", "unknown_control_state", "pending"] as const) {
      expect(describeStopOutcome(outcome).settled).toBe(false);
      expect(describeStopOutcome(outcome).action).not.toBeNull();
    }
  });

  it("불명과 실패는 빨간 물리 버튼을 안내한다", () => {
    expect(describeStopOutcome("unknown_control_state").action).toContain("물리 버튼");
    expect(describeStopOutcome("failed").action).toContain("물리 버튼");
  });
});
