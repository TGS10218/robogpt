import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PracticeTestCommand } from "./PracticeTestCommand";
import { DIALOG_TURNS_PATH } from "../lib/dialogTurn";
import { emptyConversation, readConversations, writeConversations } from "../lib/gptHistory";
import { installFetchHarness } from "../test/fetchHarness";

describe("PracticeTestCommand", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("한 줄만 보내고 RoboGPT 히스토리를 건드리지 않는다", async () => {
    const seeded = emptyConversation(1);
    seeded.title = "기존";
    writeConversations([seeded]);
    const http = installFetchHarness();
    render(<PracticeTestCommand operatorToken="op" />);
    await userEvent.type(screen.getByTestId("practice-test-input"), "테스트");
    await userEvent.click(screen.getByTestId("practice-test-send"));
    await act(async () => {
      http.respond(DIALOG_TURNS_PATH, 200, {
        turn_id: "turn-p",
        transcript_id: "tr-p",
        text: "테스트",
        intent_status: "accepted",
        action: "none",
        slots: [],
        reasons: [],
        confidence: 0,
        review_item_id: null,
      });
    });
    expect(screen.getByTestId("practice-test-last")).toBeInTheDocument();
    expect(JSON.parse(String(http.calls[0]?.init?.body))).toEqual({ text: "테스트" });
    expect(readConversations()).toEqual([seeded]);
  });
});
