/**
 * 관측 나이 — 사람에게 뺄셈을 시키지 않기 위한 계산.
 *
 * 09-08 에 화면이 어제 값을 「연결됨」으로 14.4시간 동안 보여준 일이 있습니다.
 * `revision` 이 얼어 있었는데 표시는 정상이었습니다. 원인은 화면이 관측 시각을
 * **문자열 그대로** 보여주고 나이를 계산하지 않은 것입니다. 급할 때 사람은
 * 뺄셈을 하지 않습니다.
 *
 * ## 임계값을 여기서 정하지 않습니다
 *
 * 「N 초 이상 갱신 없음 = stale」의 규약이 아직 정해지지 않았습니다(결정 큐 45).
 * 그래서 `ageLevel` 은 임계를 **인자로 받고**, 주지 않으면 `"unknown"` 을
 * 돌려줍니다. 나이 자체는 임계와 무관하게 언제나 표시됩니다 — 판정을 못 해도
 * 사실은 보여 줍니다. 기본값을 지어내면 그 숫자가 계약처럼 굳습니다.
 */

export type AgeLevel = "fresh" | "aging" | "stale" | "unknown";

export interface StalenessThresholds {
  /** 이 값을 넘으면 `aging`. */
  agingMs: number;
  /** 이 값을 넘으면 `stale`. */
  staleMs: number;
}

export interface ObservationAge {
  /** 관측 시각을 파싱하지 못했거나 없으면 null. */
  ageMs: number | null;
  level: AgeLevel;
  /** 운영자용 한국어. 나이를 모르면 이유를 적습니다. */
  text: string;
}

/** `observed_at` 파싱. 실패를 0 이나 현재 시각으로 대체하지 않습니다. */
export function parseObservedAt(value: string | null | undefined): number | null {
  if (value == null || value === "") {
    return null;
  }
  const parsed = Date.parse(value);
  return Number.isNaN(parsed) ? null : parsed;
}

/**
 * 사람이 읽는 경과 시간. 음수(관측 시각이 미래)는 감추지 않고 그대로 알립니다 —
 * 시계 어긋남은 그 자체가 조사할 거리입니다.
 */
export function formatAge(ageMs: number): string {
  if (ageMs < 0) {
    return `미래 시각 (시계 어긋남 ${formatAge(-ageMs)})`;
  }
  if (ageMs < 1_000) {
    return `${ageMs}밀리초 전`;
  }
  const seconds = Math.floor(ageMs / 1_000);
  if (seconds < 60) {
    return `${seconds}초 전`;
  }
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    return `${minutes}분 ${seconds % 60}초 전`;
  }
  const hours = Math.floor(minutes / 60);
  if (hours < 24) {
    return `${hours}시간 ${minutes % 60}분 전`;
  }
  return `${Math.floor(hours / 24)}일 ${hours % 24}시간 전`;
}

/** 임계를 주지 않으면 판정하지 않습니다. 지어내지 않기 위함입니다. */
export function ageLevel(
  ageMs: number | null,
  thresholds: StalenessThresholds | null | undefined,
): AgeLevel {
  if (ageMs === null || thresholds == null) {
    return "unknown";
  }
  if (ageMs >= thresholds.staleMs) {
    return "stale";
  }
  if (ageMs >= thresholds.agingMs) {
    return "aging";
  }
  return "fresh";
}

export function observationAge(
  observedAt: string | null | undefined,
  now: number,
  thresholds?: StalenessThresholds | null,
): ObservationAge {
  const at = parseObservedAt(observedAt);
  if (at === null) {
    return {
      ageMs: null,
      level: "unknown",
      text: observedAt == null || observedAt === "" ? "관측 시각 없음" : "관측 시각을 읽을 수 없음",
    };
  }
  const ageMs = now - at;
  return { ageMs, level: ageLevel(ageMs, thresholds), text: formatAge(ageMs) };
}
