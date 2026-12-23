import { describe, expect, it } from "vitest";

import { APP_VERSION } from "./appVersion";

describe("APP_VERSION", () => {
  it("한 자리 소수 표기다 — 0.0 에서 시작해 0.1 씩 올린다", () => {
    expect(APP_VERSION).toMatch(/^\d+\.\d$/);
  });
});
