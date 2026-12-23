/**
 * 패드/벨트 장면. 계약 필드가 오기 전에는 배지(moving/stopped)를 그리지 않는다.
 * 이 칸은 관측이다. 벨트를 켜는 명령이 아니다.
 */
export function SceneObservation() {
  return (
    <section
      className="panel observed-plane"
      data-testid="scene-observation"
      aria-labelledby="scene-observation-heading"
    >
      <p className="plane-kicker">관측</p>
      <h2 id="scene-observation-heading">장면</h2>
      <p className="muted" data-testid="scene-observation-empty">
        장면 관측 없음
      </p>
    </section>
  );
}
