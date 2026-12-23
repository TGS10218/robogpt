import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import RoboGptPage from "../pages/index";
import PracticePage from "../pages/practice";
import { useTelemetry, type UseTelemetryResult } from "../hooks/useTelemetry";
import { installFetchHarness } from "../test/fetchHarness";
import { storeTokens } from "../lib/tokens";
import { DIALOG_TURNS_PATH } from "../lib/dialogTurn";
import { DIALOG_CONVERSATIONS_PATH } from "../lib/dialogConversations";
import { streamPath } from "../lib/stream";
import type { TelemetryDetection } from "../lib/telemetry";

vi.mock("../hooks/useTelemetry", () => ({ useTelemetry: vi.fn() }));

const target: TelemetryDetection = {
  detection_id: "17.000000005:0", label: "hammer", confidence: 0.9,
  x: 0.1, y: 0.1, width: 0.2, height: 0.2, has_position: false,
};
const path = "/api/tasks/pick_and_place";
let observed: UseTelemetryResult;
let http: ReturnType<typeof installFetchHarness>;

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  storeTokens({ operatorToken: "test-operator", viewToken: "test-view" });
  observed = {
    state: "connected", isConnected: true, lastRevision: 1,
    lastPacketAt: Date.now(), connectedAt: Date.now(), authRejected: false,
    telemetry: {
      revision: 1,
      runtime: { status: "idle", task_id: null, step: null, message: "", revision: 1 },
      robot: {
        link: "connected", motion: "idle", robot_state: 1, tcp_mm_deg: null,
        joints_deg: null, observed_at: new Date().toISOString(), revision: 1, detail: "",
      },
      detections: {
        header: { stamp: { sec: 17, nanosec: 5 }, frame_id: "camera" },
        source_model: "synthetic", model_version: "test", detections: [target],
      },
    },
  };
  vi.mocked(useTelemetry).mockImplementation(() => observed);
  http = installFetchHarness();
});

afterEach(() => { vi.unstubAllGlobals(); });

async function openPage() {
  const page = render(<PracticePage />);
  await act(async () => {
    http.respond("/api/robot", 200, observed.telemetry!.robot);
    http.respond("/api/runtime", 200, observed.telemetry!.runtime);
    http.respond("/api/stream-session", 200, { max_age_seconds: 60 });
  });
  return page;
}

function nextFrame(page: ReturnType<typeof render>) {
  observed = { ...observed, telemetry: {
    ...observed.telemetry!, revision: 2,
    detections: { ...observed.telemetry!.detections!, detections: [
      { ...target, detection_id: "18.000000005:0", x: 0.6 },
    ] },
  } };
  page.rerender(<PracticePage />);
}

function starts() { return http.calls.filter(call => call.url === path); }

describe("실제 페이지의 클릭 파지 경로 (합성 관측·HTTP)", () => {
  it("다음 프레임 뒤에도 클릭 당시 ID만 보내며, 물체 선택 자체는 실행하지 않는다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    expect(starts()).toHaveLength(0);
    nextFrame(page);
    expect(screen.getByTestId("pickplace-start")).toBeEnabled();
    expect(screen.getByTestId("camera-bbox")).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(screen.getByTestId("pickplace-start"));
    expect(starts()).toHaveLength(1);
    expect(JSON.parse(starts()[0].init!.body as string)).toEqual({ detection_id: target.detection_id });
    expect(starts()[0].init!.headers).toMatchObject({ "X-Operator-Token": "test-operator" });
  });

  it("잡기 시작 직후 클릭 id 가 현재 프레임에 있으면 위 영상을 강조하고 MJPEG 는 바꾸지 않는다", async () => {
    await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    await userEvent.click(screen.getByTestId("pickplace-start"));
    const box = screen.getByTestId("camera-bbox");
    expect(box).toHaveAttribute("data-emphasis", "true");
    expect(box).toHaveAttribute("data-selected", "false");
    expect(screen.getByTestId("grasp-target-id")).toHaveTextContent(target.detection_id);
    expect(screen.getByTestId("grasp-target-waiting")).toHaveTextContent("파지 계획이 아직 없습니다");
    expect(screen.getByTestId("grasp-target-live")).toHaveAttribute("data-match", "present");
    expect(screen.queryByTestId("grasp-target-width")).not.toBeInTheDocument();
    expect(screen.getByTestId("camera-stream")).toHaveAttribute("src", streamPath());
  });

  it("다음 프레임에서 클릭 id 가 사라지면 새 상자를 실행 대상으로 바꾸지 않는다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    await userEvent.click(screen.getByTestId("pickplace-start"));
    nextFrame(page);
    expect(screen.getByTestId("camera-bbox")).toHaveAttribute("data-emphasis", "false");
    expect(screen.getByTestId("grasp-target-live")).toHaveAttribute("data-match", "absent");
    expect(screen.getByTestId("grasp-target-id")).toHaveTextContent(target.detection_id);
  });

  it("3D 맵핑 스캔은 빈 본문으로 지정 경로만 POST 하고 정지는 잠기지 않는다", async () => {
    await openPage();
    await userEvent.click(screen.getByTestId("scan-3d-map-start"));
    const scans = http.calls.filter((call) => call.url === "/api/tasks/scan_3d_map");
    expect(scans).toHaveLength(1);
    expect(JSON.parse(scans[0].init!.body as string)).toEqual({});
    expect(scans[0].init!.headers).toMatchObject({ "X-Operator-Token": "test-operator" });
    expect(starts()).toHaveLength(0);
    await act(async () => {
      http.respond("/api/tasks/scan_3d_map", 202, { task_id: "scan_3d_map:test" });
    });
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
    expect(screen.queryByText("로봇 순회")).not.toBeInTheDocument();
  });

  it("geometry:object_1 상자를 고르면 기존 pick_and_place 로 잡기를 시작한다", async () => {
    const blob: TelemetryDetection = {
      detection_id: "17.000000005:1",
      label: "geometry:object_1",
      confidence: 1,
      x: 0.5,
      y: 0.1,
      width: 0.2,
      height: 0.2,
      has_position: true,
    };
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        detections: {
          ...observed.telemetry!.detections!,
          detections: [target, blob],
        },
      },
    };
    await openPage();
    expect(screen.getByTestId("scan-3d-map-geometry-count")).toHaveTextContent("기하 라벨 1건");
    await userEvent.click(screen.getByRole("button", { name: "geometry:object_1 선택" }));
    await userEvent.click(screen.getByTestId("pickplace-start"));
    expect(starts()).toHaveLength(1);
    expect(JSON.parse(starts()[0].init!.body as string)).toEqual({
      detection_id: blob.detection_id,
    });
  });

  it("응답을 기다리는 중 중복 시작은 막고 런타임 중지는 보낼 수 있다", async () => {
    await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    await userEvent.dblClick(screen.getByTestId("pickplace-start"));
    expect(starts()).toHaveLength(1);
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    await userEvent.click(screen.getByTestId("runtime-stop"));
    expect(http.calls.filter(call => call.url === "/api/runtime/stop")).toHaveLength(1);
  });

  it.each([[409, "detection_expired"], [404, "detection_unknown"], [503, "pnp_unwired"]])(
    "%s %s이면 재전송하지 않고 명시적으로 다시 선택하게 한다", async (status, code) => {
      const page = await openPage();
      await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
      await userEvent.click(screen.getByTestId("pickplace-start"));
      await act(async () => { http.respond(path, status as number, { ok: false, code, message: "refused" }); });
      expect(screen.getByTestId("pickplace-start-error")).toHaveAttribute("data-code", code as string);
      nextFrame(page);
      expect(starts()).toHaveLength(1);
      expect(screen.getByTestId("pickplace-start")).toBeDisabled();
      await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
      await userEvent.click(screen.getByTestId("pickplace-start"));
      expect(JSON.parse(starts()[1].init!.body as string)).toEqual({ detection_id: "18.000000005:0" });
    },
  );

  it("202를 완료로 그리지 않고 같은 task_id의 WS 관측만 진행으로 표시한다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    await userEvent.click(screen.getByTestId("pickplace-start"));
    const taskId = "pick_and_place:accepted";
    await act(async () => { http.respond(path, 202, { task_id: taskId }); });
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("파지 작업 보고 대기");
    expect(screen.getByTestId("pickplace-progress-summary")).not.toHaveTextContent("들어 올리기");
    nextFrame(page);
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    observed = { ...observed, telemetry: { ...observed.telemetry!, runtime: {
      status: "running", task_id: "pick_and_place:older", step: 8, message: "done", revision: 2,
    } } };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("pickplace-progress-summary")).not.toHaveTextContent("완료 보고");
    observed = { ...observed, telemetry: { ...observed.telemetry!, runtime: {
      status: "running", task_id: taskId, step: 4, message: "lift", revision: 3,
    } } };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("들어 올리기 보고");
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    observed = { ...observed, telemetry: { ...observed.telemetry!, runtime: {
      status: "idle", task_id: null, step: null, message: "stopped", revision: 4,
    } } };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("pickplace-start")).toBeEnabled();
    expect(starts()).toHaveLength(1);
  });

  it("파지 결과 칸이 관측 옆에 있고 데이터가 없으면 숫자를 채우지 않는다", async () => {
    await openPage();
    expect(screen.getByTestId("runtime-stop").closest("details")).toBeNull();
    expect(screen.getByTestId("telemetry-plane").closest("details")).toBeNull();
    const slot = screen.getByTestId("page-grip-result");
    expect(slot.closest("details")).toBeNull();
    expect(within(slot).getByTestId("grip-result-empty")).toHaveTextContent(
      "아직 파지 결과가 없습니다",
    );
    expect(within(slot).queryByTestId("grip-commanded")).not.toBeInTheDocument();
    expect(within(slot).queryByTestId("grip-planned-grasp")).not.toBeInTheDocument();
    expect(within(slot).queryByTestId("grip-measured")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-query-status")).toHaveAttribute("data-status", "absent");
    expect(screen.getByTestId("grasp-target-empty")).toBeInTheDocument();
    expect(screen.getByTestId("grasp-target-preview").closest(".practice-camera")).not.toBeNull();
    expect(screen.getByTestId("grasp-target-slot")).toHaveAttribute("data-has-image", "false");
  });

  it("grasp empty 이면 슬롯이 조회 0개 문구를 쓰고 아직 없음과 합치지 않는다", async () => {
    const page = await openPage();
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        grasp: {
          status: "empty",
          attempt: 0,
          attempt_budget: 3,
          force_n: null,
          last_error_code: "no_feasible_candidate",
          last_error_message: "no candidate",
          chosen: null,
        },
      },
    };
    page.rerender(<PracticePage />);
    const slot = screen.getByTestId("page-grip-result");
    expect(screen.getByTestId("grasp-query-status")).toHaveAttribute("data-status", "empty");
    expect(within(slot).getByTestId("grip-result-empty")).toHaveTextContent(
      "파지 후보가 없습니다 — 조회했고 서버가 0개를 답했습니다.",
    );
    expect(within(slot).queryByText("아직 파지 결과가 없습니다.")).not.toBeInTheDocument();
    expect(screen.getByTestId("grasp-last-error")).toHaveAttribute(
      "data-code",
      "no_feasible_candidate",
    );
    expect(screen.getByTestId("grasp-last-error")).toHaveTextContent("no candidate");
    expect(screen.getByTestId("grasp-last-error")).not.toHaveTextContent("조회했고");
  });

  it("grasp ready 이면 계산한 대상 폭만 미터에서 mm 로 보이고 Detection 박스 폭을 쓰지 않는다", async () => {
    const page = await openPage();
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        grasp: {
          status: "ready",
          attempt: 1,
          attempt_budget: 3,
          force_n: 20,
          last_error_code: "",
          last_error_message: "",
          chosen: {
            detection_id: target.detection_id,
            label: target.label,
            strategy: "handle",
            width_m: 0.0325,
            quality: 0.86,
            semantic_part: "handle",
          },
        },
      },
    };
    page.rerender(<PracticePage />);
    const slot = screen.getByTestId("page-grip-result");
    expect(screen.getByTestId("grasp-query-status")).toHaveAttribute("data-status", "ready");
    expect(within(slot).getByTestId("grip-planned-grasp")).toHaveTextContent("32.5 mm");
    expect(within(slot).queryByText("200.0 mm")).not.toBeInTheDocument();
    expect(within(slot).queryByTestId("grip-commanded")).not.toBeInTheDocument();
    expect(within(slot).queryByTestId("grip-result-empty")).not.toBeInTheDocument();
    expect(within(slot).getByTestId("grasp-strategy")).toHaveTextContent("handle");
    expect(within(slot).getByTestId("grasp-quality")).toHaveTextContent("0.86");
    expect(within(slot).getByTestId("grasp-attempt")).toHaveTextContent("시도 1 / 3");
    expect(within(slot).queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.queryByTestId("grasp-last-error")).not.toBeInTheDocument();
    const preview = screen.getByTestId("grasp-target-preview");
    expect(preview.closest(".practice-camera")).not.toBeNull();
    expect(within(preview).getByTestId("grasp-target-width")).toHaveTextContent("32.5 mm");
    expect(within(preview).queryByText("200.0 mm")).not.toBeInTheDocument();
    expect(screen.getByTestId("camera-bbox")).toHaveAttribute("data-emphasis", "true");
  });

  it.each([
    ["empty_gripper_after_lift", "들어올린 뒤 그리퍼가 물건을 쥐고 있지 않습니다."],
    ["width_mismatch", "계획한 개구폭과 관측한 개구폭이 다릅니다."],
    ["verify_stale", "들어올린 뒤 관측이 오래되어 판정에 쓰지 않습니다."],
  ] as const)("%s 배너는 코드 한국어이고 서버 문장을 쓰지 않는다", async (code, copy) => {
    const page = await openPage();
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        grasp: {
          status: "ready",
          attempt: 1,
          attempt_budget: 3,
          force_n: null,
          last_error_code: code,
          last_error_message: "grip held success",
          chosen: null,
        },
      },
    };
    page.rerender(<PracticePage />);
    const banner = screen.getByTestId("grasp-last-error");
    expect(banner).toHaveAttribute("data-code", code);
    expect(banner).toHaveTextContent(copy);
    expect(banner).not.toHaveTextContent("grip held");
    expect(banner).not.toHaveTextContent("잡힘");
  });

  it("배열에 없는 코드는 문자열 그대로이고 서버 문장을 쓰지 않는다", async () => {
    const page = await openPage();
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        grasp: {
          status: "empty",
          attempt: 0,
          attempt_budget: 3,
          force_n: null,
          last_error_code: "not_a_real_code",
          last_error_message: "held",
          chosen: null,
        },
      },
    };
    page.rerender(<PracticePage />);
    const banner = screen.getByTestId("grasp-last-error");
    expect(banner).toHaveAttribute("data-code", "not_a_real_code");
    expect(banner).toHaveTextContent("not_a_real_code");
    expect(banner).not.toHaveTextContent("잡힘");
    expect(banner).not.toHaveTextContent("held");
  });

  it("PLAN 뒤 idle 이어도 서버 last_error_message 와 runtime.message 를 잡기 칸에 남긴다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    await userEvent.click(screen.getByTestId("pickplace-start"));
    const taskId = "pick_and_place:planfail";
    const message = "width/stamp gate emptied PLAN: 3 refused";
    await act(async () => {
      http.respond(path, 202, { task_id: taskId });
    });
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        runtime: { status: "idle", task_id: taskId, step: 0, message, revision: 2 },
        grasp: {
          status: "empty",
          attempt: 0,
          attempt_budget: 3,
          force_n: null,
          last_error_code: "no_feasible_candidate",
          last_error_message: message,
          chosen: null,
        },
      },
    };
    page.rerender(<PracticePage />);
    const log = screen.getByTestId("pickplace-error-log");
    expect(log).toHaveAttribute("data-has-signal", "true");
    expect(within(log).getByTestId("pickplace-error-runtime-message")).toHaveTextContent(message);
    expect(within(log).getByTestId("pickplace-error-grasp-message")).toHaveTextContent(message);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent(
      "진행 단계를 확인할 수 없습니다",
    );
    expect(screen.getByTestId("pickplace-progress-wire-message")).toHaveTextContent(message);
  });

  it("관측 생존 칸은 WS 거울이지 ros2 node list 가 아니다", async () => {
    const page = await openPage();
    await waitFor(() => {
      expect(http.calls.map((call) => call.url)).toEqual(
        expect.arrayContaining(["/api/health", "/api/bringup"]),
      );
    });
    await act(async () => {
      http.respond("/api/health", 200, { ok: true });
      http.respond("/api/bringup", 200, {
        running: true,
        managed: false,
        container_running: null,
        detail: "host bringup is answering",
      });
    });
    const board = screen.getByTestId("observation-live");
    expect(board).toHaveTextContent("GET /api/bringup");
    expect(board.querySelector('[data-id="web-api"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="bringup"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="telemetry"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="detections"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="robot"]')).toHaveAttribute("data-kind", "up");
    expect(board.querySelector('[data-id="onrobot-status"]')).toHaveAttribute("data-kind", "unwired");
    expect(board).not.toHaveTextContent("detection_node");
    expect(screen.getByTestId("bringup-running")).toHaveTextContent("연결됨");
    expect(screen.getByTestId("bringup-on")).toBeDisabled();
    expect(screen.getByTestId("bringup-off")).toBeDisabled();
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        detections: null,
        robot: { ...observed.telemetry!.robot!, link: "stale" },
      },
    };
    page.rerender(<PracticePage />);
    expect(board.querySelector('[data-id="detections"]')).toHaveAttribute("data-kind", "absent");
    expect(board.querySelector('[data-id="robot"]')).toHaveAttribute("data-kind", "stale");
  });

  it("관측 연결이 끊기면 보관된 대상이 있어도 시작하지 않는다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    observed = { ...observed, state: "disconnected", isConnected: false };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
    expect(starts()).toHaveLength(0);
  });

  it("WS 단절 상태에서 REST 폴링이 connected 여도 홈/조그 버튼이 비활성화된다", async () => {
    const page = await openPage();
    expect(screen.getByTestId("command-home")).toBeEnabled();
    expect(screen.getByTestId("command-jog")).toBeEnabled();
    observed = {
      ...observed,
      state: "disconnected",
      isConnected: false,
      lastPacketAt: Date.now(),
      connectedAt: Date.now(),
    };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-jog")).toBeDisabled();
    expect(screen.getByTestId("command-stop")).toBeDisabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
    expect(screen.queryByTestId("nav-emergency-stop")).not.toBeInTheDocument();
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
  });

  it("robot.link 가 stale 이면 조작을 잠그고 통신 지연 경고를 띄운다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    observed = {
      ...observed,
      telemetry: {
        ...observed.telemetry!,
        robot: { ...observed.telemetry!.robot!, link: "stale" },
      },
    };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("telemetry-delay-warning")).toHaveTextContent("통신 지연 경고");
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
    expect(starts()).toHaveLength(0);
  });

  it("패킷이 3초 끊기면 조작을 잠그고 통신 지연 경고를 띄운다", async () => {
    const page = await openPage();
    await userEvent.click(screen.getByRole("button", { name: "hammer 선택" }));
    observed = { ...observed, lastPacketAt: Date.now() - 4_000, connectedAt: Date.now() - 4_000 };
    page.rerender(<PracticePage />);
    expect(screen.getByTestId("telemetry-delay-warning")).toHaveTextContent("통신 지연 경고");
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(screen.getByTestId("command-home")).toBeDisabled();
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
    expect(starts()).toHaveLength(0);
  });

  it("실습 페이지에 주 메뉴가 있고 대화 입력은 RoboGPT에 있다", async () => {
    await openPage();
    expect(screen.getByTestId("nav-robogpt")).toHaveAttribute("href", "/");
    expect(screen.getByTestId("nav-practice")).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("nav-settings")).toHaveAttribute("href", "/settings");
    expect(screen.queryByTestId("situation-send")).not.toBeInTheDocument();
    expect(screen.queryByTestId("gpt-shell")).not.toBeInTheDocument();
    expect(screen.getByTestId("practice-halt")).toContainElement(screen.getByTestId("runtime-stop"));
    expect(screen.getByTestId("practice-test-command")).toBeInTheDocument();
    expect(
      screen.getByTestId("pickplace-start").compareDocumentPosition(
        screen.getByTestId("practice-test-command"),
      ) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    expect(screen.queryByTestId("token-panel")).not.toBeInTheDocument();
    expect(screen.queryByTestId("nav-emergency-stop")).not.toBeInTheDocument();
    expect(screen.getByTestId("command-emergency-stop")).toBeEnabled();
    expect(screen.getByTestId("runtime-stop")).toBeEnabled();
  });

  it("RoboGPT는 대화를 쌓고 잡기를 대신하지 않으며 메뉴에 정지를 넣지 않는다", async () => {
    render(<RoboGptPage />);
    await waitFor(() => {
      expect(http.calls.some((call) => call.url === DIALOG_CONVERSATIONS_PATH)).toBe(true);
      expect(http.calls.some((call) => call.url === "/api/stream-session")).toBe(true);
    });
    await act(async () => {
      http.respond(DIALOG_CONVERSATIONS_PATH, 200, { conversations: [] });
      http.respond("/api/stream-session", 200, { max_age_seconds: 60 });
    });
    expect(screen.getByTestId("nav-robogpt")).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("gpt-cockpit")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "RoboGPT 대화형 로봇 제어 센터" })).toBeInTheDocument();
    expect(screen.getByTestId("gpt-control-badge")).toHaveTextContent("운영자 토큰 입력됨");
    expect(screen.queryByText(/이 칸은 팔을 움직이지 않습니다/)).not.toBeInTheDocument();
    expect(screen.getByTestId("robogpt-emergency-stop")).toBeEnabled();
    expect(screen.queryByTestId("nav-emergency-stop")).not.toBeInTheDocument();
    expect(screen.queryByTestId("runtime-stop")).not.toBeInTheDocument();
    expect(screen.queryByTestId("practice-test-command")).not.toBeInTheDocument();
    expect(screen.getByTestId("gpt-send")).toBeDisabled();
    expect(http.calls.filter((call) => call.url === DIALOG_TURNS_PATH)).toHaveLength(0);
    await userEvent.type(screen.getByTestId("gpt-input"), "detection_id=17 x=0.1");
    expect(screen.getByTestId("gpt-send")).toBeEnabled();
    await userEvent.click(screen.getByTestId("gpt-send"));
    const dialogs = () => http.calls.filter((call) => call.url === DIALOG_TURNS_PATH);
    expect(dialogs()).toHaveLength(1);
    expect(JSON.parse(String(dialogs()[0]?.init?.body))).toEqual({
      text: "detection_id=17 x=0.1",
    });
    expect(starts()).toHaveLength(0);
    expect(http.commandPosts()).toHaveLength(0);
    await act(async () => {
      http.respond(DIALOG_TURNS_PATH, 200, {
        turn_id: "turn-page",
        transcript_id: "tr-page",
        text: "detection_id=17 x=0.1",
        intent_status: "accepted",
        action: "pick_and_place",
        slots: [],
        reasons: [],
        confidence: 0,
        review_item_id: null,
      });
    });
    expect(starts()).toHaveLength(0);
    expect(http.commandPosts()).toHaveLength(0);
    expect(screen.getAllByTestId("gpt-line")[0]).toHaveTextContent("detection_id=17 x=0.1");
  });

  it("장면 칸은 관측이며 필드가 없으면 배지를 그리지 않는다", async () => {
    await openPage();
    const scene = screen.getByTestId("scene-observation");
    expect(scene.closest("details")).toBeNull();
    expect(scene).toHaveTextContent("관측");
    expect(screen.getByTestId("scene-observation-empty")).toHaveTextContent("장면 관측 없음");
    expect(screen.queryByRole("button", { name: /컨베이어/ })).not.toBeInTheDocument();
    expect(starts()).toHaveLength(0);
  });
});
