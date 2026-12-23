import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PickPlaceProgress } from "./PickPlaceProgress";
import type { RuntimeSnapshot } from "../types/control";

const running: RuntimeSnapshot = {
  status: "running", task_id: "pick_and_place:one", step: 3, message: "grip", revision: 1,
};

describe("파지 단계 관측", () => {
  it("현재 보고된 단계만 강조하고 앞 단계들을 완료로 합성하지 않는다", () => {
    const { container, rerender } = render(<PickPlaceProgress runtime={running} />);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("잡기 보고");
    expect(container.querySelectorAll('[aria-current="step"]')).toHaveLength(1);
    rerender(<PickPlaceProgress runtime={{ ...running, step: 1, message: "approach", revision: 2 }} />);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("접근 보고");
    expect(container.querySelectorAll('[aria-current="step"]')).toHaveLength(1);
  });

  it.each([
    { ...running, status: "idle" as const, message: "stopped" },
    { ...running, step: 99 },
    { ...running, task_id: "other-task" },
    null,
  ])("남은 단계 번호나 다른 작업으로 진행을 만들지 않는다", (runtime) => {
    const { container } = render(<PickPlaceProgress runtime={runtime} />);
    expect(container.querySelector('[aria-current="step"]')).toBeNull();
    expect(screen.getByTestId("pickplace-progress-summary")).not.toHaveTextContent("완료 보고");
  });

  it("실패와 확인 대기를 완료로 표시하지 않는다", () => {
    const { rerender } = render(<PickPlaceProgress runtime={{ ...running, status: "failed", message: "release failed" }} />);
    expect(screen.getByRole("alert")).toHaveTextContent("release failed");
    rerender(<PickPlaceProgress runtime={{ ...running, status: "idle", message: "needs_review:one" }} />);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("운영자 확인 대기");
  });

  it("PLAN idle 의 runtime.message 가 단계 키가 아니면 원문을 숨기지 않는다", () => {
    render(
      <PickPlaceProgress
        runtime={{
          status: "idle",
          task_id: "pick_and_place:planfail",
          step: 0,
          message: "width/stamp gate emptied PLAN: 3 refused",
          revision: 2,
        }}
      />,
    );
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("진행 단계를 확인할 수 없습니다");
    expect(screen.getByTestId("pickplace-progress-wire-message")).toHaveTextContent(
      "width/stamp gate emptied PLAN: 3 refused",
    );
  });

  it("done 단계와 일치한 보고만 완료 보고라고 적는다", () => {
    render(<PickPlaceProgress runtime={{ ...running, step: 9, message: "done" }} />);
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("완료 보고");
  });

  it("1단계 칸은 plan부터 lift·done 이고 transfer/release 를 지금 하는 일로 그리지 않는다", () => {
    const { rerender } = render(
      <PickPlaceProgress runtime={{ ...running, step: 5, message: "transfer" }} />,
    );
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("1단계(집기) 이후");
    expect(screen.queryByText("놓을 곳으로 이동")).toBeNull();
    expect(screen.queryByText("놓기")).toBeNull();
    const slots = screen.getByRole("list", { name: "잡기 1단계 순서" });
    expect(slots.textContent).toContain("들어 올리기");
    expect(slots.textContent).toContain("완료");
    expect(slots.querySelector('[aria-current="step"]')).toBeNull();

    rerender(<PickPlaceProgress runtime={{ ...running, step: 6, message: "release" }} />);
    expect(screen.getByTestId("pickplace-progress-summary")).not.toHaveTextContent("놓기 보고");
    expect(screen.getByTestId("pickplace-progress-summary")).toHaveTextContent("1단계(집기) 이후");
  });
});
