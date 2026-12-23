import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { opsErrorLabel, toOpsError } from "./opsError";

describe("opsError", () => {
  it("세 갈래가 서로 다른 이름을 가진다", () => {
    const labels = (["command", "observation", "stop"] as const).map(opsErrorLabel);
    expect(new Set(labels).size).toBe(3);
    expect(opsErrorLabel("stop")).toBe("정지 실패");
  });

  it("관측 실패는 「모른다」로 적는다 — 명령 실패와 뜻이 다르다", () => {
    expect(toOpsError("observation", new Error("x")).message).toContain("알 수 없");
  });

  it("정지 실패는 멈췄다고 가정하지 말라고 적는다", () => {
    expect(toOpsError("stop", new Error("x")).message).toContain("가정하지");
  });

  it("모든 갈래가 재시도 가능하다 — 정지는 특히", () => {
    expect(toOpsError("stop", new Error("x")).retryable).toBe(true);
  });

  it("ApiError 의 문구를 살린다", () => {
    const caught = new ApiError(503, { code: "telemetry_stale" }, "정지");
    expect(toOpsError("stop", caught).message).toContain("503");
  });
});
