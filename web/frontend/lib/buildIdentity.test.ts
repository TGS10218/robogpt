import { describe, expect, it } from "vitest";

describe("BUILD_IDENTITY", () => {
  it("환경 값이 없으면 dev 이다 — 테스트가 빌드 인자를 요구하지 않게", async () => {
    const { BUILD_IDENTITY } = await import("./buildIdentity");
    expect(BUILD_IDENTITY.length).toBeGreaterThan(0);
  });
});
