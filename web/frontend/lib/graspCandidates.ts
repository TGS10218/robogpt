/**
 * 파지 후보 — **「안 물어봤다」와 「0개다」를 절대 같은 칸에 두지 않습니다.**
 *
 * 이 구분이 이 모듈의 존재 이유입니다. 둘을 합치면 화면이 「이 물체는 못
 * 잡는다」와 「아직 안 알아봤다」를 같은 모습으로 보여 주고, 운영자는 전자로
 * 읽습니다. 검출에서 `null`(미관측)과 `[]`(모델이 0건)을 가른 것과 같은 형태이며,
 * 이쪽이 더 위험합니다 — 파지는 사람이 그걸 보고 팔을 움직이기 때문입니다.
 *
 * ## RG2 스트로크
 *
 * `GraspChosen.width_m` 은 **RG2 필요 개구폭(m)** 입니다. Detection 박스 폭이
 * 아닙니다. pose·posx 는 이 타입에 없습니다.
 *
 * ## 「잡았는지」를 폭으로 판정할 수 없는 구간이 있습니다
 *
 * 09-08 실기 실측:
 * ```
 * 빈 손 닫힘         10.0 ~ 10.5 mm   ← 네 값. 상수가 아닙니다
 * screwdriver 손잡이  32.5 mm
 * 축                  6 ~ 8 mm        ← 빈 손 하한 아래
 * ```
 * 축은 빈 손 닫힘보다 얇아서, 물려도 그리퍼 폭이 빈 손과 구별되지 않습니다.
 * **집어도 「잡았다」를 말할 수 없습니다.** 그래서 「손잡이만 잡는다」는 취향이
 * 아니라 **판정이 성립하기 위한 전제**입니다.
 *
 * 그 경계값들은 측정값이라 **여기에 상수로 박지 않고 인자로 받습니다.**
 * 지어낸 기본값은 계약처럼 굳습니다 — `lib/staleness.ts` 의 임계와 같은 이유입니다.
 * 스트로크 상한(110mm)만 RG2 하드웨어 제원이라 기본값을 둡니다.
 */

import type { GraspChosen } from "@shared/types";

export type { GraspChosen };

/** RG2 최대 개구. 하드웨어 제원이라 기본값을 둡니다(m). */
export const RG2_MAX_STROKE_M = 0.11;

export interface GripperLimits {
  /** 최대 개구(m). 기본 RG2 0.11. */
  maxStrokeM: number;
  /**
   * 빈 손으로 닫았을 때의 폭(m). 측정값이라 기본값이 없습니다.
   * 이보다 얇은 대상은 물려도 폭으로 「잡았다」를 구분할 수 없습니다.
   */
  emptyClosedM: number | null;
}

export const DEFAULT_GRIPPER_LIMITS: GripperLimits = {
  maxStrokeM: RG2_MAX_STROKE_M,
  emptyClosedM: null,
};

/**
 * 후보 조회 상태. `notAsked` 와 `empty` 가 갈려 있는 것이 요점입니다.
 */
export type CandidateQuery =
  /** 아직 물어보지 않았습니다. 「없다」가 아닙니다. */
  | { status: "notAsked" }
  | { status: "loading" }
  /** 물어봤고, 서버가 후보 0개를 답했습니다. 「못 잡는다」입니다. */
  | { status: "empty"; message: string }
  | { status: "ready"; candidates: GraspChosen[] }
  /** 조회 자체가 실패했습니다. 후보가 없다는 뜻이 아닙니다. */
  | { status: "failed"; message: string };

export const NOT_ASKED: CandidateQuery = { status: "notAsked" };

/** 상태마다 다른 문구. 셋이 절대 같은 말이 되지 않게 합니다. */
export function describeQuery(query: CandidateQuery): string {
  switch (query.status) {
    case "notAsked":
      return "파지 후보를 아직 조회하지 않았습니다.";
    case "loading":
      return "파지 후보를 조회하는 중입니다.";
    case "empty":
      return "파지 후보가 없습니다 — 조회했고 서버가 0개를 답했습니다.";
    case "ready":
      return `파지 후보 ${query.candidates.length}개.`;
    case "failed":
      return `파지 후보를 조회하지 못했습니다. 후보가 없다는 뜻이 아닙니다 — ${query.message}`;
  }
}

/** quality 내림차순. 서버가 그렇게 준다고 했지만 화면이 다시 보장합니다. */
export function byQuality(candidates: GraspChosen[]): GraspChosen[] {
  return [...candidates].sort((a, b) => b.quality - a.quality);
}

export type WidthVerdict =
  /** 스트로크 안이고, 빈 손 닫힘보다 두꺼워 판정이 성립합니다. */
  | { kind: "ok" }
  /** 그리퍼가 그만큼 못 벌립니다. */
  | { kind: "tooWide"; text: string }
  /** 빈 손 닫힘보다 얇아 「잡았다」를 폭으로 구분할 수 없습니다. */
  | { kind: "tooThinToVerify"; text: string }
  /** 빈 손 닫힘 값을 아직 안 받아 판정을 보류합니다. */
  | { kind: "unknown"; text: string };

const mm = (m: number): string => `${(m * 1000).toFixed(1)}mm`;

export function widthVerdict(
  widthM: number,
  limits: GripperLimits = DEFAULT_GRIPPER_LIMITS,
): WidthVerdict {
  if (widthM > limits.maxStrokeM) {
    return {
      kind: "tooWide",
      text: `${mm(widthM)} — 그리퍼 최대 개구 ${mm(limits.maxStrokeM)} 를 넘습니다. 잡을 수 없습니다.`,
    };
  }
  if (limits.emptyClosedM === null) {
    return {
      kind: "unknown",
      text: `${mm(widthM)} — 빈 손 닫힘 폭을 받지 않아 파지 판정 가능 여부를 말할 수 없습니다.`,
    };
  }
  if (widthM < limits.emptyClosedM) {
    return {
      kind: "tooThinToVerify",
      text: `${mm(widthM)} — 빈 손 닫힘 ${mm(limits.emptyClosedM)} 보다 얇습니다. 물려도 폭으로 「잡았다」를 확인할 수 없습니다.`,
    };
  }
  return { kind: "ok" };
}

/**
 * `semantic_part` 가 손잡이가 아니면 알립니다. **막지는 않습니다** — 무엇을
 * 고를지는 사람의 판단이고, 화면이 할 일은 결과를 숨기지 않는 것입니다.
 *
 * 어떤 문자열이 「손잡이」인지는 서버가 정합니다. 화면은 목록을 받고,
 * 주지 않으면 판정하지 않습니다.
 */
export function partWarning(
  semanticPart: string,
  graspableParts: readonly string[] | null,
): string | null {
  if (graspableParts === null) {
    return null;
  }
  if (graspableParts.includes(semanticPart)) {
    return null;
  }
  return `「${semanticPart}」 — 파지 판정이 성립하는 부위가 아닙니다. 집어도 「잡았다」를 말할 수 없습니다.`;
}
