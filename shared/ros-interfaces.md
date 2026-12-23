# ROS 인터페이스 — 아키텍트 가리킴

HTTP 정본은 [`types.ts`](types.ts) · [`openapi.yaml`](openapi.yaml) 이다.
ROS `.msg`/`.srv` 정본은 이 파일이 아니라
[`ros2/rokey_p2_interfaces/`](../ros2/rokey_p2_interfaces/) 이다. CI 잠금은
[`tests/test_ros_interfaces.py`](../tests/test_ros_interfaces.py).

세 층 인덱스·필드 표·foxglove 진단·모듈 실/더미:

[`docs/architecture/system_interfaces.md`](../docs/architecture/system_interfaces.md)
(§6 이 더미·스켈레톤·문서 드리프트. 동결 전 시급은 T-REBUILD.)

세션이 필드를 여기 복제해 키를 늘리지 않는다. 프론트는 이 이름을
호출하지 않는다.
