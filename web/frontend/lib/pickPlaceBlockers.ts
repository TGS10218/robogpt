/**
 * 「집기」가 왜 잠겼는지 — **이유마다 코드를 답니다.**
 *
 * 문장 하나로 뭉치면 다음 사람이 「라우트가 없다」와 「팔이 파지 좌표로 갈
 * 수단이 없다」를 구분하지 못합니다.
 *
 * ## 문구는 「준비 중」이 아니라 「무엇이 없다」입니다
 *
 * 「준비 중입니다」는 진행 상태이지 막이가 아닙니다. **무엇이 없는지도, 언제
 * 풀렸다고 할 수 있는지도** 알려 주지 않습니다. 원인을 드러내는 문장으로
 * 적습니다 — 다음 사람이 그걸 보고 확인할 수 있어야 합니다. 둘은 서로 다른 팀이 서로 다른 시점에
 * 푸는 문제이고, 하나가 풀려도 다른 하나가 남습니다. 화면이 그걸 뭉개면
 * 「아직도 안 되네」만 남고 무엇이 진전됐는지 안 보입니다.
 */

export type BlockerCode =
  | "start_unavailable"
  | "execution_unavailable"
  | "candidates_unavailable"
  /** `POST /api/tasks/pick_and_place` 가 없습니다. */
  | "route_missing"
  /** Compatibility code: complete device execution wiring is not confirmed. */
  | "move_contract_missing"
  /** 집을 대상을 아직 안 골랐습니다. */
  | "no_selection"
  /** 고른 대상을 현재 프레임에서 놓쳤습니다. */
  | "selection_lost"
  /** 파지 후보를 아직 조회하지 않았습니다. */
  | "candidates_not_asked"
  /** 조회했고 후보가 0개입니다. */
  | "candidates_empty"
  /** 로봇·런타임 상태 게이트(IDLE·CONNECTED·not MOVING). */
  | "state_gate"
  /** 직접교시 관측. 알람 확인 전에는 시작하지 않습니다. */
  | "teaching_unacked";

export interface Blocker {
  code: BlockerCode;
  text: string;
  /** 누가 푸는가. 화면에 적어 두면 「누구 기다리는 중인지」가 보입니다. */
  owner: "개발" | "운영자" | "합의";
}

export const ROUTE_MISSING: Blocker = {
  code: "route_missing",
  text: "웹 자동 파지 백엔드 API 미연결 (POST /api/tasks/pick_and_place).",
  owner: "개발",
};

export const MOVE_CONTRACT_MISSING: Blocker = {
  code: "move_contract_missing",
  text: "자동 파지의 장비 실행 경로 미연결 (worker → MoveLine).",
  owner: "개발",
};

/** 같은 코드가 두 번 들어가지 않게 합니다. */
export function dedupe(blockers: Blocker[]): Blocker[] {
  const seen = new Set<BlockerCode>();
  return blockers.filter((b) => (seen.has(b.code) ? false : (seen.add(b.code), true)));
}
