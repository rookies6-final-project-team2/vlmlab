# VLM 입출력 명세

VLM 기반 영상 관제 솔루션 · 2조 · v0.8 초안 · 2026-12-07

## 1. 목적과 범위

백엔드와 VLM 서버 사이의 요청·응답만 정의한다. 모델 입력 구성, 모델 선택, 서빙, 합격선과 실험은 「VLM 설계·실험 계획」에서 다룬다.

- 기준 문서: MQTT 메시지 규격서 v0.9(이름·시각·좌표·이벤트 필드), API 설계서 v0.7 10.2절, 시스템 구성도 v0.9, DB 설계서 v0.7, 사람 탐지 모델 인터페이스 명세서 v0.9(이후 탐지 명세), 이벤트 판정 정의서 v0.9, 영상 스트림 명세서 v0.6.

- 이름·단위는 MQTT 규격서 v0.9 1장(데이터 사전)을 따른다(원칙 ⑤). API 설계서 v0.7도 같은 snake_case 이름을 쓴다. 이름 규칙의 최종 확정은 MQTT 규격서 6.1 D1(11/27 회의)을 따른다.

- 표의 구분 열에서 "기준"은 API 설계서 또는 MQTT 규격서에 이미 있는 내용이고, "제안"은 VLM 파트가 추가를 요청하는 내용이다. 제안은 협의 전에는 확정이 아니다.

- 모르는 값은 "미정" 또는 "확인 필요"로 표시한다. 이 문서는 초안이다.

### 연동 범위와 담당

| **처리 단계** | **담당 파트** | **전달 데이터와 책임** |
|---|---|---|
| 이벤트 판정 | AI 엔진 | 추적 결과와 ROI 규칙으로 침입·배회·이탈·쓰러짐(fall)을 판정해 cctv/{camera_id}/events로 발행한다. start 메시지에 event_id, type, camera_id, roi_id, track_id, started_at, bbox, conf, rule, snapshot, frame_objects가 있다(MQTT 규격서 v0.9 3.2). 쓰러짐은 카메라마다 등록한 화면 전체 ROI에 규칙을 붙여 판정한다(이벤트 판정 정의서) |
| 구간 영상과 프레임 | 백엔드·VLM | 두 구간을 구분한다. ① 재생용(화면 표시): 이벤트(사람)별로 entered_at − 10초 ~ (ended_at 또는 started_at) + 10초 구간 영상을 MediaMTX Playback API에서 받는다(MQTT 규격서 v0.9 3.2, 11/25 결정). ② VLM 구간 판정용: 배회·쓰러짐 이벤트별로 max(entered_at − 10초, started_at − 30초) ~ started_at + N초를 쓴다(2장, 영상 스트림 명세서 v0.6 6.2절). 구간 판정용 프레임은 VLM이 같은 GPU 서버의 수집 MediaMTX 녹화본에서 직접 뽑고, 백엔드는 녹화 반영을 확인(MediaMTX /list)한 뒤 카메라·구간 시각과 대상 정보만 보낸다(12/07 결정, 7장). 프레임별 bbox 출처는 7장 |
| 판정 요청 | 백엔드 | 모든 이벤트에 즉시 판정을 호출하고, 배회·쓰러짐 이벤트는 구간 판정도 호출한다(2.1). 점수로 호출 대상을 고르지 않는다(12/05 멘토링). 출동이 확정되면 그 출동에 묶인 이벤트 중 인상착의가 없는 이벤트(침입·이탈)만 모아 인상착의 단계를 한 번 호출한다. 응답은 단계별로 저장한다 |
| 2차 판정 | VLM | 단계별 결과를 JSON으로 돌려준다. 즉시 판정은 이벤트의 사람 여부, 구간 판정은 이벤트의 상황 설명·행동·오탐 의심·인상착의(배회는 ROI 안에서 한 행동 묘사, 쓰러짐은 실제로 쓰러졌는지 검증), 인상착의 단계는 이벤트별 인상착의만 |
| 출동 결정 | 관제 요원 | 관제 요원 알림은 VLM과 상관없이 이벤트 생성 직후에 보낸다. VLM 결과는 도착하면 덧붙인다. 즉시 판정이 사람 아님이거나 구간 판정이 오탐 의심(쓰러짐 아님 포함)이면 이벤트에 오탐 의심을 표시하고 우선순위를 낮추며, 목록에는 남긴다. 구간 판정 결과가 있으면 즉시 판정보다 우선한다. 관제는 이벤트 단위이고, 같은 카메라에서 일정 시간 안에 겹친 이벤트는 브라우저에서 묶어 보여 준다(묶음 기준 시간은 추후 확정). 관제 요원은 이벤트 여러 개를 골라 한 번에 출동시킬 수 있고, 출동 요원 1명은 백엔드가 자동 배치한다 |
| 표시 | 웹·모바일 | 백엔드가 SSE·알림으로 전달한 VLM 결과를 보여준다 |

## 2. 호출 개요

| **항목** | **내용** | **구분** |
|---|---|---|
| 방향 | backend → VLM 서버 | 기준 |
| 방식 | HTTP. 엔드포인트 이름(POST /vlm/judge)은 예시이고 확정이 아니다 | 기준 |
| 응답 | 요청 한 번에 판정 JSON 한 번을 돌려준다(동기 응답으로 가정, 확인 필요) | 제안 |
| 호출 시점 | 관제 요원 알림과 별개로 비동기 호출한다. 즉시 판정은 모든 이벤트에 start 수신 직후 snapshot으로 호출한다. 구간 판정은 배회·쓰러짐 이벤트에만, 구간 끝(started_at + N초, N 기본 3초)까지 녹화된 뒤 호출한다. 즉시 판정 결과와 상관없이 진행한다(사람 아님이어도 진행). 구간 시작은 max(entered_at − 10초, started_at − 30초)다. 인상착의는 출동이 확정된 이벤트 중 인상착의가 없는 이벤트(침입·이탈)만 모아 출동 1건당 한 번 호출한다. 구간 판정·인상착의는 백엔드가 MediaMTX /list로 구간이 녹화에 반영됐는지 확인한 뒤 호출하고, VLM이 같은 GPU 서버의 수집 MediaMTX 녹화본에서 프레임을 직접 뽑는다(12/07 결정) | 기준(12/05 멘토링) |
| 재판단 | 기본은 끈다(12/05 멘토링: 중요도가 낮은 옵션). 설정으로 켜면 구간 판정에서만 한다. confidence가 기준보다 낮거나 needs_more_frames가 true면 백엔드가 구간 끝을 10초 늘리고 attempt를 올려 다시 호출한다(reason=retry, 최대 횟수는 설정값). 끈 상태에서는 attempt가 항상 1이다 | 기준 |
| 단계 상태 | 백엔드는 즉시·구간·인상착의 단계마다 상태를 따로 기록한다(예: 대기, 진행, 완료, 실패, 시간 초과, SKIPPED). 값 이름은 API·DB 설계서에서 정한다 | 제안 |
| 실패 처리 | 단계가 실패해도 알림과 목록에는 영향이 없고, 그 단계의 상태만 실패로 남는다 | 기준 |

### 2.1 유형별 적용

VLM 호출 대상은 이벤트 유형으로 정한다. 점수 선별은 쓰지 않는다(12/05 멘토링: 애매함을 정한 근거가 없고, 높은 점수로 생긴 오탐은 VLM을 거치지 않는 문제가 있음). 즉시 판정은 모든 이벤트에, 구간 판정은 앞뒤 맥락이 필요한 배회·쓰러짐에만 적용한다. 즉시 판정은 구간 판정과 처리를 나눠 대기 시간을 줄인다(약 3.3초 → 0.33초로 추정, 12/05 멘토링. 분리 방식과 실측은 VLM 설계·실험 계획 v0.9 6.1절·E4).

| **유형** | **즉시 판정** | **구간 판정** | **인상착의(출동 시)** |
|---|---|---|---|
| intrusion(침입) | O | X | 출동 확정 후 인상착의 단계로 생성 |
| leaving(이탈) | O | X | 출동 확정 후 인상착의 단계로 생성 |
| loitering(배회) | O | O: ROI 안에서 한 행동 묘사(요약 생성용) | 구간 판정 결과 사용 |
| fall(쓰러짐) | O | O: 실제로 쓰러졌는지 검증, 아니면 오탐 의심 | 구간 판정 결과 사용 |

## 3. 요청

API 설계서는 필수 여부를 따로 적지 않았다. 아래 필수 열은 VLM 파트의 제안이다.

| **필드** | **타입** | **필수** | **설명** | **구분** |
|---|---|---|---|---|
| event_id | string | 예 | 이벤트 ID, UUID v4 (MQTT 1.1). quick·clip은 이벤트 1건 단위다. appearance는 출동 1건에 묶인 여러 이벤트를 targets\[\].event_id로 보낸다 | 기준 |
| type | string | 예 | intrusion(침입), loitering(배회), leaving(이탈), fall(쓰러짐) (MQTT 1.4). appearance는 targets\[\].type | 기준 |
| is_ir | boolean | 예 | 적외선(야간) 영상 여부. 카메라 설정 값(API 설계서 C-01 is_ir)을 백엔드가 넣는다(11/30) | 기준 |
| attempt | integer | 예 | 판정 시도 번호. 처음은 1. 재판단(retry)을 켰을 때만 clip에서 증가하고 사유 reason(initial \| retry)을 함께 보낸다. 재판단을 끈 기본 상태와 quick·appearance는 항상 1 | 기준 |
| stage | string | 예 | 판정 단계. quick(즉시) \| clip(구간) \| appearance(인상착의). quick·clip은 이벤트 단위, appearance는 출동 단위(여러 이벤트) | 제안 |
| frames | array | 예 | 시간순 프레임 목록. quick은 snapshot 1장(image 포함). clip·appearance는 image 없이 ts·objects만 보내고, VLM이 그 시각의 프레임을 수집 MediaMTX 녹화본에서 Playback API(/get)로 받아 직접 뽑는다(12/07 결정, 7장). 구간은 clip은 2장 호출 시점의 규칙, appearance는 이벤트마다 같은 규칙으로 만든 구간(침입·이탈은 구간 판정이 없으므로 새로 만듦) | 기준 |
| frames\[\].ts | integer | 예 | 프레임 시각, epoch ms UTC (MQTT 1.2) | 기준 |
| frames\[\].image | string | quick만 예 | quick의 snapshot 이미지. base64 JPEG와 이미지 경로 중 무엇으로 할지는 snapshot 공유 방식과 함께 정한다(7장). clip·appearance는 보내지 않는다 | 기준 |
| frames\[\].objects | array | 예 | 프레임 안 사람 검출 목록. 없으면 빈 배열 | 기준 |
| objects\[\].track_id | integer | 예 | 사람 추적 ID (MQTT 1.1) | 기준 |
| objects\[\].bbox | number\[4\] | 예 | \[x1, y1, x2, y2\], 프레임 크기 대비 0~1 정규화, 원점 왼쪽 위 (MQTT 1.3) | 기준 |
| started_at | integer | 예 | 판정 조건을 만족한 프레임의 시각, epoch ms (MQTT events start). clip은 entered_at도 함께 보낸다. appearance는 targets\[\].started_at과 targets\[\].entered_at | 제안 |
| track_id | integer | 예 | quick·clip의 대상 사람. MQTT 이벤트는 사람 1명 단위다(MQTT 3.2). 엔진 프로세스 안, 한 카메라 안에서만 유일하다(MQTT 1.1). appearance는 targets\[\].track_id로 여러 명을 보낸다. 프레임의 objects에서 이 값으로 대상을 찾는다 | 제안 |
| rule | object | 예 | 판정에 쓴 기준값 전부. MQTT events의 rule을 그대로 넘긴다(통제 시간대 schedule과 time zone schedule.tz 포함, 판정별 키는 이벤트 판정 정의서 v0.9 6장). DB events.rule과 같은 값. appearance는 targets\[\].rule | 제안 |
| snapshot | object | 아니오 | 판정 근거 프레임 {ts, path} (MQTT 3.2). 엔진 큐 초과나 SNAPSHOT_DIR 미설정 시 null | 제안 |
| frame_objects | array | 아니오 | 근거 프레임의 objects 전체 (MQTT 3.2). 대상 외 다른 사람까지 보기 위함 | 제안 |
| clip | object | clip·appearance는 예 | VLM이 녹화본을 읽을 구간 {start_ts, end_ts}(epoch ms, 구간은 2장 공식). 백엔드가 MediaMTX /list로 녹화 반영을 확인한 뒤 보낸다(12/07 결정). appearance는 targets\[\]마다 둔다 | 제안 |
| camera_id | string | clip·appearance는 예 | 카메라 ID (MQTT 1.1). clip·appearance에서 VLM이 읽을 MediaMTX 녹화 경로를 정한다(영상 스트림 명세서). 로그·추적에도 쓴다 | 제안 |
| frames\[\].frame_seq | integer | 아니오 | 엔진의 frame_seq와 같은 값(MQTT 1.1). timeline이 가리키는 프레임을 특정하고 DB 프레임 키와 대조할 때 쓴다. 형식은 프레임 키 합의 후 정한다 | 제안 |

appearance 요청은 event_id 대신 dispatch_id(출동 ID, 백엔드 발급)와 targets\[\]를 보낸다. targets\[\]의 각 항목은 event_id, type, track_id, entered_at, started_at, rule이다(제안). quick·clip 요청은 event_id 하나를 보낸다. 프레임 수 상한, 이미지 해상도, 요청 전체 크기 한도는 미정이다(7장). 한도를 정하면 초과 시 413 PAYLOAD_TOO_LARGE로 응답하는 것을 제안한다.

이미지 형식: 엔진 내부의 프레임은 원본 크기의 BGR 배열이고, 적외선(IR) 영상은 단일 채널 값을 3채널에 복제한다(탐지 명세 2장). VLM 요청의 이미지는 JPEG로 인코딩되며, IR 영상은 색 정보가 없다. 그래서 is_ir가 true이면 VLM은 색을 판단 근거로 쓰지 않는다.

### 요청 예시 (기준 필드만)

시각과 대상은 MQTT 규격서 v0.9 3.2의 events start 예시(2026-11-23 23:43:37.123 KST, 야간 침입)와 같다.

{

"event_id": "3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11",

"type": "intrusion",

"stage": "quick",

"is_ir": true,

"attempt": 1,

"frames": \[

{

"ts": 1795445017123,

"image": "\<base64 JPEG 또는 이미지 경로\>",

"objects": \[ { "track_id": 7, "bbox": \[0.4123, 0.3011, 0.4987, 0.882\] } \]

}

\]

}

## 4. 응답

| **필드** | **타입** | **설명** | **구분** |
|---|---|---|---|
| is_false_positive | boolean | clip 응답에서 돌려준다. VLM이 그 이벤트를 오탐으로 의심하는지. 쓰러짐은 실제로 쓰러진 상황이 아니면 true다. true이면 백엔드는 이벤트에 오탐 의심을 표시하고 우선순위를 낮춘다. clip 결과는 즉시 판정 결과보다 우선한다. 출동 여부는 관제 요원이 결정한다. 표시 값은 API 설계서에서 정한다 | 기준 |
| dispatch_needed | boolean | clip의 출동 권고. 출동 결정은 관제 요원이 하고, 출동 요원은 백엔드가 자동 배치한다 | 기준 |
| summary | string | 목록·알림용 한 줄 설명, 한국어. quick은 근거 프레임 1장에서 보이는 장면만 40자 이내로 쓰고, clip은 이벤트 구간의 흐름을 쓴다(길이 제한 미정). clip 결과가 오면 화면에서 clip의 summary로 바뀐다 | 기준 |
| description | string | 상세 상황 설명, 한국어 | 기준 |
| reasons | string\[\] | 판정 근거 목록 | 기준 |
| confidence | number | 0~1. 재판단을 켰을 때 기준보다 낮으면 백엔드가 재판단 | 기준 |
| is_person | boolean | quick 단계 전용. 근거 프레임의 대상이 사람인지. false이면 백엔드가 오탐 의심을 표시하고 우선순위를 낮춘다. 배회·쓰러짐은 false여도 구간 판정을 진행하고, 구간 판정 결과가 오면 그 결과가 우선한다 | 기준(12/05 멘토링) |
| appearance | 형식 미정 | 대상의 인상착의(옷차림, 소지품 등). clip은 이벤트의 인상착의를, appearance는 targets\[\] 안에 이벤트별로 돌려준다. 형식과 개인정보 범위는 VLM 설계·실험 계획에서 정한다 | 기준(형식 미정) |
| event_id, stage, attempt | string, integer | 요청값을 그대로 돌려준다(appearance는 dispatch_id). DB는 (event_id 또는 dispatch_id)·단계·시도 번호로 VLM 응답의 중복을 가린다 | 제안 |
| timeline\[\] | array | 판정 근거가 된 시간 순서의 관찰(ts, note). ts는 epoch ms | 제안 |
| needs_more_frames | boolean | 현재 프레임만으로 판단이 어려우면 true. 재판단을 켰을 때 재판단 호출의 신호로만 쓰고 결정은 백엔드가 한다 | 제안 |
| meta | object | model, prompt_version, latency_ms. 실험 결과를 추적하는 용도 | 제안 |

단계별 응답 필드(제안): quick은 event_id, is_person, confidence, summary. clip은 event_id와 summary, description, action, is_false_positive, reasons, appearance, dispatch_needed, confidence, timeline, needs_more_frames. action은 대상이 한 행동을 한 문장으로 쓴다(예: 출입구 앞을 오가며 안을 들여다봄). appearance는 dispatch_id와 targets\[\]: {event_id, appearance}. 모든 단계에서 stage, attempt, meta를 함께 돌려준다.

보장 규칙(제안): is_false_positive가 true이면 dispatch_needed는 false이다. 모델 출력이 이 규칙이나 JSON 규격을 어기면 VLM 서버가 검증해 재시도하고, 그래도 실패하면 오류로 응답한다.

### 응답 예시

{

"is_false_positive": false,

"dispatch_needed": true,

"summary": "야간에 한 사람이 출입문을 열고 매장 안으로 들어옴",

"description": "출입 통제 시간에 ... 이동함.",

"reasons": \["...", "..."\],

"confidence": 0.82

}



위 예시는 기준 필드만 담았다. 쓰러짐 이벤트의 clip 응답 예: {"event_id": "7b2e…", "stage": "clip", "attempt": 1, "summary": "한 사람이 매장 통로에서 넘어진 뒤 움직이지 않음", "action": "통로를 걷다가 앞으로 넘어져 바닥에 엎드려 있음", "is_false_positive": false, "dispatch_needed": true, "confidence": 0.84}

## 5. 시간과 좌표

- 시각은 epoch ms UTC, 좌표는 0~1 정규화이고 bbox는 \[x1, y1, x2, y2\], 원점 왼쪽 위다(MQTT 규격서 v0.9 1.2·1.3, API 설계서 2.2절과 같음). 탐지 명세 v0.9도 같은 표기를 쓴다.

- 프레임의 ts는 프레임이 찍힌 실제 시각이어야 한다. 시간 흐름이 VLM 판정의 핵심이기 때문이다. ts_source가 recv인 프레임의 ts는 근사값이다(MQTT 1.2).

- VLM 서버는 모델에 클립 안의 상대 초만 주고, 응답의 시각(timeline\[\].ts)은 같은 기준으로 다시 epoch ms로 바꿔 돌려준다. 변환 규칙은 VLM 설계·실험 계획 3장을 본다.

## 6. 오류

형식은 API 설계서 2.4절의 {error:{code,message}}를 따르는 것을 제안한다.

| **HTTP** | **code(제안)** | **상황** |
|---|---|---|
| 400 | INVALID_PARAMETER | 필수 필드 누락, bbox 범위 밖, ts 역전 |
| 413 | PAYLOAD_TOO_LARGE | 프레임 수·요청 크기 한도 초과(한도 미정) |
| 422 | OUTPUT_INVALID | 재시도 후에도 모델 출력이 JSON 규격에 맞지 않음 |
| 503 | MODEL_UNAVAILABLE | 모델 로딩 중(콜드 스타트) |
| 504 | TIMEOUT | 제한 시간 초과(값 미정) |

코드 이름은 대문자·밑줄 규칙을 따른다. 오류 응답 예시:

{

"error": {

"code": "INVALID_PARAMETER",

"message": "frames\[1\].ts가 이전 프레임보다 앞선다"

}

}

## 7. 합의가 필요한 항목 (모두 팀 논의 필요)

| **항목** | **내용** | **담당** |
|---|---|---|
| 프레임 출처 | 결정됨(12/07): clip·appearance 프레임은 VLM 서버가 같은 GPU 서버의 수집 MediaMTX 녹화본에서 직접 뽑는다. 녹화본은 MediaMTX Playback API(/get, path·start(RFC3339)·duration)로 받고, 녹화 파일을 직접 열지 않는다(backend의 /list와 같은 API·시각 기준, 구간이 녹화 파일 여러 개에 걸쳐도 이어서 받음, 녹화 폴더 마운트 불필요). 백엔드는 카메라·구간 시각과 대상 정보만 보내고, 녹화 반영 확인(MediaMTX /list)은 백엔드가 맡는다. 영상이 터널을 오가지 않아 지연과 송신 비용이 줄고 영상이 인터넷을 지나지 않는다(인프라 구성도 v0.9 검토 답변). 녹화본 프레임 시각과 detections 시각을 맞추는 문제는 아래 프레임별 bbox 출처 행 | 백엔드, VLM |
| 이미지 전달 방식 | clip·appearance는 이미지를 보내지 않는다(12/07, 프레임 출처 결정). quick의 snapshot 이미지를 base64 JPEG와 경로 중 무엇으로 할지만 남았고, snapshot 공유 방식 행과 함께 정한다 | 백엔드, VLM |
| 요청 필드 추가 | stage, started_at, track_id, rule, snapshot, frame_objects(필요 시 clip)를 요청에 넣을지. stage를 뺀 값은 모두 MQTT events start에 있는 값이다 | 백엔드 |
| 응답 저장 | 결정됨(12/06): quick 결과는 events.quick_result, clip 결과는 events(이벤트별, 재판단을 켜면 시도별), 인상착의는 events.appearance에 저장한다. 선별 점수를 쓰지 않으므로 events.vlm_input의 선별 값은 없앤다(DB 설계서 v0.7 반영 완료) | 백엔드, DB |
| 크기·시간 한도와 재판단 기준 | 프레임 수, 요청 크기, 제한 시간. 구간 판정의 N초·앞 여유 10초·시작점 상한 30초(E7에서 구간 길이를 집중 실험). 재판단은 기본 끔이며, 켤 때의 confidence 기준값·최대 횟수·1회당 늘릴 길이 | 백엔드, VLM |
| 엔드포인트와 포트 | 엔드포인트 이름, backend → VLM 포트와 보안그룹 | 백엔드, 인프라 |
| 이름 규칙·프레임 키 | MQTT 규격서 D1(snake_case를 API·DB에서도 쓸지), 이벤트 종류 표기는 MQTT 규격서 v0.9·탐지 명세 v0.9·API 설계서 v0.7·DB 설계서 v0.7 모두 intrusion·loitering·leaving·fall로 같음(12/06 fall 반영 완료). 프레임 키는 frame_seq(API 설계서 E-03은 ts로 매칭) | 엔진, 백엔드, DB |
| is_ir 출처·등록 | 결정됨(11/30): 카메라 설정 값(API 설계서 C-01 is_ir, DB cameras)을 백엔드가 요청에 넣는다. 테스트 카메라는 Day & Night 모드를 고정해 운용하고 그 모드를 등록한다(12/03, Auto는 범위 밖). MQTT 메시지에는 넣지 않으므로 데이터 사전 등록은 하지 않는다 | VLM, 엔진 |
| 프레임별 bbox 출처 | frames\[\].objects를 채울 탐지 결과의 출처. MQTT detections(QoS 0, 빠질 수 있음)를 DB에 얼마나 저장할지(MQTT 규격서 5장 DB 스키마), 샘플 프레임 ts와 탐지 ts를 어떤 허용 오차로 맞출지. 12/01 녹화본 시간축 검증이 실패하면(B안) 녹화본 프레임과 detections의 시각을 맞출 수 없으므로, 녹화본 프레임의 bbox는 재추론 결과를 쓰거나 snapshot·frame_objects만 쓴다(영상 스트림 명세서 6.1절) | 백엔드, DB, 엔진, VLM |
| snapshot 공유 방식 | AWS에서 엔진(gpu-server)과 백엔드(app-server)가 달라 공유 볼륨 경로만으로는 웹에서 볼 수 없음. VLM은 엔진과 같은 gpu-server에 있음. MQTT 규격서 6장이 11/27 회의 결정을 권고. 12/08 결정: 중간 발표 시연의 이벤트 카드는 snapshot 이미지 없이 표시하고, 웹 전달 방식은 인프라 구성도 수정 때 정한다 | 엔진, VLM, 인프라, 백엔드 |
| snapshot이 null일 때 | 엔진 큐 초과나 SNAPSHOT_DIR 미설정으로 snapshot·frame_objects가 없을 때(MQTT 4.3). quick은 호출하지 않고 SKIPPED로 기록하고, clip은 그대로 진행할지(추천) | 백엔드, VLM |
| 출동 결정 방식 | 정함: dispatch_needed는 권고이고, 관제 요원이 출동을 결정하고, 출동 요원은 백엔드가 자동 배치한다. 멘토 확인 완료(11/30). 관제 요원은 이벤트 여러 개를 골라 한 번에 출동시킬 수 있다(12/05) | 팀 전체, 멘토 |
| 인상착의 형식 | appearance 형식(자유 문장 / 항목별 구조)과 개인정보 범위(얼굴 특징 제외 등) | VLM, 백엔드, 웹 |

## 8. 통합 검증

구현 후 확인할 인수 조건이다. 정확도와 지연의 합격선 값은 VLM 설계·실험 계획 8.1절에서 정한다.

| **검증 대상** | **시험 방법 및 기대 결과** | **근거** |
|---|---|---|
| 요청 형식 | 필수 필드 누락, bbox 범위 밖, ts 역전 요청은 400, 정상 요청은 응답 스키마를 통과한다 | RQ-VLM-3 |
| 2차 판정 | 진짜 이벤트와 오탐 세트를 입력해 이벤트별 is_false_positive·action과 dispatch_needed를 확인하고, is_false_positive가 true이면 dispatch_needed가 false인지 본다. 쓰러짐은 실제 쓰러짐과 앉기·숙이기·눕기처럼 비슷한 자세를 섞어 넣는다 | RQ-VLM-2 |
| 상황 설명 | summary·description이 한국어이고 reasons와 timeline이 시간 순서대로 쓰였는지 본다 | RQ-VLM-1 |
| 시간 정합 | 프레임 ts와 응답 timeline\[\].ts를 대조하고 오차를 기록한다 | RQ-AI-2, RQ-NF-2 |
| 재판단 | 재판단을 끈 기본 설정에서는 attempt가 항상 1인지 본다. 켰을 때는 confidence가 낮거나 needs_more_frames가 true인 이벤트를 attempt 2(reason=retry)로 다시 호출하고, 응답의 attempt가 요청과 같은지 본다. quick·appearance는 재판단하지 않는지 본다 | RQ-VLM-4 |
| 실패 처리 | 503·504를 재현해 백엔드가 실패로 기록하고 이전 판정을 지우지 않는지, VLM 실패와 상관없이 알림이 이벤트 생성 직후 갔는지, 실패가 해당 단계 상태로만 남는지 본다 | RQ-VLM-1~4 |
| 유형별 호출 | 모든 유형의 이벤트에 즉시 판정이 호출되는지, 구간 판정은 배회·쓰러짐에만 호출되고 침입·이탈에는 호출되지 않는지 본다. 배회·쓰러짐은 즉시 판정이 사람 아님이어도 구간 판정이 호출되고, 구간 판정 결과가 오면 우선순위가 그 결과로 다시 계산되는지 본다 | RQ-VLM-2, RQ-VLM-6 |
| 출동 시 인상착의 | 침입·이탈 이벤트를 묶어 출동 확정하면 출동 알림이 먼저 가고, 인상착의가 없는 이벤트만 출동 1건당 한 번 요청되어 이벤트별로 저장된 뒤 출동 요원 앱에 갱신되는지 본다. 배회·쓰러짐은 구간 판정의 인상착의를 쓰고 다시 요청하지 않는지 본다 | RQ-VLM-1 |

※ RQ 번호는 요구사항 정의서 v1.4(12/03) 기준이다.

## 9. 변경 이력

| **날짜** | **버전** | **내용** |
|---|---|---|
| 2026-11-25 | v0.1 | 초안 |
| 2026-11-25 | v0.2 | MQTT 메시지 규격서 v0.6에 맞춤: 필드 이름 snake_case, 이벤트 종류(intrusion·loitering·leaving), event_id(UUID), started_at·track_id·rule·snapshot·frame_objects를 MQTT events start 기준으로 정리, 구간 공식(MQTT 3.2), 요청 예시를 MQTT 샘플 이벤트로 교체. 구간 영상 담당을 백엔드로 반영(11/25 결정). 열리지 않는 링크 삭제. 미확정 항목(호출 시점, bbox 출처, snapshot, is_ir, 중복 호출, 출동 결정 방식)을 7장에 팀 논의 필요로 표시. 5.1·5.2를 「5.1 VLM 설계·실험 계획」으로 합친 뒤 참조를 고침 |
| 2026-11-25 | v0.3 | 전체 재검토: 중복 설명(호출 시점, is_ir, 탐지 명세 표기 차이)을 7장 참조로 줄임, MQTT 1.1에 이미 정의된 track_id 범위 항목을 7장에서 삭제, 프레임·프레임별 bbox 준비 주체를 팀 논의 필요로 정정(구간 영상 요청만 백엔드로 결정됨), 자기 참조·근거 표기(RQ-NF-2)·참조 절 번호(8.1절) 수정, 오류 절 설명 축약 |
| 2026-11-26 | v0.4 | 출동 결정 주체를 관제 요원으로 반영(1·4·7장), VLM 오탐 이벤트는 관제 요원 확인 목록에서 제외(11/26 결정), 탐지 명세 v0.6 기준으로 표기 차이 항목 정리(5장, 7장 좌표·시각 표기 행 삭제, 6장 탐지 명세 오류 코드 참조 삭제), 12/01 실패 시 프레임별 bbox 출처 영향 추가(7장), 기준 문서 버전 갱신, API 설계서 v0.4 기준으로 이름 규칙·이벤트 종류 표기 정리, § 표기를 장/절로 변경, Google Docs 명명 규칙으로 전환 |
| 2026-11-27 | v0.4 보완 | 관제 요원 알림을 VLM 판정 후로 변경(11/27 결정): 1장 출동 결정 행에 알림 기준 추가, 8장 실패 처리 검증에 확인 목록·알림 확인 추가 |
| 2026-11-30 | v0.5 | VLM 적용 방향 변경(멘토 컨펌) 반영: 판정 단계(즉시·구간·출동 시 인상착의)와 stage 필드 추가(2·3·4장), 선별 적용 점수표 추가(2.1), 관제 요원 알림을 이벤트 생성 직후로 변경(11/27 결정 철회, 1장), 오탐 의심 이벤트는 목록에 남기고 우선순위만 낮춤(11/26 결정 철회, 1·4장), 재판단은 구간 판정만(2장), 즉시 판정 summary는 40자 이내(4장), is_ir는 카메라 설정 값으로 결정(2.1·3·7장), 7장 결정 항목 정리, 8장 검증 추가 |
| 2026-12-03 | v0.6 | 사건(incident) 단위 채택(DB 설계서 v0.6) 반영: 구간 판정·인상착의는 사건 단위(incident_id, targets\[\])로, 즉시 판정은 이벤트 단위로(1·2·3장). 구간은 max(가장 이른 entered_at − 10초, 가장 이른 started_at − 30초) ~ 가장 늦은 started_at + N초(2장). 재판단 사유 retry(최대 2회)·new_target 구분(2장). 응답을 사건 공통 필드와 대상별 targets\[\](action 추가)로 나눔(4장). 우선순위는 사건의 모든 대상이 오탐 의심일 때만 LOW. 테스트 카메라 is_ir는 모드 고정 등록값(2.1·7장). 7장 같은 장면 중복 호출·응답 저장 결정 처리, 8장 검증 추가, 기준 문서 버전 갱신 |
| 2026-12-03 | v0.6 보완 | 1장 연동 표의 구간 영상 행을 재생용 구간(이벤트별 ±10초)과 VLM 구간 판정용 구간(사건 단위 C안)으로 나눠 씀. 2.1에 선별이 즉시 판정과 구간 판정 모두에 적용됨을 명시(모든 이벤트에 즉시 판정을 하지 않음, 12/03 찬식 님 회의에서 확인). 참조 버전 갱신(MQTT 규격서 v0.8, API 설계서 v0.6, 탐지 명세 v0.7, 이벤트 판정 정의서 v0.8, 요구사항 정의서 v1.3). RQ ID를 소분류 체계(RQ-VLM-1 등)로 변경(요구사항 정의서 v1.3, 12/03) |
| 2026-12-06 | v0.7 | 2회차 멘토링(12/05) 결정 반영(윤수연): 사건(incident) 단위 폐지, 이벤트 단위 관제(같은 카메라 이벤트는 브라우저에서 묶어 표시, 묶음 기준 시간은 추후 확정). 점수 선별(2.1 점수표) 삭제, 유형별 적용으로 교체: 즉시 판정은 모든 이벤트, 구간 판정은 배회·쓰러짐만, 인상착의는 출동 확정된 침입·이탈만 생성(1·2·2.1장). 쓰러짐(fall) 추가(화면 전체 ROI로 판정). 즉시 판정 사람 아님 → 오탐 의심·우선순위 낮춤, 배회·쓰러짐은 그래도 구간 판정 진행하고 구간 판정 결과가 우선(2·4장). 재판단 기본 끔, new_target 삭제(2·3장). 요청·응답에서 incident_id·targets\[\] 삭제(quick·clip은 event_id 단위), appearance는 다중 출동 단위(dispatch_id·targets\[\])(3·4장). 쓰러짐 clip 응답 예시 추가(4장). 7장 같은 장면 중복 호출·선별 기준값 행 삭제, 응답 저장·한도·출동 결정 방식 갱신. 8장 2차 판정·재판단·유형별 호출·출동 시 인상착의 검증 갱신 |
| 2026-12-07 | v0.8 | 구간 판정 프레임 경로 결정 반영(윤수연, 인프라 구성도 v0.9 검토 답변): clip·appearance 프레임은 VLM이 같은 GPU 서버의 수집 MediaMTX 녹화본에서 직접 뽑고, 백엔드는 녹화 반영 확인(MediaMTX /list) 뒤 카메라·구간 시각과 대상 정보만 보냄(1·2장). frames\[\].image는 quick만, clip은 구간 {start_ts, end_ts}로 바꾼, clip·appearance에서 clip·camera_id 필수(3장). 7장 프레임 출처 결정 처리(녹화본은 Playback API /get으로 받음), 이미지 전달 방식은 quick snapshot만 남김 |
