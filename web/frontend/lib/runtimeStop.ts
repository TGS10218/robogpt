/**
 * 런타임 중지 결과 분류 — 「보냈다」와 「섰다」를 같은 칸에 넣지 않기 위한 모델.
 *
 * 근거는 [ADR 0005](../../../docs/adr/0005-stop-failure-branches.md) 입니다.
 *
 * ## 이 파일이 지키는 계약 셋
 *
 * **⑴ `already_idle` 은 성공입니다.** 정지는 멱등이고, 이미 멈춘 것을 세우라는
 * 요청은 「할 일 없음」이지 실패가 아닙니다. 실패로 보면 상위가 재시도하고 그
 * 재시도가 estop 레인을 먹습니다.
 *
 * **⑵ 단, 「멈춰 있다」와 「멈춘 것을 확인했다」는 다릅니다.** `already_idle` 이
 * 정상인 것은 **런타임이 idle 이라고 관측됐을 때**입니다. 관측이 없거나 stale
 * 이면 그것은 `already_idle` 이 아니라 **제어 상태 불명**입니다. 두 경우를 같은
 * 코드 경로로 합치면 이 구분이 사라집니다 — 그래서 값을 갈라 둡니다.
 *
 * **⑶ 이것은 「런타임이 멈췄는가」이지 「팔이 섰는가」가 아닙니다.**
 * 두 물음의 관측원이 다릅니다. ADR 0005 W3(임재범 09-05 채택)은 「팔이 섰는가」의
 * 관측원을 **`/dsr01/joint_states` 의 position 변화**로 정했고, 우리 스냅샷의
 * `motion` 을 명시적으로 기각했습니다. `robot_state` 가 답하는 것은 또 다른 물음
 * (「서보가 꺼졌는가 / E-Stop 인가」, 큐 31)입니다.
 *
 * 셋을 섞으면 「멈춤 확인」이 엉뚱한 것에 묶입니다. 이 패널은 **런타임(작업
 * 워커)** 만 말하고, 팔에 대해서는 말하지 않습니다.
 *
 * **⑷ 응답 200 은 완료가 아닙니다.** ADR 0005 가 실측한 것: `home()` 이
 * 0.013초에 `ok: true` 를 냈고 관절은 전혀 움직이지 않았습니다. 그래서 요청
 * 성공만으로 `stopped` 를 주지 않습니다 — 관측이 idle 로 바뀌어야 `stopped`
 * 입니다. 그 전까지는 `pending` 입니다.
 */

import type { RuntimeSnapshot } from "../types/control";
import { ageLevel, parseObservedAt, type StalenessThresholds } from "./staleness";

export type StopOutcome =
  /** 요청을 보냈고, 관측이 아직 idle 로 바뀌지 않았습니다. 완료가 아닙니다. */
  | "pending"
  /** 관측이 idle 로 바뀌었습니다. 이것만이 완료입니다. */
  | "stopped"
  /** 보내기 전부터 idle 로 관측됐습니다. 성공입니다(멱등). */
  | "already_idle"
  /** 관측이 없거나 오래됐습니다. idle 이라고 말할 근거가 없습니다. */
  | "unknown_control_state"
  /** 요청 자체가 실패했습니다. 화면을 idle 로 되돌리면 안 됩니다. */
  | "failed";

export interface StopOutcomeView {
  outcome: StopOutcome;
  /** 운영자용 한국어 한 줄. */
  headline: string;
  /** 지금 무엇을 해야 하는지. 없으면 null. */
  action: string | null;
  /** 완료로 보아 화면을 평상 상태로 돌려도 되는가. */
  settled: boolean;
}

/**
 * 관측만으로 「지금 런타임이 idle 이라고 말할 수 있는가」를 판정합니다.
 * 판정 불가와 「idle 아님」을 구분해 3값으로 돌려줍니다 — 불명을 false 로
 * 뭉개면 ⑵ 가 깨집니다.
 */
export function observedIdle(
  runtime: RuntimeSnapshot | null | undefined,
  observedAt: string | null | undefined,
  now: number,
  thresholds?: StalenessThresholds | null,
): boolean | null {
  if (runtime == null) {
    return null;
  }
  // 관측 시각을 못 읽으면 나이를 모릅니다. 모르는 것을 fresh 로 치지 않습니다.
  const at = parseObservedAt(observedAt);
  if (at === null) {
    return null;
  }
  if (ageLevel(now - at, thresholds) === "stale") {
    return null;
  }
  return runtime.status === "idle";
}

export function describeStopOutcome(outcome: StopOutcome): StopOutcomeView {
  switch (outcome) {
    case "stopped":
      return {
        outcome,
        headline: "런타임 정지 확인됨 — 작업이 대기 상태로 관측됩니다. 팔이 섰는지는 별개입니다.",
        action: null,
        settled: true,
      };
    case "already_idle":
      return {
        outcome,
        headline: "런타임은 이미 대기 상태였습니다. 정지할 작업이 없었습니다.",
        action: null,
        settled: true,
      };
    case "pending":
      return {
        outcome,
        headline: "정지 요청을 보냈습니다. 런타임이 대기로 바뀐 것을 아직 확인하지 못했습니다.",
        action: "관측이 대기 상태로 바뀌는지 보십시오. 바뀌지 않으면 빨간 물리 버튼을 쓰십시오.",
        settled: false,
      };
    case "unknown_control_state":
      return {
        outcome,
        headline: "제어 상태 불명 — 관측이 없거나 오래됐습니다.",
        action:
          "멈췄는지 확인할 수 없습니다. 멈췄다고 가정하지 마십시오. 빨간 물리 버튼이 확실한 수단입니다.",
        settled: false,
      };
    case "failed":
      return {
        outcome,
        headline: "정지 요청이 실패했습니다.",
        action: "다시 시도하십시오. 계속 실패하면 빨간 물리 버튼을 쓰십시오.",
        settled: false,
      };
  }
}

/** 정지 요청 직후의 결과. 요청이 성공해도 `stopped` 를 주지 않습니다(⑶). */
export function outcomeAfterRequest(
  requestOk: boolean,
  idleBefore: boolean | null,
): StopOutcome {
  if (!requestOk) {
    return "failed";
  }
  if (idleBefore === null) {
    return "unknown_control_state";
  }
  return idleBefore ? "already_idle" : "pending";
}

/** `pending` 인 동안 관측이 바뀌었는지 다시 봅니다. */
export function outcomeFromObservation(
  current: StopOutcome,
  idleNow: boolean | null,
): StopOutcome {
  if (current !== "pending") {
    return current;
  }
  if (idleNow === null) {
    return "unknown_control_state";
  }
  return idleNow ? "stopped" : "pending";
}
