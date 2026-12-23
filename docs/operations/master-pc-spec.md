# 교육장 마스터 PC 사양

팀 공용 마스터 워크스테이션의 관측 기록입니다. 제품 배포 대상을 확정한
문서가 아닙니다. 배포 OS·GPU·오프라인 요구는 여전히
[`docs/planning/project-brief.md`](../planning/project-brief.md)의 미정 항목입니다.

수집: Ubuntu 설정 → 시스템 상세 보고서, 2026-09-01 16:09:45.

## 하드웨어

| 항목 | 값 |
| --- | --- |
| 모델 | Micro-Star International Co., Ltd. Katana 17 B13VFK |
| 메모리 | 32.0 GiB |
| CPU | 13th Gen Intel Core i7-13620H × 16 |
| 내장 GPU | Intel Graphics (RPL-P) |
| 외장 GPU | NVIDIA GeForce RTX 4060 Laptop GPU |
| 디스크 | 512.1 GB |

실습에서 YOLO 학습·추론을 Docker + NVIDIA Container Toolkit으로 분리하는
이유는 이 장비의 외장 GPU와 호스트 ROS 의존성이 충돌하기 쉽기 때문입니다.
자세한 맥락은 [`insight/environment.md`](../insight/environment.md)를 보세요.

## 소프트웨어

| 항목 | 값 |
| --- | --- |
| OS | Ubuntu 24.04.4 LTS, 64-bit |
| 커널 | Linux 7.0.0-30-generic (설정 앱이 보고한 값) |
| 펌웨어 | E17L5IMS.114 |
| 데스크톱 | GNOME 46, 윈도잉 시스템 X11 |

X11은 컨테이너에서 GUI를 띄울 때 `DISPLAY`와 `/tmp/.X11-unix` 마운트가
쓰이는 환경입니다. Wayland가 아닙니다.

## 이 문서에 넣지 않은 것

장비 IP, 호스트명, 개인 홈 경로, 시리얼 번호는 커밋하지 않습니다.
주소와 계정은 composition root 설정과 로컬 `.env`에만 둡니다.

사양이 바뀌면 이 표를 갱신하고 수집 시각을 고칩니다. 제품 배포 장비로
쓰기로 합의하면 ADR을 열고 `docs/planning/project-brief.md` 배포 칸을 바꿉니다.
