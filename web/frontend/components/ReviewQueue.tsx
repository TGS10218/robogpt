import { FormEvent, useCallback, useEffect, useState } from "react";

import { apiRequest, ApiError } from "../lib/api";
import type {
  JogAxis,
  ReviewDecision,
  ReviewDecisionResponse,
  ReviewItemStatus,
  ReviewQueueItem,
  ReviewQueueResponse,
  ReviewSubmitResponse,
  RulesResponse,
  StoredRule,
} from "../types/control";
import { JOG_AXES } from "../types/control";
import { ErrorBanner } from "./ErrorBanner";

const QUEUE_SUBMIT_KINDS = ["home", "jog", "stop"] as const;

type QueueSubmitKind = (typeof QUEUE_SUBMIT_KINDS)[number];

function parseQueueKind(value: string): QueueSubmitKind {
  for (const kind of QUEUE_SUBMIT_KINDS) {
    if (kind === value) {
      return kind;
    }
  }
  return "home";
}

function parseJogAxis(value: string): JogAxis {
  for (const axis of JOG_AXES) {
    if (axis === value) {
      return axis;
    }
  }
  return "x";
}

interface ReviewQueueProps {
  operatorToken: string;
  viewToken: string;
}

interface BadgeSpec {
  label: string;
  className: string;
}

function badgeFor(status: ReviewItemStatus): BadgeSpec {
  if (status === "needs_review") {
    return { label: "needs_review", className: "badge badge-pending" };
  }
  if (status === "accepted") {
    return { label: "accepted", className: "badge badge-approved" };
  }
  if (status === "executed") {
    return { label: "executed", className: "badge badge-approved" };
  }
  if (status === "rejected") {
    return { label: "rejected", className: "badge badge-rejected" };
  }
  return { label: "needs_reconfirm", className: "badge badge-reconfirm" };
}

export function ReviewQueue({ operatorToken, viewToken }: ReviewQueueProps) {
  const [items, setItems] = useState<ReviewQueueItem[]>([]);
  const [rules, setRules] = useState<StoredRule[] | null>(null);
  const [rulesOpen, setRulesOpen] = useState(false);
  const [reconfirmItem, setReconfirmItem] = useState<ReviewQueueItem | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [enqueueKind, setEnqueueKind] = useState<QueueSubmitKind>("home");
  const [enqueueSummary, setEnqueueSummary] = useState("");
  const [enqueueAxis, setEnqueueAxis] = useState<JogAxis>("x");
  const [enqueueDistance, setEnqueueDistance] = useState(1);
  const [enqueueBusy, setEnqueueBusy] = useState(false);

  const loadQueue = useCallback(async () => {
    setError(null);
    try {
      const listed = await apiRequest<ReviewQueueResponse>("/api/review-queue", {
        token: operatorToken,
      });
      setItems(listed.items);
    } catch (caught) {
      setItems([]);
      setError(caught instanceof ApiError ? caught.message : "승인 큐를 불러오지 못했습니다.");
    }
  }, [operatorToken]);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  async function decide(itemId: string, decision: ReviewDecision): Promise<void> {
    setPendingId(itemId);
    setError(null);
    try {
      const result = await apiRequest<ReviewDecisionResponse>(
        `/api/review-queue/${itemId}/decision`,
        {
          method: "POST",
          token: operatorToken,
          body: { decision },
        },
      );
      setItems((current) => {
        const next = current.map((item) => (item.item_id === itemId ? result.item : item));
        if (result.item.status === "executed" || result.item.status === "rejected") {
          return next.filter((item) => item.item_id !== itemId);
        }
        return next;
      });
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "결정 전송에 실패했습니다.");
      await loadQueue();
    } finally {
      setPendingId(null);
    }
  }

  function requestApprove(item: ReviewQueueItem): void {
    if (item.status === "needs_reconfirm") {
      setReconfirmItem(item);
      return;
    }
    void decide(item.item_id, "approve");
  }

  async function confirmReapprove(): Promise<void> {
    if (reconfirmItem === null) {
      return;
    }
    const itemId = reconfirmItem.item_id;
    setReconfirmItem(null);
    await decide(itemId, "approve");
  }

  async function submitQueue(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    const summary = enqueueSummary.trim();
    if (summary.length === 0) {
      setError("요약을 입력하세요.");
      return;
    }
    if (enqueueKind === "jog" && (enqueueDistance === 0 || !Number.isFinite(enqueueDistance))) {
      setError("jog는 0이 아닌 거리가 필요합니다.");
      return;
    }
    setEnqueueBusy(true);
    setError(null);
    const command =
      enqueueKind === "jog"
        ? {
            command_id: crypto.randomUUID(),
            kind: enqueueKind,
            axis: enqueueAxis,
            distance: enqueueDistance,
          }
        : { command_id: crypto.randomUUID(), kind: enqueueKind };
    try {
      await apiRequest<ReviewSubmitResponse>("/api/review-queue", {
        method: "POST",
        token: operatorToken,
        body: { command, summary },
      });
      setEnqueueSummary("");
      await loadQueue();
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "큐 투입에 실패했습니다.");
    } finally {
      setEnqueueBusy(false);
    }
  }

  const jogReady =
    enqueueKind !== "jog" || (enqueueDistance !== 0 && Number.isFinite(enqueueDistance));
  const canSubmit = !enqueueBusy && enqueueSummary.trim().length > 0 && jogReady;

  async function openRules(): Promise<void> {
    setError(null);
    try {
      const listed = await apiRequest<RulesResponse>("/api/rules", { viewToken });
      setRules(listed.rules);
      setRulesOpen(true);
    } catch (caught) {
      setRules(null);
      setError(caught instanceof ApiError ? caught.message : "규칙을 불러오지 못했습니다.");
    }
  }

  return (
    <section className="panel" aria-labelledby="review-queue-heading">
      <div className="panel-header">
        <h2 id="review-queue-heading">승인 큐</h2>
        <div className="panel-actions">
          <button type="button" onClick={() => void loadQueue()}>
            새로고침
          </button>
          <button type="button" onClick={() => void openRules()}>
            규칙 보기
          </button>
        </div>
      </div>
      <ErrorBanner message={error} />
      <form
        className="queue-form"
        aria-label="큐 투입"
        onSubmit={(event) => void submitQueue(event)}
      >
        <label>
          명령
          <select
            data-testid="queue-kind"
            value={enqueueKind}
            onChange={(event) => setEnqueueKind(parseQueueKind(event.target.value))}
          >
            {QUEUE_SUBMIT_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {kind}
              </option>
            ))}
          </select>
        </label>
        {enqueueKind === "jog" ? (
          <>
            <label>
              축
              <select
                data-testid="queue-jog-axis"
                value={enqueueAxis}
                onChange={(event) => setEnqueueAxis(parseJogAxis(event.target.value))}
              >
                {JOG_AXES.map((axis) => (
                  <option key={axis} value={axis}>
                    {axis}
                  </option>
                ))}
              </select>
            </label>
            <label>
              거리
              <input
                data-testid="queue-jog-distance"
                type="number"
                step="0.1"
                min={-10}
                max={10}
                value={enqueueDistance}
                onChange={(event) => setEnqueueDistance(Number(event.target.value))}
              />
            </label>
          </>
        ) : null}
        <label>
          요약
          <input
            data-testid="queue-summary"
            type="text"
            required
            maxLength={2000}
            value={enqueueSummary}
            onChange={(event) => setEnqueueSummary(event.target.value)}
          />
        </label>
        <button type="submit" data-testid="queue-submit" disabled={!canSubmit}>
          투입
        </button>
      </form>
      {items.length === 0 ? (
        <p className="empty">대기 중인 검토 항목이 없습니다.</p>
      ) : (
        <ul className="queue-list">
          {items.map((item) => {
            const busy = pendingId === item.item_id;
            const badge = badgeFor(item.status);
            return (
              <li key={item.item_id} className="queue-item">
                <button
                  type="button"
                  className="queue-body"
                  data-testid={`review-item-${item.item_id}`}
                  onClick={() => {
                    if (item.status === "needs_reconfirm") {
                      setReconfirmItem(item);
                    }
                  }}
                >
                  <span className={badge.className} data-testid={`review-badge-${item.item_id}`}>
                    {badge.label}
                  </span>
                  <p>{item.summary}</p>
                  <p className="muted">
                    {item.source} · {item.created_at}
                  </p>
                  {item.last_error !== null ? (
                    <p className="muted">마지막 오류: {item.last_error}</p>
                  ) : null}
                  <p className="muted">대기 명령: {item.command.kind}</p>
                </button>
                <div className="panel-actions">
                  <button type="button" disabled={busy} onClick={() => requestApprove(item)}>
                    승인
                  </button>
                  <button
                    type="button"
                    className="danger-outline"
                    disabled={busy}
                    onClick={() => void decide(item.item_id, "reject")}
                  >
                    반려
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {reconfirmItem !== null ? (
        <div className="dialog-backdrop" role="presentation" onClick={() => setReconfirmItem(null)}>
          <aside
            className="dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="reconfirm-heading"
            data-testid="reconfirm-dialog"
            onClick={(event) => event.stopPropagation()}
          >
            <h3 id="reconfirm-heading">재확인 필요</h3>
            <p>시스템 재시작으로 인해 재확인이 필요합니다</p>
            <div className="panel-actions">
              <button type="button" onClick={() => void confirmReapprove()}>
                재승인
              </button>
              <button type="button" className="danger-outline" onClick={() => setReconfirmItem(null)}>
                취소
              </button>
            </div>
          </aside>
        </div>
      ) : null}
      {rulesOpen && rules !== null ? (
        <div className="dialog-backdrop" role="presentation" onClick={() => setRulesOpen(false)}>
          <aside
            className="dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="rules-heading"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="panel-header">
              <h3 id="rules-heading">규칙</h3>
              <button type="button" onClick={() => setRulesOpen(false)}>
                닫기
              </button>
            </div>
            {rules.length === 0 ? (
              <p className="empty">등록된 규칙이 없습니다.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th scope="col">종류</th>
                    <th scope="col">사용</th>
                    <th scope="col">내용</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.map((rule) => (
                    <tr key={rule.rule_id}>
                      <td>{rule.kind}</td>
                      <td>{rule.enabled ? "사용" : "중지"}</td>
                      <td>{rule.content}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </aside>
        </div>
      ) : null}
    </section>
  );
}
