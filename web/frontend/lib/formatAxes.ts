/**
 * 여섯 축 값을 사람이 읽을 수 있게 적습니다.
 *
 * ## 왜
 *
 * 09-08 브라우저에서 관절 칸이 이렇게 나왔습니다:
 * ```
 * 8.408208208540271e-20, 0.015071342699229717, 81.29364013671875, …
 * ```
 * 지수 표기에 17자리입니다. 운영자가 급할 때 읽는 값이 아니고, 여섯 개가 줄을
 * 넘겨 패널 높이를 세 배로 만듭니다.
 *
 * ## 무엇을 지키나
 *
 * **⑴ 실제 0 은 그대로 0 입니다.** 이 패널의 기존 계약이 「관측이 없으면 비우고,
 * 실측된 0 은 0 으로 적는다」입니다. 반올림은 그 계약을 건드리지 않습니다 —
 * 없는 값은 여전히 빈 칸이고, 여기서는 있는 값만 다듬습니다.
 *
 * **⑵ 정수는 정수로 남습니다.** `10` 이 `10.000` 이 되지 않습니다. 꼬리 0 을
 * 떼기 때문입니다.
 *
 * **⑶ 원문을 버리지 않습니다.** 반올림한 값 옆에 `title` 로 원문을 답니다.
 * 8.4e-20 을 `0` 으로 적는 것은 운영자 눈금에서 맞지만, 그 숫자가 정말 0 인지
 * 확인해야 하는 사람이 있을 때 화면이 답할 수 있어야 합니다.
 */

/** 소수 자리. mm·deg 기준으로 셋이면 눈금이 충분합니다. */
export const AXIS_DECIMALS = 3;

/**
 * 한 값. 반올림 뒤 꼬리 0 을 뗍니다.
 *
 * **작은 값에서 지수 표기가 사라지는 것이 이 함수의 요점입니다** — `8.4e-20` 이
 * `0` 이 됩니다. 다만 `toFixed` 는 절댓값 1e21 이상에서 지수 표기로 돌아갑니다.
 * mm·deg 는 그 범위에 닿지 않고, 닿았다면 그것 자체가 이상 신호이므로 그대로
 * 둡니다.
 */
export function formatAxis(value: number, decimals: number = AXIS_DECIMALS): string {
  if (!Number.isFinite(value)) {
    // NaN·Infinity 를 0 으로 바꾸지 않습니다. 이상한 값은 이상하게 보여야 합니다.
    return String(value);
  }
  const fixed = value.toFixed(decimals);
  // "10.000" → "10", "0.015" 는 그대로, "-0.000" → "0"
  const trimmed = fixed.includes(".") ? fixed.replace(/\.?0+$/, "") : fixed;
  return trimmed === "" || trimmed === "-" || trimmed === "-0" ? "0" : trimmed;
}

export function formatAxes(values: readonly number[], decimals: number = AXIS_DECIMALS): string {
  return values.map((value) => formatAxis(value, decimals)).join(", ");
}

/** `title` 에 넣을 원문. 반올림으로 잃은 것을 화면이 여전히 답할 수 있게 합니다. */
export function rawAxes(values: readonly number[]): string {
  return values.join(", ");
}
