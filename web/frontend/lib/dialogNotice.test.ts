import { describe, expect, it } from "vitest";

import { dialogNoticeTier, displayNoticeText, isDialogGraspAction, spokenDialogText, ttsPlainText } from "./dialogNotice";
import type { DialogTurnResponse } from "@shared/types";

function ok(over: Partial<DialogTurnResponse> = {}): DialogTurnResponse {
  return {
    turn_id: "turn-1",
    transcript_id: "tr-1",
    text: "파란 펜 집어줘",
    intent_status: "accepted",
    action: "",
    slots: [],
    reasons: [],
    confidence: 0,
    review_item_id: null,
    ...over,
  };
}

describe("dialogNoticeTier", () => {
  it("서버 허용 동작과 pick_and_place 는 1티어다", () => {
    expect(dialogNoticeTier(ok({ action: "pick" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ action: "pick_and_place" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ action: "home" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ action: "stop" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ action: "status" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ action: "emergency_stop" }))).toBe("tier1");
    expect(dialogNoticeTier(ok({ intent_status: "needs_review" }))).toBe("tier1");
  });

  it("일반 대사는 2티어다", () => {
    expect(dialogNoticeTier(ok({ action: "none", assistant_text: "알겠습니다." }))).toBe("tier2");
  });

  it("파지 스냅샷은 pick 과 pick_and_place 둘 다다", () => {
    expect(isDialogGraspAction("pick")).toBe(true);
    expect(isDialogGraspAction("pick_and_place")).toBe(true);
    expect(isDialogGraspAction("home")).toBe(false);
  });
});

describe("spokenDialogText", () => {
  it("1티어 assistant_text 를 말하고 강조 마크는 뺀다", () => {
    expect(
      spokenDialogText(
        ok({ action: "pick_and_place", assistant_text: "**[작업 시작] 파지합니다.**" }),
      ),
    ).toBe("[작업 시작] 파지합니다.");
    expect(spokenDialogText(ok({ action: "none", assistant_text: "알겠습니다." }))).toBeNull();
  });

  it("assistant_text 가 없으면 allowlist action 의 짧은 한국어를 읽는다", () => {
    expect(spokenDialogText(ok({ action: "home" }))).toBe("홈 위치로 이동합니다.");
    expect(spokenDialogText(ok({ action: "pick", reasons: ["pick_and_place admitted"] }))).toBe("작업을 시작하겠습니다.");
    expect(spokenDialogText(ok({ action: "pick_and_place", reasons: ["pick_and_place admitted"] }))).toBe("파지 작업을 시작합니다");
    expect(spokenDialogText(ok({ action: "stop" }))).toBe("로봇을 정지했습니다.");
    expect(spokenDialogText(ok({ action: "status" }))).toBe("현재 상태를 확인합니다");
  });

  it("파지 의도 승인이나 검토 대기를 작업 시작으로 발화하지 않는다", () => {
    expect(
      spokenDialogText(ok({ action: "pick", reasons: ["detections empty; pick_and_place was not started"] })),
    ).toBe("파지 작업을 시작하지 않았습니다");
    expect(spokenDialogText(ok({ action: "pick_and_place" }))).toBe("파지 작업을 시작하지 않았습니다");
    expect(
      spokenDialogText(ok({ action: "jog", intent_status: "needs_review" })),
    ).toBe("확인이 필요한 요청입니다. 작업을 시작하지 않았습니다");
  });
});

describe("ttsPlainText", () => {
  it("빈 문자열은 말하지 않는다", () => {
    expect(ttsPlainText("   ")).toBeNull();
    expect(ttsPlainText("완료")).toBe("완료");
  });
});

describe("displayNoticeText", () => {
  it("1티어에서 강조 마크를 지운다", () => {
    expect(displayNoticeText("**[완료] 적재**", "tier1")).toBe("[완료] 적재");
    expect(displayNoticeText("**남겨**", "tier2")).toBe("**남겨**");
  });
});
