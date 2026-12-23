import { useEffect, useRef, useState } from "react";

import { apiRequest } from "../lib/api";
import { toOpsError, type OpsError } from "../lib/opsError";
import {
  describeStopOutcome,
  observedIdle,
  outcomeAfterRequest,
  outcomeFromObservation,
  type StopOutcome,
} from "../lib/runtimeStop";
import type { StalenessThresholds } from "../lib/staleness";
import type { RuntimeSnapshot } from "../types/control";

export const RUNTIME_STOP_PATH = "/api/runtime/stop";

interface RuntimeStopPanelProps {
  operatorToken: string;
  runtime: RuntimeSnapshot | null | undefined;
  /** 런타임 관측의 신선도 판단에 쓰는 시각. `RobotSnapshot.observed_at` 을 씁니다. */
  observedAt: string | null | undefined;
  now?: number;
  thresholds?: StalenessThresholds | null;
  /** 실습 상단 한 줄. 페이지를 밀어 내리는 전면 패널이 아니다. */
  compact?: boolean;
}

/**
 * 런타임 중지 — `POST /api/runtime/stop`.
 *
 * ## 이 패널이 지키는 것
 *
 * **⑴ 「비상정지」라고 부르지 않습니다.** 현장 SOP §5-4 가 「절대 하지 말 것」으로
 * 박아 둔 항목입니다. 급할 때 사람이 화면을 찾게 되기 때문입니다. 진짜 비상은
 * 빨간 물리 버튼이고, 그 표기가 **상시** 있어야 합니다.
 *
 * **⑵ 다른 요청과 독립입니다.** 전송 중이어도 정지 버튼은 잠기지 않습니다.
 * 잠그면 시스템이 고장 나 보일 때 정확히 그 순간 정지 수단이 사라집니다.
 * 중복 클릭은 「같은 요청이 이미 나가 있는 동안」만 막고, 결과가 돌아오면 다시
 * 누를 수 있습니다.
 *
 * **⑶ 보냈다 ≠ 섰다.** 200 응답만으로 「정지됨」을 보여 주지 않습니다. 관측이
 * 대기 상태로 바뀌어야 완료입니다. 실패하면 화면을 평상 상태로 되돌리지 않고
 * 재시도와 오류 원문을 남깁니다.
 */
export function RuntimeStopPanel({
  operatorToken,
  runtime,
  observedAt,
  now,
  thresholds,
  compact = false,
}: RuntimeStopPanelProps) {
  const [outcome, setOutcome] = useState<StopOutcome | null>(null);
  const [error, setError] = useState<OpsError | null>(null);
  const [inFlight, setInFlight] = useState(false);
  const at = now ?? Date.now();
  const idleNow = observedIdle(runtime, observedAt, at, thresholds);

  // pending 은 관측으로만 풀립니다. 타이머로 성공시키지 않습니다.
  const outcomeRef = useRef(outcome);
  outcomeRef.current = outcome;
  useEffect(() => {
    const current = outcomeRef.current;
    if (current !== "pending") {
      return;
    }
    const next = outcomeFromObservation(current, idleNow);
    if (next !== current) {
      setOutcome(next);
    }
  }, [idleNow]);

  async function stop(): Promise<void> {
    if (inFlight) {
      return;
    }
    setInFlight(true);
    setError(null);
    // 화면이 쓰는 시계와 같은 것으로 판정한다. Date.now() 를 쓰면 주입한
    // `now` 가 무시되고, 픽스처 관측 시각이 벽시계와 어긋나는 순간
    // unknown_control_state 로 떨어진다.
    const idleBefore = observedIdle(runtime, observedAt, at, thresholds);
    try {
      await apiRequest<unknown>(RUNTIME_STOP_PATH, {
        method: "POST",
        token: operatorToken,
      });
      setOutcome(outcomeAfterRequest(true, idleBefore));
    } catch (caught) {
      setOutcome(outcomeAfterRequest(false, idleBefore));
      setError(toOpsError("stop", caught));
    } finally {
      setInFlight(false);
    }
  }

  const view = outcome === null ? null : describeStopOutcome(outcome);

  return (
    <section
      className={compact ? "halt-runtime" : "panel stop-panel"}
      aria-labelledby="runtime-stop-heading"
    >
      {compact ? (
        <h2 id="runtime-stop-heading" className="visually-hidden">
          런타임 중지
        </h2>
      ) : (
        <>
          <p className="plane-kicker">명령</p>
          <h2 id="runtime-stop-heading">런타임 중지</h2>
        </>
      )}

      <button
        type="button"
        className={compact ? "stop-button stop-button-compact" : "stop-button"}
        data-testid="runtime-stop"
        // 다른 요청이 나가 있어도 잠그지 않습니다. 같은 요청 중복만 막습니다.
        disabled={inFlight}
        aria-describedby="runtime-stop-notice"
        onClick={() => void stop()}
      >
        {inFlight ? "중지 요청 보내는 중…" : "런타임 중지"}
      </button>

      <p className="stop-physical" id="runtime-stop-notice" data-testid="physical-estop-notice">
        <strong>진짜 비상 정지는 빨간 물리 버튼입니다.</strong> 이 버튼은 런타임 작업을
        멈추라고 요청할 뿐이며, 멈춘 것을 보장하지 않습니다.
      </p>
      {compact ? null : (
        <p className="muted stop-scope" data-testid="stop-scope">
          여기서 말하는 것은 <strong>런타임(작업 워커)</strong> 입니다. 팔이 실제로 섰는지는
          관절 위치 변화로 판정하며 이 패널이 답하지 않습니다.
        </p>
      )}

      {view !== null ? (
        <div
          className="stop-outcome"
          data-testid="stop-outcome"
          data-outcome={view.outcome}
          data-settled={view.settled ? "true" : "false"}
          role="status"
          aria-live="polite"
        >
          <p className="stop-outcome-headline">{view.headline}</p>
          {view.action !== null ? (
            <p className="stop-outcome-action" data-testid="stop-outcome-action">
              {view.action}
            </p>
          ) : null}
        </div>
      ) : null}

      {error !== null ? (
        <div className="banner banner-error" role="alert" data-testid="stop-error">
          <p>
            <strong>정지 실패</strong> — {error.message}
          </p>
          <button type="button" data-testid="stop-retry" onClick={() => void stop()}>
            정지 다시 시도
          </button>
        </div>
      ) : null}
    </section>
  );
}
