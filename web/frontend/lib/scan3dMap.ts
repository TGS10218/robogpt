/**
 * 3D 맵 스캔 — POST /api/tasks/scan_3d_map.
 *
 * 본문은 `{}` 만. 좌표·detection_id 를 넣을 자리가 없다. 202 는 접수일 뿐
 * 맵이 끝난 증거가 아니다. 진행은 WS runtime (`scanning_3d_map` /
 * `3D 맵핑 완료 (N개 오브제 발견)`).
 */

import { API, type Scan3dMapAccepted, type Scan3dMapRequest } from "@shared/types";

import { ApiError, apiRequest } from "./api";

export const SCAN_3D_MAP_PATH = API.scan3dMap;

export const EMPTY_SCAN_3D_MAP_REQUEST: Scan3dMapRequest = {};

export type { Scan3dMapAccepted, Scan3dMapRequest };

export interface Scan3dMapRejectView {
  code: string | undefined;
  text: string;
  serverMessage?: string;
}

function serverMessageOf(caught: ApiError): string | undefined {
  return typeof caught.body.message === "string" && caught.body.message !== ""
    ? caught.body.message
    : undefined;
}

export function describeScan3dMapReject(caught: unknown): Scan3dMapRejectView {
  if (!(caught instanceof ApiError)) {
    return {
      code: undefined,
      text: caught instanceof Error ? caught.message : "스캔을 시작하지 못했습니다.",
      serverMessage: caught instanceof Error ? caught.message : undefined,
    };
  }

  const serverMessage = serverMessageOf(caught);
  if (caught.code === "scan_busy") {
    return { code: caught.code, text: "scan_busy — 정지 후 idle.", serverMessage };
  }
  if (caught.code === "scan_unwired") {
    return { code: caught.code, text: "scan_unwired — 배포/오버레이.", serverMessage };
  }
  if (caught.code === "perception_stopped") {
    return {
      code: caught.code,
      text: "perception_stopped — 인식을 켠 뒤 다시.",
      serverMessage,
    };
  }
  if (caught.status === 503) {
    return { code: caught.code, text: "이 구성에서 실행되지 않습니다 (503).", serverMessage };
  }

  return { code: caught.code, text: caught.message, serverMessage };
}

export async function startScan3dMap(operatorToken: string): Promise<Scan3dMapAccepted> {
  return await apiRequest<Scan3dMapAccepted>(SCAN_3D_MAP_PATH, {
    method: "POST",
    token: operatorToken,
    body: EMPTY_SCAN_3D_MAP_REQUEST,
  });
}
