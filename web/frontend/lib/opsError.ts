/**
 * 오류를 세 갈래로 갈라 둡니다. 한 배너에 뭉치면 운영자가 조치를 못 고릅니다.
 *
 * | 갈래 | 무엇이 실패했나 | 로봇은 |
 * | --- | --- | --- |
 * | `command` | 이동·작업 명령 전송 | 움직이지 않았을 가능성이 큽니다 |
 * | `observation` | 상태 읽기(`/api/robot`·`/api/runtime`·WS) | **모릅니다** — 계속 움직이는 중일 수 있습니다 |
 * | `stop` | 정지 | **멈췄다고 가정하면 안 됩니다** |
 *
 * 특히 `observation` 을 `command` 와 합치면 「명령이 실패했으니 안 움직였겠지」로
 * 읽힙니다. 관측 실패는 그 반대 — 무슨 일이 벌어지는지 모르는 상태입니다.
 */

import { ApiError } from "./api";

export type OpsErrorKind = "command" | "observation" | "stop";

export interface OpsError {
  kind: OpsErrorKind;
  message: string;
  /** 재시도가 의미 있는가. 정지 실패는 언제나 재시도할 수 있어야 합니다. */
  retryable: boolean;
}

const LABELS: Record<OpsErrorKind, string> = {
  command: "명령 전송 실패",
  observation: "상태 관측 실패",
  stop: "정지 실패",
};

export function opsErrorLabel(kind: OpsErrorKind): string {
  return LABELS[kind];
}

const FALLBACKS: Record<OpsErrorKind, string> = {
  command: "명령을 보내지 못했습니다.",
  observation: "상태를 읽지 못했습니다. 로봇이 무엇을 하는지 알 수 없습니다.",
  stop: "정지 요청을 보내지 못했습니다. 멈췄다고 가정하지 마십시오.",
};

export function toOpsError(kind: OpsErrorKind, caught: unknown): OpsError {
  const message = caught instanceof ApiError ? caught.message : FALLBACKS[kind];
  return { kind, message, retryable: true };
}
