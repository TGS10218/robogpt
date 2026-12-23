import { afterEach, describe, expect, it } from "vitest";

import {
  effectiveTokens,
  readStoredTokens,
  readTokenSettings,
  storeTokenSettings,
  storeTokens,
} from "./tokens";

describe("tokens", () => {
  afterEach(() => {
    sessionStorage.clear();
    localStorage.clear();
  });

  it("설정 값은 localStorage 에 두고 토글이 꺼지면 API 토큰은 빈다", () => {
    storeTokenSettings({
      operatorToken: "op",
      viewToken: "view",
      operatorEnabled: true,
      viewEnabled: false,
    });
    expect(localStorage.getItem("rokey.operator-token")).toBe("op");
    expect(readStoredTokens()).toEqual({ operatorToken: "op", viewToken: "" });
    expect(effectiveTokens(readTokenSettings()).viewToken).toBe("");
  });

  it("storeTokens 는 값이 있으면 토글을 켠다", () => {
    storeTokens({ operatorToken: "test-operator", viewToken: "test-view" });
    expect(readTokenSettings()).toEqual({
      operatorToken: "test-operator",
      viewToken: "test-view",
      operatorEnabled: true,
      viewEnabled: true,
    });
  });

  it("sessionStorage 에만 있던 값은 localStorage 로 옮긴다", () => {
    sessionStorage.setItem("rokey.operator-token", "old-op");
    sessionStorage.setItem("rokey.view-token", "old-view");
    expect(readStoredTokens()).toEqual({ operatorToken: "old-op", viewToken: "old-view" });
    expect(localStorage.getItem("rokey.operator-token")).toBe("old-op");
  });
});
