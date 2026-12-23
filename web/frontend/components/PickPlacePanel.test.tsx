import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { PickPlacePanel, gateReason } from "./PickPlacePanel";
import { NO_SELECTION, reconcileSelection, selectDetection } from "../lib/selection";
import type { PickAndPlaceClient } from "../lib/pickPlace";
import type { GraspChosen } from "../lib/graspCandidates";
import type { TelemetryDetection } from "../lib/telemetry";
import type { RobotSnapshot, RuntimeSnapshot } from "../types/control";

const idle: RuntimeSnapshot = { status: "idle", task_id: null, step: null, message: "", revision: 1 };
const connected: RobotSnapshot = {
  link: "connected",
  motion: "idle",
  tcp_mm_deg: null,
  joints_deg: null,
  observed_at: "2026-09-08T12:00:00.000Z",
  revision: 1,
  detail: "",
};

const hammer: TelemetryDetection = {
  detection_id: "1788343985.306379883:0",
  label: "hammer",
  confidence: 0.9,
  x: 0.1,
  y: 0.1,
  width: 0.2,
  height: 0.2,
  has_position: false,
};

const available: PickAndPlaceClient = {
  availability: () => ({ available: true }),
  start: vi.fn(),
};

function blockerText(): string {
  return screen.getByTestId("pickplace-blockers").textContent ?? "";
}

function codes(): string[] {
  return screen
    .queryAllByTestId("pickplace-blocker")
    .map((el) => el.getAttribute("data-code") ?? "");
}

function graspCandidate(over: Partial<GraspChosen> = {}): GraspChosen {
  return {
    detection_id: hammer.detection_id,
    label: "screwdriver",
    width_m: 0.0325,
    quality: 0.7,
    strategy: "geometry-1d-pca-rg2",
    semantic_part: "손잡이",
    ...over,
  };
}

const MEASURED = { maxStrokeM: 0.11, emptyClosedM: 0.0100 };

describe("gateReason", () => {
  it("ADR 0004 게이트(IDLE·CONNECTED·not MOVING)를 그대로 따른다", () => {
    expect(gateReason(idle, connected)).toBeNull();
    expect(gateReason(null, connected)).toContain("읽지 못했습니다");
    expect(gateReason(idle, { ...connected, link: "stale" })).toContain("연결");
    expect(gateReason({ ...idle, status: "running" }, connected)).toContain("대기 상태가 아닙니다");
    expect(gateReason(idle, { ...connected, motion: "moving" })).toContain("이동 중");
  });
});

describe("PickPlacePanel", () => {
  it("라우트가 없으면 버튼을 비활성으로 두고 그 이유를 화면에 적는다", () => {
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />);

    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(blockerText()).toContain("POST /api/tasks/pick_and_place");
  });

  it("라우트만 생겨서는 활성화되지 않는다 — 팔 이동 계약과 후보 조회가 남는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        client={available}
      />,
    );

    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(codes()).toContain("move_contract_missing");
    expect(codes()).toContain("candidates_not_asked");
  });

  it("모든 막이가 풀리면 활성화된다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        client={available}
        moveContractMissing={false}
        candidates={{ status: "ready", candidates: [graspCandidate()] }}
        onStart={vi.fn()}
      />,
    );

    expect(screen.getByTestId("pickplace-start")).toBeEnabled();
    expect(codes()).toEqual([]);
  });

  it("직접교시 미확인이면 다른 막이가 없어도 시작하지 않는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        client={available}
        moveContractMissing={false}
        candidates={{ status: "ready", candidates: [graspCandidate()] }}
        onStart={vi.fn()}
        teachingUnacked
      />,
    );

    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(codes()).toContain("teaching_unacked");
    expect(blockerText()).toContain("알람을 확인");
  });

  it("파지 결과가 없으면 빈 칸으로 자리를 잡아 둔다", () => {
    render(<PickPlacePanel selection={NO_SELECTION} runtime={idle} robot={connected} />);
    expect(screen.getByTestId("grip-result-empty")).toHaveTextContent("아직 파지 결과가 없습니다");
  });

  it("선택이 없으면 고르라고 적는다", () => {
    render(
      <PickPlacePanel selection={NO_SELECTION} runtime={idle} robot={connected} client={available} />,
    );

    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(blockerText()).toContain("고르십시오");
  });

  it("대상을 놓치면 감추지 않고 알리며 버튼을 잠근다", () => {
    const lost = reconcileSelection(selectDetection(hammer), {
      source_model: "427567a671c3+pt",
      detections: [],
    });

    render(
      <PickPlacePanel selection={lost} runtime={idle} robot={connected} client={available} />,
    );

    expect(screen.getByTestId("pickplace-lost")).toBeInTheDocument();
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(screen.getByTestId("pickplace-selection")).toHaveAttribute("data-status", "lost");
  });

  it("선택한 detection_id 를 그대로 보여 준다 — 무엇을 보낼지 숨기지 않는다", () => {
    render(
      <PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />,
    );

    expect(screen.getByTestId("pickplace-detection-id")).toHaveTextContent(
      "1788343985.306379883:0",
    );
  });

  it("여러 이유가 동시에 걸리면 모두 적는다", () => {
    render(
      <PickPlacePanel
        selection={NO_SELECTION}
        runtime={{ ...idle, status: "running" }}
        robot={connected}
      />,
    );

    const text = blockerText();
    expect(text).toContain("POST /api/tasks/pick_and_place");
    expect(text).toContain("고르십시오");
    expect(text).toContain("대기 상태가 아닙니다");
  });

  it("선택 지우기가 동작한다", async () => {
    const onClear = vi.fn();
    const lost = reconcileSelection(selectDetection(hammer), {
      source_model: "m",
      detections: [],
    });
    render(
      <PickPlacePanel
        selection={lost}
        runtime={idle}
        robot={connected}
        onClearSelection={onClear}
      />,
    );

    await userEvent.click(screen.getByTestId("pickplace-clear"));
    expect(onClear).toHaveBeenCalledTimes(1);
  });
  it("「안 물어봄」과 「0개」를 다른 코드로 가른다", () => {
    const { unmount } = render(
      <PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />,
    );
    expect(codes()).toContain("candidates_not_asked");
    expect(codes()).not.toContain("candidates_empty");
    unmount();

    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        candidates={{ status: "empty", message: "" }}
      />,
    );
    expect(codes()).toContain("candidates_empty");
    expect(codes()).not.toContain("candidates_not_asked");
  });

  it("조회 실패는 「후보 없음」으로 잠그지 않는다 — 다른 뜻이다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        candidates={{ status: "failed", message: "503" }}
      />,
    );

    expect(codes()).not.toContain("candidates_empty");
    expect(codes()).not.toContain("candidates_not_asked");
    expect(screen.getByTestId("pickplace-candidates-status").textContent).toContain(
      "후보가 없다는 뜻이 아닙니다",
    );
  });

  it("라우트 없음과 팔 이동 계약 없음을 다른 이유로 적는다", () => {
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />);

    expect(codes()).toContain("route_missing");
    expect(codes()).toContain("move_contract_missing");
  });

  it("후보를 품질 내림차순으로 보여 주고 몇 개인지 적는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        candidates={{
          status: "ready",
          candidates: [graspCandidate({ quality: 0.2 }), graspCandidate({ quality: 0.9 })],
        }}
      />,
    );

    const items = screen.getAllByTestId("pickplace-candidate");
    expect(items).toHaveLength(2);
    expect(items[0].textContent).toContain("0.900");
    expect(screen.getByTestId("pickplace-candidates-status").textContent).toContain("2개");
  });

  it("RG2 스트로크를 넘는 후보에 못 잡는다고 적는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        gripperLimits={MEASURED}
        candidates={{ status: "ready", candidates: [graspCandidate({ width_m: 0.12 })] }}
      />,
    );

    expect(screen.getByTestId("pickplace-candidate")).toHaveAttribute(
      "data-width-verdict",
      "tooWide",
    );
    expect(screen.getByTestId("pickplace-width-note").textContent).toContain("잡을 수 없습니다");
  });

  it("빈 손 닫힘보다 얇으면 「잡았다」를 못 말한다고 적는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        gripperLimits={MEASURED}
        candidates={{ status: "ready", candidates: [graspCandidate({ width_m: 0.007 })] }}
      />,
    );

    expect(screen.getByTestId("pickplace-candidate")).toHaveAttribute(
      "data-width-verdict",
      "tooThinToVerify",
    );
  });

  it("손잡이가 아닌 부위를 알리되 막지는 않는다", () => {
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        moveContractMissing={false}
        client={available}
        gripperLimits={MEASURED}
        graspableParts={["손잡이"]}
        candidates={{ status: "ready", candidates: [graspCandidate({ semantic_part: "축" })] }}
        onStart={vi.fn()}
      />,
    );

    expect(screen.getByTestId("pickplace-part-note").textContent).toContain("잡았다");
    // 경고이지 차단이 아닙니다 — 무엇을 고를지는 사람의 판단입니다.
    expect(screen.getByTestId("pickplace-start")).toBeEnabled();
  });
});

describe("실행 준비 상태", () => {
  it.each([
    { status: "loading" as const },
    { status: "failed" as const, message: "조회 실패" },
    { status: "ready" as const, candidates: [] },
    { status: "ready" as const, candidates: [graspCandidate({ detection_id: "other" })] },
  ])("유효한 현재 대상 후보가 없으면 실행하지 않는다: $status", async (candidates) => {
    const start = vi.fn();
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected}
      client={available} moveContractMissing={false} candidates={candidates} onStart={start} />);
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    await userEvent.click(screen.getByTestId("pickplace-start"));
    expect(start).not.toHaveBeenCalled();
  });

  it("실행 핸들러가 없으면 눌러도 아무 일 없는 활성 버튼을 만들지 않는다", () => {
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected}
      client={available} moveContractMissing={false}
      candidates={{ status: "ready", candidates: [graspCandidate()] }} />);
    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
    expect(codes()).toContain("execution_unavailable");
  });

  it("명시적으로 연결된 실행 핸들러만 클릭 때 호출한다", async () => {
    const start = vi.fn();
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected}
      client={available} moveContractMissing={false} onStart={start}
      candidates={{ status: "ready", candidates: [graspCandidate()] }} />);
    expect(start).not.toHaveBeenCalled();
    await userEvent.click(screen.getByTestId("pickplace-start"));
    expect(start).toHaveBeenCalledTimes(1);
    expect(start).toHaveBeenCalledWith(hammer.detection_id);
  });
  it("막이마다 담당을 화면에 적는다 — 누구를 기다리는 중인지 보이게", () => {
    // owner 는 데이터에 있었는데 렌더에서 빠져 있었다(09-08 캡처에서 확인).
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />);

    const owners = screen.getAllByTestId("pickplace-blocker-owner").map((el) => el.textContent);
    expect(owners).toContain("개발");
    expect(owners.length).toBe(screen.getAllByTestId("pickplace-blocker").length);
  });

  it("막이 문구가 「준비 중」이 아니라 무엇이 없는지를 적는다", () => {
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />);

    const text = blockerText();
    expect(text).toContain("POST /api/tasks/pick_and_place");
    expect(text).not.toContain("준비 중");
  });

  it("막이가 있으면 시작 버튼이 비활성이다", () => {
    render(<PickPlacePanel selection={selectDetection(hammer)} runtime={idle} robot={connected} />);

    expect(screen.getByTestId("pickplace-start")).toBeDisabled();
  });

  it("PLAN 이 서버에 있으면 후보 미리보기를 시작 막이로 쓰지 않는다", async () => {
    const start = vi.fn();
    render(
      <PickPlacePanel
        selection={selectDetection(hammer)}
        runtime={idle}
        robot={connected}
        client={available}
        moveContractMissing={false}
        planOnServer
        startLabel="잡기 시작"
        onStart={start}
      />,
    );

    expect(codes()).not.toContain("candidates_not_asked");
    expect(screen.getByTestId("pickplace-start")).toBeEnabled();
    expect(screen.getByTestId("pickplace-start")).toHaveTextContent("잡기 시작");
    await userEvent.click(screen.getByTestId("pickplace-start"));
    expect(start).toHaveBeenCalledTimes(1);
    expect(start).toHaveBeenCalledWith(hammer.detection_id);
  });

  it("PLAN idle 실패 사유를 오류 칸에 서버 원문으로 둔다", () => {
    render(
      <PickPlacePanel
        selection={NO_SELECTION}
        runtime={{
          status: "idle",
          task_id: "pick_and_place:planfail",
          step: 0,
          message: "no measured width",
          revision: 2,
        }}
        robot={connected}
        client={available}
        moveContractMissing={false}
        planOnServer
        grasp={{
          status: "empty",
          attempt: 0,
          attempt_budget: 3,
          force_n: null,
          last_error_code: "no_feasible_candidate",
          last_error_message: "no measured width",
          chosen: null,
        }}
      />,
    );

    expect(screen.getByTestId("pickplace-error-log")).toHaveAttribute("data-has-signal", "true");
    expect(screen.getByTestId("pickplace-error-runtime-message")).toHaveTextContent("no measured width");
    expect(screen.getByTestId("pickplace-error-grasp-message")).toHaveTextContent("no measured width");
  });
});
