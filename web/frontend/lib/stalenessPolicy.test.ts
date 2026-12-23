import { describe, expect, it } from "vitest";

import { ageLevel } from "./staleness";
import { LINK_STALE_TEXT, ROBOT_SNAPSHOT_THRESHOLDS } from "./stalenessPolicy";

const T = ROBOT_SNAPSHOT_THRESHOLDS;

describe("결정 큐 45 임계 (2026-09-08 임재범 전결)", () => {
  it("3초 · 10초다", () => {
    expect(T.agingMs).toBe(3_000);
    expect(T.staleMs).toBe(10_000);
  });

  it("스냅샷 10Hz 기준 3초는 30표본 연속 결손이다 — 정상 지터로는 안 난다", () => {
    const samplePeriodMs = 100;
    expect(T.agingMs / samplePeriodMs).toBe(30);
  });

  it("백엔드 ROKEY_SNAPSHOT_STALE_AFTER_SECONDS(3초)보다 먼저 울리지 않는다", () => {
    // 화면이 먼저 「지연」이라 하는데 link 는 「연결됨」이면 1초짜리 모순이 생긴다.
    // 같은 물음에 두 층이 다른 답을 내면 사람은 어느 쪽도 안 믿는다.
    const backendStaleAfterMs = 3_000;
    expect(T.agingMs).toBeGreaterThanOrEqual(backendStaleAfterMs);
  });

  it("10초 층은 백엔드 판정보다 뒤에 온다 — 다른 물음이고 더 강한 말이다", () => {
    expect(T.staleMs).toBeGreaterThan(T.agingMs);
  });

  it("경계에서 판정이 갈린다", () => {
    expect(ageLevel(2_999, T)).toBe("fresh");
    expect(ageLevel(3_000, T)).toBe("aging");
    expect(ageLevel(9_999, T)).toBe("aging");
    expect(ageLevel(10_000, T)).toBe("stale");
  });

  it("오늘 난 두 사고를 둘 다 stale 로 잡는다", () => {
    expect(ageLevel(8 * 60_000, T)).toBe("stale"); // 09-08 오후 8분
    expect(ageLevel(14.4 * 3_600_000, T)).toBe("stale"); // 09-08 아침 14.4시간
  });

  it("대체 문구가 「연결됨」을 포함하지 않는다 — 앞부분만 읽고 지나치지 않게", () => {
    expect(LINK_STALE_TEXT).not.toContain("연결");
  });
});
