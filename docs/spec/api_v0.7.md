# API 설계서

VLM 기반 영상 관제 솔루션 · 2조 · v0.7 보완 · 2026-12-17

작성: 웹(프론트엔드) 파트 (v0.6 강찬식, 12/03 보완·12/06 v0.7 윤수연)

12/05 2회차 멘토링 결정을 반영한 판이다. 관제·VLM·관제 판단의 기준을 사건(incident)에서 이벤트(event)로 바꾸고, 여러 이벤트를 한 번에 출동하는 dispatches, 유형별 VLM 호출(선별 점수 삭제), 쓰러짐(fall), 출동 요원 모바일 앱 푸시를 반영했다. 인프라 수정안 관련 항목은 멘토 컨펌 후 반영한다. 바뀐 곳은 13장 변경 이력에 정리했다.

# 1. 설계 범위

관제 웹·출동 요원 모바일 앱과 백엔드 사이의 REST·SSE 및 백엔드 내부 연동을 정의한다. DB 설계서 v0.7에 따라 관제 목록·상세, VLM 판정, 관제 판단의 기준은 사람·ROI·판정 유형별 event_id이고, 출동의 기준은 백엔드가 발급하는 dispatch_id다. 같은 카메라에서 일정 시간 안에 겹친 이벤트는 관제 웹이 묶어 표시하며 서버는 묶음을 저장하지 않는다(묶음 기준은 발생 시각 차이 30초, 웹 설정값, 12/11).

기준 문서: MQTT 메시지 규격서 v0.9, DB 설계서 v0.7, VLM 입출력 명세 v0.8, 이벤트 판정 정의서 v0.9, 영상 스트림 명세서 v0.6, 시스템 구성도 v0.9.

## 1.1 전체 흐름

| **흐름**              | **계약**                                                                                                                                                                                                               |
|-----------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 영상 입력 → MediaMTX  | 공개 데이터셋 영상을 반복 송출하는 가상 카메라(cam1 등)와 실습실 테스트 카메라 cam2(멘토 제공 IPC-DM5A1-W). cam2는 팀 GPU 서버의 수집 MediaMTX가 실습실 LAN으로 직접 받는다(relay 없음, 시스템 구성도 v0.9 보완 \#12). |
| MediaMTX → 엔진·웹    | 엔진은 RTSP, 웹은 WHEP/WebRTC로 같은 stream_path의 영상을 받는다. cam2 엔진은 실습실 LAN에서 카메라 RTSP를 직접 받는다.                                                                                                |
| 엔진 ↔ 백엔드         | MQTT로 프레임별 검출, 사람별 이벤트, 카메라 수신 상태와 ROI 설정을 연동한다. 백엔드는 받은 이벤트를 이벤트 단위로 저장하고 사건으로 묶지 않는다.                                                                       |
| 백엔드 → VLM          | 모든 이벤트의 즉시 판정, 배회·쓰러짐 이벤트의 구간 판정, 출동 확정된 침입·이탈 이벤트의 인상착의를 비동기로 호출한다.                                                                                                  |
| 백엔드 → MediaMTX     | 내부 Playback API로 사람별 재생 영상과 구간 판정 영상을 조회한다.                                                                                                                                                      |
| 백엔드 → 웹·모바일 앱 | 이벤트·판정·출동 데이터는 REST·SSE로 제공한다. 웹은 최초 탐지 저장 직후 이벤트를 표시한다. 출동 요원 앱에는 출동 알림만 푸시로 보내고 상세는 앱이 REST·SSE로 받는다.                                                   |

# 2. 공통 규칙

## 2.1 기본 정보

| **항목**  | **규칙**                                                                                                                                                                                                      |
|-----------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Base URL  | /api/v1                                                                                                                                                                                                       |
| 본문 형식 | JSON UTF-8. SSE는 text/event-stream, 구간 영상은 video/mp4다.                                                                                                                                                 |
| 필드 이름 | snake_case (MQTT 규격서 D1, 12/02 채택)                                                                                                                                                                       |
| 식별자    | event_id는 엔진이 발급한 UUID v4, dispatch_id는 백엔드가 출동 확정 때 발급한 UUID v4 문자열이다(12/10). camera_id와 roi_id는 소문자·숫자·하이픈 형식이다(예: cam1, cam2). roi_id의 유일 범위는 카메라 안이다. |

## 2.2 시각과 좌표

절대 시각은 UTC Unix epoch 밀리초 정수로 저장·전송한다. REST, SSE, MQTT와 DB는 같은 기준을 쓴다. 화면과 사람이 읽는 예시는 Asia/Seoul로 표시한다. 2026-12-02 21:00:00.000 KST는 API 값 1796212800000이다.

| **항목**    | **규칙**                                                                                                                                                                          |
|-------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 프레임 시각 | 엔진의 ts_source=ntp는 RTCP 기준 시각을 복원한 값이다. 기준 시각이 없으면 ts=recv_ts, ts_source=recv로 기록한다. 재생 위치와 검출의 정합은 영상 스트림 명세서 5장·6.1절을 따른다. |
| 길이        | \_ms 필드에는 경과 시간 또는 기간을 밀리초로 담는다. schedule의 시각은 HH:MM과 IANA 시간대 Asia/Seoul을 쓴다.                                                                     |
| bbox·ROI    | 좌상단 원점, 전달 영상 너비·높이 대비 0~1. bbox는 \[x1, y1, x2, y2\], 소수 최대 4자리다. ROI 다각형은 세 점 이상이다.                                                             |

## 2.3 목록과 오류 응답

목록은 items와 next_cursor를 반환한다. E-01은 include_total=true면 같은 필터 기준의 전체 개수 total_count를 함께 반환한다(12/10). next_cursor=null이면 마지막 페이지다. 커서는 정렬값과 식별자를 함께 쓰는 불투명 문자열이다. 목록 필터는 같은 키를 반복하면 OR, 다른 키끼리는 AND로 적용한다(예: ?review_status=REJECTED&review_status=DISPATCHED&label=none). 다음 페이지는 같은 쿼리에 cursor만 더해 요청하며, 서버는 필터를 적용한 뒤 정렬하고 커서로 나눈다(12/09).

오류 본문 형식은 {"error":{"code":"EVENT_NOT_FOUND","message":"해당 이벤트가 없습니다."}}이다.

| **HTTP**  | **오류 코드**                                                            | **조건**                                                                    |
|-----------|--------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| 400       | INVALID_PARAMETER                                                        | 요청 형식 또는 값이 잘못됨                                                  |
| 401 / 403 | UNAUTHORIZED / FORBIDDEN                                                 | 인증 필요 또는 대상·역할 권한 없음                                          |
| 404       | CAMERA_NOT_FOUND, EVENT_NOT_FOUND, DISPATCH_NOT_FOUND                    | 대상 리소스가 없음                                                          |
| 404       | CLIP_EXPIRED                                                             | 보관 기간 만료로 요청 영상 구간이 삭제됨                                    |
| 404       | CLIP_UNAVAILABLE                                                         | 보관 기간 안의 요청 범위에 재생할 수 있는 녹화 구간이 없음                  |
| 404       | CLIP_SEGMENT_NOT_FOUND                                                   | 상세 조회 이후 요청한 연속 녹화 구간이 없어졌거나 바뀜                      |
| 404       | NOT_FOUND                                                                | 요청한 경로가 없음 (등록되지 않은 URL)                                      |
| 405       | METHOD_NOT_ALLOWED                                                       | 경로는 있으나 허용하지 않는 HTTP 메서드                                     |
| 409       | CONFIG_CONFLICT, ALREADY_REVIEWED, ALREADY_DISPATCHED, DISPATCH_NOT_SENT | 설정 버전, 관제 판단, 이미 다른 출동에 속한 이벤트 또는 처리 완료 상태 충돌 |
| 409       | CLIP_RECORDING                                                           | 녹화 반영 대기                                                              |
| 500       | INTERNAL_ERROR                                                           | 처리되지 않은 서버 오류 (상세 내용은 서버 로그에만 남김)                    |
| 502       | UPSTREAM_ERROR                                                           | MediaMTX 등 내부 서비스 호출 실패                                           |

## 2.4 공통 열거값

| **이름**                          | **값과 의미**                                                                                                                                                                                                                               |
|-----------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| EventType / EventState            | intrusion, loitering, leaving, fall / start, update, end                                                                                                                                                                                    |
| EndReason                         | condition_cleared, track_lost, schedule_ended, config_changed, engine_stop, instant, 백엔드의 engine_offline. 새 코드는 원문을 보존한다.                                                                                                    |
| QuickStatus                       | PENDING, PERSON, NOT_PERSON, SKIPPED, FAILED, TIMEOUT. 이벤트별 즉시 판정 상태와 사람 여부다.                                                                                                                                               |
| ClipAssessmentStatus              | PENDING, DONE, FAILED, TIMEOUT. 배회·쓰러짐 이벤트의 구간 판정 상태다. 침입·이탈은 구간 판정을 하지 않아 null이다.                                                                                                                          |
| ClipAttemptReason                 | initial, retry. 구간 판정 시도의 사유다. 재판단은 기본 꺼져 있어 initial만 쓰고, 설정으로 켜면 retry를 쓴다(10.2).                                                                                                                          |
| AppearanceStatus                  | PENDING, DONE, FAILED, TIMEOUT. 출동의 인상착의 단계 상태다(dispatches.appearance_status). 출동에 인상착의가 없는 이벤트(침입·이탈)가 없어 요청하지 않았으면 null이다.                                                                      |
| ReviewStatus                      | WAITING, REJECTED, DISPATCHED. 이벤트별 값이다. reviewed_at과 dispatch_id가 모두 null이면 대기, reviewed_at이 있고 dispatch_id가 null이면 출동 안 함, dispatch_id가 있으면 출동 확정이다.                                                   |
| Priority                          | NORMAL, LOW. 이벤트별로 DB events.priority에 저장한 값이다. 생성 시 NORMAL이고, 즉시 판정이 NOT_PERSON이면 LOW로 낮춘다. 구간 판정 결과가 오면 그 결과가 우선해 is_false_positive가 true면 LOW, false면 NORMAL이다(10.2).                   |
| DispatchStatus                    | PENDING, PROCESSING, SENT, COMPLETED. 출동(dispatch_id)의 상태다. 출동 확정 전 이벤트에서는 null이다.                                                                                                                                       |
| CameraStatus                      | online 수신 중, reconnecting 연결 복구 중, offline 엔진 종료. 최초 상태 수신 전에는 null이다.                                                                                                                                               |
| ClipStatus                        | recording 녹화 반영 대기, ready 전부 또는 일부 재생 가능, expired 보관 만료, unavailable 반영 대기 종료 후 보관 기간 안에 재생할 녹화가 없음. 영상 조회 시 계산하는 API 값이다.                                                             |
| Role                              | OPERATOR, RESPONDER                                                                                                                                                                                                                         |
| OperatorLabel / FalsePositiveType | PERSON, FALSE_POSITIVE / mannequin(마네킹), image_screen(포스터·화면 속 사람), reflection_shadow(반사·그림자), object(사물), animal(동물), other(기타). 관제 요원이 이벤트별로 저장하는 정답 라벨과 오탐 객체 종류(7.5). VLM 판정과 별개다. |

# 3. API 목록

| **ID**      | **메서드·경로**                                   | **기능·권한**                                                                                                                   |
|-------------|---------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| C-01 / C-02 | GET /cameras / GET /cameras/{camera_id}           | 카메라 목록·단건. 관제                                                                                                          |
| R-01 / R-02 | GET, PUT /cameras/{camera_id}/rois                | ROI 설정·버전 조회, 전체 교체. 관제                                                                                             |
| E-01        | GET /events                                       | 이벤트 목록과 변경분. 관제                                                                                                      |
| E-02        | GET /events/{event_id}                            | 이벤트·VLM·검토·출동 상세. 관제, 해당 출동에 배치된 출동 요원                                                                   |
| E-03        | GET /events/{event_id}/detections                 | 이벤트 대상 한 명의 재생 구간 bbox와 검출 공백. 관제                                                                            |
| E-04        | GET /events/{event_id}/clip                       | 사람별 구간 영상(S3 이벤트 클립이 올라갔으면 E-02 clip.url로 재생, 그 전에는 Playback). 관제                                    |
| S-01        | GET /stream                                       | 이벤트·출동·카메라 상태 SSE. 관제, 출동                                                                                         |
| S-02        | GET /stream/detections                            | 대시보드 실시간 검출(카메라별 최신 track_id·bbox) SSE(4.1). 관제                                                                |
| D-01        | POST /dispatches                                  | 선택한 이벤트(1개 이상) 출동 확정. 관제                                                                                         |
| D-02        | POST /events/reject                               | 선택한 이벤트(1개 이상) 출동 안 함. 관제                                                                                        |
| D-03        | GET /dispatches                                   | 본인에게 배치된 출동 목록. 출동                                                                                                 |
| D-04        | POST /dispatches/{dispatch_id}/complete           | 출동 완료. 배치된 출동 요원                                                                                                     |
| L-01        | PUT, DELETE /events/{event_id}/label              | 이벤트별 관제 라벨 저장·삭제(오탐 기록). 관제                                                                                   |
| L-02        | GET /labels                                       | 라벨이 있는 이벤트 목록(오탐 학습 데이터 수집·VLM 평가). label=none이면 라벨 미입력 대상(일괄 입력 화면은 E-01 사용, 7.5). 관제 |
| P-01        | PUT, DELETE /devices/push-token                   | 출동 요원 앱의 푸시 기기 토큰 등록·삭제(8.1). 출동                                                                              |
| A-01~03     | POST /auth/login, POST /auth/logout, GET /auth/me | 로그인·로그아웃·내 정보                                                                                                         |
| A-04        | POST /auth/session/renew                          | 사용 중인 세션 연장(로그인 유지, 9장). 관제, 출동                                                                               |
| H-01        | GET /health                                       | 백엔드 동작 확인(헬스체크). 인증 없음(9장, 12/11)                                                                              |

# 4. 실시간 알림과 복구 (S-01·S-02)

GET /stream은 text/event-stream을 제공한다. 관제용 camera_id 필터는 선택이다. 백엔드는 역할과 배치 요원에 맞춰 전송하고 30초 간격으로 ping을 보낸다. 출동 요원 앱은 열려 있을 때 이 SSE로 상세 갱신을 받고, 닫혀 있을 때는 출동 알림(dispatch.sent)만 푸시로 받는다(8.1).

| **event**                   | **발행 조건과 data**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
|-----------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| event.created               | 첫 탐지 저장 직후. event_id, camera_id, type, track_id, started_at, updated_at, priority, review_status. track_id는 이벤트 대상이다. 관제 웹은 같은 camera_id의 S-02 검출에서 이 track_id와 일치하는 대상만 강조하고, 일치하는 검출이 없으면 다른 대상을 강조하지 않는다(이탈은 순간 이벤트라 대상이 이미 없을 수 있음, 12/09). 강조는 이벤트가 끝나면(ended_at이 생기면) 해제하며, 웹은 event.updated를 받으면 E-02로 ended_at을 확인한다. track_id가 바뀌면 강조가 이어지지 않는다(12/10). 관제에 바로 표시하고, 같은 카메라의 겹친 이벤트는 관제 웹이 묶어 표시한다. |
| event.updated               | 이벤트 상태(update·end), 즉시 판정, 구간 판정, 우선순위 변경, 관제 라벨 저장 또는 출동 상태 갱신. event_id, updated_at, priority. 상세는 E-02로 갱신한다.                                                                                                                                                                                                                                                                                                                                                                                                               |
| event.reviewed              | 출동 확정 또는 출동 안 함 저장 직후. event_id, review_status, dispatch_id(출동 안 함이면 null), updated_at. 출동 확정은 출동에 묶인 이벤트마다 보낸다.                                                                                                                                                                                                                                                                                                                                                                                                                  |
| dispatch.sent               | 알림 발송 성공 직후. dispatch_id, event_ids, status=SENT, assignee, sent_at. 관제에는 SSE로, 배치된 출동 요원에는 푸시(dispatch_id만)와 SSE로 보낸다. 인상착의를 기다리지 않는다.                                                                                                                                                                                                                                                                                                                                                                                       |
| dispatch.appearance_updated | 출동의 인상착의 단계 결과가 저장된 직후. dispatch_id, appearance_status, targets\[\]: {event_id, appearance}. 관제와 배치된 출동 요원에 SSE로 전송한다.                                                                                                                                                                                                                                                                                                                                                                                                                 |
| dispatch.completed          | 앱 완료 저장 직후. dispatch_id, event_ids, status=COMPLETED, assignee, completed_at. 관제와 해당 출동 요원에 전송한다.                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| camera.status               | 엔진 수신 상태 변경 직후. camera_id, status, last_frame_ts. 관제에 전송한다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ping                        | 연결 유지. 본문은 {}다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |

각 알림은 증가하는 SSE id를 가진다. 브라우저·앱이 Last-Event-ID로 재연결하면 백엔드는 버퍼에 있는 권한 범위의 메시지를 다시 보낸다. 버퍼 밖으로 벗어나면 관제는 E-01 updated_since를 같은 밀리초 경계를 포함해 조회한 뒤 event_id로 병합하고 C-01을 다시 조회한다. 출동 요원은 D-03으로 복구하고 같은 dispatch_id를 하나의 카드로 표시한다.

## 4.1 S-02 실시간 검출(라이브 bbox)

GET /stream/detections는 대시보드 전용 text/event-stream이다(12/08 강찬식 개정 요청, 경로는 협의용 제안). camera_id를 반복 쿼리로 고르고(예: ?camera_id=cam1&camera_id=cam2), 없으면 관제 권한 범위의 모든 카메라를 보낸다. 백엔드는 MQTT detections(규격서 3.1)를 받는 즉시, DB 저장과 따로 카메라별 최신 값만 보낸다. event: detections, data는 camera_id, ts, objects\[\]: {track_id, bbox}이고 bbox는 원본 기준 0~1 좌표다. 신뢰도(conf)는 보내지 않는다(실시간 화면에 표시하지 않음, 12/10). objects가 빈 목록이면 그 카메라의 박스를 모두 지운다. 엔진이 offline이 되면 백엔드가 그 카메라에 빈 목록을 보내고, 새로 연결한 화면에도 꺼진 카메라의 예전 박스를 보내지 않는다(12/12).

화면은 ROI 진입 전부터 검출된 사람마다 박스를 그리고, 사람이 움직이면 박스를 옮기며, 사라진 track_id의 박스만 지운다. track_id가 null인 검출(추적이 붙기 전 낮은 신뢰도 탐지)은 화면에 그리지 않는다. 탐지·추적 기준(conf 0.10)은 그대로이고 판정에도 영향이 없다(12/15, 배경·사물 오탐 박스 방지). 이벤트 카드는 S-01 event.created로 따로 띄우고, 그 track_id와 일치하는 같은 카메라의 박스를 강조한다(빨강 박스, 번호 라벨 없음, 12/15). 두 카메라에 같은 track_id가 있어도 이벤트가 난 카메라의 대상만 강조한다(12/09). 전송 주기(초기 초당 5회), 박스 숨김 시간(마지막 수신 뒤 1초), WebRTC 화면 지연 보정값은 초기값이며 카메라 1대·4대에서 표시 프레임과 검출 ts 대응·재연결·카드 도착을 실측해 정한다(WBS 5.5·5.7). 연결이 끊기면 오래된 박스를 숨기고, 재연결하면 다시 보내지 않고 최신 상태부터 표시한다(Last-Event-ID 재전송 없음). 30초 간격 ping은 S-01과 같다. 12/18 시연에는 가능하면 포함하고, 시간이 부족하면 가장 먼저 뺀다(중간 발표 전 일정 계획 6장).

# 5. 카메라 API (C-01/C-02)

GET /cameras는 items와 next_cursor=null을 반환한다. GET /cameras/{camera_id}는 항목 하나를 반환한다. 등록된 카메라가 없으면 단건 조회는 404 CAMERA_NOT_FOUND다.

| **필드**              | **설명**                                                                                                                                                                                    |
|-----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| camera_id, name, site | 카메라 식별자·표시명·장소 또는 장면 표시명.                                                                                                                                                 |
| is_ir                 | DB cameras.is_ir에 등록한 불리언 값이다. 테스트 카메라는 Day & Night 모드를 고정해 운용하고 그 모드를 등록한다(Auto는 범위 밖, 영상 스트림 명세서 v0.6 5장). VLM 요청도 이 값을 쓴다(10.2). |
| webrtc_url            | stream_path로 구성한 WHEP 주소. 예시는 https://{host}/webrtc/cam2/whep이다. 백엔드에 기준 주소(WEBRTC_BASE_URL)가 설정되지 않아 주소를 만들 수 없으면 null이고, 관제 웹은 영상을 연결하지 않는다(12/14).                                                                                                                 |
| status, last_frame_ts | 가장 최근 엔진 상태와 마지막 프레임 시각. 첫 상태가 오기 전에는 각각 null이다.                                                                                                              |

원본 RTSP 주소와 계정은 서버 비공개 설정으로 관리한다. 브라우저에는 WHEP 주소만 제공한다.

다음 단건 응답의 last_frame_ts는 2026-12-02 21:00:00 KST다.

{

"camera_id": "cam2",

"name": "실습실 테스트 카메라",

"site": "실습실",

"is_ir": false,

"webrtc_url": "https://example.test/webrtc/cam2/whep",

"status": "online",

"last_frame_ts": 1796212800000

}

# 6. ROI 설정 API (R-01/R-02)

R-01 응답은 camera_id, config_version, updated_at, common, rois, applied를 반환한다. 저장 전에는 처음 세 설정값인 config_version, updated_at, common이 null이고 rois에는 카메라 등록(백엔드 시드) 때 만든 roi-full 하나만 있다(12/10). applied={config_source, config_version}은 엔진 상태를 쓰며 첫 상태를 받기 전에는 null이다. config_source는 file, mqtt, none이다.

common은 track_lost_ms, cooldown_ms를 담는다. min_conf는 관제 웹에서 보이지 않고 수정할 수 없어 R-01 응답과 R-02 요청에 넣지 않는다. 백엔드가 서버 설정값(.env, 기본 0.10 = 모델 운영 임계값)을 common에 채워 config/roi로 발행하고, 카메라별 변경은 개발팀이 서버 설정으로 한다(12/11, 멘토 의견). rois\[\]는 roi_id, name, polygon, enabled, rules를 담는다. 규칙 키와 기본값은 이벤트 판정 정의서와 MQTT 3.4절을 따르고, schedule=null이면 항상 판정한다. 카메라를 등록하면 백엔드가 화면 전체를 덮는 ROI(roi-full)를 쓰러짐(fall) 규칙과 함께 기본으로 만든다. 누워 있어도 되는 영역은 이 ROI를 줄여 뺄 수 있다(12/05 멘토링).

R-02 요청은 편집 기준 config_version, 전체 common과 rois를 받는다. 처음 저장할 때 편집 기준은 null이다. 버전이 다르면 409 CONFIG_CONFLICT로 응답한다. 배회 규칙의 dwell_ms가 10초~10분(10000~600000) 범위를 벗어나면 400 INVALID_PARAMETER로 응답한다(12/05 멘토링). 같으면 updated_at을 기록하고 버전을 올려 저장한 뒤 cctv/{camera_id}/config/roi로 QoS 1·retain 발행한다. 실패하면 최신 버전을 다시 발행한다.

R-02 성공 응답(200)은 R-01과 같은 구조다. MQTT 적용 전에는 저장 버전과 적용 버전이 다를 수 있다. 엔진이 새 기준을 적용하면 진행 중인 이벤트를 config_changed로 닫는다.

# 7. 이벤트·영상 API

## 7.1 E-01 이벤트 목록

GET /events는 이벤트를 한 행씩 반환한다. 응답 항목은 event_id, camera_id, camera_name, type, roi_id, track_id, state, started_at, ended_at, updated_at, priority, quick_status, clip_status, review_status, reviewed_at, dispatch_id, dispatch_status, dispatch_needed, operator_label, summary를 포함한다. 관제 웹은 목록 한 번으로 출동 권고·라벨·판단 시각을 표시하고 행마다 E-02를 다시 호출하지 않는다(12/09 강찬식 개정 요청). track_id는 이벤트 대상으로, SSE 버퍼 밖으로 밀려 updated_since로 복구한 뒤에도 S-02 강조에 쓴다. reviewed_at은 관제 요원이 출동 또는 출동 안 함을 결정한 시각이고(완료 시각 열), 대기(WAITING)는 null이다. 이벤트 종료 시각(ended_at)이나 현장 출동 완료 시각(dispatch completed_at)과 다르다. dispatch_needed는 배회·쓰러짐의 마지막 성공 구간 판정의 출동 권고(true/false)이고, 침입·이탈이거나 성공 결과가 없으면 null이다. null의 두 경우(판정 대상 아님 / 아직 미판정)는 type과 clip_status로 구분한다. 관제 웹은 true일 때 권고 열과 카드를 강조하고 false와 null을 구분해 표시한다. operator_label은 라벨 값 PERSON 또는 FALSE_POSITIVE만 싣고 미입력은 null이다. 오탐 종류·메모 등 상세는 E-02에서 조회한다. 새 컬럼 없이 기존 events 컬럼(라벨 컬럼, reviewed_at, clip_result)으로 만든다. clip_status는 DB의 구간 판정 상태로 침입·이탈은 null이다. summary는 구간 판정 요약, 없으면 즉시 판정 요약, 그것도 없으면 null이다. 관제 웹은 camera_id와 started_at으로 같은 카메라에서 발생 시각 차이가 일정 시간 안인 이벤트를 묶어 표시한다(현재 30초, 웹 설정값으로 두고 테스트 영상으로 조정, 12/11). 정렬은 같은 밀리초에서도 순서가 유지되도록 event_id를 함께 쓴다.

| **쿼리**                                    | **적용**                                                                                                                                                                                                                                                                                                                                                                                                                    |
|---------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| camera_id, type, state                      | 카메라·판정 유형 필터. state=open은 ended_at=null, closed는 종료된 이벤트다.                                                                                                                                                                                                                                                                                                                                                |
| review_status, priority, clip_status, label | 관제 판단, 우선순위, VLM 구간 판정 상태 필터. 확인 목록은 review_status=WAITING&sort=priority다. review_status는 반복해 여러 상태를 함께 조회한다(판단 완료 탭: review_status=REJECTED&review_status=DISPATCHED, 대기 탭: review_status=WAITING). label은 L-02와 같은 값 PERSON, FALSE_POSITIVE, none(미입력)이고, 생략하면 라벨로 제한하지 않는다(L-02는 생략 시 라벨 있는 이벤트만). 출동 권고 필터는 두지 않는다(12/09). |
| from, to                                    | started_at 범위.                                                                                                                                                                                                                                                                                                                                                                                                            |
| sort                                        | 기본은 시작 최신순(desc). asc는 시작 과거순이다. priority는 NORMAL 먼저, 같은 우선순위는 시작 최신순이다. 저장된 events.priority 인덱스를 쓴다.                                                                                                                                                                                                                                                                             |
| updated_since                               | 이 시각 이상으로 변경된 이벤트. 재동기화 시 updated_at, event_id 오름차순을 쓴다.                                                                                                                                                                                                                                                                                                                                           |
| cursor, size                                | 기본 20, 최대 100. include_total=true면 응답에 total_count(같은 필터 기준 전체 개수)를 추가한다(기본 false, 탭·그룹 건수 표시용, 12/10).                                                                                                                                                                                                                                                                                    |

## 7.2 E-02 이벤트 상세와 사람별 재생 범위

GET /events/{event_id}는 관제와 이 이벤트가 속한 출동에 배치된 요원이 조회한다. 사건 묶음과 종료 유예는 없다. 같은 카메라의 겹친 이벤트가 필요하면 관제 웹이 E-01을 camera_id와 시간 범위로 조회한다. 1차 구현(12/15, PR #170)은 아래 필드를 모두 보내되 clip·snapshot은 null(구간 영상·근거 프레임 업로드는 2차), dispatch.assignee는 null(출동 요원 배치는 2차)이고, event_id가 UUID 형식이 아니면 400 INVALID_PARAMETER, 없으면 404 EVENT_NOT_FOUND다.

| **응답 필드**                                                      | **데이터와 의미**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
|--------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| event_id, camera_id, camera_name, is_ir                            | 이벤트 식별자와 카메라 정보.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| track_id, roi_id, type, state, rule                                | 추적 대상, 판정 구역, 판정 유형(intrusion, loitering, leaving, fall), 탐지 상태, 엔진에 적용된 기준값.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| entered_at, started_at, ended_at, end_reason, updated_at, priority | ROI 진입, 판정 조건 충족, 종료 시각과 사유, 변경 시각, 저장된 우선순위.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| quick                                                              | status(QuickStatus), summary(40자 이내), confidence. 결과가 없으면 summary·confidence는 null이다(DB events.quick_result).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| appearance                                                         | 이 이벤트의 인상착의와 출처 단계(clip 또는 appearance). 배회·쓰러짐은 구간 판정, 침입·이탈은 출동 확정 후 인상착의 단계에서 받는다. 없으면 null이다(DB events.appearance).                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| clip                                                               | start_at, end_at, status, segments\[\], gaps\[\]. 사람별 재생 범위는 entered_at − 10초 ~ (ended_at 또는 started_at) + 10초다. 이벤트가 끝나 S3 clips/에 올라간 이벤트 클립이 있으면 url(presigned URL)을 함께 주고, 업로드 전이거나 실패하면 null이다(7.4).                                                                                                                                                                                                                                                                                                                                                                                            |
| snapshot                                                           | 근거 프레임 {ts, url, track_id, bbox}. track_id·bbox는 근거 프레임(이벤트 start 프레임)의 대상 값으로 events start의 track_id·bbox와 같다(bbox는 0~1, 12/08 강찬식 개정 요청). 카드는 이미지가 준비되기 전에도 표시하고, snapshot이 null이면 이미지 없이 유지한다. url은 S3 snapshots/{camera_id}/{event_id}.jpg의 presigned URL이다(팀 GPU 서버 snapshot-uploader가 업로드, 12/08, 인프라 구성도 3.2 \#9). 업로드 전에는 403 또는 404가 오므로 화면은 잠시 뒤 다시 불러온다. 근거 프레임이 없으면 null이다(DB events.vlm_input의 근거 프레임 참조). 보관은 cam1 7일, cam2 30일(인프라 구성도 3.4). 중간 발표 시연 카드는 이미지 없이 표시한다(12/08). |
| clip_assessment                                                    | 배회·쓰러짐만. status, attempt, last_success. 성공 결과는 그 시도의 attempt, reason, start_at, end_at, summary, description, action, is_false_positive, reasons, dispatch_needed, confidence, timeline, appearance를 담는다(VLM 입출력 명세 v0.8 4장). 성공 전에는 last_success=null, 침입·이탈은 clip_assessment=null이다.                                                                                                                                                                                                                                                                                                                            |
| suspected_false_positive                                           | 오탐 의심 표시. 구간 판정 성공 결과가 있으면 그 is_false_positive, 없으면 quick.status=NOT_PERSON 여부다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| review                                                             | status, reviewed_by, reviewed_at. 검토 전에는 상태를 뺀 값은 null이다. 출동 안 함 메모는 없다.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| dispatch                                                           | dispatch_id, status, event_ids(같은 출동에 묶인 이벤트), assignee, assigned_at, sent_at, completed_at, appearance_status. 출동 확정 전에는 null이다. 배치 전에는 assignee와 assigned_at이 null이다.                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| operator_label                                                     | 관제 라벨 {label, false_positive_type, memo, labeled_by, labeled_at}. 라벨이 없으면 null(7.5, DB events의 라벨 컬럼).                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |

재판단을 켠 경우 재시도 중이나 실패 뒤에는 최신 상태와 마지막 성공 결과를 함께 제공한다. 우선순위는 즉시 판정과 구간 판정 결과로 정해 저장한 값이다(10.2). 사람별 영상 상태는 Playback 조회 시간과 /list의 해당 범위를 함께 확인한다. 영상(녹화) 보관과 검출 저장은 모두 5일이다(12/17 결정, 기존 1일·6시간. 탐지 단계 오탐 수집이 두 기록을 함께 쓰므로 통일). 이벤트 클립은 S3에 7일 보관하므로, 백엔드는 클립을 올릴 때 재생 범위의 대상 좌표를 이벤트에 따로 저장한다(DB events.target_track). 검출 원본이 지워진 뒤에도 E-03은 이 값으로 대상 박스를 준다.

녹화 반영 대기가 끝난 뒤 재생 가능한 부분이 하나라도 있으면 ready다. segments\[\]는 재생 가능한 연속 구간을 시간순으로 담고 gaps\[\]는 영상이 빠진 범위를 담는다. 두 배열의 항목은 각각 start_at, end_at을 갖는다. 화면은 각 구간을 재생하고 공백을 시간축에 표시한다. 재생할 구간이 없고 요청 범위가 보관 기간 밖이면 expired, 보관 기간과 겹치지만 녹화가 없으면 unavailable이다. unavailable은 조회에서 계산하며 DB 상태 컬럼을 바꾸지 않는다. MediaMTX 조회 자체의 실패는 502 UPSTREAM_ERROR로 처리한다.

예를 들어 21:00:00 KST에 A, 21:00:05 KST에 B가 같은 카메라에서 침입하면 이벤트는 두 건이고 관제 웹은 두 카드를 한 묶음으로 나란히 표시한다. A의 quick.status가 NOT_PERSON이면 A만 priority=LOW다. 쓰러짐 이벤트 C의 즉시 판정이 NOT_PERSON이어도 구간 판정은 진행하며, 구간 판정이 is_false_positive=false로 오면 C는 NORMAL로 돌아간다.

## 7.3 E-03 구간 검출 결과

이벤트 대상 한 명(이벤트의 track_id)의 재생 범위 검출을 조회한다. 같은 카메라의 다른 사람은 주지 않는다(12/08 강찬식 개정 요청. 실시간 화면의 여러 사람 표시는 S-02). 검출 원본(5일)이 있으면 detection_frames에서, 없으면 events.target_track에서 읽는다. step은 양의 정수로 기본 1이다. 알려진 공백과 DB의 engine_run_id·frame_seq 경계를 확인한 뒤 step을 적용한다.

| **응답 필드**           | **의미**                                                                                                                                                                    |
|-------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| event_id, width, height | 조회 대상과 전달 영상 해상도.                                                                                                                                               |
| frames\[\]              | 각 프레임의 ts와 대상의 bbox·conf. 처리한 프레임에서 대상이 보이지 않으면 bbox=null이다. MQTT detections와 DB 원본 프레임 기록은 여러 사람을 담지만 E-03은 대상만 돌려준다. |
| gaps\[\]                | start_ts, end_ts로 표시한 검출 공백. 수신 공백이나 검출 만료 구간에서는 이전 박스를 숨긴다.                                                                                 |

영상 시간축 검증이 통과하면 현재 재생 중인 구간의 첫 프레임 절대 시각에 video.currentTime × 1000을 더해 검출과 맞춘다. 녹화 시간축 보정(5.1, 12/14 판정 cam1 −540ms)은 백엔드가 E-04에서 처리하므로(7.4) 관제 웹은 보정하지 않고 segments[].start_at + video.currentTime × 1000을 그대로 쓴다(12/16 결정). 녹화 공백을 건너 다음 구간을 재생할 때는 다음 구간의 시작점을 다시 쓴다. 녹화·검출 기준 시각이 맞지 않아 재추론을 쓰기로 하면 재생용 bbox의 시간 기준과 분석 상태를 그때 확정한다.

## 7.4 E-04 사람별 구간 영상

이벤트가 끝나면(end) 백엔드가 재생 범위(entered_at − 10초 ~ ended_at + 10초)를 Playback(터널, 인프라 구성도 3.2 \#4)으로 받아 S3 clips/에 올린다(7일 보관, 인프라 구성도 3.2 \#8, 12/08 채택). 올라간 뒤에는 관제 웹이 E-02 clip.url로 바로 재생하므로 팀 GPU 서버가 꺼진 뒤에도 볼 수 있다. 아래 API는 업로드 전이거나 진행 중인 이벤트를 Playback에서 꺼내 준다. GET /events/{event_id}/clip은 video/mp4를 반환하고 탐색용 HTTP Range 요청을 지원한다. 관제 웹은 E-02에서 clip.status=ready를 확인한 뒤 선택한 segments\[\].start_at 값을 segment_start_at으로 보낸다. 생략하면 첫 번째 연속 구간을 반환한다. segment_start_at과 segments[] 시각은 엔진 ts 기준이며, 백엔드가 카메라별 시간축 보정값(cam1 540ms, 5.1)을 더해 Playback /get을 요청하므로 반환 영상의 0초는 segment_start_at과 같다(12/16 결정). 선택한 시작 시각의 구간이 바뀌면 404 CLIP_SEGMENT_NOT_FOUND를 반환하고 화면은 E-02를 다시 조회한다. 녹화 반영 대기는 409 CLIP_RECORDING, 보관 만료는 404 CLIP_EXPIRED, 보관 기간 안에 재생 가능한 구간이 없으면 404 CLIP_UNAVAILABLE, MediaMTX 오류와 팀 GPU 서버가 꺼져 Playback에 접속할 수 없는 경우는 502 UPSTREAM_ERROR다. 검출 데이터가 만료되어도 영상 구간은 재생할 수 있다.

## 7.5 L-01·L-02 관제 라벨(오탐 기록)

관제 요원이 이벤트 상세에서 이벤트마다 실제 사람인지 오탐인지 정답을 기록한다. 테스트 카메라에서 자주 나오는 오탐 객체를 학습 데이터로 모으고(12/01 멘토 조언), VLM 판정(NOT_PERSON, is_false_positive)을 평가하는 정답으로 쓴다. 라벨은 VLM 결과·우선순위·관제 판단(review)·출동 상태를 바꾸지 않으며, 출동 결정과 별개로 언제든 저장·수정할 수 있다. 입력은 선택이다(12/03 멘토 컨펌). 출동 처리 중에는 입력하지 않아도 되고, 관제 요원이 일과 중 여유 있을 때 라벨 검토 화면(W-05)에서 라벨이 없는 판단 완료 이벤트를 모아 L-01로 입력한다. 대기열은 E-01(label=none&sort=asc, 1차는 D-01·D-02 구현 전이라 review_status 조건을 빼고 라벨 없는 이벤트 전체(12/17 결정), 구현 뒤 review_status=REJECTED&review_status=DISPATCHED 추가 여부 재검토, 종류는 type 반복, 건수는 include_total)로 조회하고 선택한 1건은 E-02로 본다(12/10). 테스트 카메라(cam2) 이벤트도 같은 선택 입력이다.

**L-01 PUT /events/{event_id}/label**. 요청 {"label":"FALSE_POSITIVE","false_positive_type":"mannequin","memo":"진열대 마네킹"}. label은 PERSON 또는 FALSE_POSITIVE이고, false_positive_type은 FALSE_POSITIVE일 때 필수, memo는 선택이다. 같은 대상에 다시 보내면 덮어쓴다. 응답 200은 event_id, label, false_positive_type, memo, labeled_by, labeled_at이다. 저장하면 S-01 event.updated를 보낸다. 또한 백엔드는 근거 프레임을 S3 training/{camera_id}/{event_id}.jpg로 복사하고, training/ 경로는 수명 주기 자동 삭제(snapshots/ cam1 7일·cam2 30일)에서 제외해 학습 전에 지워지지 않게 한다(12/17 결정, 인프라 구성도 3.4 반영 필요). 근거 프레임이 없으면 복사하지 않는다. 같은 경로의 DELETE는 라벨을 지우고 복사본도 지운 뒤 204를 반환한다. 오류는 400 INVALID_PARAMETER(label 값 오류, 오탐인데 종류 없음), 403 FORBIDDEN(출동 요원), 404 EVENT_NOT_FOUND다.

**L-02 GET /labels**. 쿼리는 camera_id, label, false_positive_type, from, to(started_at 범위), cursor, size다. label은 PERSON, FALSE_POSITIVE, none(라벨 미입력) 중 하나이고, 생략하면 라벨이 있는 이벤트만 반환한다. label=none은 라벨이 없는 대상을 started_at 오래된 순으로 반환하며(판단 대기 포함, 일괄 입력 화면은 E-01을 씀), 항목의 라벨 관련 값(label, false_positive_type, memo, labeled_by, labeled_at)은 null이다. 항목은 event_id, camera_id, type, started_at, label, false_positive_type, memo, labeled_by, labeled_at, snapshot(근거 프레임 {ts, url}, url은 E-02와 같은 presigned URL, 없으면 null), bbox(근거 프레임의 대상 bbox), quick_status, vlm_is_false_positive(마지막 성공 구간 판정의 값, 침입·이탈이거나 결과가 없으면 null)다. 학습 데이터 내보내기와 VLM 오탐 제거율·미탐률 계산에 쓴다.

# 8. 출동 API

출동 기준 키는 dispatch_id다. 관제 요원은 이벤트 하나 이상(같은 묶음의 여러 이벤트 포함)을 골라 한 번에 출동을 확정하고, 출동 1건에 출동 요원 1명이 배치된다(12/05 멘토링). 출동 상태와 완료 이력은 DB dispatches에, 이벤트와 출동의 연결은 events.dispatch_id에 저장한다. 출동 결정과 요원 자동 배치는 VLM 결과 도착에 의존하지 않는다.

| **API**                                      | **요청·응답**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
|----------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| D-01 POST /dispatches                        | 요청 {"event_ids":\["evt-a","evt-b"\]}. event_ids는 1개 이상이고 메모는 받지 않는다. dispatches 행을 만들고 고른 이벤트의 dispatch_id·reviewed_by·reviewed_at을 한 트랜잭션에서 저장한다. 새 확정은 201, 같은 이벤트 목록의 재시도는 기존 출동과 200을 반환한다. 이미 다른 출동에 속한 이벤트가 섞이면 409 ALREADY_DISPATCHED와 해당 event_id·dispatch_id를 반환한다. 응답은 dispatch_id, event_ids, status, reviewed_by, reviewed_at, assignee, assigned_at, sent_at, completed_at, appearance_status다.                                                                  |
| D-02 POST /events/reject                     | 요청 {"event_ids":\["evt-a","evt-b"\]}. event_ids는 1개 이상이고 메모는 받지 않는다(12/05 멘토링). 고른 이벤트의 reviewed_by·reviewed_at을 한 트랜잭션에서 저장해 전부 처리하거나 전부 처리하지 않는다(D-01과 같은 방식, 12/10). 출동 확정된 이벤트가 섞이면 409 ALREADY_REVIEWED와 해당 event_id 목록을 주고 아무것도 저장하지 않는다. 이미 출동 안 함인 이벤트는 기존 값을 유지하고, 목록이 모두 이미 출동 안 함이면 기존 결과로 200을 반환한다. 응답은 items\[\]: {event_id, review_status=REJECTED, reviewed_by, reviewed_at}이고, event.reviewed는 이벤트마다 보낸다. |
| D-03 GET /dispatches                         | status, cursor, size 선택. 본인에게 배치된 SENT·COMPLETED 출동을 발송 최신순으로 반환한다. 항목은 dispatch_id, status, camera_name, site, summary, sent_at, completed_at, appearance_status, events\[\]: {event_id, type, started_at, appearance}를 포함한다. 이벤트 상세는 E-02로 연다.                                                                                                                                                                                                                                                                                   |
| D-04 POST /dispatches/{dispatch_id}/complete | 본문 없이 배치된 출동 요원 본인이 호출한다. SENT를 COMPLETED로 바꾸고 completed_at을 한 번 기록한다. 기존 완료 호출은 기존 상태와 200, 발송 전 요청은 409 DISPATCH_NOT_SENT다.                                                                                                                                                                                                                                                                                                                                                                                             |

백엔드는 미완료 출동이 없는 요원 중 배치 이력이 없는 요원을 먼저 고른다. 이후 가장 오래 전에 배치된 요원을 한 명 배치한다. 대기자가 없으면 PENDING과 assignee=null을 유지한다. 발송 중에는 PROCESSING, 성공하면 SENT와 sent_at을 기록한다. 실패하면 기존 배치와 같은 dispatch_id로 재시도한다. 요원이 완료를 보고하면 먼저 출동이 확정된 배치 대기 건부터 배치한다.

인상착의. 출동을 확정하면 백엔드는 출동에 묶인 이벤트 중 events.appearance가 없는 이벤트(침입·이탈)만 모아 VLM 인상착의 단계를 출동당 한 번 호출하고 appearance_status=PENDING으로 둔다. 배회·쓰러짐은 구간 판정 결과의 인상착의를 쓴다. 출동 알림(dispatch.sent)은 인상착의를 기다리지 않는다. 결과는 이벤트별로 events.appearance에 저장하고 S-01 dispatch.appearance_updated로 보낸다. 요청할 이벤트가 없으면 호출하지 않고 appearance_status는 null이다.

같은 묶음에 새 이벤트가 생기면 관제에 event.created를 보내 묶음에 표시하고, 관제 요원이 그 이벤트를 따로 판단한다. 이미 확정된 출동에 이벤트를 추가하는 기능은 없다. 같은 이벤트의 중복 출동이 생기지 않도록 출동 확정과 배치의 상태 전이를 트랜잭션으로 보호한다.

## 8.1 출동 요원 앱 푸시(P-01)

출동 요원 앱은 로그인 후 PUT /devices/push-token에 {"push_token":"…"}을 보내 기기 토큰을 등록하고(DB operators.push_token), 로그아웃할 때 DELETE로 지운다(204). 백엔드는 출동 알림(dispatch.sent)만 푸시로 보내며 내용은 dispatch_id와 짧은 문구로 최소화한다. 앱은 푸시를 받으면 D-03·E-02로 상세를 조회하고, 열려 있는 동안 S-01로 인상착의 갱신과 완료 상태를 받는다. 토큰이 없으면 앱 안 SSE로만 받는다. 일정이 부족하면 SSE를 먼저 구현하고 푸시는 나중에 붙인다(12/05 멘토링). 푸시 서비스(FCM 등)는 추후 확정한다.

# 9. 인증·권한

인증 기능의 적용 시점과 출동 요원 로그인 방식은 미정이다. A-01은 login_id, password를 받고 {user_id, name, role}과 HttpOnly 세션 쿠키를 반환한다. 입력이 일치하지 않으면 401이다. 비밀번호 검증에는 서버의 password_hash를 쓴다.

A-02는 세션을 지우고 204를 반환하고, A-03은 로그인 사용자의 user_id, name, role을 반환한다.

A-04 POST /auth/session/renew는 사용 중인 유효한 세션을 연장한다(12/08 강찬식 개정 요청, 경로·응답 코드는 협의용 제안). 세션이 유효하면 정책 범위에서 만료 시각을 늘리고 204를 반환하며, 쿠키 만료 시각도 바꿔야 하면 응답에서 쿠키를 다시 설정한다. 만료·폐기된 세션은 401이고 웹·앱은 재로그인을 안내한다. 관제 웹은 대시보드에서 영상을 보는 동안 키보드·마우스 입력이 없어도 주기적으로 호출하고, 출동 요원 앱은 사용하는 동안 호출한다. 새로고침하면 A-03으로 사용자와 역할을 복원한다. 유휴 만료·최대 수명(근무 교대 단위 권장)·갱신 주기·브라우저 재실행 후 유지 여부는 3.27에서 정하고, 출동 요원 앱은 HttpOnly 쿠키 대신 다른 인증 수단이 필요할 수 있어 앱 로그인 방식(3.31)과 함께 정한다.

관제는 C/R/E, D-01/D-02, L-01/L-02에 접근한다. 출동 요원은 본인에게 배치된 출동에 묶인 이벤트의 E-02, 본인 D-03/D-04, P-01, 관련 출동 SSE(dispatch.sent, dispatch.appearance_updated, dispatch.completed)에 접근한다. E-03/E-04는 관제 권한이다. S-02는 관제 권한이다. H-01 GET /health는 인증 없이 200 {"status":"ok"}를 반환하며 컨테이너 헬스체크와 배포 확인에 쓴다. 응답에 버전·내부 상태는 넣지 않는다(12/11). SSE와 영상 video 요청에도 세션을 적용하고, 로그아웃·세션 만료 때 S-01·S-02 연결을 끊는다. 재연결 때 세션과 역할을 다시 확인한다.

# 10. 내부 연동

## 10.1 엔진과 MQTT

| **토픽**                    | **전달 규칙**                                                                                                  |
|-----------------------------|----------------------------------------------------------------------------------------------------------------|
| cctv/{camera_id}/detections | QoS 0. 프레임을 (camera_id, engine_run_id, frame_seq)로 식별한다. 정상 무검출은 objects=\[\]다.                |
| cctv/{camera_id}/events     | QoS 1. event_id의 last_seq보다 큰 값만 반영한다. start가 유실돼도 이벤트를 만들고 이미 종료한 상태를 유지한다. |
| cctv/{camera_id}/status     | QoS 1·retain. 카메라 수신·재연결·엔진 종료 및 설정 반영 상태.                                                  |
| cctv/{camera_id}/config/roi | 백엔드 → 엔진. QoS 1·retain. 검증한 전체 설정을 발행한다.                                                      |

같은 event_id의 메시지는 seq 순서로 반영한다. 엔진의 offline을 확인하면 진행 중인 이벤트를 engine_offline으로 닫고, 카메라에서 마지막으로 받은 detections.ts(없으면 마지막 events.ts)와 그 이벤트의 마지막 events.ts 중 큰 값을 종료 시각으로 쓴다. 그 뒤 엔진의 end가 오면 덮어쓰고 start·update는 반영하지 않는다(MQTT 4.3, 12/10). RTSP 재연결 상태는 카메라 상태로 알린다.

## 10.2 VLM 즉시 판정·구간 판정·인상착의

요청·응답 필드와 오류는 VLM 입출력 명세 v0.8을 따른다. 아래는 백엔드 처리와 웹 API에 필요한 범위의 요약이다.

| **단계**            | **호출 단위**                                         | **입력과 결과**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
|---------------------|-------------------------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| quick 즉시 판정     | event_id, 모든 이벤트                                 | start 시점의 근거 프레임 한 장과 대상 bbox, frame_objects, is_ir를 전달한다. 응답 is_person, confidence, summary(40자 이내)를 받아 quick_status를 PERSON 또는 NOT_PERSON으로 기록하고 events.quick_result에 저장한다. NOT_PERSON이면 priority를 LOW로 낮춘다.                                                                                                                                                                                                                                                                           |
| clip 구간 판정      | event_id, attempt, reason. 배회·쓰러짐 이벤트만       | camera_id, 구간 시각 clip {start_ts, end_ts}, 프레임 시각별 대상 bbox(frames\[\]의 ts·objects, 이미지 없음)와 대상 정보(type, track_id, entered_at, started_at, rule), is_ir를 전달한다. 영상은 VLM이 수집 MediaMTX에서 Playback /get으로 직접 받는다(12/07 결정). summary, description, action, is_false_positive, reasons, appearance, dispatch_needed, confidence, timeline, needs_more_frames를 받아 events.clip_result에 저장한다. 배회는 ROI 안 행동 묘사, 쓰러짐은 실제 쓰러짐 검증이다(쓰러짐이 아니면 is_false_positive=true). |
| appearance 인상착의 | dispatch_id, 인상착의가 없는 이벤트 목록(targets\[\]) | 출동 확정된 침입·이탈 이벤트만. 이벤트별로 구간 판정과 같은 규칙으로 만든 구간 시각과 대상 정보를 전달하고, 영상은 VLM이 Playback /get으로 직접 받는다. targets\[\]: {event_id, appearance}를 받는다.                                                                                                                                                                                                                                                                                                                                   |

유형별 호출. 선별 점수는 쓰지 않는다(12/05 멘토링). 백엔드는 이벤트를 저장해 먼저 화면에 표시하고, 모든 이벤트에 즉시 판정을, 배회·쓰러짐 이벤트에는 즉시 판정 결과와 관계없이 구간 판정을 호출한다. 침입·이탈은 구간 판정을 하지 않는다. events.vlm_input에는 요청에 쓴 근거 프레임 참조와 대상 박스를 기록한다. start 또는 근거 프레임이 없으면 quick_status=SKIPPED다. 호출 오류와 시간 초과는 FAILED·TIMEOUT으로 기록한다. NOT_PERSON은 그 이벤트의 오탐 의심으로 표시한다.

예를 들어 정문 카메라가 표지판을 사람으로 탐지해 이벤트를 만들면, 백엔드는 이벤트 발생 당시 프레임 한 장과 표지판을 가리킨 bbox로 즉시 판정을 요청한다. VLM이 대상이 사람이 아니라고 판단하면 그 event_id만 NOT_PERSON으로 갱신한다. 즉시 판정은 녹화 반영을 기다리지 않는다.

구간 판정 범위(C안). 배회·쓰러짐 이벤트 단위로 다음 구간을 쓴다. 10초·30초·N은 설정값이고 E7에서 조정한다(N 기본 3초, 녹화 반영 지연 최대 1초 + 여유 2초).

start = max(entered_at − 10초,

started_at − 30초)

end = started_at + N초

구간 판정은 end까지 녹화된 뒤 호출한다. 예: 쓰러짐 이벤트가 21:00:00 KST에 화면에 들어와 21:00:20에 쓰러짐 조건을 만족하면 구간은 20:59:50 ~ 21:00:23 KST다. 배회처럼 21:00:00에 들어와 60초 체류로 21:01:00에 만족하면 시작점 상한이 적용돼 21:00:30 ~ 21:01:03 KST다.

재판단. 기본은 끈다(12/05 멘토링). 설정으로 켜면 confidence가 기준보다 낮거나 needs_more_frames=true일 때 구간 끝을 10초 늘려 다시 호출한다(reason=retry, 최대 2회 제안). 꺼진 상태에서는 attempt=1, reason=initial만 쓴다. 결과는 (event_id, attempt)로 식별해 events.clip_result에 저장하고(재판단을 켜면 시도별 배열), 이전 시도의 늦은 응답은 그 시도에 기록하고 최신 상태를 유지한다.

결과 반영. 즉시 판정이 NOT_PERSON이면 priority를 LOW로 낮추고, 구간 판정 결과가 오면 그 결과가 우선해 is_false_positive가 true면 LOW, false면 NORMAL로 정한다. 바뀔 때마다 events.priority에 저장하고 S-01 event.updated로 알린다. dispatch_needed는 권고이며 출동 결정은 관제 요원이 한다. 인상착의 결과는 8장을 따른다.

AWS 배포에서는 백엔드가 팀 GPU 서버의 VLM을 WireGuard 터널 안 HTTP로 호출한다(포트 8000, 주소는 .env에서 읽음, 인프라 구성도 5장). VLM은 근거 프레임을 같은 서버에서 로컬로 읽고, 웹 표시용은 S3 presigned URL(7.2 snapshot)로 준다(12/08).

## 10.3 MediaMTX Playback

Playback 주소(로컬은 http://mediamtx:9996, AWS 배포는 팀 GPU 서버 수집 MediaMTX의 터널 주소:9996. 주소·Playback 계정은 .env에서 읽음)에 DB cameras.stream_path를 path로 보낸다. /list로 요청 시작·끝과 구간 안의 공백을 확인한다. 아직 늦게 반영되는 구간은 0.5~1초 간격으로 제한 시간까지 다시 조회한다(녹화 반영 지연 최대 1초, 11/29 측정). 관제 영상은 재생 가능한 연속 구간별로 /get을 호출한다. VLM 구간 판정의 입력은 10.2의 C안 구간이다. 백엔드는 /list로 녹화 반영만 확인한 뒤 구간 시각을 VLM에 보내고, VLM이 같은 /get을 직접 호출한다(path = cameras.stream_path = camera_id, 12/07·12/08 결정). 지속 공백으로 입력을 만들 수 없거나 시간 제한을 넘기면 그 시도의 FAILED 또는 TIMEOUT을 기록한다. /get에는 RFC3339 start와 초 단위 duration을 전달한다. start는 엔진 ts에 카메라별 시간축 보정값(cam1 +540ms, 5.1 12/14 판정)을 더한 시각이고, 보정은 백엔드 한 곳에서 한다. VLM 구간 판정에 구간 시각을 보낼 때도 보정한 /get 시각을 함께 보낸다(VLM 입출력 명세 반영 필요, 12/16 결정). 영상 조회 기간은 5일이고(12/17, 기존 1일, 이슈 #198), 팀 GPU 서버가 꺼진 동안(매일 18시 이후)은 Playback을 쓸 수 없으므로 끝난 이벤트는 S3 이벤트 클립(7.4)으로 본다. Playback은 mediamtx.yml에서 playback: yes로 켠다. 참고: https://mediamtx.org/docs/features/playback

다음은 위 쓰러짐 예시의 VLM 구간(20:59:50 ~ 21:00:23 KST, 33초)을 요청하는 예다. +09:00 오프셋을 URL 인코딩한다.

GET /get?path=cam2&start=2026-12-02T20%3A59%3A50%2B09%3A00&duration=33&format=mp4

# 11. 요구사항 추적

RQ 번호는 요구사항 정의서 v1.4(12/03) 기준이다. 12/05 멘토링 변경은 요구사항 정의서 v1.4에서 반영할 예정이다.

| **범위**                          | **구현·확인 위치**                                                                                                                 |
|-----------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| RQ-STR-1~4, RQ-AI-1·2             | 가상 카메라 송출, 테스트 카메라 연결(RQ-STR-2), 분배·녹화, 엔진 수신·시각. C-01/C-02, E-04, 영상 스트림 명세서.                    |
| RQ-AI-3~5, RQ-EVT-1~6, RQ-DET-1·2 | 탐지·검출·ROI·이벤트 판정(쓰러짐 fall, 화면 전체 ROI 포함). E-03, R-01/R-02, 엔진·이벤트 규격.                                     |
| RQ-VLM-1~4                        | 상황 설명, 2차 판정(오탐 의심·쓰러짐 검증), 판정 결과 저장, 재판단(기본 끔). E-02 clip_assessment·quick, S-01 event.updated, 10.2. |
| RQ-RSP-1·3, RQ-BE-1               | 출동 알림, 모바일 앱 확인(푸시 + SSE), 이벤트 저장. D-01~04, P-01, S-01 dispatch.\*, 8.1, 10.1.                                    |
| RQ-BE-3·4, RQ-WEB-1~5, RQ-NF-1~3  | 이벤트 조회·화면·인증·정합·재연결. E-01~04, C-01/C-02, S-01·S-02(실시간 bbox), A-01~04(로그인 유지).                               |
| RQ-VLM-5, RQ-RSP-2·5, RQ-NF-4~6   | 보안·개인정보·배포, 확인 목록 우선순위(RQ-VLM-5), 자동 배치(RQ-RSP-2), 완료 보고(RQ-RSP-5). 8~10장.                                |
| RQ-VLM-6                          | VLM 유형별 호출(선별 점수 삭제, 12/05 멘토링). 10.2 유형별 호출, events.vlm_input.                                                 |
| RQ-RSP-4                          | 출동 시 인상착의(침입·이탈만 인상착의 단계, 배회·쓰러짐은 구간 판정 결과). 8장 인상착의, D-03, S-01 dispatch.appearance_updated.   |
| RQ-BE-2                           | 사건 묶음 → 관제 웹의 묶음 표시(서버 저장 없음, 기준 30초·웹 설정값). E-01, 7.1.                                                   |
| RQ-DET-2                          | 오탐 분석. L-01·L-02 관제 라벨(테스트 카메라 오탐 객체 수집, VLM 평가 정답, 처리 중 선택 입력·사후 일괄 입력), 7.5.                |

# 12. 미확정 항목

- 최초 엔진 로컬 ROI 설정을 웹 편집 초기값에 넣는 방식, 출동 요원 앱 인증 방식과 푸시 서비스(FCM 등), 관제 웹 묶음 기준 시간(현재 30초, 테스트 영상으로 조정)

- 테스트 카메라 스트림 실제 규격(1920x1080·15fps·GOP 15, has_b_frames, High Profile WHEP 재생), 녹화 시간축과 공백 처리 검증, B안 채택 여부(영상 스트림 명세서 v0.6 4.1)

- 재판단을 켤 때의 confidence 기준값, VLM 타임아웃, 발송 작업 중단 후 PROCESSING 복구 방식. S-02 전송 주기·박스 숨김 시간·화면 지연 보정값(5.5·5.7에서 실측), A-04 세션 정책(유휴 만료·최대 수명·갱신 주기·브라우저 재실행 후 유지, 앱 인증 수단)

- 인상착의 형식(자유 문장 / 항목별 구조), VLM 설계·실험 계획 9장 \#9

- 오탐 객체 종류(false_positive_type) 목록은 테스트 카메라 운영 후 조정. 근거 프레임 S3 보관은 cam1 7일·cam2 30일로 정함(12/08, 인프라 구성도 3.4·6장 \#12, 멘토 컨펌 때 함께 확인)

- WebRTC Nginx 경로와 AWS에서의 연결 시험, 운영 시 검출 보관 기간(DB는 PostgreSQL·RDS 단일 AZ로 확정, 12/07·12/08, 인프라 구성도 v0.9 보완). 실물 카메라(cam2~cam4)의 시간축 보정값은 카메라별로 측정해 백엔드 설정으로 둔다(5.1 추가 측정)

# 13. 변경 이력

| **날짜**   | **버전**  | **내용**                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
|------------|-----------|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| 2026-11-30 | v0.5      | 최초 탐지 직후 알림, VLM 선별·단계별 판정, 확인 목록 우선순위                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| 2026-12-02 | v0.6      | DB v0.6의 사건·이벤트 구분, 사람별 즉시 판정과 사건별 구간 판정, 사건 단위 출동·SSE, 영상 조회 기간 1일 반영 (강찬식, docx)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| 2026-12-03 | v0.6 보완 | Google 문서로 옮기며 12/03 결정 반영(윤수연): 10.2 구간 판정 범위를 −5초/+10초에서 C안으로 변경, 요청 targets\[\]와 시도 사유(initial·retry·new_target, ClipAttemptReason 추가), 응답을 사건 공통 필드와 대상별 targets\[\](action·is_false_positive·reasons·appearance)로 정리(E-02 clip_assessment), 즉시 판정 summary·confidence 추가(E-02 events\[\].quick), 인상착의 단계와 S-01 dispatch.appearance_updated 추가(AppearanceStatus, 8장, D-01·D-03, 9장 권한), 우선순위를 incidents.priority 저장값으로 명시(2.4, E-01, 10.2), trigger_frame_is_ir 제안 삭제하고 카메라 등록 is_ir 사용(모드 고정 운용, 5장·10.2), 테스트 카메라 ID를 ip-cam1에서 cam2로 변경(1.1, 5장, 10.3), E-01 summary 추가, 11장 RQ-VLM-6, RQ-RSP-4, RQ-BE-2 추가, 기준 문서 버전 명시. 관제 라벨(오탐 기록, MQTT 규격서 6.2 \#10) 추가: 2.4 OperatorLabel·FalsePositiveType, 3장·7.5 L-01·L-02, E-02 events\[\].operator_label, S-01 incident.updated, 9장 권한, 11장 RQ-DET-2, 12장 미확정. 관제 라벨 입력 시점(출동 처리 중 선택 입력, 일과 중 미입력 대상 일괄 입력, cam2 포함, 12/03 멘토 컨펌)과 L-02 label=none 필터 추가(3장, 7.5, 11장). RQ ID를 소분류 체계(RQ-VLM-1 등)로 변경(요구사항 정의서 v1.3, 12/03)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| 2026-12-06 | v0.7      | (윤수연) 12/05 2회차 멘토링 반영. 관제·VLM·관제 판단 기준을 incident_id에서 event_id로 변경(E-01~04·L-01 경로를 /events로, S-01을 GET /stream과 event.created·updated·reviewed로). 사건 묶음·종료 유예 삭제, 같은 카메라의 겹친 이벤트는 관제 웹이 묶어 표시(기준 시간 추후 확정). D-01을 event_ids 다중 출동으로(dispatch_id 발급, ALREADY_DISPATCHED), D-02 메모 삭제, D-03·D-04·dispatch.\* 키를 dispatch_id로. 출동 요원 모바일 앱 푸시(8.1, P-01 기기 토큰 등록). 10.2 선별 점수 삭제·유형별 호출(즉시 판정은 모든 이벤트, 구간 판정은 배회·쓰러짐, 인상착의는 출동 확정된 침입·이탈), 구간 범위를 이벤트 단위로, 재판단 기본 끔·new_target 삭제, 우선순위를 이벤트별로. EventType에 fall, R-01 화면 전체 ROI 기본 등록, R-02 dwell_ms 10초~10분 검증. 11장·12장 갱신. 인프라 항목(10.3 Playback 경로, 클립 S3)은 멘토 컨펌 후 반영                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| 2026-12-08 | v0.7 보완 | (윤수연) 12/07·12/08 결정 반영: 10.2 clip·appearance는 backend가 camera_id·구간 시각(clip)·프레임 시각별 대상 bbox만 보내고 VLM이 Playback /get으로 영상을 직접 받음, 10.3 VLM도 같은 /get 호출(path = camera_id). 참조 버전 갱신(VLM 입출력 명세 v0.8). 12/08 인프라 반영(인프라 구성도 v0.9 보완): 7.2 E-02에 snapshot {ts, url}(S3 presigned URL, 업로드 전 403·404는 다시 불러옴)과 clip.url 추가, 7.4 E-04 이벤트 클립 S3 업로드(7일, 12/08 채택)와 팀 GPU 서버가 꺼졌을 때의 502, 7.5 L-02 snapshot 형식, 10.2 VLM 호출 주소(.env)·근거 프레임 공유, 10.3 Playback 주소(터널)·18시 이후 처리, 12장 근거 프레임 보관(cam1 7일·cam2 30일)·DB 제품 확정 반영. 12/08 강찬식 개정 요청 반영: S-02 실시간 검출 SSE 신설(4.1), E-02 snapshot에 track_id·bbox, E-03을 이벤트 대상 한 명으로 축소하고 원본 만료 뒤에는 events.target_track 사용, A-04 로그인 유지(9장), 12장 실측·세션 정책 항목. RDS 단일 AZ(12/08). 12/09 강찬식 개정 요청 반영(윤수연): E-01 항목에 track_id·reviewed_at·dispatch_needed·operator_label 추가와 label 필터·review_status 반복 조회(7.1), 목록 필터의 반복 키 OR·다른 키 AND 규칙(2.3), S-01 event.created에 track_id와 S-02 대상 강조 규칙(4장·4.1), 12장 강조 종료 시점. DB 컬럼 변경 없음. 카메라 ID 재배정 요청은 보류(12/09). 12/10 화면 설계서 v0.5 검토 반영(윤수연): S-01 대상 강조는 이벤트 종료 시 해제(4장, 12장 미확정 해소), S-02 신뢰도는 보내지 않음(4.1), E-01 include_total·total_count(2.3, 7.1), D-02를 POST /events/reject 일괄·원자 처리로 변경(3장, 8장), 라벨 일괄 입력 대기열은 E-01 사용(3장, 7.5, L-02는 내보내기·평가용). 12/10 백엔드 구현 착수 결정 반영: R-01 저장 전 rois는 시드로 만든 roi-full만 있음(6장), dispatch_id는 UUID v4 문자열(2.1). 12/11: H-01 GET /health 추가(3장·9장, 백엔드 컨테이너 헬스체크용), 관제 웹 묶음 기준을 발생 시각 차이 30초로 기재(1장·7.1·11장·12장, 화면 설계서 v0.7), min_conf를 R-01·R-02에서 빼고 백엔드 서버 설정값으로 발행(6장). 12/12: S-02는 엔진 offline이면 그 카메라에 objects 빈 목록을 보냄(4.1), 공통 오류 코드 NOT_FOUND(404, 없는 경로)·METHOD_NOT_ALLOWED(405)·INTERNAL_ERROR(500)를 2.3 오류 표에 추가(WBS 3.15 백엔드 구현 기준). 12/14: C-01 webrtc_url은 기준 주소 미설정 시 null(5장, 관제 웹 PR #135). 12/15: E-02 1차 구현 범위(clip·snapshot·assignee null, 7.2, PR #170). S-02의 track_id null 검출은 화면에 그리지 않음(4.1), 박스 번호 라벨("대상 #n" / "#n")은 표시하지 않고 강조는 색으로만 함(4.1, 화면 설계서 3.1). 12/16: 녹화 시간축 보정(cam1 −540ms, 5.1)은 백엔드가 E-04·Playback 요청 때 적용하고, 관제 웹은 segments 시작 시각 + currentTime으로 계산(7.3·7.4·10.3·12장, PR #184 리뷰). 12/17: 라벨 저장 시 근거 프레임을 S3 training/으로 복사하고 자동 삭제에서 제외(7.5 L-01), W-05 대기열 1차는 라벨 없는 이벤트 전체(7.5), 녹화·검출 보관 5일로 통일(7.3·10.3) |
