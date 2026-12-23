# M-시리즈 Modbus TCP 및 Fieldbus Gateway 통신 연동 엔지니어링 가이드

본 문서는 프로젝트 리포지토리의 저작권 및 라이선스 정책(#35)을 준수하여 작성된 내부 작업용 참조 문서입니다. 벤더 매뉴얼(*Doosan Robotics Modbus Manual v1.2*) 본문을 전재·재배포하지 않으며, PLC 및 상위 시스템 연동에 필요한 통신 규격 상수(Constants), 제약 조건, 게이트웨이 매핑 표 및 공식 매뉴얼 참조 인덱스(Reference Index)만 수록합니다.

구체적인 툴(GX Works2, SYCON.net 등)의 설정 스크린샷과 단계별 클릭 가이드는 벤더 공식 매뉴얼 원본을 직접 참조하십시오.

---

## 1. Modbus TCP Master 통신 규격 및 제약 (Config Constants)

두산로봇 제어기는 **Modbus TCP Master (Client)** 기능만 공식 지원하며, 센서/PLC 등 외부 장치는 **Slave (Server)**로 동작해야 합니다.

### 1.1 지원 데이터 타입 및 Modbus 함수 코드
| 신호 타입 (Signal Type) | 접근 권한 (Access) | 데이터 크기 (Size) | 지원 Function Code (FC) |
| :--- | :--- | :--- | :--- |
| **Discrete Input** | Read-Only | 1 bit | FC 2 (Read Discrete Inputs) |
| **Coil** | Read-Write | 1 bit | FC 1 (Read Coils), FC 5 (Write Single Coil) |
| **Input Register** | Read-Only | 16 bits (1 Word) | FC 4 (Read Input Registers) |
| **Holding Register** | Read-Write | 16 bits (1 Word) | FC 3 (Read Multiple Holding Registers), FC 6 (Write Single Holding Register) |

> **DRL 함수 매핑**: DRL 명령어 `set_modbus_outputs()` 호출 시 제어기 내부적으로 FC 5 또는 FC 6을 반복 호출하여 다중 쓰기를 수행합니다.

### 1.2 통신 제약 사항 (System Constraints)
- **최대 슬레이브 장비 연결 수**: 최대 5대 (Slaves <= 5)
- **장비당 최대 등록 레지스터 수**: 슬레이브 1대당 최대 50개 (Registers/Slave <= 50)
- **전체 레지스터 총합 제한**: 시스템 전체 100개 초과 불가 (Total Registers <= 100)

### 1.3 기본 네트워크 파라미터 (Default Factory Network)
- **로봇 제어기 기본 IP**: `<ROBOT_CONTROLLER_IP>`  # 벤더 공장 기본값. 실값은 .env의 ROBOT_IP
  - **서브넷 마스크**: `255.255.255.0`
  - **게이트웨이**: `<GATEWAY_IP>`
- **물리 포트**: 제어기 내부 스위칭 허브의 LAN 포트(LAN1 ~ LAN4)에 슬레이브 연결
- **기본 Modbus 통신 포트**: TCP `502`

---

## 2. 이기종 Fieldbus 게이트웨이 연동 규격

제어기가 Modbus TCP Master 전용이므로, 타 산업용 네트워크(PROFIBUS, EtherNet/IP, PROFINET, CC-Link) 연동 시 프로토콜 변환 게이트웨이(Slave-to-Slave)를 사용합니다.

### 2.1 검증 게이트웨이 모델 및 동작 모드
| 상위 네트워크 | 권장 게이트웨이 모델 | 게이트웨이 인터페이스 구성 |
| :--- | :--- | :--- |
| **PROFIBUS DP** | Hilscher NT 50-DP-EN / Anybus X-Gateway | Port X2: PROFIBUS-DP Master/Slave <-> Port X3: Modbus TCP Slave (I/O Server) |
| **EtherNet/IP** | Hilscher NT 100-RE-EN | Port X2: EtherNet/IP Scanner <-> Port X3: Modbus TCP Slave (I/O Server) |
| **PROFINET IO** | Hilscher NT 100-RE-EN / cifX 90e | Port X2: PROFINET IO Controller <-> Port X3: Modbus TCP Slave (I/O Server) |
| **CC-Link** | Hilscher NT 50-CC-EN | Port X2: CC-Link Slave <-> Port X3: Modbus TCP Slave (I/O Server) |

### 2.2 CC-Link (Mitsubishi Q-Series PLC) 메모리 매핑 참조치
- **전송 속도**: 10 Mbps (스위치 MODE: `4`, 국번: `0`)
- **점유 국수**: Remote Device Station, 4국 점유 (Exclusive Station 4)
- **I/O 및 레지스터 할당**:
  - Digital Input (128 bits): PLC `X1000 ~ X1070` <-> Modbus Digital Input (mDi0 ~ mDi127)
  - Digital Output (128 bits): PLC `Y1000 ~ Y1070` <-> Modbus Digital Output (mDo0 ~ mDo127)
  - Register Input (24 Words): PLC `W100 ~ W10F` (및 X1000 매핑 영역) <-> Modbus Register Input
  - Register Output (24 Words): PLC `W200 ~ W20F` (및 Y1000 매핑 영역) <-> Modbus Register Output

---

## 3. 작업별 벤더 매뉴얼 참조 인덱스 (Manual Pointer)

장비별 상세 설정 화면 및 펌웨어 다운로드 절차는 공식 매뉴얼(*Doosan Robotics Modbus Manual v1.2*)의 해당 절을 참조하십시오.

| 연동/설정 항목 | 공식 매뉴얼 장/절 | 핵심 참조 내용 |
| :--- | :--- | :--- |
| **기본 Modbus 등록 및 설정** | 1.2 ~ 1.4 | 티치펜던트 `Setting > Modbus Slave` 신호 추가 UI 및 IP 설정 |
| **PROFIBUS DP (공작기계)** | 첨부 1 (p. 13~36) | FANUC CNC GSD 파일 임포트, NT50-DP-EN 드라이버 설정, Signal Mapping |
| **EtherNet/IP (공작기계)** | 첨부 2 (p. 37~49) | FANUC 30iB EDS 파일 등록, NT100 USB 설정, Scanlist 구성 |
| **PROFINET IO 연동** | 첨부 3 (p. 50~59) | GSDML 임포트, cifX 90e 모듈 설정, SYCON.net Auto Mapping |
| **CC-Link (MELSEC-Q PLC)** | 첨부 4 (p. 60~79) | QJ61BT11N 스위치, GX Works2 파라미터/ST 코드, NT50-CC-EN 매핑 |

---

## 4. 현장 셋업 및 통신 검증 체크리스트

### 4.1 네트워크 및 물리 계층 점검
- [ ] 제어기 LAN 포트 및 슬레이브(또는 게이트웨이) 간 이더넷 케이블 직결/스위칭 허브 연결 확인
- [ ] 슬레이브 장비 IP가 제어기 서브넷 대역과 동일 대역 및 중복 없는 고정 IP인지 확인 (실값은 `.env` 참조)
- [ ] Modbus TCP 기본 포트(`502`) 방화벽/포트 차단 여부 점검

### 4.2 티치펜던트(TP) 슬레이브 및 신호 등록
- [ ] `Setting > Modbus Slave`에서 Slave IP 및 포트(502) 등록 완료 여부
- [ ] 신호 등록 제한(슬레이브 <= 5개, 장비당 <= 50개, 전체 <= 100개) 준수 여부
- [ ] Coil/Holding Register(RW) 및 Discrete/Input Register(RO) 타입 구분 일치 확인
- [ ] `Setting > I/O Monitor` 또는 `Modbus Test` 화면에서 실시간 입출력 통신 상태(녹색 점등) 확인

### 4.3 DRL / Task 제어 코드 검증
- [ ] `set_modbus_output("<Signal_Name>", <Value>)` 출력 제어 동작 확인
- [ ] `wait_modbus_input("<Signal_Name>", <Value>)` 입력 대기 및 핸드셰이크 시퀀스 검증
- [ ] 통신 단선 또는 응답 지연 시 타임아웃 예외 처리 구성 여부