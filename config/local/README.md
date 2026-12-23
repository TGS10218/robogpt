# config/local

이 디렉터리는 **이 머신·현장만** 쓰는 캘리브레이션 오버레이, 장비 IP/포트,
serial, ROS domain 값을 둡니다. Git에 넣지 않습니다.

팀이 공유하는 메타데이터 포함 hand-eye YAML은 `config/calibration/`에 둡니다.
원시 `*.npy`와 내부 주소는 여기에도, `config/calibration/`에도 커밋하지 않습니다.

파일 이름은 `*.local.yaml` / `*.local.json`을 권장합니다.
