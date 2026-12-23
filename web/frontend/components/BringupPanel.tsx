import { useState } from "react";

import type { BringupAction } from "@shared/types";
import { ApiError, apiRequest } from "../lib/api";
import {
  BRINGUP_PATH,
  bringupToggleBody,
  canStartBringup,
  canStopBringup,
  formatContainerRunning,
  formatLinkRunning,
  formatManaged,
  type BringupProbe,
} from "../lib/bringup";
import { ErrorBanner } from "./ErrorBanner";

interface BringupPanelProps {
  operatorToken: string;
  probe: BringupProbe;
  onObserved: () => Promise<void>;
}

/**
 * GET 관측과 POST on/off. 켠 뒤에는 GET이 다시 말할 때까지 running을 바꾸지 않는다.
 */
export function BringupPanel({ operatorToken, probe, onObserved }: BringupPanelProps) {
  const [sending, setSending] = useState<BringupAction | null>(null);
  const [error, setError] = useState<string | null>(null);

  const snapshot = probe.status === "ok" ? probe.snapshot : null;
  const canStart = snapshot !== null && canStartBringup(snapshot) && sending === null;
  const canStop = snapshot !== null && canStopBringup(snapshot) && sending === null;

  async function toggle(action: BringupAction): Promise<void> {
    if (operatorToken.trim() === "" || sending !== null) return;
    if (action === "on" && !canStart) return;
    if (action === "off" && !canStop) return;
    setSending(action);
    setError(null);
    try {
      await apiRequest(BRINGUP_PATH, {
        method: "POST",
        token: operatorToken,
        body: bringupToggleBody(action),
      });
    } catch (caught: unknown) {
      setError(caught instanceof ApiError ? caught.message : String(caught));
    }
    await onObserved();
    setSending(null);
  }

  return (
    <section className="panel bringup-panel" data-testid="bringup-panel">
      <div className="panel-header">
        <h2>드라이버 브링업</h2>
      </div>
      <p className="muted">
        GET /api/bringup 관측입니다. last POST가 아닙니다. 호스트 launch는 웹이 켜고 끌 수
        없습니다. /onrobot/status 는 이 계약에 없습니다.
      </p>
      <BringupFacts probe={probe} />
      <ErrorBanner message={error} />
      <div className="panel-actions">
        <button
          type="button"
          data-testid="bringup-on"
          disabled={!canStart || operatorToken.trim() === ""}
          onClick={() => {
            void toggle("on");
          }}
        >
          켜기
        </button>
        <button
          type="button"
          data-testid="bringup-off"
          disabled={!canStop || operatorToken.trim() === ""}
          onClick={() => {
            void toggle("off");
          }}
        >
          끄기
        </button>
      </div>
    </section>
  );
}

function BringupFacts({ probe }: { probe: BringupProbe }) {
  if (probe.status === "unread") {
    return (
      <p className="muted" data-testid="bringup-unread">
        확인 전
      </p>
    );
  }
  if (probe.status === "error") {
    return (
      <p className="banner banner-error" role="alert" data-testid="bringup-error">
        {probe.detail}
      </p>
    );
  }
  const { snapshot } = probe;
  return (
    <dl className="facts" data-testid="bringup-facts">
      <div>
        <dt>드라이버 링크</dt>
        <dd data-testid="bringup-running">{formatLinkRunning(snapshot.running)}</dd>
      </div>
      <div>
        <dt>관리 주체</dt>
        <dd data-testid="bringup-managed">{formatManaged(snapshot.managed)}</dd>
      </div>
      <div>
        <dt>robot-driver</dt>
        <dd data-testid="bringup-container">{formatContainerRunning(snapshot.container_running)}</dd>
      </div>
      <div>
        <dt>상세</dt>
        <dd data-testid="bringup-detail">{snapshot.detail}</dd>
      </div>
    </dl>
  );
}
