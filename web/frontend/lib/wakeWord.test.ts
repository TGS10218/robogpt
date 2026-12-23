import { describe, expect, it } from "vitest";

import { parseWakeUtterance } from "./wakeWord";

describe("parseWakeUtterance", () => {
  it("한 호흡에서 호출어를 떼고 명령을 남긴다", () => {
    expect(parseWakeUtterance("어이 로보, 파란 펜 집어줘")).toEqual({
      woke: true,
      command: "파란 펜 집어줘",
    });
    expect(parseWakeUtterance("로보야 홈으로 가줘")).toEqual({
      woke: true,
      command: "홈으로 가줘",
    });
    expect(parseWakeUtterance("헤이 로보 정지해")).toEqual({
      woke: true,
      command: "정지해",
    });
  });

  it("호출만 있으면 명령은 빈 문자열이다", () => {
    expect(parseWakeUtterance("어이 로보")).toEqual({ woke: true, command: "" });
    expect(parseWakeUtterance("로보야")).toEqual({ woke: true, command: "" });
  });

  it("호출어가 없으면 깨우지 않는다", () => {
    expect(parseWakeUtterance("파란 펜 집어줘")).toEqual({ woke: false, command: "" });
    expect(parseWakeUtterance("")).toEqual({ woke: false, command: "" });
  });
});
