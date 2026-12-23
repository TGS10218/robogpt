/**
 * 파지 결과 — **「잡혔다」와 「계획대로 잡았다」를 가릅니다.**
 *
 * ## 왜 이게 있나
 *
 * 09-08 실기에서 파지가 **「성공」으로 보고됐다가 물러났습니다.**
 * ```
 * 1회차  계획 55.8 mm   실측 33.6 mm   차이 22.2 mm     ← 우연히 물림
 * 2회차  계획 21.8 mm   실측 21.9 mm   차이  0.1 mm     ← 조준 성공
 * ```
 * **1회차도 「잡혔다」는 참이었습니다.** 그리퍼가 무언가를 물었으니까요. 틀린
 * 것은 **「계획대로 잡았다」**입니다. 두 물음이 안 갈려서 성공으로 올라갔고,
 * 사장님이 현장에 계셔서 물렸습니다. **두 수가 나란히 있었으면 사람 눈에
 * 안 기댔을 겁니다.**
 *
 * ## 차이를 화면이 계산하는 것은 판정이 아니라 뺄셈입니다
 *
 * `width_tolerance_m` 이 아직 `null` 이라 서버가 판정을 안 합니다
 * (`has_width_verdict = false`). 그래도 **두 수와 그 차이는 보여 줍니다.**
 * 임계를 지어내는 것과 뺄셈은 다릅니다 — 사람에게 뺄셈을 시키지 않는 것뿐이고,
 * 관측 나이에서 한 것과 같습니다. 22.2 와 0.1 은 임계 없이도 사람이 가릅니다.
 *
 * ## ⚠ 폭은 **셋**입니다 — 무엇과 무엇을 뺐는지 화면이 말해야 합니다
 *
 * ```
 * 계산한 대상 폭   파지 계획이 낸 값        GraspChosen.width_m      ← 이 응답에 없습니다
 * 명령한 개구폭    그리퍼에 보낸 값          GripperCommand.width_m
 *                                          → planned_width_m 으로 되돌아옵니다
 * 관측 폭         실제로 읽은 값            final_width_m
 * ```
 *
 * **`planned_width_m` 은 「계획 폭」이 아니라 「명령한 개구폭」입니다.** `.srv`
 * 요청부가 `width_m` 을 「the target opening」으로 정의하고 응답이 그것을 그대로
 * 되돌립니다. 09-08 실기에서 계산 21.8 인데 `'500'`(46.6)으로 미리 닫고 최종
 * 21.9 였습니다 — **세 수가 다 달랐습니다.**
 *
 * 그래서 차이를 그냥 「차이」라고 적으면 안 됩니다. **어느 쌍을 뺀 값인지**
 * 화면이 말합니다. 계산한 대상 폭은 이 응답에 없으므로, 알고 있는 쪽에서
 * 넘겨줄 때만 함께 보여 줍니다.
 *
 * ## 「다르다」가 「잘못 잡았다」는 아닙니다
 *
 * `planned_width_m` 은 **요청한 폭**입니다. 그리퍼가 실제로 도달하는 개구는
 * **10 mm 단위로 양자화**되고('450' 과 '500' 이 둘 다 46.6 mm) 그 오차는
 * 계통적이며 **아직 측정되지 않았습니다.** 그래서 차이가 크다고 파지가 틀린
 * 것이 아닐 수 있습니다. **화면 문구가 그 여지를 지워서는 안 됩니다.**
 */

/** `GripperCommand.srv` 응답을 그대로 옮긴 것. 필드를 늘리지 마십시오. */
export interface GripResult {
  success: boolean;
  /** 요청한 폭(m). 도달 폭이 아닙니다 — 위 주석 참조. */
  planned_width_m: number;
  /** false 면 장치가 값을 안 줬다는 뜻입니다. 0 으로 닫혔다는 뜻이 아닙니다. */
  has_measured_width: boolean;
  final_width_m: number;
  /** false 는 「비었음이 증명됨」이 아니라 「확립되지 않음」입니다. */
  grip_detected: boolean;
  /** false 면 허용 오차가 설정돼 있지 않아 아무도 판정하지 않았다는 뜻입니다. */
  has_width_verdict: boolean;
  width_matches: boolean;
}

export type GripDetection =
  /** 무언가를 물고 있는 것이 관측됐습니다. */
  | { kind: "held" }
  /** 감지되지 않았습니다. 「비었다」가 아닙니다. */
  | { kind: "notEstablished"; text: string }
  /** 감지 사각 안입니다 — 빈 손 닫힘보다 얇아 물려도 구분이 안 됩니다. */
  | { kind: "blindSpot"; text: string };

/**
 * 빈 손 닫힘 폭(m). **측정값이라 기본값이 없습니다.**
 * 이 그리퍼는 한 수가 아니라 다섯 틱(10.0 / 10.2 / 10.3 / 10.5)이고, 아직
 * 계약 경로에 값이 실려 오지 않습니다. 없으면 사각 여부를 말하지 않습니다.
 */
export function gripDetection(
  result: GripResult,
  emptyClosedM: number | null,
): GripDetection {
  if (result.grip_detected) {
    return { kind: "held" };
  }
  const inBlindSpot =
    emptyClosedM !== null &&
    result.has_measured_width &&
    result.final_width_m < emptyClosedM;
  if (inBlindSpot) {
    return {
      kind: "blindSpot",
      text: "감지 사각 — 빈 손 닫힘보다 얇아 물려 있어도 구분되지 않습니다.",
    };
  }
  return {
    kind: "notEstablished",
    text: "잡힘이 확립되지 않았습니다. 비어 있다는 뜻은 아닙니다.",
  };
}

export interface WidthComparison {
  /** 명령한 개구폭(mm). 「계획 폭」이 아닙니다 — 위 주석 참조. */
  commandedMm: number;
  /** 실측을 못 읽었으면 null. **0 으로 대체하지 않습니다.** */
  measuredMm: number | null;
  /** 실측이 없으면 null. 화면이 계산합니다 — 판정이 아니라 뺄셈입니다. */
  differenceMm: number | null;
  /** 무엇과 무엇을 뺀 값인지. 화면이 이 문구를 그대로 씁니다. */
  differenceLabel: string;
}

const toMm = (m: number): number => Math.round(m * 1000 * 10) / 10;

export const DIFFERENCE_LABEL = "명령 개구폭 − 관측 폭";

export function compareWidth(result: GripResult): WidthComparison {
  const commandedMm = toMm(result.planned_width_m);
  if (!result.has_measured_width) {
    return {
      commandedMm,
      measuredMm: null,
      differenceMm: null,
      differenceLabel: DIFFERENCE_LABEL,
    };
  }
  const measuredMm = toMm(result.final_width_m);
  return {
    commandedMm,
    measuredMm,
    differenceMm: Math.round(Math.abs(commandedMm - measuredMm) * 10) / 10,
    differenceLabel: DIFFERENCE_LABEL,
  };
}

export type WidthVerdictView =
  /** 서버가 판정했습니다. */
  | { kind: "matched" }
  | { kind: "mismatched"; text: string }
  /** 허용 오차가 없어 아무도 판정하지 않았습니다. 당분간 이것이 기본입니다. */
  | { kind: "noVerdict"; text: string };

const QUANTISATION_NOTE =
  "요청 폭과 도달 폭은 그리퍼 양자화(10 mm 단위)로도 벌어집니다. 파지가 틀렸다는 뜻이 아닐 수 있습니다.";

export function widthVerdictView(result: GripResult): WidthVerdictView {
  if (!result.has_width_verdict) {
    return {
      kind: "noVerdict",
      text: `판정 기준 미설정 — 허용 오차가 없어 아무도 판정하지 않았습니다. 「불일치」와 다릅니다. 두 수를 보고 판단하십시오. ${QUANTISATION_NOTE}`,
    };
  }
  if (result.width_matches) {
    return { kind: "matched" };
  }
  return {
    kind: "mismatched",
    text: `계획과 실측이 허용 오차를 벗어납니다. ${QUANTISATION_NOTE}`,
  };
}
