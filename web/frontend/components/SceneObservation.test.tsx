import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SceneObservation } from "./SceneObservation";

describe("SceneObservation", () => {
  it("필드가 없으면 한 줄만 보이고 명령 버튼이 없다", () => {
    render(<SceneObservation />);
    const panel = screen.getByTestId("scene-observation");
    expect(panel).toHaveTextContent("관측");
    expect(screen.getByTestId("scene-observation-empty")).toHaveTextContent("장면 관측 없음");
    expect(screen.queryByRole("button", { name: /컨베이어/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /conveyor/i })).not.toBeInTheDocument();
    expect(screen.queryByTestId("scene-belt")).not.toBeInTheDocument();
  });
});
