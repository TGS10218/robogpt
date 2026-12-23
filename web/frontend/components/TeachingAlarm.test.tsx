import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { TeachingAlarm } from "./TeachingAlarm";

describe("TeachingAlarm", () => {
  it("교시가 아니면 그리지 않는다 — 없는 알람을 띄우지 않는다", () => {
    const { container } = render(
      <TeachingAlarm active={false} acknowledged={false} onAcknowledge={vi.fn()} />,
    );
    expect(container).toBeEmptyDOMElement();
  });

  it("확인 전에는 경고와 확인 버튼을 보여 준다", () => {
    render(<TeachingAlarm active acknowledged={false} onAcknowledge={vi.fn()} />);
    const alarm = screen.getByTestId("teaching-alarm");
    expect(alarm).toHaveAttribute("role", "alert");
    expect(alarm).toHaveAttribute("data-acked", "false");
    expect(alarm).toHaveTextContent("TEACHING(4)");
    expect(screen.getByTestId("teaching-alarm-ack")).toHaveTextContent("알람 확인");
  });

  it("확인 뒤에는 버튼을 치우고 관측이 남았다고만 적는다", () => {
    render(<TeachingAlarm active acknowledged onAcknowledge={vi.fn()} />);
    expect(screen.getByTestId("teaching-alarm")).toHaveAttribute("data-acked", "true");
    expect(screen.queryByTestId("teaching-alarm-ack")).not.toBeInTheDocument();
    expect(screen.getByTestId("teaching-alarm")).toHaveTextContent("확인했습니다");
  });

  it("확인 버튼이 콜백만 부른다 — 명령을 보내지 않는다", async () => {
    const onAcknowledge = vi.fn();
    render(<TeachingAlarm active acknowledged={false} onAcknowledge={onAcknowledge} />);
    await userEvent.click(screen.getByTestId("teaching-alarm-ack"));
    expect(onAcknowledge).toHaveBeenCalledTimes(1);
  });
});
