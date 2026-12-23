import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RobotCommandPanel } from "./RobotCommandPanel";
import { CONNECTED_SNAPSHOT, IDLE_RUNTIME, TEACHING_SNAPSHOT, installFetchHarness } from "../test/fetchHarness";

function viewHeaders(init: RequestInit | undefined): Record<string, string> {
  const headers = init?.headers;
  if (headers === undefined || Array.isArray(headers) || headers instanceof Headers) {
    return {};
  }
  return headers as Record<string, string>;
}

async function completeSnapshotLoad(
  harness: ReturnType<typeof installFetchHarness>,
): Promise<void> {
  await waitFor(() => {
    expect(harness.calls.map((call) => call.url)).toEqual(
      expect.arrayContaining(["/api/robot", "/api/runtime", "/api/stream-session"]),
    );
  });
  harness.respond("/api/robot", 200, CONNECTED_SNAPSHOT);
  harness.respond("/api/runtime", 200, IDLE_RUNTIME);
  harness.respond("/api/stream-session", 200, {
    ok: true,
    cookie: "rokey_stream",
    expires_at: "2026-09-02T00:05:00Z",
    max_age_seconds: 300,
  });
}

describe("RobotCommandPanel §2-3 UI gate", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("mounts with every button but the estop disabled before any snapshot arrives", () => {
    installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-stop")).toBeDisabled();
    expect(screen.getByTestId("command-gripper-open")).toBeDisabled();
    expect(screen.getByTestId("command-jog")).toBeDisabled();
    // 정지 3단 중 웹 정지는 스냅샷이 없을 때야말로 필요하다. 백엔드
    // RobotControlPolicy 가 emergency_stop 을 검사 앞에서 통과시키므로
    // 화면만 잠그면 그 층이 조용히 빠진다 — /api/robot 이 안 뜨는 창이
    // 바로 사람이 정지를 누르는 창이다.
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
    // 정지 3단(09-07): 상시 표기는 스냅샷·토큰과 무관하게 항상 보인다
    expect(screen.getByTestId("physical-estop-notice")).toHaveTextContent(
      "진짜 비상은 빨간 물리 버튼입니다",
    );
    expect(screen.getByTestId("command-stop").compareDocumentPosition(
      screen.getByTestId("command-gripper-open"),
    ) & Node.DOCUMENT_POSITION_FOLLOWING).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(screen.getByTestId("command-gripper-open").compareDocumentPosition(
      screen.getByTestId("command-emergency-stop"),
    ) & Node.DOCUMENT_POSITION_FOLLOWING).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("does not POST a command while snapshots are still pending", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    await user.click(screen.getByTestId("command-home"));
    expect(harness.commandPosts()).toEqual([]);
    expect(harness.calls.map((call) => call.url)).not.toContain("/api/robot/commands");
    expect(harness.calls.map((call) => call.url)).not.toContain("/api/control-policy");
  });

  it("posts gripper_open between Stop and 강제 정지", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await completeSnapshotLoad(harness);
    await waitFor(() => expect(screen.getByTestId("command-gripper-open")).toBeEnabled());
    await user.click(screen.getByTestId("command-gripper-open"));
    await waitFor(() => expect(harness.commandPosts()).toHaveLength(1));
    const body = JSON.parse(String(harness.commandPosts()[0]?.init?.body ?? "{}")) as {
      kind: string;
    };
    expect(body.kind).toBe("gripper_open");
    expect(body).not.toHaveProperty("axis");
    expect(body).not.toHaveProperty("distance");
  });

  it("shows a conflict banner and relocks motion buttons on 409", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    await completeSnapshotLoad(harness);

    await waitFor(() => {
      expect(screen.getByTestId("command-home")).toBeEnabled();
    });
    expect(viewHeaders(harness.calls.find((call) => call.url === "/api/robot")?.init)).toEqual(
      expect.objectContaining({ "X-View-Token": "view-secret" }),
    );
    expect(viewHeaders(harness.calls.find((call) => call.url === "/api/runtime")?.init)).toEqual(
      expect.objectContaining({ "X-View-Token": "view-secret" }),
    );

    await user.click(screen.getByTestId("command-home"));
    await waitFor(() => expect(harness.commandPosts()).toHaveLength(1));
    harness.respond("/api/robot/commands", 409, {
      ok: false,
      code: "robot_moving",
      message: "robot is already moving",
    });

    expect(await screen.findByRole("alert")).toHaveTextContent("다른 동작이 진행 중입니다");
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-jog")).toBeDisabled();
    expect(screen.getByTestId("command-stop")).toBeDisabled();
    expect(screen.getByTestId("command-gripper-open")).toBeDisabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
  });

  it("shows a policy-rejection toast on 422", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    await completeSnapshotLoad(harness);
    await waitFor(() => expect(screen.getByTestId("command-home")).toBeEnabled());

    await user.click(screen.getByTestId("command-home"));
    await waitFor(() => expect(harness.commandPosts()).toHaveLength(1));
    harness.respond("/api/robot/commands", 422, {
      ok: false,
      message: "kind is not in the allowlist",
    });

    expect(await screen.findByTestId("policy-toast")).toHaveTextContent(
      "kind is not in the allowlist",
    );
  });

  it("shows 없음 when observed detail is empty", async () => {
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await completeSnapshotLoad(harness);

    expect(await screen.findByTestId("robot-snapshot-detail")).toHaveTextContent("없음");
  });

  it("leaves RobotSnapshot tcp, joints, and observed_at blank when they are null", async () => {
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await completeSnapshotLoad(harness);

    // 운영자 화면 문구는 한국어입니다(enum 원문 대신).
    expect(await screen.findByTestId("robot-snapshot-link")).toHaveTextContent("연결됨");
    expect(screen.getByTestId("robot-snapshot-motion")).toHaveTextContent("정지 상태");
    expect(screen.getByTestId("observed-tcp").textContent).toBe("");
    expect(screen.getByTestId("robot-snapshot-joints").textContent).toBe("");
    expect(screen.getByTestId("robot-snapshot-observed-at").textContent).toBe("");
    expect(screen.getByTestId("robot-snapshot-panel")).not.toHaveTextContent("없음");
    expect(screen.getByTestId("observed-plane")).toContainElement(
      screen.getByTestId("robot-snapshot-panel"),
    );
    expect(screen.getByTestId("robot-snapshot-panel")).not.toContainElement(
      screen.getByTestId("last-sent-command"),
    );
  });

  it("renders RobotSnapshot.detail from the observed snapshot", async () => {
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await waitFor(() => {
      expect(harness.calls.map((call) => call.url)).toEqual(
        expect.arrayContaining(["/api/robot", "/api/runtime", "/api/stream-session"]),
      );
    });
    harness.respond("/api/robot", 200, { ...CONNECTED_SNAPSHOT, detail: "adapter: FAKE_OBSERVED" });
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);
    harness.respond("/api/stream-session", 200, {
      ok: true,
      cookie: "rokey_stream",
      expires_at: "2026-09-02T00:05:00Z",
      max_age_seconds: 300,
    });

    expect(await screen.findByTestId("robot-snapshot-detail")).toHaveTextContent(
      "adapter: FAKE_OBSERVED",
    );
  });

  it("mounts the camera image on /stream after the cookie is issued, without a query ticket", async () => {
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await completeSnapshotLoad(harness);

    const image = await screen.findByTestId("camera-stream");
    expect(image).toHaveAttribute("src", "/stream/camera.camera.color.image_raw.compressed");
    expect(image.getAttribute("src")).not.toContain("?");
    const sessionCall = harness.calls.find((call) => call.url === "/api/stream-session");
    expect(sessionCall?.init?.credentials).toBe("include");
    expect(sessionCall?.init?.method).toBe("POST");
  });

  it("keeps observed TCP in the observation plane after a command is sent", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    await waitFor(() => {
      expect(harness.calls.map((call) => call.url)).toEqual(
        expect.arrayContaining(["/api/robot", "/api/runtime", "/api/stream-session"]),
      );
    });
    harness.respond("/api/robot", 200, {
      ...CONNECTED_SNAPSHOT,
      tcp_mm_deg: [10, 20, 30, 0, 0, 0],
      detail: "before-send",
    });
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);
    harness.respond("/api/stream-session", 200, {
      ok: true,
      cookie: "rokey_stream",
      expires_at: "2026-09-02T00:05:00Z",
      max_age_seconds: 300,
    });

    expect(await screen.findByTestId("observed-tcp")).toHaveTextContent("10, 20, 30, 0, 0, 0");
    expect(screen.getByTestId("observed-plane")).toContainElement(screen.getByTestId("observed-tcp"));
    expect(screen.getByTestId("command-plane")).toContainElement(screen.getByTestId("last-sent-command"));
    expect(screen.getByTestId("last-sent-command")).toHaveTextContent("아직 전송한 명령이 없습니다");
    expect(screen.getByTestId("observed-plane")).toContainElement(
      screen.getByTestId("robot-runtime-status"),
    );
    expect(screen.getByTestId("command-plane")).not.toContainElement(
      screen.getByTestId("robot-runtime-status"),
    );

    await waitFor(() => expect(screen.getByTestId("command-home")).toBeEnabled());
    await user.click(screen.getByTestId("command-home"));
    await waitFor(() => expect(harness.commandPosts()).toHaveLength(1));
    harness.respond("/api/robot/commands", 200, {
      ok: true,
      command_id: "cmd-home-1",
      message: "accepted",
    });

    await waitFor(() => {
      expect(harness.calls.filter((call) => call.url === "/api/robot")).toHaveLength(2);
    });
    harness.respond("/api/robot", 200, {
      ...CONNECTED_SNAPSHOT,
      tcp_mm_deg: [11, 20, 30, 0, 0, 0],
      detail: "after-send",
    });
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);

    expect(await screen.findByTestId("last-sent-command")).toHaveTextContent(
      "마지막 전송: home (cmd-home-1)",
    );
    expect(screen.getByTestId("observed-tcp")).toHaveTextContent("11, 20, 30, 0, 0, 0");
    expect(screen.getByTestId("observed-tcp")).not.toHaveTextContent("cmd-home-1");
    expect(screen.getByTestId("command-plane")).toContainElement(screen.getByTestId("last-sent-command"));
    expect(screen.getByTestId("observed-plane")).not.toContainElement(
      screen.getByTestId("last-sent-command"),
    );
    expect(screen.getByTestId("observed-plane")).toContainElement(
      screen.getByTestId("robot-runtime-status"),
    );
    expect(screen.getByTestId("command-plane")).not.toContainElement(
      screen.getByTestId("robot-runtime-status"),
    );
  });

  it("keeps the camera empty when the stream session is rejected", async () => {
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await waitFor(() => {
      expect(harness.calls.map((call) => call.url)).toEqual(
        expect.arrayContaining(["/api/robot", "/api/runtime", "/api/stream-session"]),
      );
    });
    harness.respond("/api/robot", 200, CONNECTED_SNAPSHOT);
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);
    harness.respond("/api/stream-session", 401, { ok: false, auth: "required" });

    expect(await screen.findByTestId("camera-stream-empty")).toBeInTheDocument();
    expect(screen.queryByTestId("camera-stream")).not.toBeInTheDocument();
  });
  it("강제 정지가 서보를 끄는지 화면이 확인 못 한다고 적는다", async () => {
    // 09-08 실기: estop_primitive 가 move_stop 이라 서보가 안 꺼졌다. 그 값도
    // ServoOff verdict 도 웹에 오지 않으므로 화면은 값을 아는 척하지 않는다.
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);
    await completeSnapshotLoad(harness);

    const notice = await screen.findByTestId("estop-scope-notice");
    expect(notice.textContent).toContain("확인하지 못합니다");
    expect(notice.textContent).toContain("빨간 물리 버튼");
    // 값을 아는 척하지 않는다 — 파라미터가 바뀐 날 거짓말이 된다.
    expect(notice.textContent).not.toContain("move_stop");
    expect(notice.textContent).not.toContain("servo_off");
  });

  it("locks home, jog, and stop on TEACHING until the operator acks the alarm", async () => {
    const user = userEvent.setup();
    const harness = installFetchHarness();
    render(<RobotCommandPanel operatorToken="secret" viewToken="view-secret" />);

    await waitFor(() => {
      expect(harness.calls.map((call) => call.url)).toEqual(
        expect.arrayContaining(["/api/robot", "/api/runtime", "/api/stream-session"]),
      );
    });
    harness.respond("/api/robot", 200, TEACHING_SNAPSHOT);
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);
    harness.respond("/api/stream-session", 200, {
      ok: true,
      cookie: "rokey_stream",
      expires_at: "2026-09-02T00:05:00Z",
      max_age_seconds: 300,
    });

    expect(await screen.findByTestId("teaching-alarm")).toHaveAttribute("data-acked", "false");
    expect(screen.getByTestId("teaching-command-lock")).toBeInTheDocument();
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-jog")).toBeDisabled();
    expect(screen.getByTestId("command-stop")).toBeDisabled();
    expect(screen.getByTestId("command-gripper-open")).toBeEnabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();

    await user.click(screen.getByTestId("command-home"));
    expect(harness.commandPosts()).toEqual([]);

    await user.click(screen.getByTestId("command-emergency-stop"));
    await waitFor(() => expect(harness.commandPosts()).toHaveLength(1));
    const body = JSON.parse(String(harness.commandPosts()[0]?.init?.body ?? "{}")) as {
      kind: string;
    };
    expect(body.kind).toBe("emergency_stop");
    harness.respond("/api/robot/commands", 200, {
      ok: true,
      command_id: "cmd-estop-1",
      message: "accepted",
    });
    await waitFor(() => {
      expect(harness.calls.filter((call) => call.url === "/api/robot")).toHaveLength(2);
    });
    harness.respond("/api/robot", 200, TEACHING_SNAPSHOT);
    harness.respond("/api/runtime", 200, IDLE_RUNTIME);

    await user.click(screen.getByTestId("teaching-alarm-ack"));
    expect(await screen.findByTestId("teaching-alarm")).toHaveAttribute("data-acked", "true");
    expect(screen.queryByTestId("teaching-command-lock")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("command-home")).toBeEnabled());
    expect(screen.getByTestId("command-stop")).toBeEnabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
  });

  it("locks from the live snapshot even when the polled snapshot is not teaching", async () => {
    const harness = installFetchHarness();
    render(
      <RobotCommandPanel
        operatorToken="secret"
        viewToken="view-secret"
        liveRobot={TEACHING_SNAPSHOT}
      />,
    );
    await completeSnapshotLoad(harness);

    expect(await screen.findByTestId("teaching-alarm")).toHaveAttribute("data-acked", "false");
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
  });
});
