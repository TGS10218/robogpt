# shared — FE/BE 데이터 계약

이 디렉터리는 공유 **계약 자리**입니다. 런타임 패키지(npm workspace, 생성
코드)는 아직 없습니다. 이중 정본을 만들지 않기 위해 구현 타입을 여기 복제하지
않습니다.

1단계(웹 클릭 → 파지 계획 → 잡기) 정본:

- 필드·널·에러 코드: [`docs/contracts/web-practice.md`](../docs/contracts/web-practice.md)
- 와이어 타입(문서의 옮김, import 하지 않음): [`web-practice.d.ts`](web-practice.d.ts)
- TypeScript DTO 옮김(프론트가 import): [`types.ts`](types.ts)
- WebSocket·스트림 브릿지(샘플링·끊김·E-Stop 매핑): [`bridge-types.ts`](bridge-types.ts),
  JSON Schema [`bridge.schema.json`](bridge.schema.json)
- FE 목 서버(실기 없이 2 Hz WS + 1 fps MJPEG):
  [`scripts/mock_telemetry_server.py`](../scripts/mock_telemetry_server.py)
- HTTP 경로 옮김: [`openapi.yaml`](openapi.yaml)
- ROS 가리킴(복제 아님): [`ros-interfaces.md`](ros-interfaces.md) →
  [`docs/architecture/system_interfaces.md`](../docs/architecture/system_interfaces.md)
- 태스크 분할: [`TASK.md`](../TASK.md)
- #558 후속(기록): [`docs/planning/web-click-grasp-558-followup.md`](../docs/planning/web-click-grasp-558-followup.md)
- 지금 할 일: [`docs/planning/web-click-grasp-next.md`](../docs/planning/web-click-grasp-next.md)

어긋나면 문서가 이기고, `types.ts` · `openapi.yaml` · Pydantic 을 문서에 맞춥니다.
`types.ts` 가 있다고 해서 정본이 둘인 것은 아닙니다.
