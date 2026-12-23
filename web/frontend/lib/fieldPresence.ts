/**
 * 「필드가 안 왔다」와 「필드가 null 이다」는 다릅니다.
 *
 * ## 왜 이 구분이 필요한가
 *
 * `#390` 이 `RobotSnapshot` 에 `robot_state` 를 넣고 화면에 「확인 불가」까지
 * 붙였습니다. **그런데 지금 배포된 web-api 는 그 필드를 아예 보내지 않습니다** —
 * `.msg` 정의가 설치본·컨테이너에서 옛 것이라 재빌드가 안 끝났기 때문입니다.
 *
 * 그 상태에서 `formatRobotState(undefined)` 는 「확인 불가」를 냅니다. 화면은
 * **「읽어 봤는데 못 읽었다」**로 보이고, 실제로는 **「아직 안 물어봤다」**입니다.
 * 전자는 로봇을 의심할 일이고 후자는 배포를 의심할 일입니다 — 운영자가 엉뚱한
 * 곳을 봅니다.
 *
 * 파지 후보에서 「0개」와 「안 물어봄」을 가른 것과 같은 형태입니다.
 *
 * ## 타입이 현실과 다릅니다 — 이 파일이 그 틈을 메웁니다
 *
 * `types/control.ts` 는 `robot_state: number | null` 로 **비옵셔널**이라 「항상
 * 온다」고 말합니다. 런타임은 그렇지 않습니다. 타입을 고치는 것은 `#390` 계약을
 * 건드리는 일이라, 여기서는 **런타임 존재 여부를 실제로 확인**합니다.
 */

export type FieldPresence =
  /** 스냅샷 자체가 없습니다. 관측 이전입니다. */
  | "noSnapshot"
  /** 스냅샷에 그 키가 없습니다. 이 값을 보내지 않는 버전이 돌고 있습니다. */
  | "notDeployed"
  /** 키는 있고 값이 null 입니다. 물어봤고 못 읽었습니다. */
  | "unread"
  /** 값이 있습니다. */
  | "read";

/**
 * 키의 실제 존재를 봅니다. `?.` 로는 `undefined` 와 「키 없음」이 구분되지
 * 않으므로 `in` 을 씁니다.
 */
export function fieldPresence(
  snapshot: object | null | undefined,
  key: string,
): FieldPresence {
  if (snapshot == null) {
    return "noSnapshot";
  }
  if (!(key in snapshot)) {
    return "notDeployed";
  }
  return (snapshot as Record<string, unknown>)[key] == null ? "unread" : "read";
}

/**
 * 미배포일 때의 문구. **「확인 불가」와 다른 말이어야** 합니다.
 *
 * 무엇을 해야 하는지까지 적습니다 — 운영자가 로봇을 점검하러 가지 않도록.
 */
export const NOT_DEPLOYED_TEXT =
  "미배포 — 이 값을 보내지 않는 버전이 돌고 있습니다. 로봇 문제가 아닙니다.";
