import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RoboGptWorkspace } from "./RoboGptWorkspace";
import { DIALOG_CONVERSATIONS_PATH } from "../lib/dialogConversations";
import { DIALOG_TURNS_PATH } from "../lib/dialogTurn";
import { PICK_AND_PLACE_PATH } from "../lib/pickPlace";
import { readConversations } from "../lib/gptHistory";
import { installFetchHarness } from "../test/fetchHarness";

const PIXEL =
  "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==";

async function openWorkspace(
  http: ReturnType<typeof installFetchHarness>,
  extra: Parameters<typeof RoboGptWorkspace>[0] = { operatorToken: "op" },
) {
  render(<RoboGptWorkspace {...extra} operatorToken={extra.operatorToken ?? "op"} />);
  await waitFor(() => {
    expect(http.calls.some((call) => call.url === DIALOG_CONVERSATIONS_PATH)).toBe(true);
    expect(http.calls.some((call) => call.url === "/api/stream-session")).toBe(true);
  });
  await act(async () => {
    http.respond(DIALOG_CONVERSATIONS_PATH, 200, { conversations: [] });
    http.respond("/api/stream-session", 200, {
      ok: true,
      cookie: "rokey_stream=x",
      expires_at: "2099-01-01T00:00:00Z",
      max_age_seconds: 60,
    });
  });
}

function dialogBody(over: Record<string, unknown> = {}) {
  return {
    turn_id: "turn-1",
    transcript_id: "tr-1",
    text: "첫 지시",
    intent_status: "accepted",
    action: "none",
    slots: [],
    reasons: [],
    confidence: 0,
    review_item_id: null,
    assistant_text: "알겠습니다.",
    ...over,
  };
}

describe("RoboGptWorkspace", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("좌측 스트림과 우측 대화를 나누고 강제 정지를 관측 칸에 둔다", async () => {
    const http = installFetchHarness();
    await openWorkspace(http);
    expect(screen.getByTestId("gpt-cockpit")).toBeInTheDocument();
    expect(screen.getByTestId("gpt-stream")).toBeInTheDocument();
    expect(screen.getByTestId("gpt-shell")).toBeInTheDocument();
    expect(screen.getByTestId("robogpt-emergency-stop")).toBeInTheDocument();
    expect(screen.getByTestId("gpt-halt")).toBeInTheDocument();
    expect(screen.getByTestId("robogpt-halt-estop")).toBeInTheDocument();
    expect(screen.getByTestId("gpt-mic")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "RoboGPT 대화형 로봇 제어 센터" })).toBeInTheDocument();
    expect(screen.getByTestId("gpt-control-badge")).toHaveAttribute("data-token-ready", "true");
    expect(screen.getByTestId("gpt-control-badge")).toHaveTextContent("운영자 토큰 입력됨");
    expect(screen.getByTestId("gpt-control-badge")).not.toHaveTextContent("로봇 제어 API 연결됨");
    expect(screen.getByTestId("gpt-control-badge")).not.toHaveTextContent("6종 스킬 활성");
    expect(screen.queryByText(/이 칸은 팔을 움직이지 않습니다/)).not.toBeInTheDocument();
  });

  it("보낸 말을 히스토리에 남기고 새 대화를 따로 연다", async () => {
    const http = installFetchHarness();
    await openWorkspace(http);
    await userEvent.type(screen.getByTestId("gpt-input"), "첫 지시");
    await userEvent.click(screen.getByTestId("gpt-send"));
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === DIALOG_TURNS_PATH)).toBe(true);
    });
    await act(async () => {
      http.respond(DIALOG_TURNS_PATH, 200, dialogBody());
    });
    await waitFor(() => {
      expect(screen.getByTestId("gpt-thread")).toHaveTextContent("알겠습니다.");
    });
    expect(screen.getAllByTestId("gpt-line")[0]).toHaveAttribute("data-role", "operator");
    expect(readConversations()[0]?.lines.length).toBe(2);
    await userEvent.click(screen.getByTestId("gpt-new"));
    expect(screen.getByTestId("gpt-empty")).toBeInTheDocument();
    expect(screen.getAllByTestId("gpt-history-item")).toHaveLength(2);
  });

  it("대화를 지울 수 있다", async () => {
    const http = installFetchHarness();
    await openWorkspace(http);
    expect(screen.getAllByTestId("gpt-history-item")).toHaveLength(1);
    await userEvent.click(screen.getByTestId("gpt-history-delete"));
    expect(screen.getByTestId("gpt-empty")).toBeInTheDocument();
    expect(screen.getAllByTestId("gpt-history-item")).toHaveLength(1);
    expect(screen.getByTestId("gpt-history-item")).toHaveTextContent("새 대화");
  });

  it("1티어 동작은 초록 볼드와 TTS 로 알리고 스냅샷을 붙이며 발명된 agent 경로를 부르지 않는다", async () => {
    const speak = vi.fn();
    const cancel = vi.fn();
    class FakeUtterance {
      lang = "";
      constructor(public text: string) {}
    }
    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    vi.stubGlobal("speechSynthesis", { speak, cancel });
    const http = installFetchHarness();
    await openWorkspace(http, {
      operatorToken: "op",
      captureFrame: () => ({
        dataUrl: PIXEL,
        box: { x: 0.2, y: 0.2, width: 0.1, height: 0.1 },
      }),
    });
    await userEvent.type(screen.getByTestId("gpt-input"), "bolt 잡아줘");
    await userEvent.click(screen.getByTestId("gpt-send"));
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === DIALOG_TURNS_PATH)).toBe(true);
    });
    await act(async () => {
      http.respond(
        DIALOG_TURNS_PATH,
        200,
        dialogBody({
          action: "pick",
          assistant_text: "**[작업 시작] 파지합니다.**",
          reasons: ["keyword pick with a known object label", "pick_and_place admitted"],
        }),
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("gpt-notice-tier1")).toHaveTextContent("파지합니다");
    });
    expect(screen.getByTestId("gpt-notice-tier1")).toHaveAttribute("data-notice", "tier1");
    expect(screen.getAllByTestId("gpt-notice-tier2").map((line) => line.textContent)).toEqual([
      "keyword pick with a known object label",
      "pick_and_place admitted",
    ]);
    expect(screen.getByTestId("gpt-snapshot")).toBeInTheDocument();
    expect(speak).toHaveBeenCalled();
    const uttered = speak.mock.calls[0]?.[0] as FakeUtterance;
    expect(uttered.text).toBe("[작업 시작] 파지합니다.");
    expect(http.calls.every((call) => call.url !== PICK_AND_PLACE_PATH)).toBe(true);
    expect(http.calls.every((call) => !call.url.includes("/api/chat/agent"))).toBe(true);
    expect(http.calls.every((call) => !call.url.includes("/api/snapshots"))).toBe(true);
  });

  it.each([
    { action: "pick", intent_status: "accepted", reasons: ["detections empty; pick_and_place was not started"] },
    { action: "pick", intent_status: "accepted", reasons: ["runtime_busy"] },
    { action: "pick", intent_status: "needs_review", reasons: ["pick without a known object label"] },
    { action: "pick_and_place", intent_status: "needs_review", reasons: ["needs review"] },
  ])("파지가 시작되지 않은 응답에는 스냅샷을 붙이지 않는다: $reasons", async (result) => {
    const http = installFetchHarness();
    await openWorkspace(http, {
      operatorToken: "op",
      captureFrame: () => ({ dataUrl: PIXEL, box: null }),
    });
    await userEvent.type(screen.getByTestId("gpt-input"), "bolt 잡아줘");
    await userEvent.click(screen.getByTestId("gpt-send"));
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === DIALOG_TURNS_PATH)).toBe(true);
    });
    await act(async () => {
      http.respond(DIALOG_TURNS_PATH, 200, dialogBody({
        ...result,
        assistant_text: "파지 작업을 시작하지 않았습니다.",
      }));
    });
    await waitFor(() => {
      expect(screen.getByTestId("gpt-notice-tier1")).toHaveTextContent("시작하지 않았습니다");
    });
    expect(screen.queryByTestId("gpt-snapshot")).not.toBeInTheDocument();
    expect(http.calls.every((call) => call.url !== PICK_AND_PLACE_PATH)).toBe(true);
  });

  it("홈 이동 응답은 초록 카드와 TTS 로 알린다", async () => {
    const speak = vi.fn();
    const cancel = vi.fn();
    class FakeUtterance {
      lang = "";
      constructor(public text: string) {}
    }
    vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
    vi.stubGlobal("speechSynthesis", { speak, cancel });
    const http = installFetchHarness();
    await openWorkspace(http);
    await userEvent.type(screen.getByTestId("gpt-input"), "홈으로 이동해줘");
    await userEvent.click(screen.getByTestId("gpt-send"));
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === DIALOG_TURNS_PATH)).toBe(true);
    });
    await act(async () => {
      http.respond(
        DIALOG_TURNS_PATH,
        200,
        dialogBody({
          action: "home",
          assistant_text: "**[작업 시작] 로봇이 홈 위치로 이동합니다.**",
          reasons: ["컨트롤러 STANDBY"],
        }),
      );
    });
    await waitFor(() => {
      expect(screen.getByTestId("gpt-notice-tier1")).toHaveTextContent(
        "[작업 시작] 로봇이 홈 위치로 이동합니다.",
      );
    });
    expect(screen.getByTestId("gpt-notice-tier1")).toHaveAttribute("data-notice", "tier1");
    const uttered = speak.mock.calls[0]?.[0] as FakeUtterance;
    expect(uttered.text).toBe("[작업 시작] 로봇이 홈 위치로 이동합니다.");
    const turnCall = http.calls.find((call) => call.url === DIALOG_TURNS_PATH);
    expect(turnCall?.init?.headers).toMatchObject({ "X-Operator-Token": "op" });
    expect(turnCall?.init?.headers).not.toHaveProperty("Authorization");
  });

  it("웨이크 중간 전사를 입력창에 채운다", async () => {
    class FakeRecognition {
      lang = "";
      continuous = false;
      interimResults = false;
      onresult: ((event: { results: Array<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null =
        null;
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      start = vi.fn();
      stop = vi.fn();
      abort = vi.fn();
      emit(transcript: string, isFinal: boolean): void {
        this.onresult?.({ results: [{ isFinal, 0: { transcript } }] });
      }
    }
    const rec = new FakeRecognition();
    vi.stubGlobal(
      "webkitSpeechRecognition",
      vi.fn(function WebkitSpeechRecognition() {
        return rec;
      }),
    );
    const http = installFetchHarness();
    await openWorkspace(http);
    await act(async () => {
      rec.emit("어이 로보, 파란 펜", false);
    });
    expect(screen.getByTestId("gpt-listen-badge")).toBeInTheDocument();
    expect(screen.getByTestId("gpt-input")).toHaveValue("파란 펜");
  });
});
