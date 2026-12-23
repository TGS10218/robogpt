/**
 * 콕핏(직접교시) 알람 게이트 — 임재범 전결 2026-09-07.
 *
 * 웹 관제를 **끊지 않습니다.** 관측이 `robot_state` 4(TEACHING) 이면 알람을
 * 띄우고, 운영자가 「알람 확인」을 누르기 전에는 **모션 명령을 보내지 않습니다.**
 * 사람과 프로그램이 같은 팔을 동시에 지시하지 않게 하려는 게이트입니다.
 *
 * 관측 근거는 `RobotSnapshot.robot_state` 하나입니다. 펌웨어가 직접교시 중에
 * 4 를 안 주면 이 게이트는 열리지 않습니다 — 없는 관측을 지어내지 않습니다.
 * `null`(못 읽음) 과 키 부재는 교시가 아닙니다. 모르는 것을 TEACHING 으로
 * 승격하면 화면이 잠긴 채 확인 버튼이 안 나옵니다.
 */

import type { RobotSnapshot } from "../types/control";

/** `GetRobotState.srv` / `DRFC.h` `STATE_TEACHING`. 전선에는 숫자만 있습니다. */
export const ROBOT_STATE_TEACHING = 4;

export function isTeaching(robot: RobotSnapshot | null | undefined): boolean {
  return robot?.robot_state === ROBOT_STATE_TEACHING;
}

/** REST 폴링본과 WS 푸시본 중 **하나라도** 4 이면 교시입니다. 둘을 섞어 평균내지 않습니다. */
export function anyTeaching(
  ...robots: ReadonlyArray<RobotSnapshot | null | undefined>
): boolean {
  return robots.some(isTeaching);
}

/**
 * 확인은 회차마다 다시 받습니다. 교시 관측이 끊기면 확인을 버립니다 —
 * 다음에 다시 4 가 오면 그때의 운영자가 다시 봅니다.
 */
export function acknowledgedAfterObservation(
  teachingActive: boolean,
  acknowledged: boolean,
): boolean {
  return teachingActive ? acknowledged : false;
}

/** 확인 전에는 home / jog / stop 을 잠급니다. `emergency_stop` 은 이 함수가 모릅니다. */
export function teachingBlocksMotion(
  teachingActive: boolean,
  acknowledged: boolean,
): boolean {
  return teachingActive && !acknowledged;
}
