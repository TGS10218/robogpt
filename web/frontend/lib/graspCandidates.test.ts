import { describe, expect, it } from "vitest";

import {
  byQuality,
  describeQuery,
  DEFAULT_GRIPPER_LIMITS,
  NOT_ASKED,
  partWarning,
  RG2_MAX_STROKE_M,
  widthVerdict,
  type CandidateQuery,
  type GraspChosen,
} from "./graspCandidates";

function candidate(over: Partial<GraspChosen> = {}): GraspChosen {
  return {
    detection_id: "1788343985.306379883:0",
    label: "screwdriver",
    width_m: 0.0325,
    quality: 0.5,
    strategy: "geometry-1d-pca-rg2",
    semantic_part: "손잡이",
    ...over,
  };
}

// 09-08 실기 실측값. 상수가 아니라 측정값이라 테스트에서도 주입한다.
const MEASURED = { maxStrokeM: RG2_MAX_STROKE_M, emptyClosedM: 0.0100 };

describe("describeQuery — 「안 물어봄」과 「0개」를 절대 같은 말로 두지 않는다", () => {
  const states: CandidateQuery[] = [
    NOT_ASKED,
    { status: "loading" },
    { status: "empty", message: "" },
    { status: "ready", candidates: [candidate()] },
    { status: "failed", message: "503" },
  ];

  it("다섯 상태가 모두 다른 문구를 낸다", () => {
    const texts = states.map(describeQuery);
    expect(new Set(texts).size).toBe(5);
  });

  it("안 물어본 것을 「없다」로 말하지 않는다", () => {
    expect(describeQuery(NOT_ASKED)).toContain("아직");
    expect(describeQuery(NOT_ASKED)).not.toContain("없습니다");
  });

  it("0개는 조회한 결과임을 밝힌다", () => {
    expect(describeQuery({ status: "empty", message: "" })).toContain("조회했고");
  });

  it("조회 실패를 「후보 없음」으로 읽히지 않게 한다", () => {
    expect(describeQuery({ status: "failed", message: "503" })).toContain(
      "후보가 없다는 뜻이 아닙니다",
    );
  });

  it("몇 개인지 화면에 있다", () => {
    expect(describeQuery({ status: "ready", candidates: [candidate(), candidate()] })).toContain("2개");
  });
});

describe("byQuality", () => {
  it("내림차순으로 정렬하고 원본을 건드리지 않는다", () => {
    const input = [candidate({ quality: 0.2 }), candidate({ quality: 0.9 }), candidate({ quality: 0.5 })];
    expect(byQuality(input).map((c) => c.quality)).toEqual([0.9, 0.5, 0.2]);
    expect(input[0].quality).toBe(0.2);
  });
});

describe("widthVerdict — RG2 스트로크", () => {
  it("110mm 를 넘으면 못 잡는다고 말한다", () => {
    const verdict = widthVerdict(0.12, MEASURED);
    expect(verdict.kind).toBe("tooWide");
    expect(verdict.kind === "tooWide" && verdict.text).toContain("잡을 수 없습니다");
  });

  it("경계값 110mm 자체는 통과시킨다", () => {
    expect(widthVerdict(0.11, MEASURED).kind).toBe("ok");
  });

  it("screwdriver 손잡이 32.5mm 는 정상이다", () => {
    expect(widthVerdict(0.0325, MEASURED).kind).toBe("ok");
  });

  it("축 6~8mm 는 빈 손 닫힘보다 얇아 파지 판정이 성립하지 않는다", () => {
    for (const m of [0.006, 0.008]) {
      const verdict = widthVerdict(m, MEASURED);
      expect(verdict.kind).toBe("tooThinToVerify");
      expect(verdict.kind === "tooThinToVerify" && verdict.text).toContain("확인할 수 없습니다");
    }
  });

  it("빈 손 닫힘 값을 안 받으면 판정을 보류한다 — 지어내지 않는다", () => {
    const verdict = widthVerdict(0.006, DEFAULT_GRIPPER_LIMITS);
    expect(verdict.kind).toBe("unknown");
    expect(verdict.kind === "unknown" && verdict.text).toContain("말할 수 없습니다");
  });

  it("빈 손 닫힘이 상수가 아니라 인자다 — 10.0 과 10.5 에서 답이 갈린다", () => {
    expect(widthVerdict(0.0102, { ...MEASURED, emptyClosedM: 0.0100 }).kind).toBe("ok");
    expect(widthVerdict(0.0102, { ...MEASURED, emptyClosedM: 0.0105 }).kind).toBe("tooThinToVerify");
  });

  it("폭을 mm 로 보여 준다 — m 단위 숫자를 사람에게 읽히지 않는다", () => {
    const verdict = widthVerdict(0.12, MEASURED);
    expect(verdict.kind === "tooWide" && verdict.text).toContain("120.0mm");
  });
});

describe("partWarning", () => {
  it("손잡이면 경고하지 않는다", () => {
    expect(partWarning("손잡이", ["손잡이"])).toBeNull();
  });

  it("손잡이가 아니면 「잡았다」를 못 말한다고 알린다", () => {
    const warning = partWarning("축", ["손잡이"]);
    expect(warning).toContain("축");
    expect(warning).toContain("잡았다");
  });

  it("목록을 주지 않으면 판정하지 않는다 — 어느 부위가 파지 가능한지는 서버가 정한다", () => {
    expect(partWarning("축", null)).toBeNull();
  });
});
