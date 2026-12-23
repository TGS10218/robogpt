import { observationAge, type StalenessThresholds } from "../lib/staleness";

interface ObservationAgeProps {
  observedAt: string | null | undefined;
  now: number;
  /**
   * 임계는 아직 정해지지 않았습니다(결정 큐 45). 주지 않으면 나이만 보여 주고
   * 판정하지 않습니다 — 기본값을 지어내면 그 숫자가 계약처럼 굳습니다.
   */
  thresholds?: StalenessThresholds | null;
  testId?: string;
}

const LEVEL_TEXT = {
  fresh: "최신",
  aging: "지연",
  stale: "오래됨",
  unknown: "판정 없음",
} as const;

/**
 * 관측 나이를 사람이 읽을 수 있게 보여 줍니다.
 *
 * 화면이 어제 값을 「연결됨」으로 14.4시간 보여준 사고가 있었습니다. 원인은
 * 관측 시각을 문자열로만 적고 나이를 계산하지 않은 것입니다. 급할 때 사람은
 * 뺄셈을 하지 않습니다.
 *
 * 상태를 **색으로만** 구분하지 않습니다 — `data-level` 과 함께 글자로도 적습니다.
 */
export function ObservationAge({ observedAt, now, thresholds, testId }: ObservationAgeProps) {
  const age = observationAge(observedAt, now, thresholds);
  const stale = age.level === "stale";
  return (
    <span
      className="observation-age"
      data-level={age.level}
      data-testid={testId ?? "observation-age"}
      // 오래된 값은 보조 기술에도 알립니다. 조용히 낡아 가는 것이 이 사고의 형태였습니다.
      role={stale ? "status" : undefined}
      aria-live={stale ? "polite" : undefined}
    >
      <span className="observation-age-value">{age.text}</span>
      {age.level !== "unknown" ? (
        <span className="observation-age-level">{LEVEL_TEXT[age.level]}</span>
      ) : null}
    </span>
  );
}
