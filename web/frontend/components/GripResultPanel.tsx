import type { ReactNode } from "react";

import {
  compareWidth,
  gripDetection,
  widthVerdictView,
  type GripResult,
} from "../lib/gripResult";

interface GripResultPanelProps {
  /** 아직 파지 결과가 없으면 null. 「실패」가 아니라 「없음」입니다. */
  result: GripResult | null | undefined;
  /**
   * 파지 계획이 낸 **계산한 대상 폭**(m). `GripperCommand` 응답에는 없고
   * `GraspChosen.width_m` 에서 옵니다. 알고 있는 쪽에서 넘겨줄 때만 보여 줍니다 —
   * 없으면 그 행을 안 그립니다. 다른 값으로 대신 채우지 않습니다.
   */
  plannedGraspWidthM?: number | null;
  /**
   * 빈 손 닫힘 폭(m). 측정값이라 기본값이 없고 아직 계약 경로에 안 실립니다.
   * 없으면 감지 사각 여부를 말하지 않습니다.
   */
  emptyClosedM?: number | null;
  /** result·planned 가 둘 다 없을 때만. absent 와 empty 를 한 줄로 합치지 않습니다. */
  emptyCopy?: string;
}

const mm = (value: number): string => `${value.toFixed(1)} mm`;
const EMPTY_COPY = "아직 파지 결과가 없습니다.";

function Shell({ children }: { children: ReactNode }) {
  return (
    <section className="panel grip-result" aria-labelledby="grip-result-heading">
      <p className="plane-kicker">관측</p>
      <h2 id="grip-result-heading">파지 결과</h2>
      {children}
    </section>
  );
}

/**
 * 파지 결과 — **두 수를 나란히 놓는 것이 이 패널의 전부입니다.**
 *
 * 09-08 실기에서 파지가 「성공」으로 보고됐다가 물러났습니다. 계획 55.8 mm 에
 * 실측 33.6 mm 였고, **22.2 mm 차이가 「다른 데를 물었다」의 신호였는데 아무도
 * 읽지 않았습니다.** 같은 날 조준에 성공한 회차는 21.8 대 21.9 로 0.1 mm 였습니다.
 *
 * **두 수만으로 사람이 가릅니다.** 그래서 「성공」을 크게 쓰지 않고 두 수와 그
 * 차이를 크게 씁니다. 한 수만 있어도 그 수를 보여 줍니다.
 */
export function GripResultPanel({
  result,
  plannedGraspWidthM = null,
  emptyClosedM = null,
  emptyCopy = EMPTY_COPY,
}: GripResultPanelProps) {
  const planned = plannedGraspWidthM ?? null;

  if (result == null && planned == null) {
    return (
      <Shell>
        <p className="muted" data-testid="grip-result-empty">
          {emptyCopy}
        </p>
      </Shell>
    );
  }

  if (result == null && planned != null) {
    return (
      <Shell>
        <dl className="facts grip-widths" data-testid="grip-widths">
          <div>
            <dt>계산한 대상 폭</dt>
            <dd data-testid="grip-planned-grasp">{mm(planned * 1000)}</dd>
          </div>
        </dl>
      </Shell>
    );
  }

  if (result == null) {
    return null;
  }

  const widths = compareWidth(result);
  const verdict = widthVerdictView(result);
  const detection = gripDetection(result, emptyClosedM);

  return (
    <Shell>
      {/* 「성공」을 크게 쓰지 않습니다. 09-08 에 success=true 인 채로 틀렸습니다. */}
      <p className="grip-detection" data-testid="grip-detection" data-kind={detection.kind}>
        <strong>잡힘 감지: {detection.kind === "held" ? "예" : "아니오"}</strong>
        {detection.kind !== "held" ? <> — {detection.text}</> : null}
      </p>

      <dl className="facts grip-widths" data-testid="grip-widths">
        {/* 폭이 셋이라 각각 무엇인지 이름으로 갈라 둡니다. 09-08 에 계산 21.8 ·
            명령 46.6 · 관측 21.9 로 셋이 다 달랐습니다. */}
        {planned != null ? (
          <div>
            <dt>계산한 대상 폭</dt>
            <dd data-testid="grip-planned-grasp">{mm(planned * 1000)}</dd>
          </div>
        ) : null}
        <div>
          <dt>명령 개구폭</dt>
          <dd data-testid="grip-commanded">{mm(widths.commandedMm)}</dd>
        </div>
        <div>
          <dt>관측 폭</dt>
          <dd data-testid="grip-measured">
            {widths.measuredMm === null ? "읽지 못함" : mm(widths.measuredMm)}
          </dd>
        </div>
        <div>
          {/* 「차이」라고만 적으면 어느 쌍인지 모릅니다. 화면이 그 쌍을 말합니다. */}
          <dt data-testid="grip-difference-label">{widths.differenceLabel}</dt>
          <dd data-testid="grip-difference">
            {widths.differenceMm === null ? "" : mm(widths.differenceMm)}
          </dd>
        </div>
      </dl>

      <p
        className={verdict.kind === "matched" ? "muted" : "banner banner-warn"}
        data-testid="grip-verdict"
        data-kind={verdict.kind}
        role={verdict.kind === "mismatched" ? "alert" : undefined}
      >
        {verdict.kind === "matched"
          ? "명령 개구폭과 관측 폭이 허용 오차 안입니다. 계획한 부위를 물었다는 뜻은 아닙니다."
          : verdict.text}
      </p>
    </Shell>
  );
}
