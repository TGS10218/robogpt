import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RobotSnapshotPanel } from "./RobotSnapshotPanel";
import type { RobotSnapshot } from "../types/control";

const emptyObserved: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  robot_state: null,
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: null,
  revision: 1,
  detail: "",
};

function cellText(testId: string): string {
  return screen.getByTestId(testId).textContent ?? "";
}

describe("RobotSnapshotPanel", () => {
  it("leaves every field blank when there is no snapshot", () => {
    render(<RobotSnapshotPanel snapshot={null} />);

    expect(cellText("robot-snapshot-link")).toBe("");
    expect(cellText("robot-snapshot-motion")).toBe("");
    expect(cellText("observed-tcp")).toBe("");
    expect(cellText("robot-snapshot-joints")).toBe("");
    expect(cellText("robot-snapshot-observed-at")).toBe("");
    expect(screen.getByTestId("robot-snapshot-panel")).not.toHaveTextContent("없음");
    expect(screen.getByTestId("robot-snapshot-panel")).not.toHaveTextContent("—");
    expect(screen.queryByTestId("last-sent-command")).not.toBeInTheDocument();
  });

  it("says 확인 불가 for an unread controller state, never blank and never reassuring", () => {
    // ADR 0003 decision 3: a false has_robot_state must not read as a healthy robot.
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);
    expect(cellText("robot-snapshot-robot-state")).toBe("확인 불가");

    render(<RobotSnapshotPanel snapshot={{ ...emptyObserved, robot_state: 3 }} />);
    expect(screen.getAllByTestId("robot-snapshot-robot-state").at(-1)?.textContent).toBe(
      "3 SAFE_OFF",
    );
  });

  it("does not paint zeros when tcp, joints, and observed_at are null", () => {
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);

    // 운영자 화면 문구는 한국어입니다. enum 원문(`connected`/`idle`)은 급할 때
    // 읽는 값이 아닙니다. 표에 없는 값이 오면 원문을 그대로 보여 줍니다.
    expect(cellText("robot-snapshot-link")).toBe("연결됨");
    expect(cellText("robot-snapshot-motion")).toBe("정지 상태");
    expect(cellText("observed-tcp")).toBe("");
    expect(cellText("robot-snapshot-joints")).toBe("");
    expect(cellText("robot-snapshot-observed-at")).toBe("");
    expect(screen.getByTestId("observed-tcp")).not.toHaveTextContent("0");
    expect(screen.getByTestId("robot-snapshot-joints")).not.toHaveTextContent("0");
    expect(screen.queryByTestId("last-sent-command")).not.toBeInTheDocument();
  });

  it("renders measured six-tuples, including real zeros, and the observation stamp", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{
          ...emptyObserved,
          tcp_mm_deg: [10, 20, 30, 0, 0, 0],
          joints_deg: [0, 1, 2, 3, 4, 5],
          observed_at: "2026-09-04T04:00:00Z",
        }}
      />,
    );

    expect(cellText("observed-tcp")).toBe("10, 20, 30, 0, 0, 0");
    expect(cellText("robot-snapshot-joints")).toBe("0, 1, 2, 3, 4, 5");
    expect(cellText("robot-snapshot-observed-at")).toBe("2026-09-04T04:00:00Z");
    expect(screen.getByTestId("robot-snapshot-panel")).not.toHaveTextContent("home");
    expect(screen.getByTestId("robot-snapshot-panel")).not.toHaveTextContent("cmd-");
  });
  it("관측 시각이 있으면 나이를 함께 보여 준다 — 사람에게 뺄셈을 시키지 않는다", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-08T11:59:57.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
      />,
    );

    expect(cellText("robot-snapshot-age")).toContain("3초 전");
  });

  it("14.4시간 얼어붙은 관측을 시간 단위로 드러낸다", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-07T21:36:00.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
        thresholds={{ agingMs: 2_000, staleMs: 10_000 }}
      />,
    );

    expect(cellText("robot-snapshot-age")).toContain("14시간 24분 전");
    // 색만으로 구분하지 않습니다 — 글자로도 적습니다.
    expect(cellText("robot-snapshot-age")).toContain("오래됨");
    expect(screen.getByTestId("robot-snapshot-age")).toHaveAttribute("data-level", "stale");
  });

  it("임계를 주지 않으면 판정하지 않고 나이만 보여 준다 (결정 큐 45 미정)", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-07T21:36:00.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
      />,
    );

    expect(screen.getByTestId("robot-snapshot-age")).toHaveAttribute("data-level", "unknown");
    expect(cellText("robot-snapshot-age")).not.toContain("오래됨");
  });

  it("관측 시각이 없으면 나이 칸 자체를 그리지 않는다", () => {
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);

    expect(screen.queryByTestId("robot-snapshot-age")).not.toBeInTheDocument();
  });
  it("필드가 아예 안 오면 「확인 불가」가 아니라 미배포라고 적는다", () => {
    // 지금 배포된 web-api 가 robot_state 키를 안 보냅니다. 「확인 불가」로 두면
    // 「읽어 봤는데 못 읽었다」로 읽혀 운영자가 로봇을 의심하게 됩니다.
    const { robot_state: _omitted, ...withoutField } = emptyObserved;
    render(<RobotSnapshotPanel snapshot={withoutField as typeof emptyObserved} />);

    const cell = screen.getByTestId("robot-snapshot-robot-state");
    expect(cell).toHaveAttribute("data-presence", "notDeployed");
    expect(cell.textContent).toContain("미배포");
    expect(cell.textContent).not.toContain("확인 불가");
  });

  it("필드가 오고 null 이면 여전히 「확인 불가」다 (#390 그대로)", () => {
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);

    const cell = screen.getByTestId("robot-snapshot-robot-state");
    expect(cell).toHaveAttribute("data-presence", "unread");
    expect(cell.textContent).toBe("확인 불가");
  });

  it("재빌드 뒤 값이 오면 그대로 보여 준다", () => {
    render(<RobotSnapshotPanel snapshot={{ ...emptyObserved, robot_state: 1 }} />);

    const cell = screen.getByTestId("robot-snapshot-robot-state");
    expect(cell).toHaveAttribute("data-presence", "read");
    expect(cell.textContent).toBe("1 STANDBY");
  });
  it("실기에서 나온 관절 값을 읽을 수 있게 줄인다", () => {
    // 09-08 브라우저 캡처의 실제 값. 지수 표기 17자리가 여섯 개라 패널 높이가
    // 세 배가 됐다.
    render(
      <RobotSnapshotPanel
        snapshot={{
          ...emptyObserved,
          joints_deg: [
            8.408208208540271e-20, 0.015071342699229717, 81.29364013671875,
            0.000449240731541067, 89.99934387207031, 0.0008898593951016665,
          ],
        }}
      />,
    );

    expect(cellText("robot-snapshot-joints")).toBe("0, 0.015, 81.294, 0, 89.999, 0.001");
  });

  it("반올림해도 원문을 버리지 않는다 — title 로 남는다", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, joints_deg: [8.408208208540271e-20, 0, 0, 0, 0, 0] }}
      />,
    );

    expect(screen.getByTestId("robot-snapshot-joints")).toHaveAttribute(
      "title",
      "8.408208208540271e-20, 0, 0, 0, 0, 0",
    );
  });

  it("관측이 없으면 title 도 달지 않는다 — 빈 칸에 붙일 원문이 없다", () => {
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);

    expect(screen.getByTestId("robot-snapshot-joints")).not.toHaveAttribute("title");
  });

  it("출처를 적으면 보여 준다 — 같은 패널이 두 번 그려지므로", () => {
    // 화면에 WS 푸시본과 REST 폴링본이 함께 있습니다. 둘이 어긋났을 때 어느
    // 쪽이 참인지 알 수 있어야 합니다.
    render(<RobotSnapshotPanel snapshot={emptyObserved} source="WebSocket 푸시" />);

    expect(cellText("robot-snapshot-source")).toBe("WebSocket 푸시");
  });

  it("출처를 안 주면 그 행을 그리지 않는다", () => {
    render(<RobotSnapshotPanel snapshot={emptyObserved} />);

    expect(screen.queryByTestId("robot-snapshot-source")).not.toBeInTheDocument();
  });
  it("임계를 넘으면 링크 칸에서 「연결됨」을 지운다", () => {
    // 09-08 에 14.4시간과 8분짜리가 둘 다 link=connected 인 채로 서 있었다.
    // 강조만으로는 사람이 앞부분만 읽고 지나친다.
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-07T21:36:00.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
        thresholds={{ agingMs: 2_000, staleMs: 10_000 }}
      />,
    );

    const cell = screen.getByTestId("robot-snapshot-link");
    expect(cell.textContent).toBe("관측 없음");
    expect(cell.textContent).not.toContain("연결");
    expect(cell).toHaveAttribute("data-stale", "true");
  });

  it("신선하면 링크 값을 그대로 보여 준다", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-08T11:59:59.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
        thresholds={{ agingMs: 2_000, staleMs: 10_000 }}
      />,
    );

    expect(cellText("robot-snapshot-link")).toBe("연결됨");
  });

  it("임계를 안 주면 「연결됨」을 지우지 않는다 — 모르면서 지우지 않는다", () => {
    render(
      <RobotSnapshotPanel
        snapshot={{ ...emptyObserved, observed_at: "2026-09-07T21:36:00.000Z" }}
        now={Date.parse("2026-09-08T12:00:00.000Z")}
      />,
    );

    expect(cellText("robot-snapshot-link")).toBe("연결됨");
    expect(screen.getByTestId("robot-snapshot-link")).toHaveAttribute("data-stale", "false");
  });
});
