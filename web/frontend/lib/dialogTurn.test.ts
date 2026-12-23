import { afterEach, describe, expect, it, vi } from "vitest";
import { waitFor } from "@testing-library/react";

import { ApiError } from "./api";
import {
  DIALOG_TURNS_PATH,
  describeDialogReject,
  dialogTurnRequest,
  formatDialogAccepted,
  formatAssistantLine,
  httpDialogTurns,
  isDialogTurnResponse,
} from "./dialogTurn";
import { PICK_AND_PLACE_PATH } from "./pickPlace";
import { installFetchHarness } from "../test/fetchHarness";
import type { DialogTurnResponse } from "@shared/types";

function ok(over: Partial<DialogTurnResponse> = {}): DialogTurnResponse {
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

describe("dialogTurnRequest", () => {
  it("text 만 넣고 extra 키 자리가 없다", () => {
    expect(dialogTurnRequest("hammer 집어")).toEqual({ text: "hammer 집어" });
    expect(dialogTurnRequest("x")).not.toHaveProperty("detection_id");
    expect(dialogTurnRequest("x")).not.toHaveProperty("chosen_by");
    expect(dialogTurnRequest("x")).not.toHaveProperty("label");
    expect(dialogTurnRequest("x")).not.toHaveProperty("audio");
    expect(Object.keys(dialogTurnRequest("x"))).toEqual(["text"]);
  });
});

describe("describeDialogReject", () => {
  it("dialog_unwired 코드가 문장에 드러난다", () => {
    const caught = new ApiError(
      503,
      { ok: false, code: "dialog_unwired", message: "not wired" },
      DIALOG_TURNS_PATH,
    );
    const view = describeDialogReject(caught);
    expect(view.code).toBe("dialog_unwired");
    expect(view.text).toContain("dialog_unwired");
    expect(view.text).toContain("대화가 이 구성에 연결되지 않았습니다");
  });

  it("그 외 503·401·422 는 apiRequest 문장을 다시 짓지 않는다", () => {
    const unauthorized = new ApiError(
      401,
      { ok: false, code: "unauthorized", message: "missing" },
      DIALOG_TURNS_PATH,
    );
    const invalid = new ApiError(
      422,
      { ok: false, code: "validation_error", message: "blank" },
      DIALOG_TURNS_PATH,
    );
    expect(describeDialogReject(unauthorized).text).toBe(unauthorized.message);
    expect(describeDialogReject(invalid).text).toBe(invalid.message);
  });
});

describe("formatAssistantLine", () => {
  it("assistant_text 가 있으면 메타데이터 줄을 쓰지 않는다", () => {
    expect(formatAssistantLine(ok({ assistant_text: "망치를 접수했습니다." }))).toBe(
      "망치를 접수했습니다.",
    );
  });
});

describe("formatDialogAccepted", () => {
  it("intent_status · action · turn_id · reasons 를 한 줄로 적는다", () => {
    expect(
      formatDialogAccepted(
        ok({
          intent_status: "needs_review",
          action: "pick_and_place",
          turn_id: "turn-9",
          reasons: ["empty_allowlist"],
        }),
      ),
    ).toBe("needs_review · pick_and_place · turn-9 — empty_allowlist");
  });
});

describe("httpDialogTurns", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("본문은 { text } 만 보내고 pick_and_place 를 부르지 않는다", async () => {
    const harness = installFetchHarness();
    const pending = httpDialogTurns.submit("hammer 집어", "op-token");
    await waitFor(() => expect(harness.calls[0]?.url).toBe(DIALOG_TURNS_PATH));
    expect(JSON.parse(String(harness.calls[0]?.init?.body))).toEqual({ text: "hammer 집어" });
    expect(harness.calls[0]?.init?.headers).toMatchObject({
      "X-Operator-Token": "op-token",
    });
    expect(harness.calls[0]?.init?.headers).not.toHaveProperty("Authorization");
    harness.respond(DIALOG_TURNS_PATH, 200, ok({ action: "pick_and_place" }));
    const response = await pending;
    expect(response.action).toBe("pick_and_place");
    expect(harness.calls.every((call) => call.url !== PICK_AND_PLACE_PATH)).toBe(true);
  });
});

describe("isDialogTurnResponse", () => {
  it("계약 필드가 없으면 거절한다", () => {
    expect(isDialogTurnResponse(ok())).toBe(true);
    expect(isDialogTurnResponse({ ...ok(), intent_status: "maybe" })).toBe(false);
    expect(isDialogTurnResponse({ turn_id: "t" })).toBe(false);
  });
});
