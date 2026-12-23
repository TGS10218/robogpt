import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TokenPanel } from "./TokenPanel";
import type { TokenSettings } from "../lib/tokens";

const BOTH: TokenSettings = {
  operatorToken: "op",
  viewToken: "view",
  operatorEnabled: true,
  viewEnabled: true,
};
const NONE: TokenSettings = {
  operatorToken: "",
  viewToken: "",
  operatorEnabled: false,
  viewEnabled: false,
};

function panel(settings: TokenSettings, onChange = vi.fn()) {
  return <TokenPanel settings={settings} onChange={onChange} />;
}

describe("TokenPanel", () => {
  it("사용 토글과 입력칸을 나눈다", () => {
    render(panel(BOTH));
    expect(screen.getByTestId("token-toggles")).toBeInTheDocument();
    expect(screen.getByTestId("token-inputs")).toBeInTheDocument();
    expect(screen.getByTestId("token-operator-on")).toBeChecked();
    expect(screen.getByTestId("token-view-on")).toBeChecked();
  });

  it("값이 없으면 토글이 꺼지고 비활성이다", () => {
    render(panel(NONE));
    expect(screen.getByTestId("token-operator-on")).not.toBeChecked();
    expect(screen.getByTestId("token-operator-on")).toBeDisabled();
    expect(screen.getByTestId("token-view-on")).toBeDisabled();
  });

  it("요약줄에 토큰 값을 쓰지 않는다", () => {
    render(panel(BOTH));
    const summary = screen.getByTestId("token-summary").textContent ?? "";
    expect(summary).not.toContain("op");
    expect(summary).not.toContain("view");
    expect(summary).toContain("저장됨");
  });

  it("무엇이 없는지는 요약줄이 말한다", () => {
    render(
      panel({ operatorToken: "op", viewToken: "", operatorEnabled: true, viewEnabled: false }),
    );
    expect(screen.getByTestId("token-summary").textContent).toContain("조회 없음");
  });

  it("입력은 password 라 화면에 드러나지 않는다", () => {
    render(panel(NONE));
    expect(screen.getByTestId("token-operator")).toHaveAttribute("type", "password");
    expect(screen.getByTestId("token-view")).toHaveAttribute("type", "password");
  });

  it("입력하면 onChange 가 그 필드만 바꾼다", async () => {
    const onChange = vi.fn();
    render(panel(NONE, onChange));

    await userEvent.type(screen.getByTestId("token-operator"), "x");

    expect(onChange).toHaveBeenCalledWith({
      operatorToken: "x",
      viewToken: "",
      operatorEnabled: true,
      viewEnabled: false,
    });
  });

  it("토글은 저장한 값을 켜고 끈다", async () => {
    const onChange = vi.fn();
    render(panel(BOTH, onChange));

    await userEvent.click(screen.getByTestId("token-operator-on"));

    expect(onChange).toHaveBeenCalledWith({
      ...BOTH,
      operatorEnabled: false,
    });
  });

  it("정지 수단이 들어 있지 않다", () => {
    render(panel(BOTH));
    const panelEl = screen.getByTestId("token-panel");
    expect(panelEl.querySelector('[data-testid="runtime-stop"]')).toBeNull();
    expect(panelEl.textContent).not.toContain("중지");
    expect(panelEl.textContent).not.toContain("정지");
  });
});
