import { afterEach, describe, expect, it } from "vitest";

import {
  emptyConversation,
  readConversations,
  titleFromLines,
  writeConversations,
} from "./gptHistory";

describe("gptHistory", () => {
  afterEach(() => {
    localStorage.clear();
  });

  it("대화를 localStorage 에 쌓는다", () => {
    const created = emptyConversation(1);
    created.lines = [{ id: "operator:1", role: "operator", text: "home" }];
    created.title = titleFromLines(created.lines);
    writeConversations([created]);
    expect(readConversations()[0]?.title).toBe("home");
  });
});
