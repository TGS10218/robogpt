import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { SnapshotCard } from "./SnapshotCard";

const PIXEL =
  "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==";

describe("SnapshotCard", () => {
  it("클릭하면 모달로 확대하고 십자선은 박스 중심에 둔다", async () => {
    const user = userEvent.setup();
    render(
      <SnapshotCard imageSrc={PIXEL} box={{ x: 0.25, y: 0.5, width: 0.1, height: 0.2 }} />,
    );
    const mark = screen.getByTestId("gpt-snapshot-crosshair");
    expect(mark).toHaveStyle({ left: "30%", top: "60%" });
    expect(screen.getByTestId("gpt-snapshot-bbox")).toHaveStyle({
      left: "25%",
      top: "50%",
      width: "10%",
      height: "20%",
    });
    await user.click(screen.getByTestId("gpt-snapshot"));
    expect(screen.getByTestId("gpt-snapshot-modal")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByTestId("gpt-snapshot-modal")).not.toBeInTheDocument();
  });
});
