/**
 * 텍스트 대화 — POST /api/dialog/turns.
 *
 * 본문은 `{ text }` 만. 웹이 클릭 잡기 경로를 대신 부르지 않는다.
 * 허용된 동작은 서버가 같은 턴에서 기존 robot/commands · pick_and_place 로 실행한다.
 */

import { API, type DialogTurnRequest, type DialogTurnResponse } from "@shared/types";

import { ApiError, apiRequest } from "./api";

export const DIALOG_TURNS_PATH = API.dialogTurns;

export type { DialogTurnRequest, DialogTurnResponse };

export interface DialogRejectView {
  code: string | undefined;
  text: string;
}

/** 전송 본문. detection_id·chosen_by·좌표·audio 를 넣을 자리가 없다. */
export function dialogTurnRequest(text: string): DialogTurnRequest {
  return { text };
}

export function formatAssistantLine(response: DialogTurnResponse): string {
  const spoken = response.assistant_text?.trim() ?? "";
  if (spoken.length > 0) {
    return spoken;
  }
  return formatDialogAccepted(response);
}

export function formatDialogAccepted(response: DialogTurnResponse): string {
  const parts = [response.intent_status, response.action, response.turn_id].filter(
    (part) => part !== "",
  );
  const head = parts.join(" · ");
  if (response.reasons.length === 0) {
    return head;
  }
  return `${head} — ${response.reasons.join(", ")}`;
}

export function describeDialogReject(caught: unknown): DialogRejectView {
  if (!(caught instanceof ApiError)) {
    return {
      code: undefined,
      text: caught instanceof Error ? caught.message : "대화를 보내지 못했습니다.",
    };
  }
  if (caught.code === "dialog_unwired") {
    return {
      code: caught.code,
      text: "dialog_unwired — 대화가 이 구성에 연결되지 않았습니다",
    };
  }
  return { code: caught.code, text: caught.message };
}

function isDialogIntentSlot(value: unknown): boolean {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const slot = value as Record<string, unknown>;
  return typeof slot.name === "string" && typeof slot.value === "string";
}

export function isDialogTurnResponse(value: unknown): value is DialogTurnResponse {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const body = value as Record<string, unknown>;
  if (
    typeof body.turn_id !== "string" ||
    body.turn_id.length < 1 ||
    typeof body.transcript_id !== "string" ||
    typeof body.text !== "string" ||
    (body.intent_status !== "accepted" && body.intent_status !== "needs_review") ||
    typeof body.action !== "string" ||
    !Array.isArray(body.slots) ||
    !body.slots.every(isDialogIntentSlot) ||
    !Array.isArray(body.reasons) ||
    !body.reasons.every((item) => typeof item === "string") ||
    typeof body.confidence !== "number" ||
    !Number.isFinite(body.confidence) ||
    body.confidence < 0 ||
    body.confidence > 1
  ) {
    return false;
  }
  if (body.review_item_id !== null && typeof body.review_item_id !== "string") {
    return false;
  }
  if (
    body.assistant_text !== undefined &&
    typeof body.assistant_text !== "string"
  ) {
    return false;
  }
  return true;
}

export const httpDialogTurns = {
  async submit(text: string, operatorToken: string): Promise<DialogTurnResponse> {
    const raw = await apiRequest<unknown>(DIALOG_TURNS_PATH, {
      method: "POST",
      token: operatorToken,
      body: dialogTurnRequest(text),
    });
    if (!isDialogTurnResponse(raw)) {
      throw new Error("대화 응답 형식이 아닙니다.");
    }
    return raw;
  },
};
