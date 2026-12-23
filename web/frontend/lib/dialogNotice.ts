/**
 * 대화 응답의 화면 계층. 새 HTTP 필드(`tier`, `spoken_notification`)를
 * 만들지 않는다. `DialogTurnResponse.action` · `intent_status` ·
 * `assistant_text` · `reasons` 만 쓴다.
 */

import { ROBOT_COMMAND_KINDS, type DialogTurnResponse } from "@shared/types";

export type DialogNoticeTier = "tier1" | "tier2";

/**
 * 1티어 동작. `main_ros` 허용은 pick/stop/home/status 이고,
 * 웹 픽스처가 아직 쓰는 pick_and_place 와 명령 kind 도 같은 칸에 둔다.
 */
export const TIER1_DIALOG_ACTIONS: ReadonlySet<string> = new Set([
  ...ROBOT_COMMAND_KINDS,
  "pick",
  "pick_and_place",
  "status",
]);

/** 파지 스냅샷. 서버 action 은 pick, 옛 응답은 pick_and_place. */
export function isDialogGraspAction(action: string): boolean {
  return action === "pick" || action === "pick_and_place";
}

/** 의도 승인과 작업 접수를 구분한다. 완료나 실기 성공 판정은 아니다. */
export function isAdmittedDialogGrasp(response: DialogTurnResponse): boolean {
  return (
    isDialogGraspAction(response.action) &&
    response.intent_status === "accepted" &&
    response.reasons.includes("pick_and_place admitted")
  );
}

export function dialogNoticeTier(response: DialogTurnResponse): DialogNoticeTier {
  if (TIER1_DIALOG_ACTIONS.has(response.action)) {
    return "tier1";
  }
  if (response.intent_status === "needs_review") {
    return "tier1";
  }
  return "tier2";
}

/** TTS 원문. 마크다운 강조는 목소리에서 뺀다. */
export const TIER1_FALLBACK_SPEECH: Readonly<Record<string, string>> = {
  pick: "작업을 시작하겠습니다.",
  pick_and_place: "파지 작업을 시작합니다",
  home: "홈 위치로 이동합니다.",
  stop: "로봇을 정지했습니다.",
  emergency_stop: "강제 정지합니다",
  jog: "조그 이동합니다",
  status: "현재 상태를 확인합니다",
};

export function spokenDialogText(response: DialogTurnResponse): string | null {
  if (dialogNoticeTier(response) !== "tier1") {
    return null;
  }
  const fromAssistant = ttsPlainText(response.assistant_text ?? "");
  if (fromAssistant != null) {
    return fromAssistant;
  }
  if (response.intent_status === "needs_review") {
    return "확인이 필요한 요청입니다. 작업을 시작하지 않았습니다";
  }
  if (isDialogGraspAction(response.action) && !isAdmittedDialogGrasp(response)) {
    return "파지 작업을 시작하지 않았습니다";
  }
  return TIER1_FALLBACK_SPEECH[response.action] ?? null;
}

export function ttsPlainText(text: string): string | null {
  const spoken = text.replace(/\*\*/g, "").trim();
  return spoken.length > 0 ? spoken : null;
}

/** 1티어는 CSS 가 이미 볼드이므로 `**` 를 화면에 남기지 않는다. */
export function displayNoticeText(text: string, notice?: "tier1" | "tier2" | ""): string {
  if (notice !== "tier1") {
    return text;
  }
  return text.replace(/\*\*/g, "");
}
