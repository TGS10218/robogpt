import { describe, expect, it } from "vitest";

import { formatAxes, formatAxis, rawAxes } from "./formatAxes";

describe("formatAxis", () => {
  it("실기에서 나온 값을 읽을 수 있게 만든다", () => {
    // 09-08 브라우저 캡처의 실제 관절 값.
    expect(formatAxis(8.408208208540271e-20)).toBe("0");
    expect(formatAxis(0.015071342699229717)).toBe("0.015");
    expect(formatAxis(81.29364013671875)).toBe("81.294");
    expect(formatAxis(89.99934387207031)).toBe("89.999");
  });

  it("정수는 정수로 남는다 — 10 이 10.000 이 되지 않는다", () => {
    expect(formatAxis(10)).toBe("10");
    expect(formatAxis(0)).toBe("0");
    expect(formatAxis(-30)).toBe("-30");
  });

  it("음의 0 을 만들지 않는다", () => {
    expect(formatAxis(-1e-20)).toBe("0");
  });

  it("작은 값의 지수 표기를 없앤다 — 이게 요점이다", () => {
    expect(formatAxis(1.23e-15)).not.toContain("e");
    expect(formatAxis(8.408208208540271e-20)).not.toContain("e");
  });

  it("1e21 이상은 toFixed 가 지수 표기로 돌려준다 — mm·deg 범위 밖이라 그대로 둔다", () => {
    // 관절각·TCP 가 여기 닿았다면 그것 자체가 이상 신호다. 감추지 않는다.
    expect(formatAxis(1.23e21)).toContain("e");
  });

  it("NaN·Infinity 를 0 으로 바꾸지 않는다 — 이상한 값은 이상하게 보여야 한다", () => {
    expect(formatAxis(Number.NaN)).toBe("NaN");
    expect(formatAxis(Number.POSITIVE_INFINITY)).toBe("Infinity");
  });
});

describe("formatAxes", () => {
  it("기존 계약을 그대로 지킨다 — 실측된 0 은 0 으로 적는다", () => {
    expect(formatAxes([10, 20, 30, 0, 0, 0])).toBe("10, 20, 30, 0, 0, 0");
  });

  it("여섯 축을 한 줄로 줄인다", () => {
    const raw = [
      8.408208208540271e-20, 0.015071342699229717, 81.29364013671875,
      0.000449240731541067, 89.99934387207031, 0.0008898593951016665,
    ];
    expect(formatAxes(raw)).toBe("0, 0.015, 81.294, 0, 89.999, 0.001");
  });
});

describe("rawAxes", () => {
  it("원문을 그대로 남긴다 — 반올림으로 잃은 것을 화면이 답할 수 있게", () => {
    expect(rawAxes([8.408208208540271e-20, 10])).toBe("8.408208208540271e-20, 10");
  });
});
