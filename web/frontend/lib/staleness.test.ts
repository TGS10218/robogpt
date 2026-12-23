import { describe, expect, it } from "vitest";

import { ageLevel, formatAge, observationAge, parseObservedAt } from "./staleness";

const T = { agingMs: 2_000, staleMs: 10_000 };
const NOW = Date.parse("2026-09-08T12:00:00.000Z");

describe("parseObservedAt", () => {
  it("빈 값과 잘못된 값을 현재 시각으로 대체하지 않는다", () => {
    expect(parseObservedAt(null)).toBeNull();
    expect(parseObservedAt("")).toBeNull();
    expect(parseObservedAt("어제")).toBeNull();
  });
});

describe("ageLevel", () => {
  it("임계를 주지 않으면 판정하지 않는다 — 기본값을 지어내지 않는다", () => {
    expect(ageLevel(999_999, null)).toBe("unknown");
    expect(ageLevel(999_999, undefined)).toBe("unknown");
  });

  it("나이를 모르면 임계가 있어도 판정하지 않는다", () => {
    expect(ageLevel(null, T)).toBe("unknown");
  });

  it("임계를 주면 경계값 포함으로 판정한다", () => {
    expect(ageLevel(0, T)).toBe("fresh");
    expect(ageLevel(1_999, T)).toBe("fresh");
    expect(ageLevel(2_000, T)).toBe("aging");
    expect(ageLevel(9_999, T)).toBe("aging");
    expect(ageLevel(10_000, T)).toBe("stale");
  });
});

describe("formatAge", () => {
  it("사람이 읽는 단위로 적는다", () => {
    expect(formatAge(500)).toBe("500밀리초 전");
    expect(formatAge(3_000)).toBe("3초 전");
    expect(formatAge(90_000)).toBe("1분 30초 전");
    expect(formatAge(3_660_000)).toBe("1시간 1분 전");
  });

  it("14.4시간 전 값을 시간 단위로 드러낸다 — 이 사고가 실제로 났다", () => {
    expect(formatAge(14.4 * 3_600_000)).toBe("14시간 24분 전");
  });

  it("미래 시각을 감추지 않는다 — 시계 어긋남은 조사할 거리다", () => {
    expect(formatAge(-5_000)).toContain("미래 시각");
  });
});

describe("observationAge", () => {
  it("관측 시각이 없으면 이유를 적고 나이를 null 로 둔다", () => {
    const result = observationAge(null, NOW, T);
    expect(result.ageMs).toBeNull();
    expect(result.level).toBe("unknown");
    expect(result.text).toBe("관측 시각 없음");
  });

  it("파싱 실패를 0초 전으로 보이지 않게 한다", () => {
    const result = observationAge("not-a-date", NOW, T);
    expect(result.ageMs).toBeNull();
    expect(result.text).toBe("관측 시각을 읽을 수 없음");
  });

  it("임계가 없어도 나이 자체는 언제나 보여 준다", () => {
    const result = observationAge("2026-09-08T11:59:57.000Z", NOW, null);
    expect(result.ageMs).toBe(3_000);
    expect(result.level).toBe("unknown");
    expect(result.text).toBe("3초 전");
  });

  it("얼어붙은 관측을 stale 로 판정한다", () => {
    const result = observationAge("2026-09-07T21:36:00.000Z", NOW, T);
    expect(result.level).toBe("stale");
    expect(result.text).toBe("14시간 24분 전");
  });
});
