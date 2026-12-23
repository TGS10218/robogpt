import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PickPlaceErrorLog, pickPlaceErrorHasSignal } from "./PickPlaceErrorLog";
import type { GraspObservation, RuntimeSnapshot } from "../types/control";

const idle: RuntimeSnapshot = {
  status: "idle",
  task_id: null,
  step: null,
  message: "ready",
  revision: 1,
};

const emptyGrasp: GraspObservation = {
  status: "absent",
  attempt: 0,
  attempt_budget: 3,
  force_n: null,
  last_error_code: "",
  last_error_message: "",
  chosen: null,
};

describe("PickPlaceErrorLog", () => {
  it("오류가 없으면 신호 없음이고 필드는 빈 문자열로 남긴다", () => {
    render(<PickPlaceErrorLog runtime={idle} grasp={emptyGrasp} />);
    expect(screen.getByTestId("pickplace-error-log")).toHaveAttribute("data-has-signal", "false");
    expect(screen.getByTestId("pickplace-error-grasp-code")).toHaveTextContent('""');
    expect(screen.getByTestId("pickplace-error-grasp-message")).toHaveTextContent('""');
    expect(screen.queryByTestId("grasp-last-error")).not.toBeInTheDocument();
    expect(screen.queryByTestId("pickplace-start-error")).not.toBeInTheDocument();
  });

  it("PLAN 실패 idle 이어도 last_error_message 원문을 덮지 않는다", () => {
    const message = "width/stamp gate emptied PLAN: 3 refused";
    render(
      <PickPlaceErrorLog
        runtime={{
          status: "idle",
          task_id: "pick_and_place:planfail",
          step: 0,
          message,
          revision: 2,
        }}
        grasp={{
          ...emptyGrasp,
          status: "empty",
          last_error_code: "no_feasible_candidate",
          last_error_message: message,
        }}
      />,
    );
    expect(screen.getByTestId("pickplace-error-log")).toHaveAttribute("data-has-signal", "true");
    expect(screen.getByTestId("pickplace-error-runtime-status")).toHaveTextContent("idle");
    expect(screen.getByTestId("pickplace-error-runtime-step")).toHaveTextContent("0");
    expect(screen.getByTestId("pickplace-error-runtime-message")).toHaveTextContent(message);
    expect(screen.getByTestId("pickplace-error-grasp-code")).toHaveTextContent("no_feasible_candidate");
    expect(screen.getByTestId("pickplace-error-grasp-message")).toHaveTextContent(message);
    expect(screen.getByTestId("grasp-last-error")).toHaveTextContent(message);
  });

  it("HTTP 거절은 운영자 문장과 body.message 를 같이 둔다", () => {
    render(
      <PickPlaceErrorLog
        startError={{
          code: "detection_expired",
          text: "detection_expired — 지금 상자 다시 클릭.",
          serverMessage: "detection id is older than the live window",
        }}
        runtime={idle}
        grasp={emptyGrasp}
      />,
    );
    expect(screen.getByTestId("pickplace-start-error")).toHaveAttribute("data-code", "detection_expired");
    expect(screen.getByTestId("pickplace-error-http-code")).toHaveTextContent("detection_expired");
    expect(screen.getByTestId("pickplace-error-http-message")).toHaveTextContent(
      "detection id is older than the live window",
    );
  });

  it("empty_gripper 배너는 한국어 카피이고 facts 칸만 서버 문장을 둔다", () => {
    render(
      <PickPlaceErrorLog
        runtime={idle}
        grasp={{
          ...emptyGrasp,
          status: "ready",
          last_error_code: "empty_gripper_after_lift",
          last_error_message: "grip held success",
        }}
      />,
    );
    const banner = screen.getByTestId("grasp-last-error");
    expect(banner).toHaveTextContent("들어올린 뒤 그리퍼가 물건을 쥐고 있지 않습니다.");
    expect(banner).not.toHaveTextContent("grip held");
    expect(screen.getByTestId("pickplace-error-grasp-message")).toHaveTextContent("grip held success");
  });

  it("grasp 키가 없으면 지어내지 않고 (없음) 으로 둔다", () => {
    render(<PickPlaceErrorLog runtime={idle} />);
    expect(screen.getByTestId("pickplace-error-grasp-status")).toHaveTextContent("(없음)");
    expect(screen.getByTestId("pickplace-error-grasp-code")).toHaveTextContent("(없음)");
    expect(screen.getByTestId("pickplace-error-grasp-message")).toHaveTextContent("(없음)");
  });

  it("running 단계 이름 pre_close 는 오류 신호가 아니다", () => {
    const runtime: RuntimeSnapshot = {
      status: "running",
      task_id: "pick_and_place:1",
      step: 1,
      message: "pre_close",
      revision: 3,
    };
    expect(pickPlaceErrorHasSignal({ runtime, grasp: emptyGrasp })).toBe(false);
    render(<PickPlaceErrorLog runtime={runtime} grasp={emptyGrasp} />);
    expect(screen.getByTestId("pickplace-error-log")).toHaveAttribute("data-has-signal", "false");
  });
});
