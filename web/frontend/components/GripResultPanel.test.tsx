import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { GripResultPanel } from "./GripResultPanel";
import type { GripResult } from "../lib/gripResult";

function result(over: Partial<GripResult> = {}): GripResult {
  return {
    success: true,
    planned_width_m: 0.0558,
    has_measured_width: true,
    final_width_m: 0.0336,
    grip_detected: true,
    has_width_verdict: false,
    width_matches: false,
    ...over,
  };
}

function text(testId: string): string {
  return screen.getByTestId(testId).textContent ?? "";
}

describe("GripResultPanel — 09-08 실기 두 회차", () => {
  it("우연히 물린 회차: 두 수와 22.2mm 차이를 나란히 보여 준다", () => {
    render(<GripResultPanel result={result()} />);

    expect(text("grip-commanded")).toBe("55.8 mm");
    expect(text("grip-measured")).toBe("33.6 mm");
    expect(text("grip-difference")).toBe("22.2 mm");
  });

  it("조준 성공 회차: 0.1mm 차이", () => {
    render(
      <GripResultPanel result={result({ planned_width_m: 0.0218, final_width_m: 0.0219 })} />,
    );

    expect(text("grip-difference")).toBe("0.1 mm");
  });

  it("success=true 여도 「성공」을 크게 쓰지 않는다", () => {
    // 09-08 에 success=true 인 채로 잘못된 성공 보고가 나갔다.
    render(<GripResultPanel result={result({ success: true })} />);

    expect(screen.getByTestId("grip-detection").textContent).toContain("잡힘 감지: 예");
    expect(screen.getByTestId("grip-detection").textContent).not.toContain("성공");
  });

  it("실측을 못 읽으면 0 이 아니라 「읽지 못함」이고 차이 칸은 빈다", () => {
    render(<GripResultPanel result={result({ has_measured_width: false, final_width_m: 0 })} />);

    expect(text("grip-measured")).toBe("읽지 못함");
    expect(text("grip-difference")).toBe("");
    expect(text("grip-measured")).not.toContain("0.0");
  });

  it("허용 오차가 없으면 판정 없음이라고 적고 양자화 여지를 남긴다", () => {
    render(<GripResultPanel result={result({ has_width_verdict: false })} />);

    const verdict = screen.getByTestId("grip-verdict");
    expect(verdict).toHaveAttribute("data-kind", "noVerdict");
    expect(verdict.textContent).toContain("판정 기준 미설정");
    expect(verdict.textContent).toContain("양자화");
  });

  it("불일치는 alert 로 알리되 「잘못 잡았다」로 단정하지 않는다", () => {
    render(
      <GripResultPanel result={result({ has_width_verdict: true, width_matches: false })} />,
    );

    const verdict = screen.getByTestId("grip-verdict");
    expect(verdict).toHaveAttribute("role", "alert");
    expect(verdict.textContent).toContain("아닐 수 있습니다");
  });

  it("잡힘 미감지를 「비었음」으로 말하지 않는다", () => {
    render(<GripResultPanel result={result({ grip_detected: false })} />);

    expect(text("grip-detection")).toContain("비어 있다는 뜻은 아닙니다");
  });

  it("빈 손 닫힘 값을 주면 감지 사각을 알린다", () => {
    render(
      <GripResultPanel
        result={result({ grip_detected: false, final_width_m: 0.007 })}
        emptyClosedM={0.01}
      />,
    );

    expect(screen.getByTestId("grip-detection")).toHaveAttribute("data-kind", "blindSpot");
  });

  it("결과가 없으면 「없음」이지 「실패」가 아니다", () => {
    render(<GripResultPanel result={null} />);

    expect(text("grip-result-empty")).toContain("아직");
    expect(screen.queryByTestId("grip-widths")).not.toBeInTheDocument();
  });

  it("result 없이 계획 폭만 있으면 그 한 수를 보여 준다", () => {
    render(<GripResultPanel result={null} plannedGraspWidthM={0.0325} />);

    expect(text("grip-planned-grasp")).toBe("32.5 mm");
    expect(screen.queryByTestId("grip-commanded")).not.toBeInTheDocument();
    expect(screen.queryByTestId("grip-measured")).not.toBeInTheDocument();
    expect(screen.queryByTestId("grip-result-empty")).not.toBeInTheDocument();
    expect(screen.queryByTestId("grip-detection")).not.toBeInTheDocument();
  });
  it("폭 셋을 각각 다른 이름으로 적는다 — 09-08 에 셋이 다 달랐다", () => {
    // 계산 21.8 · 명령 46.6 · 관측 21.9
    render(
      <GripResultPanel
        result={result({ planned_width_m: 0.0466, final_width_m: 0.0219 })}
        plannedGraspWidthM={0.0218}
      />,
    );

    expect(text("grip-planned-grasp")).toBe("21.8 mm");
    expect(text("grip-commanded")).toBe("46.6 mm");
    expect(text("grip-measured")).toBe("21.9 mm");
  });

  it("차이가 어느 쌍을 뺀 값인지 화면이 말한다", () => {
    render(<GripResultPanel result={result()} />);

    expect(text("grip-difference-label")).toBe("명령 개구폭 − 관측 폭");
  });

  it("계산한 대상 폭을 모르면 그 행을 안 그린다 — 다른 값으로 안 채운다", () => {
    render(<GripResultPanel result={result()} />);

    expect(screen.queryByTestId("grip-planned-grasp")).not.toBeInTheDocument();
  });

  it("일치해도 「계획한 부위를 물었다」로 말하지 않는다", () => {
    // 0.1mm 는 폭 일치일 뿐 위치 정확도나 파지 성공의 증거가 아니다.
    render(
      <GripResultPanel result={result({ has_width_verdict: true, width_matches: true })} />,
    );

    expect(text("grip-verdict")).toContain("계획한 부위를 물었다는 뜻은 아닙니다");
  });

  it("판정 기준 미설정을 「불일치」와 다르게 적는다", () => {
    render(<GripResultPanel result={result({ has_width_verdict: false })} />);

    expect(text("grip-verdict")).toContain("판정 기준 미설정");
  });
});
