/**
 * Pick & Place 진입점 — POST /api/tasks/pick_and_place.
 *
 * 웹 클릭은 `{ detection_id }` 를 보낸다. `motion_profile` 생략은 safe.
 * 좌표·chosen_by·label 로 시작하지 않는다.
 *
 * 2xx 는 접수일 뿐 집힘이 아니다. 집힘은 파지 결과 칸과 WS runtime 으로만
 * 본다. 거절은 HTTP 상태가 아니라 code 로 가른다 — 같은 409 에
 * detection_expired 와 pnp_busy 가 있다. 404 와 503 을 한 문장으로 묶지
 * 않는다.
 */

import { ApiError, apiRequest } from "./api";
import { API, type MotionProfile, type PickAndPlaceAccepted, type PickAndPlaceRequest } from "@shared/types";

export const PICK_AND_PLACE_PATH = API.pickAndPlace;

export type { PickAndPlaceAccepted, PickAndPlaceRequest };

export type PickAndPlaceAvailability =
  | { available: true }
  | { available: false; reason: string };

export interface PickAndPlaceClient {
  availability(): PickAndPlaceAvailability;
  start(request: PickAndPlaceRequest, operatorToken: string): Promise<PickAndPlaceAccepted>;
}

export interface PickPlaceRejectView {
  code: string | undefined;
  text: string;
  /** HTTP `message`. 운영자 문장(`text`)과 다를 수 있다. 디버그 칸이 원문을 둔다. */
  serverMessage?: string;
}

/** 클릭 본문. label·좌표·chosen_by 를 넣을 자리가 없다. 기본은 safe. */
export function detectionStartRequest(
  detectionId: string,
  motionProfile: MotionProfile = "safe",
): PickAndPlaceRequest {
  if (motionProfile === "fly_in") {
    return { detection_id: detectionId, motion_profile: "fly_in" };
  }
  return { detection_id: detectionId };
}

/**
 * 거절 code → 운영자가 다음에 할 일. 분기는 message 가 아니라 code.
 * 같은 409 라도 expired 와 busy 는 다른 문장이다.
 */
function serverMessageOf(caught: ApiError): string | undefined {
  return typeof caught.body.message === "string" && caught.body.message !== ""
    ? caught.body.message
    : undefined;
}

export function describePickPlaceReject(caught: unknown): PickPlaceRejectView {
  if (!(caught instanceof ApiError)) {
    return {
      code: undefined,
      text: caught instanceof Error ? caught.message : "시작하지 못했습니다.",
      serverMessage: caught instanceof Error ? caught.message : undefined,
    };
  }

  const serverMessage = serverMessageOf(caught);
  if (caught.code === "detection_expired") {
    return { code: caught.code, text: "detection_expired — 지금 상자 다시 클릭.", serverMessage };
  }
  if (caught.code === "pnp_busy") {
    return { code: caught.code, text: "pnp_busy — 정지 후 idle.", serverMessage };
  }
  if (caught.code === "pnp_unwired") {
    return { code: caught.code, text: "pnp_unwired — 배포/오버레이.", serverMessage };
  }
  if (caught.code === "detection_unknown") {
    return {
      code: caught.code,
      text: "detection_unknown — 그 대상이 창에 없습니다. 지금 상자를 다시 고르십시오.",
      serverMessage,
    };
  }

  if (caught.status === 404) {
    return { code: caught.code, text: "대상을 찾지 못했습니다 (404).", serverMessage };
  }
  if (caught.status === 503) {
    return { code: caught.code, text: "이 구성에서 실행되지 않습니다 (503).", serverMessage };
  }

  return { code: caught.code, text: caught.message, serverMessage };
}

/**
 * 라우트가 아직 주입되지 않은 화면용. 페이지는 `httpPickAndPlace` 를 씁니다.
 */
export const unavailablePickAndPlace: PickAndPlaceClient = {
  availability: () => ({
    available: false,
    reason: "웹 자동 파지 유스케이스 미연결 (POST /api/tasks/pick_and_place).",
  }),
  start: () =>
    Promise.reject(
      new Error("Pick & Place 기본 클라이언트는 네트워크를 치지 않습니다."),
    ),
};

export const httpPickAndPlace: PickAndPlaceClient = {
  availability: () => ({ available: true }),
  async start(request, operatorToken) {
    return await apiRequest<PickAndPlaceAccepted>(PICK_AND_PLACE_PATH, {
      method: "POST",
      token: operatorToken,
      body: request,
    });
  },
};
