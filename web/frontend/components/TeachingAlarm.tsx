/**
 * 콕핏 알람. 관제를 끊지 않고, 운영자가 보고 넘길 때까지 모션만 잠급니다.
 *
 * 이 컴포넌트는 버튼을 그릴 뿐 명령을 보내지 않습니다. 잠금은 `teachingGate` 와
 * `commandGate` 가 담당합니다 — 알람을 가렸다고 명령이 나가면 안 됩니다.
 */

interface TeachingAlarmProps {
  active: boolean;
  acknowledged: boolean;
  onAcknowledge: () => void;
}

export function TeachingAlarm({ active, acknowledged, onAcknowledge }: TeachingAlarmProps) {
  if (!active) {
    return null;
  }

  if (acknowledged) {
    return (
      <p
        className="banner banner-info teaching-alarm"
        role="status"
        data-testid="teaching-alarm"
        data-acked="true"
      >
        컨트롤러 상태가 직접교시(TEACHING, 4) 입니다. 운영자가 알람을 확인했습니다.
        사람과 프로그램이 같은 팔을 지시할 수 있습니다.
      </p>
    );
  }

  return (
    <div
      className="banner banner-warn teaching-alarm"
      role="alert"
      data-testid="teaching-alarm"
      data-acked="false"
    >
      <p className="teaching-alarm-copy">
        <strong>직접교시(콕핏)가 관측됐습니다.</strong> 컨트롤러 상태가 TEACHING(4)
        입니다. 사람이 팔을 잡고 있을 수 있습니다. 웹 관제는 끊지 않습니다. 확인하기
        전에는 이 화면에서 홈·조그·정지를 보내지 않습니다.
      </p>
      <button type="button" data-testid="teaching-alarm-ack" onClick={onAcknowledge}>
        알람 확인
      </button>
    </div>
  );
}
