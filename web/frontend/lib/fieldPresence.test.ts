import { describe, expect, it } from "vitest";

import { fieldPresence, NOT_DEPLOYED_TEXT } from "./fieldPresence";

describe("fieldPresence — 「안 왔다」와 「null 이다」를 가른다", () => {
  it("스냅샷이 없으면 noSnapshot", () => {
    expect(fieldPresence(null, "robot_state")).toBe("noSnapshot");
    expect(fieldPresence(undefined, "robot_state")).toBe("noSnapshot");
  });

  it("키가 없으면 notDeployed — 지금 배포된 web-api 가 이 상태다", () => {
    // 실측: GET /api/robot 이 link·motion·tcp_mm_deg·joints_deg·observed_at·
    // revision·detail 만 보내고 robot_state 키가 아예 없다.
    const deployed = {
      link: "connected",
      motion: "idle",
      tcp_mm_deg: null,
      joints_deg: null,
      observed_at: "2026-09-08T12:00:00Z",
      revision: 1,
      detail: "",
    };
    expect(fieldPresence(deployed, "robot_state")).toBe("notDeployed");
  });

  it("키가 있고 null 이면 unread — 물어봤고 못 읽었다", () => {
    expect(fieldPresence({ robot_state: null }, "robot_state")).toBe("unread");
  });

  it("값이 있으면 read", () => {
    expect(fieldPresence({ robot_state: 1 }, "robot_state")).toBe("read");
  });

  it("0 을 없는 값으로 보지 않는다 — robot_state 0 은 INITIALIZING 이다", () => {
    expect(fieldPresence({ robot_state: 0 }, "robot_state")).toBe("read");
  });

  it("미배포 문구가 「확인 불가」와 다른 말이고, 로봇 문제가 아님을 밝힌다", () => {
    expect(NOT_DEPLOYED_TEXT).not.toContain("확인 불가");
    expect(NOT_DEPLOYED_TEXT).toContain("로봇 문제가 아닙니다");
  });
});
