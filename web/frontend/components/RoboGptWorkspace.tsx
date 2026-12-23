import { useEffect, useRef, useState } from "react";

import { EmergencyStopButton } from "./EmergencyStopButton";
import { ChatView, type ChatLineView } from "./RoboGPT/ChatView";
import { StreamView } from "./RoboGPT/StreamView";
import { useSpeechToText } from "../hooks/useSpeechToText";
import { useTextToSpeech } from "../hooks/useTextToSpeech";
import { httpDialogConversations } from "../lib/dialogConversations";
import { dialogNoticeTier, isAdmittedDialogGrasp, spokenDialogText } from "../lib/dialogNotice";
import {
  describeDialogReject,
  formatAssistantLine,
  httpDialogTurns,
} from "../lib/dialogTurn";
import {
  emptyConversation,
  readConversations,
  titleFromLines,
  writeConversations,
  type GptConversation,
} from "../lib/gptHistory";
import { graspQueryStatus } from "../lib/telemetry";
import {
  captureStreamFrame,
  overlayBoxFromDetections,
  type FrozenStreamFrame,
} from "../lib/streamFrame";
import { situationTurns } from "../lib/situationLog";
import type { GraspObservation, RobotSnapshot, RuntimeSnapshot, TelemetryDetections } from "../types/control";
import type { TelemetryConnectionState } from "../lib/telemetry";

interface RoboGptWorkspaceProps {
  operatorToken: string;
  robot?: RobotSnapshot | null;
  runtime?: RuntimeSnapshot | null;
  detections?: TelemetryDetections | null;
  grasp?: GraspObservation | null;
  wsState?: TelemetryConnectionState;
  lastRevision?: number | null;
  /** 테스트용. 주면 라이브 프레임 대신 이 함수가 얼린 장을 돌려준다. */
  captureFrame?: () => FrozenStreamFrame | null;
}

/**
 * 대화 추적 + 관측 분할. POST /api/dialog/turns `{text}` 만.
 * 웹이 /api/chat/agent · /api/snapshots · 클릭 잡기 경로를 부르지 않는다.
 * 허용된 동작은 서버가 같은 턴에서 실행한다.
 */
export function RoboGptWorkspace({
  operatorToken,
  robot = null,
  runtime = null,
  detections = null,
  grasp = null,
  wsState,
  lastRevision = null,
  captureFrame,
}: RoboGptWorkspaceProps) {
  const [conversations, setConversations] = useState<GptConversation[]>([]);
  const [activeId, setActiveId] = useState<string>("");
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [frames, setFrames] = useState<Record<string, FrozenStreamFrame>>({});
  const inFlight = useRef(false);
  const seq = useRef(0);
  const frameRef = useRef<HTMLImageElement | null>(null);
  const pendingFreeze = useRef<FrozenStreamFrame | null>(null);
  const spokenIds = useRef(new Set<string>());
  const { speak } = useTextToSpeech();

  const graspStatus = graspQueryStatus(grasp);
  const emphasisDetectionId =
    graspStatus === "ready" && grasp?.chosen != null ? grasp.chosen.detection_id : null;

  useEffect(() => {
    let stopped = false;

    async function load(): Promise<void> {
      const local = readConversations();
      if (operatorToken.trim() === "") {
        applyLoaded(local);
        return;
      }
      try {
        const remote = await httpDialogConversations.list(operatorToken);
        if (stopped) return;
        if (remote.length > 0) {
          applyLoaded(remote);
          writeConversations(remote);
          return;
        }
        if (local.length > 0) {
          applyLoaded(local);
          void httpDialogConversations.save(operatorToken, local).catch(() => undefined);
          return;
        }
        applyLoaded([]);
      } catch {
        if (!stopped) applyLoaded(local);
      }
    }

    function applyLoaded(items: GptConversation[]): void {
      if (items.length === 0) {
        const created = emptyConversation();
        setConversations([created]);
        setActiveId(created.id);
        writeConversations([created]);
        return;
      }
      setConversations(items);
      setActiveId(items[0]?.id ?? "");
    }

    void load();
    return () => {
      stopped = true;
    };
  }, [operatorToken]);

  const active = conversations.find((item) => item.id === activeId) ?? conversations[0];
  const trimmed = draft.trim();
  const canSend =
    trimmed.length > 0 &&
    trimmed.length <= 2000 &&
    operatorToken.trim() !== "" &&
    !sending;

  function persist(next: GptConversation[]): void {
    setConversations(next);
    writeConversations(next);
    if (operatorToken.trim() !== "") {
      void httpDialogConversations.save(operatorToken, next).catch(() => undefined);
    }
  }

  function patchActive(update: (current: GptConversation) => GptConversation): void {
    setConversations((items) => {
      const next = items.map((item) => (item.id === activeId ? update(item) : item));
      writeConversations(next);
      if (operatorToken.trim() !== "") {
        void httpDialogConversations.save(operatorToken, next).catch(() => undefined);
      }
      return next;
    });
  }

  function startNew(): void {
    const created = emptyConversation();
    persist([created, ...conversations.filter((item) => item.id !== created.id)]);
    setActiveId(created.id);
    setDraft("");
  }

  function removeConversation(id: string): void {
    const remaining = conversations.filter((item) => item.id !== id);
    if (remaining.length === 0) {
      const created = emptyConversation();
      persist([created]);
      setActiveId(created.id);
      return;
    }
    persist(remaining);
    if (id === activeId) {
      setActiveId(remaining[0]?.id ?? "");
    }
  }

  function freezeNow(): FrozenStreamFrame | null {
    if (captureFrame != null) {
      return captureFrame();
    }
    return captureStreamFrame(
      frameRef.current,
      overlayBoxFromDetections(detections?.detections, emphasisDetectionId),
    );
  }

  async function send(textOverride?: string): Promise<void> {
    const text = (textOverride ?? draft).trim();
    if (text.length < 1 || text.length > 2000) return;
    if (operatorToken.trim() === "" || inFlight.current || active === undefined) return;
    inFlight.current = true;
    setSending(true);
    seq.current += 1;
    const operatorLine: ChatLineView = { id: `operator:${seq.current}`, role: "operator", text };
    pendingFreeze.current = freezeNow();
    patchActive((current) => ({
      ...current,
      title: titleFromLines([...current.lines, operatorLine]),
      updatedAt: Date.now(),
      lines: [...current.lines, operatorLine],
    }));
    setDraft("");
    try {
      const response = await httpDialogTurns.submit(text, operatorToken);
      seq.current += 1;
      const assistantId = `assistant:${seq.current}`;
      const notice = dialogNoticeTier(response);
      const reply: ChatLineView = {
        id: assistantId,
        role: "assistant",
        text: formatAssistantLine(response),
        notice,
        reasons: response.reasons,
      };
      const frozen = pendingFreeze.current;
      pendingFreeze.current = null;
      if (frozen != null && isAdmittedDialogGrasp(response)) {
        setFrames((current) => ({ ...current, [assistantId]: frozen }));
      }
      patchActive((current) => ({
        ...current,
        updatedAt: Date.now(),
        lines: [...current.lines, reply],
      }));
      const spoken = spokenDialogText(response);
      if (spoken != null) {
        speak(spoken);
      }
    } catch (caught: unknown) {
      seq.current += 1;
      const reply: ChatLineView = {
        id: `assistant:${seq.current}`,
        role: "assistant",
        text: describeDialogReject(caught).text,
        notice: "tier1",
      };
      pendingFreeze.current = null;
      patchActive((current) => ({
        ...current,
        updatedAt: Date.now(),
        lines: [...current.lines, reply],
      }));
    } finally {
      inFlight.current = false;
      setSending(false);
    }
  }

  const speech = useSpeechToText({
    enabled: operatorToken.trim() !== "",
    onPreview: (text) => {
      setDraft(text);
    },
    onCommand: (text) => {
      setDraft(text);
      void send(text);
    },
  });

  const observed = situationTurns({
    runtime,
    reject: null,
    awaitingAdmission: false,
    detections: undefined,
  });

  useEffect(() => {
    for (const turn of observed) {
      if (turn.weight !== "high") {
        continue;
      }
      if (spokenIds.current.has(turn.id)) {
        continue;
      }
      spokenIds.current.add(turn.id);
      speak(turn.text);
    }
  }, [observed, speak]);

  const lines: ChatLineView[] = active?.lines ?? [];

  return (
    <div className="gpt-cockpit" data-testid="gpt-cockpit">
      <div className="gpt-halt" data-testid="gpt-halt">
        <EmergencyStopButton operatorToken={operatorToken} compact testId="robogpt-halt-estop" />
      </div>
      <StreamView
        operatorToken={operatorToken}
        detections={detections}
        wsState={wsState}
        robot={robot}
        runtime={runtime}
        lastRevision={lastRevision}
        emphasisDetectionId={emphasisDetectionId}
        frameRef={frameRef}
      />
      <ChatView
        conversations={conversations}
        activeId={active?.id ?? ""}
        lines={lines}
        frames={frames}
        observed={observed}
        draft={draft}
        sending={sending}
        canSend={canSend}
        hasOperatorToken={operatorToken.trim() !== ""}
        listening={speech.listening}
        micOn={speech.manual}
        speechSupported={speech.supported}
        onSelectConversation={setActiveId}
        onNewConversation={startNew}
        onRemoveConversation={removeConversation}
        onDraftChange={setDraft}
        onSend={() => {
          void send();
        }}
        onToggleMic={speech.toggleManual}
      />
    </div>
  );
}
