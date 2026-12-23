import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { APP_VERSION } from "../lib/appVersion";
import { AppNav } from "./AppNav";

describe("AppNav", () => {
  it("RoboGPT, 실습, 설정 순으로 세 칸이다", () => {
    render(<AppNav current="robogpt" />);
    const nav = screen.getByTestId("app-nav");
    const links = [...nav.querySelectorAll("a")].map((node) => node.getAttribute("href"));
    expect(links).toEqual(["/", "/practice", "/settings"]);
    expect(screen.getByTestId("nav-robogpt")).toHaveAttribute("aria-current", "page");
    expect(screen.getByTestId("nav-practice")).not.toHaveAttribute("aria-current");
    expect(screen.getByTestId("nav-settings")).toHaveTextContent("설정");
  });

  it("앱 버전과 빌드 식별자가 있다", () => {
    render(<AppNav current="robogpt" />);
    expect(screen.getByTestId("app-version")).toHaveTextContent(APP_VERSION);
    expect(screen.getByTestId("app-build-id").textContent?.trim().length).toBeGreaterThan(0);
  });

  it("강제 정지를 메뉴에 두지 않는다", () => {
    render(<AppNav current="robogpt" />);
    expect(screen.queryByTestId("nav-emergency-stop")).not.toBeInTheDocument();
    expect(screen.getByTestId("app-nav").textContent).not.toContain("강제 정지");
  });
});
