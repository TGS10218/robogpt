import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "./ChatPanel";
import { DIALOG_TURNS_PATH } from "../lib/dialogTurn";
import { PICK_AND_PLACE_PATH } from "../lib/pickPlace";
import { installFetchHarness } from "../test/fetchHarness";
import type { RuntimeSnapshot } from "../types/control";
import type { DialogTurnResponse } from "@shared/types";

const approaching: RuntimeSnapshot = {
  status: "running",
  task_id: "pick_and_place:one",
  step: 1,
  message: "approach",
  revision: 3,
};

function dialogOk(over: Partial<DialogTurnResponse> = {}): DialogTurnResponse {
  return {
    turn_id: "turn-1",
    transcript_id: "tr-1",
    text: "hammer 집어",
    intent_status: "accepted",
    action: "",
    slots: [],
    reasons: [],
    confidence: 0,
    review_item_id: null,
    ...over,
  };
}

const idleProps = {
  runtime: null as RuntimeSnapshot | null,
  progressTaskId: null as string | null,
  reject: null,
  awaitingAdmission: false,
  detections: [] as { detection_id: string; label: string }[],
};

describe("ChatPanel", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("runtime 없이 접근 중을 만들지 않는다", () => {
    render(<ChatPanel {...idleProps} />);
    expect(screen.getByTestId("situation-log")).not.toHaveTextContent("접근");
    expect(screen.getByTestId("situation-empty")).toBeInTheDocument();
  });

  it("스냅샷에 묶인 진행 문장만 그리고 같은 revision 을 렌더마다 쌓지 않는다", () => {
    const { rerender } = render(
      <ChatPanel
        runtime={approaching}
        progressTaskId="pick_and_place:one"
        reject={null}
        awaitingAdmission={false}
        detections={[]}
      />,
    );
    expect(screen.getAllByTestId("situation-turn")).toHaveLength(1);
    expect(screen.getByTestId("situation-turn")).toHaveTextContent("접근 보고");
    rerender(
      <ChatPanel
        runtime={approaching}
        progressTaskId="pick_and_place:one"
        reject={null}
        awaitingAdmission={false}
        detections={[]}
      />,
    );
    expect(screen.getAllByTestId("situation-turn")).toHaveLength(1);
  });

  it("마운트만으로 dialog 나 pick_and_place 를 부르지 않는다", () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} operatorToken="op" />);
    expect(harness.calls).toHaveLength(0);
    expect(screen.getByTestId("situation-send")).toBeDisabled();
    expect(screen.getByTestId("situation-send-reason")).not.toHaveTextContent("대화 계약 대기");
  });

  it("공백이면 전송하지 않고, 보내면 { text } 만 POST 한다", async () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} operatorToken="op" />);
    fireEvent.submit(screen.getByTestId("situation-compose"));
    expect(harness.calls).toHaveLength(0);
    await userEvent.type(screen.getByTestId("situation-input"), "   ");
    expect(screen.getByTestId("situation-send")).toBeDisabled();
    await userEvent.clear(screen.getByTestId("situation-input"));
    await userEvent.type(screen.getByTestId("situation-input"), "hammer 집어");
    expect(screen.getByTestId("situation-send")).toBeEnabled();
    await userEvent.click(screen.getByTestId("situation-send"));
    await waitFor(() => expect(harness.calls[0]?.url).toBe(DIALOG_TURNS_PATH));
    expect(JSON.parse(String(harness.calls[0]?.init?.body))).toEqual({ text: "hammer 집어" });
    expect(harness.calls[0]?.init?.headers).toMatchObject({ "X-Operator-Token": "op" });
    await act(async () => {
      harness.respond(DIALOG_TURNS_PATH, 200, dialogOk());
    });
    expect(harness.calls.every((call) => call.url !== PICK_AND_PLACE_PATH)).toBe(true);
    expect(screen.getByTestId("situation-log")).toHaveTextContent("hammer 집어");
    expect(screen.getByTestId("situation-log")).toHaveTextContent("accepted · turn-1");
  });

  it("200 의 action 이 pick_and_place 여도 로봇 명령과 잡기를 부르지 않는다", async () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} operatorToken="op" />);
    await userEvent.type(screen.getByTestId("situation-input"), "그거 집어");
    await userEvent.click(screen.getByTestId("situation-send"));
    await waitFor(() => expect(harness.calls[0]?.url).toBe(DIALOG_TURNS_PATH));
    await act(async () => {
      harness.respond(
        DIALOG_TURNS_PATH,
        200,
        dialogOk({
          intent_status: "accepted",
          action: "pick_and_place",
          turn_id: "turn-pnp",
          reasons: ["demo"],
        }),
      );
    });
    await waitFor(() =>
      expect(screen.getByTestId("situation-log")).toHaveTextContent(
        "accepted · pick_and_place · turn-pnp — demo",
      ),
    );
    expect(harness.calls.filter((call) => call.url === PICK_AND_PLACE_PATH)).toHaveLength(0);
    expect(harness.commandPosts()).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "재시도" })).not.toBeInTheDocument();
  });

  it("503 dialog_unwired 는 코드를 드러내고 재시도 버튼은 없다", async () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} operatorToken="op" />);
    await userEvent.type(screen.getByTestId("situation-input"), "hello");
    await userEvent.click(screen.getByTestId("situation-send"));
    await waitFor(() => expect(harness.calls).toHaveLength(1));
    await act(async () => {
      harness.respond(DIALOG_TURNS_PATH, 503, {
        ok: false,
        code: "dialog_unwired",
        message: "not wired",
      });
    });
    await waitFor(() =>
      expect(screen.getByTestId("situation-log")).toHaveTextContent("dialog_unwired"),
    );
    expect(screen.queryByRole("button", { name: /재시도/ })).not.toBeInTheDocument();
  });

  it("Enter 는 전송하고 Shift+Enter 는 줄을 바꾼다", async () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} operatorToken="op" />);
    const input = screen.getByTestId("situation-input");
    await userEvent.type(input, "첫 줄");
    fireEvent.keyDown(input, { key: "Enter", shiftKey: true });
    expect(harness.calls).toHaveLength(0);
    fireEvent.keyDown(input, { key: "Enter", shiftKey: false });
    await waitFor(() => expect(harness.calls[0]?.url).toBe(DIALOG_TURNS_PATH));
    expect(JSON.parse(String(harness.calls[0]?.init?.body))).toEqual({ text: "첫 줄" });
  });

  it("칩은 읽기 전용이고 좌표를 POST 하지 않는다", async () => {
    const harness = installFetchHarness();
    render(
      <ChatPanel
        {...idleProps}
        operatorToken="op"
        detections={[{ detection_id: "17.000000005:0", label: "hammer" }]}
      />,
    );
    const chip = screen.getByTestId("situation-chip");
    expect(chip.tagName).not.toBe("BUTTON");
    await userEvent.click(chip);
    expect(harness.calls).toHaveLength(0);
    expect(within(screen.getByTestId("situation-chips")).getByText(/hammer/)).toBeInTheDocument();
  });

  it("TTS 를 호출하지 않는다", () => {
    const speak = vi.fn();
    vi.stubGlobal("speechSynthesis", { speak, cancel: vi.fn() });
    render(
      <ChatPanel
        runtime={approaching}
        progressTaskId="pick_and_place:one"
        reject={null}
        awaitingAdmission={false}
        detections={[]}
      />,
    );
    expect(speak).not.toHaveBeenCalled();
  });

  it("확인 대기는 승인 큐로 시선만 보낸다", () => {
    render(
      <ChatPanel
        runtime={{ ...approaching, message: "needs_review:budget", revision: 4 }}
        progressTaskId="pick_and_place:one"
        reject={null}
        awaitingAdmission={false}
        detections={[]}
      />,
    );
    expect(screen.getByTestId("situation-turn")).toHaveAttribute("data-kind", "review");
    expect(screen.getByRole("link", { name: "승인 큐" })).toHaveAttribute(
      "href",
      "#review-queue-heading",
    );
    expect(screen.queryByRole("button", { name: /승인/ })).not.toBeInTheDocument();
  });

  it("토큰이 없으면 전송하지 않는다", async () => {
    const harness = installFetchHarness();
    render(<ChatPanel {...idleProps} />);
    await userEvent.type(screen.getByTestId("situation-input"), "x=1 detection_id=17");
    expect(screen.getByTestId("situation-send")).toBeDisabled();
    fireEvent.submit(screen.getByTestId("situation-compose"));
    expect(harness.calls).toHaveLength(0);
  });
});
