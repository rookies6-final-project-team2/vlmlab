# MQTT 메시지 규격서

상태: v0.9 보완 · 2026-12-15

## 0. 문서 개요

이 문서는 AI 엔진이 주고받는 MQTT 메시지(토픽, 필드, QoS, 전달 보장)와, 인터페이스 명세 3~7번이 함께 쓰는 데이터 사전(식별자, 시각, 좌표, 열거값)을 고정합니다. 여기서 정한 이름과 단위는 탐지 모델 출력, VLM 입력, API 응답, DB 컬럼까지 그대로 이어집니다.

영향 파트: engine(발행), backend(구독·저장), vlm(이벤트 입력), web(backend 경유), model(탐지 결과 형식), infra(브로커)

### 0.1 원칙

| 원칙 | 내용 |
|---|---|
| ① 엔진은 발행만 한다 | 누가 받는지 모르고, 구독자가 없어도 똑같이 동작함 |
| ② 엔진은 다른 파트를 기다리지 않는다 | 필요한 것은 영상(수집 MediaMTX. 테스트 카메라 cam2도 수집 MediaMTX가 받아 엔진에 공급)과 로컬 설정 파일뿐. 브로커가 끊겨도 탐지·판정은 계속함 (4.1) |
| ③ 반대쪽도 엔진을 기다리지 않는다 | backend·web·vlm은 docs/interface/samples/의 예시 메시지를 직접 발행(mock)해서 개발함 |
| ④ 문서가 계약이다 | 구현이 이 문서와 다르면 문서부터 고치고 합의함 |
| ⑤ 이름과 단위는 한 번만 정한다 | 1장의 이름·단위는 다른 명세와 코드(API 필드, DB 컬럼 포함)에서 그대로 씀. 새 이름은 1장에 먼저 추가 |

## 

## 1. 데이터 사전 (인터페이스 명세 공통)

인터페이스 명세와 코드는 아래 이름·형식·단위를 그대로 씁니다. API 응답과 DB 컬럼도 snake_case 이름을 유지하고, 바꾸려면 API 정의서·DB 스키마에 대응표를 두고 이 장에 기록합니다.

### 1.1 식별자

| 이름 | 타입·형식 | 만드는 곳 | 유일한 범위 | 수명·주의 |
|---|---|---|---|---|
| camera_id | string, \[a-z0-9-\]+ | infra (MediaMTX 경로 이름) | 시스템 전체 | 가상 카메라 1개 = 영상 파일 1개 (영상 스트림 명세서 0장). 실습실 테스트 카메라는 cam2, 멘토 제공 IPC-DM5A1-W (MediaMTX 경로 이름은 수집·송출 MediaMTX 모두 camera_id와 같게, 12/08) |
| roi_id | string, \[a-z0-9-\]+ (예: roi-store) | ROI 설정 작성자 | 카메라 안 | 전역 키는 (camera_id, roi_id) |
| track_id | int | 엔진의 추적기 | 엔진 프로세스 안, 한 카메라 안 | 재시작·RTSP 재연결 후 다른 사람에게 다시 쓰일 수 있음 → 이벤트 밖에서 사람을 구분하는 키로 쓰지 않음 |
| event_id | string, UUID v4 | 엔진 (start 때) | 시스템 전체 | 영구. VLM 입력 키, DB 기본 키 |
| seq | int, 0부터 1씩 | 엔진 | event_id 안 | (event_id, seq)로 중복 제거 |
| frame_seq | int, 0부터 | 엔진 | 엔진 프로세스 안 | RTSP 재연결해도 이어서 증가, 엔진 재시작 시 0 |
| engine_run_id | string, UUID v4 | 엔진 (프로세스 시작 때) | 시스템 전체 | 엔진 재시작마다 새로 발급, RTSP 재연결에는 유지. (camera_id, engine_run_id, frame_seq)로 프레임을 구분(DB detection_frames PK) |
| config_version | int, 1부터 | ROI 설정 작성자 (file: 사람, mqtt: backend) | (camera_id, config_source) 안 | 파일과 토픽은 서로 다른 번호 |
| model | string (예: yolo26s-person-v3) | model 파트 | 시스템 전체 | 이름 규칙은 탐지 모델 명세에서 정함 |
| schema_version | string "MAJOR.MINOR" | 이 문서 | \- | 1.5 |

### 

### 1.2 시각

| 항목 | 규칙 |
|---|---|
| 형식 | **Unix epoch 밀리초 정수, UTC.** 이름이 ts이거나 \_ts·\_at으로 끝남 |
| 크기 | 약 1.8×10¹² → DB는 BIGINT. JavaScript Number는 안전 범위 안 |
| 기준 시계 | ts = 송출측 RTCP SR 기준 NTP 절대시각 (rtsp_receiver.py의 ntp_unix × 1000, 반올림). 녹화본·탐지·이벤트를 맞추는 유일한 기준. 테스트 카메라(cam2)는 송출측이 카메라 자체라 카메라 시계도 NTP 동기화. 수집 MediaMTX를 거친 뒤 cam1은 12/14 확인(recv−ts 중앙값 3.9ms, useAbsoluteTimestamp false, 서버 NTP 동기화). cam2는 카메라 복구 후 재검증 (6.2 \#9, 인프라 구성도 6장 \#17) |
| ts_source | "ntp" 정상 / "recv" RTCP SR을 받기 전(연결 후 1~3초)이라 수신 시각으로 대신 채움 |
| recv_ts | 엔진이 프레임을 받은 시각 (time.time() × 1000). 지연 = recv_ts − ts (ts_source = "ntp"일 때만) |
| 서버 시계 | 서버가 나뉘면(AWS) app-server와 팀 GPU 서버(예비 gpu-server 포함) 모두 NTP 동기화(chrony 등)를 켬 |
| 화면 표시 | 저장·전송은 UTC epoch ms, 사람에게 보일 때만 KST로 변환 |
| 사람이 정하는 시각 | 판정 시간대(schedule)는 "HH:MM" + IANA 시간대("Asia/Seoul") |
| 녹화본 검증 | 검증 완료(12/14, cam1 · 배포 경로 팀 GPU 서버). **A안 + 고정 보정값 −540ms.** 녹화본 프레임의 ts = Playback 요청 시작 시각 + 녹화본 pts − 540ms(방식1: 첫 pts를 빼지 않음). 흔들림 0.7ms, 요청 위치 · 녹화 파일 · 송출기 재시작과 상관없이 1ms 안에서 같음. 요청 시작 앞 키프레임부터 붙는 프레임(첫 pts에 몰린 프레임)은 bbox 매칭에서 뺌. 보정값은 백엔드 설정값으로 둠. cam2는 카메라 복구 후 따로 확인(6.2 \#9). 측정 기록: infra/scripts/timing/README.md |

### 

### 1.3 좌표

| 항목 | 규칙 |
|---|---|
| 형식 | 프레임 크기로 나눈 **0~1 정규화 값**, 소수 최대 4자리, 원점 왼쪽 위 |
| bbox | \[x1, y1, x2, y2\] (왼쪽 위, 오른쪽 아래) |
| 다각형 | \[\[x, y\], ...\] 꼭짓점 3개 이상 |
| 픽셀 변환 | 픽셀 = 정규화 값 × width/height (detections에 원래 해상도가 있음) |
| 이유 | 데이터셋마다 해상도가 달라도 ROI·오버레이를 다시 계산하지 않기 위함 |

### 

### 1.4 열거값

| 필드 | 값 | 의미를 정하는 곳 |
|---|---|---|
| objects\[\].class | person | 탐지 모델 명세 |
| events.type | intrusion(침입) \| loitering(배회) \| leaving(이탈) \| fall(쓰러짐, 12/05 추가) | 이벤트 판정 정의서 |
| events.state | start \| update \| end | 3.2 |
| events.end_reason | condition_cleared \| track_lost \| schedule_ended \| config_changed \| engine_stop \| instant \| engine_offline(백엔드 전용, 엔진은 발행하지 않음. 4.3) | 3.2, 판정별 사용은 판정 정의서 |
| ts_source | ntp \| recv | 1.2 |
| status.state | online \| reconnecting \| offline | 3.3 |
| config_source | file \| mqtt \| none(status만) | 3.4 |

- 열거값 **추가** = schema_version minor, **삭제·의미 변경** = major

- 받는 쪽은 모르는 열거값을 받으면 메시지를 저장하되, 알림 같은 후속 처리는 건너뛰고 로그를 남김

### 1.5 메시지 형식 · 버전

| 항목 | 규칙 |
|---|---|
| 형식 | JSON, UTF-8, 메시지 1개 = 객체 1개, 키는 snake_case |
| 버전 | 모든 메시지에 schema_version (현재 "1.0"). 문서 버전과 별개. 문서 v1.0 확정 후 필드·열거값 추가 = minor, 삭제·이름·의미 변경 = major. 초안 단계에서는 올리지 않음 |
| 모르는 필드 | 받는 쪽은 무시함 |
| 값 없음 | 키를 빼지 않고 null |
| 소수 | conf 최대 3자리, \*\_ms·fps 최대 1자리 |
| 시간 길이 | 이름이 \_ms로 끝나는 밀리초 (예: infer_ms, duration_ms) |
| 비밀정보 | 토픽·메시지에 카메라 주소·계정·키를 넣지 않음 |

## 

## 2. 브로커 · 토픽

브로커는 Mosquitto 2.x 하나이고, 토픽은 cctv/{camera_id}/{종류} 형식의 4개(예약 2개 별도)입니다. 브로커 설정 파일과 compose 내용은 infra/README.md에 둡니다.

### 2.1 브로커

| 항목 | 값 |
|---|---|
| 브로커 | Eclipse Mosquitto 2.x, compose 서비스 이름 mosquitto |
| 접속 주소 | 컨테이너 안 mosquitto:1883 / 내 PC localhost:1883 / AWS 배포 팀 GPU 서버 → app-server 터널 주소 10.8.0.1:8883 (WireGuard 터널 안, 인터넷 쪽 8883 허용 없음, 12/08) / 예비 gpu-server → app-server 사설 IP:8883 (gpu-sg만 허용). 브로커 주소·CA 경로는 코드에 고정하지 않고 .env에서 읽음(접속 방식이 바뀌면 주소만 변경, 인프라 구성도 v0.9 보완 5장) |
| 인증 | 로컬 개발: 1883, 익명 / AWS 배포: 8883, TLS + 계정·비밀번호 + 토픽 ACL, 1883은 열지 않음 (값은 .env에만). 계정은 장비별(engine-cam1·engine-cam2·backend)이고 엔진은 자기 카메라 토픽만 발행. 브로커 인증서는 팀 자체 CA로 발급(SAN: 10.8.0.1, app-server 사설 IP, mosquitto)하고 클라이언트(엔진·backend)는 CA 파일로 검증함(인프라 구성도 v0.9 보완 3.5, 12/08) |
| 저장 | persistence 켬 (끄면 브로커 재시작 시 retain된 status·config/roi와 backend 세션의 events가 사라짐) |
| 클라이언트 ID | 엔진 engine-{camera_id}, 예: engine-cam1, engine-cam2. backend backend-{번호} (고정 값, 겹치면 서로 접속을 끊음. 같은 카메라의 엔진을 팀 GPU 서버와 예비 gpu-server에서 동시에 띄우지 않음) |
| 엔진 구성 | 엔진 1개 = 카메라 1대 |

### 

### 2.2 토픽 목록

| 토픽 | 방향 | QoS | retain | 주기 | 규격 |
|---|---|---|---|---|---|
| cctv/{camera_id}/detections | engine → backend | 0 | X | 추론한 프레임마다 | 3.1 |
| cctv/{camera_id}/events | engine → backend | 1 | X | 이벤트 상태가 바뀔 때 | 3.2 |
| cctv/{camera_id}/status | engine → backend | 1 | **O** | 5초마다 + 상태 변화 시 | 3.3 |
| cctv/{camera_id}/config/roi | backend → engine | 1 | **O** | ROI 설정이 바뀔 때 (선택) | 3.4 |
| cctv/{camera_id}/verdicts | (예약) | \- | \- | \- | VLM 판정 결과를 MQTT로 보내기로 하면 이 이름 사용, 형식은 이 문서에 추가 |
| cctv/{camera_id}/event_status | (예약) | \- | \- | \- | 이벤트 처리 상태(구간 영상 확보·VLM 진행)를 MQTT로 알리기로 하면 이 이름 사용 |

- cctv/{camera_id}/ 아래 이름은 이 문서에만 추가함

- 브라우저는 MQTT에 직접 붙지 않음. web은 backend의 API·SSE로만 받음

- backend는 cctv/+/detections를 QoS 0, cctv/+/events·cctv/+/status를 **QoS 1**로 구독 (4.3)

## 3. 메시지 규격

모든 예시는 docs/interface/samples/와 같은 내용이고, 예시 시각 1795445017123은 2026-11-23(월) 23:43:37.123 KST(야간 침입 시간대 안)입니다. 다른 명세의 예시도 같은 event_id·시각을 이어서 씁니다.

### 3.1 cctv/{camera_id}/detections — 프레임별 탐지 결과

| 항목 | 값 |
|---|---|
| QoS / retain | 0 / X (빈도가 높고, 몇 개 빠져도 다음 프레임이 바로 옴) |
| 주기 | 추론한 프레임마다. **사람이 없어도 objects: \[\]로 발행** (web이 박스를 지우는 기준) |
| 참고 | 엔진은 max-buffers=1 drop=true라 추론이 느리면 프레임을 건너뜀 → 발행 주기 = 실제 추론 fps |

| 필드 | 타입 | 설명 |
|---|---|---|
| schema_version | string | "1.0" |
| camera_id | string | |
| engine_run_id | string | 1.1. 엔진 프로세스 시작 때 발급한 UUID v4 |
| frame_seq | int | 1.1 |
| ts | int | 프레임 시각 (1.2) |
| ts_source | string | "ntp" \| "recv" |
| recv_ts | int | 수신 시각 |
| infer_ms | number | 이 프레임의 탐지+추적 처리 시간 (측정 구간은 탐지 모델 명세) |
| width, height | int | 원래 프레임 해상도(px) |
| model | string | 1.1 |
| objects | array | 탐지 결과. 없으면 \[\] |
| objects\[\].track_id | int \| null | 추적 ID. 추적이 아직 안 붙었으면 null |
| objects\[\].class | string | 지금은 "person"만 |
| objects\[\].conf | number | 신뢰도 0~1 |
| objects\[\].bbox | number\[4\] | 정규화 \[x1, y1, x2, y2\] |
| objects\[\].roi_ids | string\[\] | 이 사람의 기준점이 들어가 있는 ROI (enabled: false 포함, 기준점 정의는 판정 정의서). 없으면 \[\] |

모든 필드는 필수입니다(값이 없으면 null).

{ 
"schema_version": "1.0", 
"camera_id": "cam1", 
"engine_run_id": "5d0b7c2e-8a41-4f6b-9c3d-2e7f1a6b8c90", 
"frame_seq": 1530, 
"ts": 1795445017123, 
"ts_source": "ntp", 
"recv_ts": 1795445017131, 
"infer_ms": 18.4, 
"width": 1280, 
"height": 720, 
"model": "yolo26s-person-v3", 
"objects": \[ 
{ "track_id": 7, "class": "person", "conf": 0.912, "bbox": \[0.4123, 0.3011, 0.4987, 0.882\], "roi_ids": \["roi-store", "roi-full"\] } 
\] 
}

### 3.2 cctv/{camera_id}/events — 이벤트 판정 결과

| 항목 | 값 |
|---|---|
| QoS / retain | 1 / X (빠지면 안 됨. 중복으로 올 수 있음 → event_id + seq로 중복 제거) |
| 주기 | 이벤트 상태가 바뀔 때: start → update(0회 이상) → end |
| 단위 | **사람(track_id) 1명 × ROI 1개 × 판정 종류 1개 = 이벤트 1개** |

| state | 언제 | 받는 쪽 처리 (참고) |
|---|---|---|
| start | 판정 조건을 처음 만족 | 이벤트 생성, 관제 요원 알림(SSE. 같은 카메라의 겹친 이벤트는 관제 웹이 묶어 표시, DB 설계서 v0.7 3.1). VLM은 유형별로 비동기 요청하고(즉시 판정은 모든 이벤트, 구간 판정은 배회·쓰러짐 이벤트), 결과는 도착하는 대로 이벤트에 덧붙임(VLM 입출력 명세 v0.8 2장). 출동 요원 앱 출동 알림(푸시)은 관제 요원이 이벤트 하나 이상을 골라 출동을 확정하고 backend가 출동 요원을 자동 배치한 뒤 보내며, 인상착의는 침입·이탈 이벤트만 그때 생성해 덧붙임 |
| update | 진행 중 5초마다 (엔진 상수) | 지속 시간·위치 갱신 (무시해도 됨) |
| end | 조건이 풀림 / 추적이 끊김 / 시간대가 끝남 / ROI 설정 변경 / 엔진 종료. 순간 이벤트(instant)는 start 바로 뒤 | 종료 시각 저장, 녹화 구간 매칭 |

- 같은 이벤트의 seq는 0부터 1씩 증가. 이미 받은 seq 이하는 무시

- 엔진이 비정상 종료되면 end가 오지 않음 → status.state가 offline이 되면 그 카메라의 진행 중 이벤트를 닫음

- 같은 사람·ROI·종류의 이벤트는 end 후 cooldown_ms 동안 다시 만들지 않음. 엔진은 이벤트만 발행함. 같은 카메라의 겹친 이벤트는 관제 웹이 묶어 표시하고 서버에는 묶음을 저장하지 않음(이벤트 판정 정의서 v0.9 7.3)

**시각 필드** — backend는 **entered_at − 10초 ~ (ended_at 또는 started_at) + 10초** 구간을 MediaMTX Playback API에서 꺼냅니다(이벤트별 재생용). VLM 구간 판정(배회·쓰러짐)은 이벤트 단위로 별도 구간을 씁니다(VLM 입출력 명세 v0.8 2장).

| 필드 | 기준 |
|---|---|
| entered_at | 대상의 기준점이 이 ROI에 들어온 첫 프레임의 ts (시작 전 트랙 소실 규칙 포함). schedule이 있으면 max(들어온 첫 프레임 ts, 해당 시간대 구간의 시작 시각): 시간대 시작 전 체류는 침입이 아니므로 제외 (이벤트 판정 정의서 6.0) |
| started_at | 판정 조건을 만족한 프레임의 ts. 순간 이벤트는 대상을 마지막으로 본 프레임의 ts |
| ts | 이 메시지를 만든 프레임의 ts |
| ended_at | end에서만. condition_cleared: 기준점이 ROI를 벗어난 첫 프레임 / track_lost: 대상을 마지막으로 본 프레임 / schedule_ended: 시간대 구간의 끝 시각(예: 07:00:00.000. 시간대 밖 첫 프레임에서 clear_ms 대기 없이 바로 end하고 이 메시지의 ts는 그 프레임) / config_changed·engine_stop: 이 메시지의 ts / instant: started_at과 같음 / engine_offline(백엔드 전용): 그 카메라에서 마지막으로 받은 detections의 ts(없으면 마지막 events 메시지의 ts)와 그 이벤트의 마지막 events 메시지 ts 중 큰 값(4.3) |
| duration_ms | ROI에 머문 시간. end는 ended_at − entered_at, 그 외는 ts − entered_at |

| 필드 | 타입 | 설명 |
|---|---|---|
| schema_version | string | "1.0" |
| event_id | string | UUID v4 |
| seq | int | 1.1 |
| camera_id | string | |
| type | string | 1.4 |
| state | string | 1.4 |
| roi_id | string | 판정에 쓴 ROI |
| track_id | int | 대상 사람 |
| entered_at, started_at, ts | int | 위 표 |
| ts_source | string | ts 프레임의 ts_source |
| ended_at | int \| null | end가 아니면 null |
| duration_ms | int | 위 표 |
| end_reason | string \| null | end일 때 1.4 값, 나머지 null |
| bbox | number\[4\] | ts 시점 대상의 정규화 bbox. 추적이 끊긴 뒤면 마지막으로 본 bbox |
| conf | number | ts 시점 대상의 신뢰도 |
| rule | object | 판정에 실제로 쓴 기준값 **전부** (아래) |
| config_source | string | 판정에 쓴 ROI 설정 출처 file \| mqtt |
| config_version | int | 그 출처의 설정 버전 |
| snapshot | object \| null | 판정 근거 프레임 {"ts": int, "path": string}. start에서만. SNAPSHOT_DIR이 없으면 null |
| frame_objects | array \| null | start에서만: 근거 프레임의 objects 전체 (3.1 형식). VLM이 대상 외 다른 사람까지 보게 하기 위함 |

**rule** — 틀은 이 문서, 판정별 키·기본값은 이벤트 판정 정의서가 정합니다.

| 키 | 정하는 곳 |
|---|---|
| type | 이 문서 (이벤트의 type과 같음) |
| 판정별 키 (min_ms, dwell_ms, clear_ms …) | 이벤트 판정 정의서. ROI 설정의 rule 항목, 빠진 값은 기본값으로 채움 |
| schedule | 형식은 이 문서(3.4), 값은 판정 정의서. 없으면 null |
| min_conf, track_lost_ms, cooldown_ms | 키는 이 문서, 값은 판정 정의서 (ROI 설정 common) |

- 받는 쪽은 rule을 **통째로 저장**하고 해석하지 않아도 됨 (DB는 JSON 컬럼). 판정별 키가 바뀌어도 backend·DB를 고치지 않기 위함

- snapshot.path 초안은 SNAPSHOT_DIR 기준 상대 경로 {camera_id}/{event_id}.jpg, snapshot.ts = started_at. 엔진·VLM은 같은 팀 GPU 서버라 로컬로 읽고, 웹 표시용은 snapshot-uploader가 같은 상대 경로로 S3 snapshots/에 올려 backend가 presigned URL로 제공(12/08, 인프라 구성도 3.2 \#9). 필드 형식은 유지 (6장)

- 원본 영상 구간은 메시지에 넣지 않음. backend가 위 시각으로 Playback API에서 꺼냄 (엔진은 요청하지 않음)

예시 (start)

{ 
"schema_version": "1.0", 
"event_id": "3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11", 
"seq": 0, 
"camera_id": "cam1", 
"type": "intrusion", 
"state": "start", 
"roi_id": "roi-store", 
"track_id": 7, 
"entered_at": 1795445016123, 
"started_at": 1795445017123, 
"ts": 1795445017123, 
"ts_source": "ntp", 
"ended_at": null, 
"duration_ms": 1000, 
"end_reason": null, 
"bbox": \[0.4123, 0.3011, 0.4987, 0.882\], 
"conf": 0.912, 
"rule": { 
"type": "intrusion", 
"min_ms": 1000, 
"clear_ms": 2000, 
"schedule": { "tz": "Asia/Seoul", "windows": \[{ "days": \[1, 2, 3, 4, 5, 6, 7\], "start": "22:00", "end": "07:00" }\] }, 
"min_conf": 0.10, 
"track_lost_ms": 1500, 
"cooldown_ms": 10000 
}, 
"config_source": "file", 
"config_version": 1, 
"snapshot": { "ts": 1795445017123, "path": "cam1/3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11.jpg" }, 
"frame_objects": \[ 
{ "track_id": 7, "class": "person", "conf": 0.912, "bbox": \[0.4123, 0.3011, 0.4987, 0.882\], "roi_ids": \["roi-store", "roi-full"\] } 
\] 
}

예시 (end) — 대상이 23:43:52.500에 매장 ROI를 벗어나고 clear_ms(2초) 뒤 확정

{ 
"schema_version": "1.0", 
"event_id": "3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11", 
"seq": 4, 
"camera_id": "cam1", 
"type": "intrusion", 
"state": "end", 
"roi_id": "roi-store", 
"track_id": 7, 
"entered_at": 1795445016123, 
"started_at": 1795445017123, 
"ts": 1795445034500, 
"ts_source": "ntp", 
"ended_at": 1795445032500, 
"duration_ms": 16377, 
"end_reason": "condition_cleared", 
"bbox": \[0.1502, 0.3204, 0.2311, 0.8805\], 
"conf": 0.884, 
"rule": { 
"type": "intrusion", 
"min_ms": 1000, 
"clear_ms": 2000, 
"schedule": { "tz": "Asia/Seoul", "windows": \[{ "days": \[1, 2, 3, 4, 5, 6, 7\], "start": "22:00", "end": "07:00" }\] }, 
"min_conf": 0.10, 
"track_lost_ms": 1500, 
"cooldown_ms": 10000 
}, 
"config_source": "file", 
"config_version": 1, 
"snapshot": null, 
"frame_objects": null 
}

### 3.3 cctv/{camera_id}/status — 엔진 상태

| 항목 | 값 |
|---|---|
| QoS / retain | 1 / **O** (나중에 구독해도 마지막 상태를 바로 받음) |
| 주기 | 5초마다 + 상태가 바뀔 때 |
| LWT | 엔진이 접속할 때 같은 토픽에 state: "offline" 메시지를 Last Will(QoS 1, retain)로 등록 → 비정상 종료 시 브로커가 대신 발행 |

| 필드 | 타입 | 설명 |
|---|---|---|
| schema_version | string | "1.0" |
| camera_id | string | |
| state | string | online(프레임 수신 중) \| reconnecting(RTSP 끊김, 재연결 대기) \| offline(엔진 종료) |
| ts | int \| null | 메시지를 만든 시각 (엔진 시계). LWT는 null → 받은 시각 사용 |
| last_frame_ts | int \| null | 마지막으로 받은 프레임의 ts |
| fps_in | number \| null | 최근 5초 수신 fps |
| fps_infer | number \| null | 최근 5초 추론 fps |
| delay_ms_avg | number \| null | 최근 5초 평균 recv_ts − ts (ts_source = "ntp"만) |
| infer_ms_avg | number \| null | 최근 5초 평균 추론 시간 |
| active_events | int \| null | 진행 중인 이벤트 수 |
| config_source | string \| null | 지금 쓰는 ROI 설정 출처 file \| mqtt \| none |
| config_version | int \| null | 지금 적용된 설정 버전 |
| engine_version | string \| null | 이미지 태그 APP_VERSION |
| model | string \| null | detections의 model과 같음 |
| last_error | string \| null | 최근 오류 (RTSP 끊김, 잘못된 ROI 설정 등) |

LWT(offline) 메시지는 접속 때 미리 등록하는 고정 내용이라 schema_version, camera_id, state를 빼고 모두 null입니다.

{ 
"schema_version": "1.0", 
"camera_id": "cam1", 
"state": "online", 
"ts": 1795445020000, 
"last_frame_ts": 1795445019987, 
"fps_in": 15.0, 
"fps_infer": 14.8, 
"delay_ms_avg": 8.2, 
"infer_ms_avg": 18.1, 
"active_events": 1, 
"config_source": "file", 
"config_version": 1, 
"engine_version": "develop", 
"model": "yolo26s-person-v3", 
"last_error": null 
}

### 3.4 cctv/{camera_id}/config/roi — ROI 설정 (엔진 입력, 선택)

로컬 파일(ROI_CONFIG_PATH)과 토픽이 **같은 형식**입니다. backend·web의 ROI 편집 기능이 생기기 전에는 아무도 발행하지 않고, 엔진은 로컬 파일로 판정합니다.

| 항목 | 값 |
|---|---|
| 방향 | backend → engine |
| QoS / retain | 1 / **O** (엔진이 재시작해도 마지막 설정을 바로 받음) |
| 삭제 | 빈 payload를 retain으로 발행 → 로컬 파일 설정으로 돌아감 |

| 순위 | 출처 | 언제 | config_source |
|---|---|---|---|
| 1 | config/roi 토픽 | 유효한 설정을 한 번이라도 받은 뒤부터 | mqtt |
| 2 | 로컬 파일 | 엔진 시작 시 1회 읽음. 토픽 설정이 없는 동안 사용 (**기본**) | file |
| 3 | 없음 | 둘 다 없을 때 | none → 판정 없이 detections·status만 발행 |

- **출처가 우선, 버전은 같은 출처 안에서만 비교.** 토픽 설정끼리는 config_version이 지금보다 클 때만 적용

- 형식이 잘못되거나 camera_id가 다른 설정은 무시하고 status.last_error에 남김

- 설정이 바뀌면 진행 중 이벤트를 end_reason: "config_changed"로 닫고 새 기준으로 다시 판정

| 필드 | 타입 | 설명 |
|---|---|---|
| schema_version | string | "1.0" |
| camera_id | string | 엔진의 CAMERA_ID와 다르면 무시 |
| config_version | int | 같은 출처 안에서 바꿀 때마다 1씩 증가 |
| updated_at | int | epoch ms |
| common | object | min_conf, track_lost_ms, cooldown_ms (값은 판정 정의서) |
| rois | array | ROI 목록. 빈 배열이면 판정 안 함 |
| rois\[\].roi_id | string | 1.1 |
| rois\[\].name | string | 화면 표시용 |
| rois\[\].polygon | number\[\]\[\] | 정규화 꼭짓점 (1.3) |
| rois\[\].enabled | bool | false면 판정에서 뺌 |
| rois\[\].rules | array | 각 항목 = type + 판정별 키 + schedule(선택). 빠진 키는 기본값 |
| schedule.tz | string | IANA 시간대, 기본 "Asia/Seoul". schedule이 없거나 null이면 항상 판정 |
| schedule.windows\[\].days | int\[\] | 요일 1(월)~7(일). 시작 시각의 요일 기준: 자정을 넘는 구간(예: 22:00~07:00)은 시작한 날 요일로 보고 끝나는 쪽도 같은 기준. 예: \[1\]이면 월 22:00 ~ 화 07:00 감시, \[2\]만 있으면 화 00:00~07:00은 감시 안 함(월요일 밤 시간대 소속) |
| schedule.windows\[\].start, end | string | "HH:MM". end \< start면 다음 날까지 (예: 22:00~07:00) |

{ 
"schema_version": "1.0", 
"camera_id": "cam1", 
"config_version": 1, 
"updated_at": 1795445000000, 
"common": { "min_conf": 0.10, "track_lost_ms": 1500, "cooldown_ms": 10000 }, 
"rois": \[ 
{ 
"roi_id": "roi-store", 
"name": "매장 내부", 
"polygon": \[\[0.3, 0.35\], \[0.75, 0.35\], \[0.75, 0.95\], \[0.3, 0.95\]\], 
"enabled": true, 
"rules": \[ 
{ "type": "intrusion", "min_ms": 1000, "clear_ms": 2000, 
"schedule": { "tz": "Asia/Seoul", "windows": \[{ "days": \[1, 2, 3, 4, 5, 6, 7\], "start": "22:00", "end": "07:00" }\] } } 
\] 
}, 
{ 
"roi_id": "roi-entrance", 
"name": "출입구", 
"polygon": \[\[0.05, 0.4\], \[0.25, 0.4\], \[0.25, 0.95\], \[0.05, 0.95\]\], 
"enabled": true, 
"rules": \[ 
{ "type": "loitering", "dwell_ms": 30000, "clear_ms": 3000, "schedule": null }, 
{ "type": "leaving", "requires": "intrusion", "lookback_ms": 600000, "schedule": null } 
\] 
}, 
{ 
"roi_id": "roi-full", 
"name": "화면 전체", 
"polygon": \[\[0, 0\], \[1, 0\], \[1, 1\], \[0, 1\]\], 
"enabled": true, 
"rules": \[ 
{ "type": "fall", "schedule": null } 
\] 
} 
\] 
}

시간대와 ROI 범위는 가상 카메라용 예시 값입니다. 테스트 카메라(cam2)는 같은 형식의 roi_cam2.json을 따로 둡니다(값은 이벤트 판정 정의서, 카메라 설치 후). roi-full은 카메라를 등록할 때 backend가 기본으로 만드는 화면 전체 ROI이고 쓰러짐(fall) 규칙을 붙입니다. 누워 있어도 되는 영역은 이 ROI를 줄여 뺍니다. fall의 판정별 키(aspect_ratio_min·hold_ms·clear_ms)는 실험 후 값을 정해 넣고, 그 전에는 엔진 기본값을 씁니다(이벤트 판정 정의서 v0.9 6.4). 배회 dwell_ms는 사용자가 10초~10분(10000~600000) 범위에서 정하고 backend가 저장할 때 검증합니다(API 설계서 v0.7 R-02).

### 3.5 샘플 파일

docs/interface/samples/는 위 예시와 같은 내용이고, 규격이 바뀌면 같은 \[docs(interface)\] 커밋에서 함께 고칩니다. mock 발행 명령과 시나리오 발행 스크립트(publish_samples.ps1)는 docs/interface/samples/README.md에 둡니다(PR \#35).

| 파일 | 토픽 | 발행 옵션 |
|---|---|---|
| detections.json | cctv/cam1/detections | QoS 0 |
| event_start.json, event_end.json | cctv/cam1/events | QoS 1 |
| status_online.json, status_offline.json | cctv/cam1/status | QoS 1, retain |
| roi_cam1.json | cctv/cam1/config/roi (= 엔진 로컬 파일 초기값) | QoS 1, retain |
| roi_cam2.json (카메라 설치 후) | cctv/cam2/config/roi (= cam2 엔진 로컬 파일 초기값) | QoS 1, retain |

## 

## 4. 신뢰성 (끊김 · 종료 · 받는 쪽 규칙)

엔진은 브로커 상태와 상관없이 영상 수신 → 탐지 → 판정을 계속하고, 받는 쪽은 중복·누락·순서 뒤바뀜을 아래 규칙으로 처리합니다.

### 4.1 브로커가 없거나 끊겼을 때 (엔진)

| 상황 | detections | events | status |
|---|---|---|---|
| MQTT_ENABLED=false | 발행 안 함 | EVENT_LOG_PATH에만 기록 | 발행 안 함 |
| 브로커 접속 실패·끊김 | 버림 | 메모리 큐에 보관(최대 1000건, 넘치면 오래된 것부터 버림) → 다시 연결되면 순서대로 발행 | 다시 연결되면 최신 1건 발행 |
| 정상 | 발행 | 발행 (+ EVENT_LOG_PATH가 있으면 함께 기록) | 발행 |

- 재접속은 백그라운드에서 3초 간격 (RTSP 재연결과 같은 값)

- 발행은 비동기. 프레임 처리 스레드가 MQTT 때문에 멈추면 안 됨

### 4.2 엔진 종료

<table>
<colgroup>
<col style="width: 28%" />
<col style="width: 71%" />
</colgroup>
<thead>
<tr class="header">
<th>종료</th>
<th>순서</th>
</tr>
<tr class="odd">
<th>정상 종료<br />
(docker compose stop)</th>
<th>① 진행 중 이벤트를 engine_stop으로 모두 end → ② status offline 직접 발행 → ③ 접속 종료. <strong>offline이 마지막</strong></th>
</tr>
<tr class="header">
<th>비정상 종료<br />
(kill, 컨테이너 죽음)</th>
<th>브로커가 LWT(offline)를 발행. end는 오지 않음 → 받는 쪽이 닫음 (4.3). 팀 GPU 서버는 매일 18시에 전원이 꺼지므로 그 전에 docker compose stop으로 정상 종료함(전원이 먼저 꺼지면 비정상 종료로 처리됨)</th>
</tr>
</thead>
<tbody>
</tbody>
</table>

### 

### 4.3 받는 쪽 규칙 (backend · DB 스키마 · API 정의서가 따름)

| 규칙 | 이유 |
|---|---|
| backend는 고정 클라이언트 ID + clean_session=false(MQTT 5: clean_start=false + session expiry)로 접속하고, **events·status는 QoS 1로 구독** | 브로커는 구독 QoS보다 높게 보내지 않음. QoS 0으로 구독하면 꺼져 있던 동안의 events가 쌓이지 않음 |
| events는 (event_id, seq)로 중복 제거 | QoS 1은 같은 메시지가 두 번 올 수 있음 |
| 처음 보는 event_id가 update·end로 와도 이벤트를 새로 만듦 | 엔진 큐가 넘치면 start가 버려질 수 있음 (이 경우 snapshot·frame_objects 없음) |
| status.state = "offline"을 받으면 그 카메라의 진행 중 이벤트를 end_reason: engine_offline, ended_at: max(그 카메라에서 마지막으로 받은 detections의 ts(없으면 마지막 events 메시지의 ts), 그 이벤트의 마지막 events 메시지 ts)로 닫음. 그 뒤 같은 이벤트의 end가 오면 엔진이 보낸 ended_at·end_reason으로 덮어쓰고, start·update는 seq가 더 커도 반영하지 않음(12/10) | 엔진 비정상 종료 시 end가 오지 않음 |
| 시각 필드는 BIGINT(64비트), rule은 JSON으로 통째 저장 | 1.2, 3.2 |
| 모르는 필드는 무시, 모르는 열거값은 저장하되 후속 처리 건너뜀, schema_version major가 다르면 로그 남기고 버림 | 1.4, 1.5 |

## 

## 5. 다른 명세로 넘기는 항목

각 명세는 "가져갈 것"을 그대로 쓰고 "정할 것"을 채웁니다. "이 문서를 먼저 고칠 때"에 해당하면 그 명세를 쓰기 전에 이 문서부터 고칩니다.

| 문서 | 가져갈 것 | 정할 것 | 이 문서를 먼저 고칠 때 |
|---|---|---|---|
| 3\. 이벤트 판정 정의서 | type·end_reason(1.4), 이벤트 단위·시각 필드(3.2), rule 틀·ROI 설정·schedule 형식(3.2·3.4). 판정 기준 초안은 v0.4 5장 | 침입·배회·이탈·쓰러짐 최종 정의(이탈 제안안 채택 여부, 쓰러짐 판정 방식), 사람 기준점, 판정별 키와 기본값, common 값, 시설별 프리셋, 판정 테스트 케이스 | 판정 종류·end_reason 추가·변경, common 키 추가 |
| 4\. 탐지 모델 인터페이스 명세 | objects\[\] 형식(3.1), 좌표 규칙(1.3), model·infer_ms, track_id 유일 범위(1.1) | 모델 입력·전처리, 클래스와 conf 의미, 추적기, model 이름 규칙·가중치 배포, infer_ms 측정 구간, 주·야간 성능 기준 | 클래스 추가, objects\[\] 필드 추가, track_id 타입·범위 변경 |
| 5\. VLM 입출력 명세 | events start의 event_id·type·bbox·conf·rule·snapshot·frame_objects, 이벤트 시각 필드(3.2. 구간 판정 구간은 VLM 입출력 명세 v0.8 2장, 배회·쓰러짐 이벤트 단위), 예약 토픽(2.2) | 호출 주체·방식·시간 제한, 판정 단계(즉시는 모든 이벤트, 구간은 배회·쓰러짐 이벤트, 인상착의는 출동 확정된 침입·이탈 이벤트), 입력 형태, 프롬프트, 출력 형식, 근거 프레임 공유 방식(엔진과 VLM이 같은 팀 GPU 서버라 VLM은 로컬로 읽고, 웹 표시용은 S3 snapshots/ 업로드·presigned URL, 12/08 결정), 호스팅. 적용 범위는 유형별 호출(선별용 필드는 12/05 삭제). dispatch_needed는 출동 권고(출동 결정은 관제 요원) | 판정 결과를 MQTT로 전달(verdicts 형식 추가), 엔진이 추가 정보를 넣어야 함, snapshot.path 의미 변경 |
| 6\. API 정의서 | 데이터 사전(1장), events·status 필드(3.2·3.3), ROI 설정 형식(3.4), 받는 쪽 규칙(4.3) | SSE 이벤트 종류·형식, REST 리소스, KST 변환, 인증, 출동 요원 앱 푸시 알림, ROI 편집 → config/roi 발행 흐름 | 웹에 필요한 정보를 엔진만 만들 수 있음 (예: WebRTC 영상과 SSE bbox의 지연 차이 보정용 정보) |
| 7\. DB 스키마 초안 | 식별자·유일 범위(1.1), 시각 BIGINT(1.2), 열거값(1.4), 중복 제거 키, rule JSON 저장, start 없는 이벤트 처리(4.3) | 테이블, 기본 키·인덱스, detections 저장 범위·보관 기간, DB 종류, 이벤트별 우선순위·출동(dispatches) 저장(DB 설계서 v0.7) | 저장에 필요한 값이 메시지에 없음 |

## 

## 6. 결정·확인 항목

6.1의 D1·D2·D3·D5는 초안대로 채택했습니다(12/02). D4도 초안(엔진 1개 = 카메라 1대)대로 채택했고(12/08), GPU 메모리는 12/15 팀 GPU 서버에서 확인했습니다(엔진은 RTX 4060 Ti에서 cam1·cam2 합쳐 508MiB, VLM은 RTX 5080을 따로 씀, 인프라 구성도 6장 \#13). snapshot(근거 프레임) 공유 방식은 12/08에 정했습니다(웹 표시용은 S3 업로드, 3.2·5장). 그 밖에 명세 안에서 정할 항목(이탈 정의, detections 저장 범위 등)은 5장 "정할 것"에 있습니다.

### 6.1 회의에서 결정

| \# | 항목 | 초안 (채택 제안) | 대안 | 결정 담당 | 결정 |
|---|---|---|---|---|---|
| D1 | 이름·단위를 API·DB에서도 그대로 쓸지 | snake_case·epoch ms UTC를 API 응답·DB 컬럼에 그대로 | API에서만 camelCase + 대응표 | 전 파트 | 채택 (12/02) |
| D2 | 이벤트 시각 기준 | entered_at·started_at·ended_at + 녹화 구간 공식 (3.2) | started_at만 두고 고정 길이로 자름 | engine · backend | 채택 (12/02) |
| D3 | ROI 설정 우선순위 | 출처 우선(토픽 \> 파일), 버전은 같은 출처 안에서만 (3.4) | 출처 상관없이 버전만 비교 | engine · backend | 채택 (12/02) |
| D4 | 엔진 구성 | 엔진 1개 = 카메라 1대 | 엔진 1개가 여러 대 (클라이언트 ID·LWT 변경) | engine · infra | 채택 (12/08). GPU 메모리는 12/15 확인: 엔진(cam1·cam2)은 RTX 4060 Ti에서 508MiB·두 카메라 15fps, VLM은 RTX 5080을 따로 써서 같은 GPU를 나누지 않음 (인프라 구성도 6장 \#13, infra/gpu-server/README.md 9-4) |
| D5 | rule 처리 방식 | 틀만 고정, 판정별 키는 판정 정의서, backend는 JSON으로 통째 저장 | rule 키를 모두 고정하고 DB 컬럼으로 풀기 | engine · backend | 채택 (12/02) |

### 

### 6.2 이후 확인

| \# | 확인할 것 | 시점 | 담당 | 결과가 다르면 |
|---|---|---|---|---|
| 1 | 녹화본 시각과 ts가 같은 시간축인지 | 12/01 시간 동기화 1차, 12/14 완료 → A안 + 보정 −540ms (1.2 녹화본 검증). B안 불필요 | engine | **영향이 가장 큼.** 녹화본 구간 재분석 방식으로 바꾸고 detections 제외, event_status 추가(영상 스트림 명세서 6.1절 B안). 3~7번 담당에게 바로 알림 |
| 2 | 각 파트 리뷰 | 11/27 회의, 기준 확정 11/30 | 팀장 | 반영 후 v1.0 확정 |
| 3 | 샘플로 파싱 테스트 (엔진은 만들고 backend는 읽음) | 각 파트 MQTT 구현 시작 시 | engine · backend | 샘플과 문서를 같이 고침 |
| 4 | 엔진 실측값 (fps, infer_ms, delay_ms, 큐 1000건, update 5초) | 엔진 발행 구현 후 | engine | 상수만 갱신 (형식 변경 없음) |
| 5 | 이탈 제안안이 가상 카메라 영상에서 동작하는지 | 엔진 판정 구현 후 | engine | 판정 정의서 수정. 열거값이 바뀌면 이 문서도 |
| 6 | AWS 브로커 인증·자체 CA TLS·장비별 계정·ACL, 팀 GPU 서버에서 WireGuard 터널 안(10.8.0.1:8883) 접속 (엔진은 detections·events·status 발행만, backend는 config/roi 발행) | 터널 접속·인증서 검증은 12/10 1차, 인증·ACL은 12/15~12/18 2차, 늦어도 01/23 전 | infra | 2.1 갱신 |
| 7 | Mosquitto 저장·세션 동작 (backend가 꺼진 동안의 events, 재시작 후 retain) | 브로커를 compose에 추가한 뒤 | infra · backend | 2.1·4.3 갱신 |
| 8 | 출동 여부 결정 방식. 11/26 결정: VLM 권고 후 관제 요원이 결정, 출동 요원은 backend 자동 배치 | 2회차 멘토링(~12/05) | 팀장 · vlm | 12/05 멘토링에서 확인(여러 이벤트를 한 번에 출동, 출동 요원 모바일 앱 푸시). VLM 명세·API·DB에 반영함. VLM 결과는 HTTP 응답이라 verdicts 형식은 추가하지 않음 |
| 9 | cam2: 엔진 입력과 녹화가 같은 수집 MediaMTX 경로라(relay 삭제, 12/07) 엔진 ts와 녹화본 시각의 기준 시계가 같은지 재검증 (#1과 같은 방법, 인프라 구성도 6장 \#17) | 카메라 설치 후 | engine · infra | Playback 구간이 어긋남. 카메라 NTP 설정을 바꾸고, 안 되면 \#1 B안과 같이 처리 |
| 10 | cam2 오탐 기록 방식 (예: 관제 요원이 이벤트를 오탐으로 표시해 저장. 결정(12/03): DB events의 operator_label·false_positive_type 등 라벨 컬럼과 API L-01·L-02 관제 라벨로 기록. 입력은 선택(12/03 멘토 컨펌): 출동 처리 중에는 입력하지 않아도 되고 일과 중 미입력 대상을 모아 일괄 입력, cam2 이벤트도 같음) | 카메라 설치 후, 테스트 전 | 팀장 · backend · engine | 메시지 형식은 그대로. API·DB 설계서에 오탐 표시 항목 추가 |

규격 변경은 CONVENTION.md를 따릅니다. 이슈 → 이 문서와 samples/를 먼저 고친 \[docs(interface)\] PR → 영향 파트 리뷰 후 머지 → 구현 PR 순서이고, 1~8번 확정(11/30) 후 바꾸면 관련 파트에 공지합니다.

## 7. 변경 이력

<table>
<colgroup>
<col style="width: 15%" />
<col style="width: 10%" />
<col style="width: 74%" />
</colgroup>
<thead>
<tr class="header">
<th>날짜</th>
<th>버전</th>
<th>내용</th>
</tr>
<tr class="odd">
<th>2026-11-24</th>
<th>v0.4</th>
<th>초안</th>
</tr>
<tr class="header">
<th>2026-11-25</th>
<th>v0.5</th>
<th>축약본. 규격 본체(데이터 사전·토픽·메시지·신뢰성)는 v0.4와 동일.<br />
판정 기준은 이벤트 판정 정의서로, 환경변수·실행 환경·mock 명령은 파트 README로 옮김. 진행·결정 항목 압축.</th>
</tr>
<tr class="odd">
<th>2026-11-25</th>
<th>v0.6</th>
<th>리뷰 반영(윤수연). 2.2 backend 구독 QoS를 4.3과 맞춤(detections 0, events·status 1), 6장에 snapshot 공유 방식 회의 결정 권장 추가, 5장 API 정의서에 WebRTC·SSE 지연 차이 예시 추가. 규격 본체는 v0.5와 동일.</th>
</tr>
<tr class="header">
<th>2026-11-26</th>
<th>v0.6 보완</th>
<th>1.4 end_reason에 engine_offline(백엔드 전용) 추가. 엔진 offline 수신 후 백엔드가 진행 중 이벤트를 닫을 때 사용하며 ended_at은 마지막으로 받은 메시지의 ts(3.2, 4.3). DB 설계서 검토 결과 반영. 바뀐 전제 반영: 공개 데이터셋 전용(1.1, 1.3), 출동 결정 방식 확정(3.2, 5장, 6.2 #8), B안 참조(6.2 #1). 규격 본체(토픽·필드·QoS)는 변경 없음</th>
</tr>
<tr class="odd">
<th>2026-11-27</th>
<th>v0.6 보완</th>
<th>3.2 start의 받는 쪽 처리에서 웹 알림 삭제, 관제 요원 알림은 VLM 판정 후(11/27 결정). engine_offline의 ended_at을 그 카메라에서 마지막으로 받은 detections의 ts로 명확히 함(3.2, 4.3). detections에 engine_run_id 필드 추가(1.1, 3.1, DB 설계서 detection_frames PK용). 토픽·QoS는 변경 없음</th>
</tr>
<tr class="header">
<th>2026-11-30</th>
<th>v0.7</th>
<th>VLM 적용 방향 변경(멘토 컨펌) 반영: 관제 요원 알림을 이벤트 생성 직후로 변경(3.2 start, 11/27 결정 철회), events에 VLM 선별용 필드 conf_min·conf_mean·edge_dist_min·roi_flip_count 추가(3.2 필드·예시), 거리 단위(1.3)와 소수 자릿수(1.5) 추가, 5장 VLM 입출력 명세의 정할 것 갱신. 토픽·QoS는 변경 없음</th>
</tr>
<tr class="odd">
<th>2026-12-02</th>
<th>v0.8</th>
<th>배포 구성 변경(클라우드 사용계획서 1.3·인프라 구성도 v0.7) 반영: 엔진이 팀 GPU 서버에서 인터넷을 거쳐 app-server 브로커(8883)에 접속(2.1 접속 주소·인증서 검증·클라이언트 ID), NTP 대상(1.2), 18시 전원 차단 전 정상 종료(4.2), 5장 근거 프레임 공유 방식 메모, 6.2 #6 시점·대상. 실습실 테스트 카메라 cam2 추가: 0.1 ②, 1.1 camera_id, 1.2 카메라 시계, 3.4·3.5 roi_cam2.json, 6.2 #9·#10. 6.1 D1·D2·D3·D5 초안 채택, D4는 GPU 메모리 확인 후 확정(6장 도입부·6.1). 토픽·QoS·필드는 변경 없음</th>
</tr>
<tr class="header">
<th>2026-12-03</th>
<th>v0.8 보완</th>
<th>사건(incident) 단위 채택(DB 설계서 v0.6, 이벤트 판정 정의서 v0.8 7.3) 반영(윤수연): 3.2 start의 받는 쪽 처리에 backend 사건 묶음·사건 카드 알림·사건 출동·인상착의는 없는 대상만 추가, 엔진은 사건을 모르고 메시지에 incident_id가 없음을 명시, 시각 필드의 구간 공식은 이벤트별 재생용이고 VLM 구간 판정은 사건 단위 C안(VLM 입출력 명세 v0.6 2장)임을 분리(3.2, 5장 VLM 행), 5장 DB 행에 사건 저장 추가, 1.1 cam2 기종(IPC-DM5A1-W), 6.2 #10 오탐 표시 대상을 사건의 대상으로, 관제 라벨로 기록 결정과 입력 시점(처리 중 선택·사후 일괄 입력, 12/03 멘토 컨펌). 토픽·QoS·필드는 변경 없음</th>
</tr>
<tr class="odd">
<th>2026-12-06</th>
<th>v0.9</th>
<th>12/05 2회차 멘토링 반영(윤수연): 1.4 events.type에 fall(쓰러짐) 추가. VLM 선별용 필드 conf_min·conf_mean·edge_dist_min·roi_flip_count 삭제(3.2 필드·예시, 1.3 거리 행, 1.5 소수 자릿수). 3.2 start 받는 쪽 처리를 이벤트 단위로(사건 묶음 삭제, 관제 웹 묶음 표시, VLM 유형별 호출, 여러 이벤트 출동, 출동 요원 앱 푸시, 침입·이탈만 인상착의). 3.4 예시에 화면 전체 ROI(roi-full)와 fall 규칙 추가, 배회 dwell_ms 10초~10분 범위. 5장 판정 정의서·VLM·API·DB 행, 6.2 #8·#10 갱신. 토픽·QoS는 변경 없음. 인프라 항목(relay 등)은 멘토 컨펌 후 반영</th>
</tr>
<tr class="header">
<th>2026-12-08</th>
<th>v0.9 보완</th>
<th>개인 작업 전 파트 간 결정 반영(윤수연): 6.1 D4(엔진 1개 = 카메라 1대) 채택, GPU 메모리는 12/17 배포 테스트 2차에서 확인(6장 도입부·6.1). 예시 model 값을 yolo26s-person-v2(야간 IR v2, 탐지 명세 v0.9 8장)로 변경(1.1·3.1·3.3, samples도 함께). 토픽·QoS·필드는 변경 없음. 12/08 인프라 반영(인프라 구성도 v0.9 보완): 0.1 ② 영상 출처, 1.1 경로 이름 = camera_id(relay 삭제), 1.2 cam2 기준 시계 재검증, 2.1 접속 주소(터널 10.8.0.1:8883, 예비는 사설 IP)·장비별 계정·자체 CA 인증서·.env 주소, 3.2 snapshot S3 업로드, 5장 VLM 행, 6장 도입부, 6.2 #6 시점·#9 relay 삭제. 판정 규칙 반영(rule_module.md PR #15·#23, 12/08): 3.2 entered_at(시작 전 트랙 소실 포함, 시간대 시작 전 체류 제외), 3.4 schedule.windows[].days(자정을 넘는 구간은 시작한 날 요일 기준). 형식·필드 변경 없음. 12/09: 탐지 모델 v3 채택에 따라 예시 model 값을 yolo26s-person-v3, rule·common의 min_conf를 v3 운영 임계값 0.10으로 변경(1.1·3.1·3.2·3.3·3.4, samples도 함께). 형식·필드 변경 없음. 12/09 엔진 침입 구현 반영(PR \#34·\#42): 3.2 시각 필드에서 schedule_ended의 ended_at을 시간대 구간의 끝 시각으로 정정(clear_ms 대기 없이 바로 end). 3.5 mock 발행 안내 위치를 samples/README.md로(PR \#35). 형식·필드 변경 없음. 12/10 백엔드 구독·저장(WBS 3.14) 결정 반영(윤수연): engine_offline의 ended_at을 그 이벤트의 마지막 events ts보다 앞서지 않게 하고, 그 뒤 엔진의 end는 덮어쓰고 start·update는 반영하지 않음(3.2·4.3). 형식·필드 변경 없음</th>
</tr>
<tr class="odd">
<th>2026-12-15</th>
<th>v0.9 보완</th>
<th>(서다영) 녹화본 시간축 검증(WBS 5.1) 결과 반영: 1.2 녹화본 검증을 A안 + 고정 보정값 −540ms(방식1)로 기록, 1.2 기준 시계에 cam1 배포 경로 확인값 추가, 6.2 \#1 완료 표시. cam2는 6.2 \#9로 남김. 토픽 · QoS · 필드는 변경 없음. (윤수연) 6장 도입부·6.1 D4의 GPU 메모리 확인을 12/15 팀 GPU 서버 실측(엔진 508MiB, VLM 별도 GPU)으로 갱신</th>
</tr>
</thead>
<tbody>
</tbody>
</table>
