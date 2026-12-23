import { describe, expect, it } from "vitest";

import { compareWidth, gripDetection, widthVerdictView, type GripResult } from "./gripResult";

function result(over: Partial<GripResult> = {}): GripResult {
  return {
    success: true,
    planned_width_m: 0.0558,
    has_measured_width: true,
    final_width_m: 0.0336,
    grip_detected: true,
    has_width_verdict: false,
    width_matches: false,
    ...over,
  };
}

// 09-08 실기 두 회차. 이 둘을 가르는 것이 이 모듈의 전부다.
const ACCIDENTAL = result(); // 우연히 물림 — 55.8 대 33.6
const AIMED = result({ planned_width_m: 0.0218, final_width_m: 0.0219 }); // 조준 성공

describe("compareWidth — 09-08 두 회차", () => {
  it("우연히 물린 회차의 차이를 22.2mm 로 낸다", () => {
    expect(compareWidth(ACCIDENTAL)).toMatchObject({
      commandedMm: 55.8,
      measuredMm: 33.6,
      differenceMm: 22.2,
    });
  });

  it("조준 성공 회차의 차이를 0.1mm 로 낸다", () => {
    expect(compareWidth(AIMED)).toMatchObject({
      commandedMm: 21.8,
      measuredMm: 21.9,
      differenceMm: 0.1,
    });
  });

  it("두 회차가 임계 없이도 갈린다 — 이게 요점이다", () => {
    const a = compareWidth(ACCIDENTAL).differenceMm ?? 0;
    const b = compareWidth(AIMED).differenceMm ?? 0;
    expect(a).toBeGreaterThan(b * 100);
  });

  it("실측을 못 읽었으면 0 이 아니라 null 이다", () => {
    const view = compareWidth(result({ has_measured_width: false, final_width_m: 0 }));
    expect(view.measuredMm).toBeNull();
    expect(view.differenceMm).toBeNull();
    expect(view.commandedMm).toBe(55.8);
  });

  it("차이는 절댓값이다 — 실측이 더 커도 음수로 안 낸다", () => {
    expect(compareWidth(AIMED).differenceMm).toBe(0.1);
  });

  it("어느 쌍을 뺀 값인지 이름이 붙는다 — 폭이 셋이라 「차이」로는 부족하다", () => {
    expect(compareWidth(AIMED).differenceLabel).toBe("명령 개구폭 − 관측 폭");
  });
});

describe("widthVerdictView", () => {
  it("허용 오차가 없으면 판정하지 않는다 — 당분간 이것이 기본이다", () => {
    const view = widthVerdictView(result({ has_width_verdict: false }));
    expect(view.kind).toBe("noVerdict");
    expect(view.kind === "noVerdict" && view.text).toContain("판정 기준 미설정");
    // 「불일치」와 다르다는 것을 문구가 스스로 말한다.
    expect(view.kind === "noVerdict" && view.text).toContain("「불일치」와 다릅니다");
  });

  it("has_width_verdict 가 false 면 width_matches 를 읽지 않는다", () => {
    // 게이트가 없던 초안이면 여기서 「불일치」로 새어 나왔다.
    const view = widthVerdictView(result({ has_width_verdict: false, width_matches: false }));
    expect(view.kind).toBe("noVerdict");
  });

  it("판정이 있고 맞으면 matched", () => {
    expect(widthVerdictView(result({ has_width_verdict: true, width_matches: true })).kind).toBe(
      "matched",
    );
  });

  it("불일치를 「잘못 잡았다」로 단정하지 않는다 — 양자화 여지를 남긴다", () => {
    const view = widthVerdictView(result({ has_width_verdict: true, width_matches: false }));
    expect(view.kind).toBe("mismatched");
    expect(view.kind === "mismatched" && view.text).toContain("양자화");
    expect(view.kind === "mismatched" && view.text).toContain("아닐 수 있습니다");
  });

  it("판정 없음 문구에도 양자화 여지가 들어간다", () => {
    const view = widthVerdictView(result({ has_width_verdict: false }));
    expect(view.kind === "noVerdict" && view.text).toContain("양자화");
  });
});

describe("gripDetection", () => {
  it("감지되면 held", () => {
    expect(gripDetection(result({ grip_detected: true }), 0.0100).kind).toBe("held");
  });

  it("false 를 「비었음」으로 말하지 않는다", () => {
    const view = gripDetection(result({ grip_detected: false }), null);
    expect(view.kind).toBe("notEstablished");
    expect(view.kind === "notEstablished" && view.text).toContain("비어 있다는 뜻은 아닙니다");
  });

  it("빈 손 닫힘보다 얇으면 감지 사각이라고 말한다 — screwdriver 축 6~8mm", () => {
    const view = gripDetection(
      result({ grip_detected: false, final_width_m: 0.007 }),
      0.0100,
    );
    expect(view.kind).toBe("blindSpot");
    expect(view.kind === "blindSpot" && view.text).toContain("사각");
  });

  it("빈 손 닫힘 값이 없으면 사각 여부를 말하지 않는다 — 아직 계약에 값이 없다", () => {
    const view = gripDetection(result({ grip_detected: false, final_width_m: 0.007 }), null);
    expect(view.kind).toBe("notEstablished");
  });

  it("실측이 없으면 사각이라 단정하지 않는다", () => {
    const view = gripDetection(
      result({ grip_detected: false, has_measured_width: false, final_width_m: 0 }),
      0.0100,
    );
    expect(view.kind).toBe("notEstablished");
  });
});
