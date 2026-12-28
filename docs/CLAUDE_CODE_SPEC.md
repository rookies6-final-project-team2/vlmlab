# AIVIS VLM 파트 통합 명세 (Claude Code 전용, 12/10 명세 기준 + 12/11~12/21 반영)

이 파일 하나로 VLM 파트 작업에 필요한 명세를 모았다. 계획서(VLM 설계·실험 계획)와 입출력 명세를 중심으로 이벤트 판정, MQTT, 영상 스트림, API, 인프라 중 VLM과 맞닿은 부분을 합쳤다.

## 0. 읽는 법

- **우선순위**: 12/09 명세가 항상 맞다. 이 파일이 원문과 다르면 원문이 맞고 이 파일을 고친다. 베이스 레포(Final_Project develop) 문서는 낡은 곳이 있다.
- **표기**: [확정] 결정된 것, [제안] VLM 파트 제안이며 협의 전, [미정] 정해지지 않음(11장). **[미정]은 임의로 정하지 않는다.** 코드에서는 설정값으로 두고 사용자에게 묻는다.
- **출처**(원문은 `docs/spec/`, 노션 "프로젝트 현황 요약서 (ver. 26.12.10) - VLM 중심"과 하위 페이지):
  VLM 입출력 명세 v0.8, VLM 설계·실험 계획 v0.9 보완, 이벤트 판정 정의서 v0.9(12/09 엔진 침입 구현·이탈 확정 반영), MQTT 메시지 규격서 v0.9 보완, 영상 스트림 명세서 v0.6 보완, API 설계서 v0.7 보완(12/10), DB 설계서 v0.7 보완(12/10), 화면 설계서 v0.6(12/10), WBS(12/10), 시스템 구성도 v0.9, 사람 탐지 모델 인터페이스 명세서 v0.9, 인프라 구성도 v0.9(모두 `docs/spec/`, 파일 목록은 그 폴더의 README), 회의록 12/09(원문은 15장 점검 후 레포에서 뺐고 git 이력에 있음).
- 이 레포는 구현이 아니라 **실험·지연 측정**이다. 작업 방식은 `CLAUDE.md`, `CONTRIBUTING.md`, `experiments/README.md`를 따른다.

---

## 1. 시스템 한눈에

AIVIS는 카메라 영상에서 사람을 찾아 침입·배회·이탈·쓰러짐을 판정하고, VLM이 2차로 판정해 관제 요원이 먼저 볼 이벤트를 줄이는 영상 관제 솔루션이다. 출동은 관제 요원이 결정하고 출동 요원은 모바일 앱(푸시 + SSE)으로 받는다.

흐름:

1. 영상 입력(MediaMTX): 가상 카메라 cam1(주간 배회·침입)·cam2(야간 쓰러짐, 60초 판: 사람 없는 배경 45초 + 야간 IR 클립 15초)는 공개 데이터셋 반복 송출, 실제 카메라 cam3(교육장 출입구)·cam4(교육장 실내)는 멘토 제공 IPC-DM5A1-W(12/16~, 교육장 내부만, 기존 cam2 실물 카메라 대체). 경로 이름 = `camera_id`.
2. AI 엔진(YOLO, gst-engine): 사람 탐지·추적(ByteTrack), ROI RULE로 침입·배회·이탈·쓰러짐 판정 → 이벤트 생성.
3. MQTT(Mosquitto): 엔진이 이벤트 발행 → 백엔드 수신.
4. 백엔드: 이벤트 단위 저장, 첫 탐지 즉시 관제 웹에 카드(SSE). 같은 카메라에서 일정 시간 안에 겹친 이벤트는 **브라우저**가 묶어 표시하고 서버는 묶음을 저장하지 않는다.
5. VLM: 백엔드가 이벤트 유형별로 호출. 결과는 알림을 막지 않고 뒤에 덧붙는다.
6. 관제 요원: 이벤트 여러 개를 골라 한 번에 출동 또는 출동 안 함.
7. 출동 요원: 백엔드가 대기 중인 요원 1명을 자동 배치, 앱 푸시, 상세는 SSE로 갱신.

서버 배치:

| 서버 | 실행하는 것 |
|---|---|
| AWS app-server (t3.large) | web(Nginx), 송출 MediaMTX(WebRTC 전용), Mosquitto, Backend, WireGuard(VPN 서버) |
| AWS RDS | PostgreSQL, 단일 AZ + 자동 백업 7일 (Multi-AZ는 운영 시 적용 방안으로만 문서화, 12/08 확정) |
| AWS S3 | 이벤트 클립 7일, 근거 프레임(cam1·cam2 7일, cam3·cam4 30일) |
| 팀 GPU 서버 (RTX 5080 16GB + RTX 4060 Ti 16GB, 매일 18시 전원 차단) | 수집 MediaMTX(수신·녹화·Playback), gst-engine(컨테이너 1개가 cam1~cam4 처리, **4060 Ti 사용**. 12/16 4대 fps_infer 14.8~15.2·엔진 VRAM 768MiB는 VLM 없이 잰 값), **VLM(5080 사용)**, snapshot-uploader, WireGuard, 학습·평가. 4060 Ti는 12/14 장착(원문 인프라 구성도·클라우드 사용계획서에는 12/15~12/17 반영됨, 팀 서버 가이드 12/15). 엔진과 VLM은 GPU를 나눠 쓰지 않는다. VLM 서버는 `nvidia.com/gpu=all`이 아니라 5080만 지정(7장 GPU 지정, `experiments/README.md`) |
| AWS gpu-server (g6.xlarge, L4 24GB) | 평소 중지. 넘치는 작업, 발표 리허설, 시연 예비 (총 58시간 이내) |

- 두 서버는 WireGuard 터널로 연결된다. MQTT, Playback, backend→VLM 호출이 모두 터널 안으로 지난다.
- backend→VLM은 터널 안 HTTP 8000(주소는 .env). 카메라 → 수집 MediaMTX → 엔진까지는 로컬에서 처리한다(영상이 클라우드와 실습실을 오가지 않게, 12/05).

---

## 2. 이벤트와 엔진 1차 판정 (VLM이 알아야 할 것)

- 이벤트 1개 = 사람(`track_id`) 1명 × ROI 1개 × 판정 종류 1개. 엔진이 `event_id`(UUID v4)를 붙인다. 관제·VLM·출동·우선순위 모두 이벤트 단위다. 사건(incident) 묶음은 폐지(12/05).
- 종류(`type`): `intrusion`(침입), `loitering`(배회), `leaving`(이탈), `fall`(쓰러짐, 12/05 추가). 총 4개(12/09 확인). 심각도는 범위 밖.
- 대상 클래스는 사람 단일. 카메라를 만들 때(백엔드 시드 스크립트, 등록 API는 없음) 화면 전체 ROI(`roi-full`)를 함께 생성하고 쓰러짐은 여기에 붙인다.

공통 기준: 사람 기준점은 bbox 하단 중심 `((x1+x2)/2, y2)`, 경계 위는 내부. `min_conf`는 탐지 모델 운영 임계값(v3 0.10)과 같은 값이 기본. 추적이 `track_lost_ms`(예 1500) 안 보이면 `track_lost`로 end. 같은 사람·ROI·종류는 end 후 `cooldown_ms`(예 10000) 동안 다시 만들지 않는다(시작 전 후보도 만들지 않고, 쿨다운은 `ended_at`이 아니라 end 메시지 ts부터 셈, 12/09). `schedule`이 없거나 null이면 항상 판정. 모든 이벤트는 엔진의 첫 추론 결과로 실시간 판정하고 녹화본을 재분석하지 않는다.

| | 침입 | 배회 | 이탈 | 쓰러짐 |
|---|---|---|---|---|
| 정의 | 출입 통제 시간에 통제 구역에 진입 | 지정 구역에 기준 시간 이상 체류 | 침입한 사람이 출입구 등으로 공간을 벗어남 | 넘어지거나 쓰러져 누운 자세가 일정 시간 지속 |
| start | schedule 시간대 안에서 기준점이 ROI 안에 `min_ms` 이상 | 같은 track의 기준점이 ROI 안에 `dwell_ms` 이상 | 확정(12/09): 침입 이력자의 기준점이 출입구 ROI 안에서 마지막으로 보인 뒤 `track_lost_ms` 동안 안 보임(가상선 방식은 안 씀) | bbox 가로/세로 비율이 `aspect_ratio_min` 이상인 상태가 `hold_ms` 이상 |
| end | ROI를 벗어나고 `clear_ms` 경과 | 같음. `clear_ms` 안에 돌아오면 체류 시간을 이어서 셈(12/07) | 순간 이벤트(`instant`) | 비율 미만이 `clear_ms` 이상 지속 |
| 예시값 | min_ms 1000, clear_ms 2000, 매일 22:00~07:00 Asia/Seoul | dwell_ms 30000(허용 10초~10분), clear_ms 3000 | lookback_ms 600000 | aspect_ratio_min·hold_ms·clear_ms 실험 후 확정(그 전까지 임시 기본값 1.2·2000·3000, 12/17) |

- 쓰러짐은 1차로 사전학습 YOLO의 bbox 비율 규칙, 이후 쓰러짐 클래스 학습과 같은 영상(TC-20·21)으로 비교(최종 발표). 12/12 영상 시험(AI Hub 쓰러짐 5개)은 쓰러진 사람 검출 0/5, 12/14 시연 모델 v4(쓰러짐 데이터 추가)는 야간 IR 시연 영상에서 start 확인(판정 정의서 6.4·TC-21). 엔진 구현의 임시 기준값은 비율 1.2·hold 2000ms·clear 3000ms(확정 아님), 화면 가장자리에 닿은 bbox는 조건에서 빠진다. 앉기·웅크림, 카메라 각도로 가로로 긴 bbox, 침대·벤치는 오탐 원인이라 **VLM 구간 판정으로 실제 쓰러짐인지 검증**한다.
- 이탈은 룰 구현이 3.19(12/21~)라 샘플·엔진 출력에 아직 없다. 출입구 근처에서 가려진 경우와의 구분은 TC-10으로 확인하고, 안 되면 조건은 두고 `lookback_ms`·`track_lost_ms` 값만 조정한다.
- 엔진 규칙 보완(12/09, 이벤트 판정 정의서 6.0): 시작 전 트랙이 `track_lost_ms` 이내로 안 보였다가 돌아오면 `entered_at`을 이어 쓰고 초과하면 후보를 버린다. 진행 중 시간대가 끝나면 시간대 밖 첫 프레임에서 `clear_ms` 대기 없이 `schedule_ended`로 닫고 `ended_at`은 구간의 끝 시각이다. 반복 경계(시연 파일 반복)를 위한 별도 규칙은 없다(TC-14로 확인).
- 이벤트 상태: start → update(5초마다, 무시 가능) → end. `seq`는 0부터 증가, 이미 받은 seq 이하는 무시. 중복 제거 키는 `(event_id, seq)`.
- VLM 선별용 값(`conf_min`, `conf_mean`, `edge_dist_min`, `roi_flip_count`)은 **삭제됐다**(12/05). 쓰지 않는다.

탐지 모델: 주·야간 통합 yolo26s-person-v3(imgsz 960, conf 0.10, 12/09 채택), ByteTrack. 같은 사람에게 새 track_id가 붙으면 별도 이벤트이며 알려진 한계로 둔다.

탐지 모델 가중치(참고, 12/10 수령 `모델 가중치` 압축본, 레포에는 넣지 않음): V2 야간 IR `best.pt`(yolo26s에서 시작, 20 epoch, batch 16, imgsz 960, person 1클래스)와 V3 주야간 통합 `yolo26s-person-v3.pt`(V3 학습 설정 파일 기준 `daynight_v3_960`의 `last.pt`에서 이어 10 epoch, batch 16, imgsz 960). 학습 설정의 conf는 비어 있어 운영 임계값 0.10은 명세 값이다. VLM 실험에는 직접 쓰이지 않는다.

---

## 3. VLM 호출: 유형별, 선별 없음 [확정 12/05]

점수 선별은 폐지됐다(애매함의 근거가 없고, 높은 점수로 생긴 오탐은 VLM을 거치지 않는 문제). **호출 대상은 이벤트 유형으로만 정한다.**

| 유형 | 즉시 판정(quick) | 구간 판정(clip) | 인상착의(appearance, 출동 시) |
|---|---|---|---|
| intrusion | O | X | 출동 확정 후 인상착의 단계로 생성 |
| leaving | O | X | 출동 확정 후 인상착의 단계로 생성 |
| loitering | O | O: ROI 안 행동 묘사 | 구간 판정 결과 사용 |
| fall | O | O: 실제 쓰러짐 검증, 아니면 오탐 의심 | 구간 판정 결과 사용 |

- **quick**: 모든 이벤트. start 수신 직후, 녹화 반영을 기다리지 않는다. 근거 프레임 1장 + 대상 bbox로 "사람인가"만 본다.
- **clip**: 배회·쓰러짐만. `started_at + N초`까지 녹화된 뒤 호출. 즉시 판정이 사람 아님이어도 진행한다.
- **appearance**: 출동 확정된 이벤트 중 인상착의가 없는 이벤트(침입·이탈)만 모아 **출동 1건당 한 번**. 출동 알림은 인상착의를 기다리지 않는다.

처리 순서:

1. start 수신 → 저장, 관제 웹에 카드(SSE `event.created`). VLM을 기다리지 않는다.
2. 모든 이벤트 → quick. 사람 아님이면 우선순위 LOW.
3. 배회·쓰러짐 → N초 뒤 clip. 결과가 오면 **clip 결과가 quick보다 우선**해 우선순위를 다시 계산한다.
4. 관제 요원이 출동(D-01) 또는 출동 안 함(D-02)을 결정. 출동 알림을 먼저 보낸다.
5. 출동에 침입·이탈 이벤트가 있으면 appearance를 한 번 호출하고 결과는 SSE `dispatch.appearance_updated`로 갱신.
6. 출동 요원이 완료(D-04) → 대기 상태로 복귀.
7. 관제 요원은 상세에서 라벨(실제 사람/오탐 종류)을 남길 수 있다(선택, L-01). 이 라벨(경로 A)은 VLM 오탐 판정 평가와 규칙 단계 오탐 통계에 쓰고, 저장하면 근거 프레임을 S3 `training/`에 복사해 자동 삭제에서 제외한다. 탐지 모델 재학습용 오탐은 따로 모은다(경로 B, `docs/spec/false_positive_collection_v0.1.md`, 멘토 검토용 초안).

우선순위(이벤트별): 생성 시 `NORMAL`. quick `NOT_PERSON` → `LOW`. clip 결과가 있으면 `is_false_positive`=true → `LOW`, false → `NORMAL`. LOW도 목록에 남고 우선순위만 낮다. VLM 판정 중·실패 이벤트도 NORMAL이라 확인 필요 그룹에 들어가고 화면에 "VLM 판정 실패 · 직접 확인 필요"로 표시된다(화면 설계서 v0.6). `dispatch_needed`는 **권고**이고 출동 결정은 관제 요원이다.

단계 상태(제안, 값 이름은 API·DB): 대기, 진행, 완료, 실패, 시간 초과, SKIPPED. 단계마다 따로 기록한다. VLM이 실패·지연되어도 알림·목록에는 영향이 없고 해당 단계 상태만 FAILED/TIMEOUT으로 남는다. snapshot이 null이면 quick은 SKIPPED, clip은 그대로 진행(제안).

---

## 4. VLM API 계약 (VLM 입출력 명세 v0.8)

### 4.1 호출

- 방향 backend → VLM 서버, HTTP. 엔드포인트 이름(`POST /vlm/judge`)은 **예시이며 확정 아님**. 요청 1번에 판정 JSON 1번(동기 응답 가정, 확인 필요). 포트는 터널 안 8000.
- 재판단: **기본 끔**(12/05). 켜면 구간 판정에서만, `confidence`가 기준보다 낮거나 `needs_more_frames`=true일 때 백엔드가 구간 끝을 10초 늘려 `attempt`를 올려 재호출(`reason`=retry, 최대 2회·+10초는 제안). 끈 상태, quick, appearance는 `attempt`가 항상 1. `new_target`은 삭제됐다.

### 4.2 요청 필드

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `event_id` | string | 예 | UUID v4. quick·clip은 이벤트 1건. appearance는 `targets[].event_id` |
| `type` | string | 예 | intrusion / loitering / leaving / fall. appearance는 `targets[].type` |
| `is_ir` | boolean | 예 | 야간 IR 여부. 카메라 설정값(API C-01 `is_ir`)을 백엔드가 넣는다. true면 색을 판단 근거로 쓰지 않는다 |
| `attempt` | integer | 예 | 처음 1. 재판단을 켰을 때만 clip에서 증가, `reason`(initial \| retry)과 함께 |
| `stage` | string | 예 | quick \| clip \| appearance (제안) |
| `frames[]` | array | 예 | 시간순. quick은 snapshot 1장(`image` 포함). clip·appearance는 `image` 없이 `ts`·`objects[]`만 보내고 VLM이 녹화본에서 직접 뽑는다 |
| `frames[].ts` | integer | 예 | 프레임 시각, epoch ms UTC |
| `frames[].image` | string | quick만 | base64 JPEG 또는 이미지 경로 [미정] |
| `frames[].objects[]` | array | 예 | `track_id`(int), `bbox`[x1,y1,x2,y2] (0~1, 원점 왼쪽 위). 없으면 빈 배열 |
| `frames[].frame_seq` | integer | 아니오 | 엔진 `frame_seq`와 같은 값 [미정] |
| `started_at` | integer | 예 | 판정 조건 만족 프레임 시각. clip은 `entered_at`도 |
| `track_id` | integer | 예 | 대상 사람. `frames[].objects`에서 이 값으로 대상을 찾는다 |
| `rule` | object | 예 | 판정에 쓴 기준값 전부(MQTT events의 `rule` 그대로, `schedule.tz` 포함) |
| `snapshot` | object | 아니오 | 근거 프레임 `{ts, path}`. 엔진 큐 초과·`SNAPSHOT_DIR` 미설정이면 null |
| `frame_objects` | array | 아니오 | 근거 프레임의 objects 전체(대상 외 다른 사람까지 보기 위함) |
| `clip` | object | clip·appearance는 예 | VLM이 읽을 구간 `{start_ts, end_ts}`(epoch ms). 백엔드가 MediaMTX `/list`로 녹화 반영을 확인한 뒤 보낸다. appearance는 `targets[]`마다 |
| `camera_id` | string | clip·appearance는 예 | VLM이 읽을 MediaMTX 녹화 경로를 정한다 |

appearance 요청은 `event_id` 대신 `dispatch_id`(백엔드 발급)와 `targets[]`(각 항목: `event_id`, `type`, `track_id`, `entered_at`, `started_at`, `rule`, `clip`)를 보낸다(제안).

한도: 프레임 수 상한, 이미지 해상도, 요청 크기, 제한 시간 모두 **[미정]**. 한도를 정하면 초과 시 413으로 응답하는 것을 제안.

이미지: 엔진 내부 프레임은 BGR 배열, IR은 단일 채널을 3채널에 복제한다. 요청 이미지는 JPEG다.

quick 요청 예(명세 원문 예시, 2026-11-23 23:43:37.123 KST 야간 침입):

```json
{"event_id": "3f1c2a9e-6b1d-4c3e-9a51-2d7c0f8e4b11", "type": "intrusion", "stage": "quick",
 "is_ir": true, "attempt": 1,
 "frames": [{"ts": 1795445017123, "image": "<base64 JPEG 또는 이미지 경로>",
             "objects": [{"track_id": 7, "bbox": [0.4123, 0.3011, 0.4987, 0.882]}]}]}
```

### 4.3 응답 필드

| 필드 | 타입 | 단계 | 설명 |
|---|---|---|---|
| `is_person` | boolean | quick | 근거 프레임의 대상이 사람인지. false → 오탐 의심·LOW. 배회·쓰러짐은 false여도 clip 진행, clip 결과 우선 |
| `confidence` | number 0~1 | quick, clip | |
| `summary` | string | quick, clip | 한국어 한 줄. **quick은 보이는 장면만 40자 이내**, 행동·시간 흐름은 추측하지 않는다. clip은 구간의 흐름(길이 제한 [미정]). clip 결과가 오면 화면에서 clip의 summary로 바뀐다 |
| `description` | string | clip | 상세 상황 설명, 한국어, 시간순 |
| `action` | string | clip | 대상이 한 행동 한 문장 |
| `is_false_positive` | boolean | clip | 오탐 의심. 쓰러짐은 실제로 쓰러진 상황이 아니면 true. true → LOW |
| `reasons` | **string[]** | clip | 판정 근거 목록 |
| `appearance` | 형식 [미정] | clip, appearance | 인상착의. clip은 이벤트의 것을, appearance 단계는 `targets[]` 안에 이벤트별로 |
| `dispatch_needed` | boolean | clip | 출동 권고 |
| `timeline[]` | array | clip | `ts`(epoch ms), `note`. 판정 근거가 된 시간순 관찰 |
| `needs_more_frames` | boolean | clip | 재판단을 켰을 때의 신호. 결정은 백엔드 |
| `event_id` / `dispatch_id`, `stage`, `attempt` | | 모두 | 요청값을 그대로 돌려준다(appearance는 `dispatch_id`) |
| `meta` | object | 모두 | `model`, `prompt_version`, `latency_ms` (실험 추적용) |

단계별 응답(제안): quick = `event_id, is_person, confidence, summary`. clip = `event_id, summary, description, action, is_false_positive, reasons, appearance, dispatch_needed, confidence, timeline, needs_more_frames`. appearance = `dispatch_id, targets[]: {event_id, appearance}`. 모든 단계에 `stage, attempt, meta`.

보장 규칙(제안): **`is_false_positive`가 true이면 `dispatch_needed`는 false.** 모델 출력이 이 규칙이나 JSON 규격을 어기면 VLM 서버가 검증해 재시도(재판단과 별개)하고, 그래도 실패하면 오류로 응답.

쓰러짐 clip 응답 예(원문): `{"event_id": "7b2e…", "stage": "clip", "attempt": 1, "summary": "한 사람이 매장 통로에서 넘어진 뒤 움직이지 않음", "action": "통로를 걷다가 앞으로 넘어져 바닥에 엎드려 있음", "is_false_positive": false, "dispatch_needed": true, "confidence": 0.84}`

### 4.4 오류 (형식 `{"error": {"code", "message"}}`, 제안)

| HTTP | code | 상황 |
|---|---|---|
| 400 | INVALID_PARAMETER | 필수 필드 누락, bbox 범위 밖, ts 역전 |
| 413 | PAYLOAD_TOO_LARGE | 프레임 수·요청 크기 한도 초과(한도 [미정]) |
| 422 | OUTPUT_INVALID | 재시도 후에도 모델 출력이 JSON 규격에 안 맞음 |
| 503 | MODEL_UNAVAILABLE | 모델 로딩 중(콜드 스타트) |
| 504 | TIMEOUT | 제한 시간 초과(값 [미정]) |

### 4.5 시간과 좌표

- 시각은 epoch ms UTC. 길이는 `_ms`. 좌표는 0~1 정규화, bbox `[x1,y1,x2,y2]`, 원점 왼쪽 위. 모든 메시지 snake_case. 값이 없으면 키를 빼지 않고 null.
- `frames[].ts`는 프레임이 찍힌 **실제 시각**이어야 한다(시간 흐름이 판정의 핵심). `ts_source`가 `recv`인 프레임의 ts는 근사값.
- VLM 서버는 모델에 **클립 안 상대 초** `(ts − 첫 프레임 ts)/1000`만 주고, 응답 `timeline[].ts`는 같은 기준으로 다시 epoch ms로 바꿔 돌려준다.
- **bbox 변환**: 명세는 0~1이고 **Qwen3-VL은 0~1000 상대 좌표**를 쓰므로 ×1000 후 반올림(Qwen2.5-VL은 리사이즈된 이미지의 절대 픽셀). 크롭 입력에는 원본 기준 bbox를 붙이지 않는다(또는 크롭 기준으로 재계산).

---

## 5. 구간과 프레임 출처

- **VLM 구간 판정 구간**(배회·쓰러짐, 이벤트 단위, 연속 구간 하나):
  - 시작 = `max(entered_at − 10초, started_at − 30초)`, 끝 = `started_at + N초`(N 기본 3 = 녹화 반영 지연 최대 1초 + 여유 2초).
  - 10초·30초·N은 **설정값**이며 E7에서 조정(N = 3/5/10, 시작점 상한 20/30/60).
  - 예: 쓰러짐이 21:00:00 KST 진입, 21:00:20 충족 → 20:59:50 ~ 21:00:23(33초). 배회가 21:00:00 진입, 60초 체류로 21:01:00 충족 → 상한 적용돼 21:00:30 ~ 21:01:03.
  - 위 공식은 `started_at − min(dwell+10, 30)초`와 같다(dwell = entered_at~started_at, mock 구현이 쓰는 형태. 명세 원문은 max 공식).
- **재생용 구간**(백엔드가 만든다, VLM용과 구분): `entered_at − 10초 ~ (ended_at 또는 started_at) + 10초`.
- **프레임 출처 [확정 12/07]**: clip·appearance 프레임은 VLM이 같은 서버의 수집 MediaMTX 녹화본에서 Playback API로 직접 받는다. 요청 예: `GET /get?path=cam2&start=<RFC3339>&duration=33&format=mp4`. 녹화 파일을 직접 열지 않는다. VLM은 `http://mediamtx:9996`(전용 읽기 계정, .env). 백엔드는 `/list`로 녹화 반영만 확인하고 카메라·구간 시각·대상 정보·프레임 시각별 bbox만 보낸다(이미지 안 보냄). 구간이 녹화 파일 여러 개에 걸쳐도 이어서 받는다. [12/16 결정, 필드 미정] 백엔드가 카메라별 시간축 보정값(cam1 +540ms)을 더한 `/get` 시각을 구간 시각과 함께 VLM에 보낸다(API 설계서 10.3, "VLM 입출력 명세 반영 필요"). 보정값을 담는 필드 이름은 정해지지 않아 `vlm/contract.py`에는 넣지 않았다.
- 녹화: `stream_path`별 순환 녹화(영상 조회 기간 5일. 12/17 결정, 기존 1일. API·DB 설계서와 오탐 데이터 수집 방안 기준이고, 영상 스트림 명세 6장·인프라 구성도 3.4 원문은 아직 1일), 위치는 팀 GPU 서버 SSD 2TB. 11/29 가상 입력 시험(MediaMTX v1.21.4, fMP4, part 1초, segment 1시간)에서 녹화 반영 지연 약 1초 이내. 테스트 카메라 메인 스트림과 AWS 경로에서 다시 측정 예정. 팀 GPU 서버가 18시에 꺼지면 Playback도 멈추므로 이벤트가 끝나면 백엔드가 재생 구간을 S3 `clips/`에 올려 7일 보관.
- **녹화본 시간축 검증**(12/01, 결과 미기록): 차이가 1프레임 이내이고 일정하면 A안(녹화 시각과 DB의 검출 ts를 맞춰 bbox 표시), 일정한 오차면 고정 보정 후 A안, 일정치 않으면 B안(이벤트 종료 후 녹화본 재추론). B안이면 프레임별 bbox 출처가 달라진다.

---

## 6. 모델 입력과 프롬프트 설계

### 6.1 입력 구성

| 항목 | 기본안 | 비교 후보 |
|---|---|---|
| 프레임 선택 | 균등 샘플링, 프레임 수 상한은 VRAM·지연 측정 후 | 변화량 기준 샘플링 |
| 대상 표시 | 원본 프레임 + bbox 좌표 텍스트 | bbox 합성 이미지·영상, 사람 영역 크롭, 전체+크롭 |
| 시간 표기 | **T1**: 프레임 앞에 클립 안 상대 초를 텍스트로 | T0 표기 없음, T2 실제 시각(HH:MM:SS 현지), T3 모델 고유 방식(영상 입력 + 메타데이터) |
| appearance 입력 | 이벤트마다 같은 규칙으로 만든 구간에서 대상이 크게 보이는 프레임 몇 장(크롭 허용) | 프레임 수(1/3장), 크롭 여부 |

- T3 주의: Qwen3-VL 프로세서는 `video_metadata`가 없으면 fps=24를 가정하고 vLLM에서 프레임 수와 타임스탬프가 어긋난다는 버그 보고가 있어, T1·T2(이미지 여러 장 + 텍스트 시각)를 기본으로 하고 T3은 비교군.
- `is_ir`=true면 프롬프트에 야간 IR임을 알리고 색으로 판단하지 못하게 한다. 통제 시간대는 `rule.schedule`의 time zone(`schedule.tz`, 기본 Asia/Seoul). T2에 쓸 time zone은 rule/schedule이 없을 때 [미정].

모델별 시간 처리: Qwen2.5-VL은 MRoPE가 절대 시간에 정렬(제3자 연구는 절대 시간 위치 찾기가 사람 수준의 절반에 못 미친다고 보고). Qwen3-VL은 영상 시간 조각 앞에 텍스트 타임스탬프(보고서 확인, 우리 영상은 미검증). Qwen3.5는 모델 카드에 fps=2 설명뿐, 타임스탬프 처리는 확인 필요. Gemma 4는 vLLM이 mm:ss를 삽입하고 모델 지원은 확인 필요.

### 6.2 프롬프트 원칙

1. 역할과 과업: 규칙으로 판정된 이벤트가 진짜인지 시간 흐름으로 확인.
2. 이벤트 정보: `type`, 규칙 충족 시각(클립 기준 상대 초), 규칙 내용과 기준값(통제 시간, `dwell_ms`, 쓰러짐 비율 기준), 대상 `track_id`. 요청은 이벤트 1건(사람 1명).
3. 프레임 목록: 각 프레임 앞에 시각 텍스트, 대상 bbox(대상이 아닌 사람과 구분되게 번호 표시).
4. 판정 기준과 출력 JSON 스키마(필드·타입 고정, 근거는 시간 순서, 한국어).
5. 근거가 부족하면 억지로 판정하지 말고 `confidence`를 낮추거나 `needs_more_frames`=true.
6. Qwen3.5는 사고 모드를 끈다(`enable_thinking: False`).
7. 유형별: 배회는 기준 시간 이상 머무는 동안 ROI 안에서 무엇을 했는지 묘사. 쓰러짐은 실제 쓰러졌는지 검증(앉기·허리 숙이기·스스로 눕기는 오탐 의심), 엔진이 bbox 가로·세로 비율로 판정했음을 알림. 침입·이탈은 quick만 하므로 유형별 기준을 quick 프롬프트에 넣지 않는다. 사람 위치는 bbox 하단(발) 기준, `track_id`는 재연결로 바뀔 수 있어 bbox 위치·크기와 시간 흐름으로 같은 사람을 따라간다.
8. 인상착의: 옷 종류·색, 소지품, 체형·키만. 얼굴 특징, 나이·성별, 신원 추정은 쓰지 않는다. IR이면 색 사용 금지. 형식과 개인정보 범위는 [미정].

---

## 7. 모델·하드웨어·서빙

- **기준안: Qwen3-VL-4B-Instruct**, 원본 정밀도(BF16) 약 8.9GB, 16GB GPU에 들어간다. 전제: 로컬 자체 호스팅이라 영상이 외부로 나가지 않는다. 외부 API는 모든 대안이 실패했을 때의 최후 수단. 양자화는 전제가 아니고 필요할 때만 정밀도별 손실을 재고 결정.
- 범위 밖: 탐지·추적·ROI 규칙(엔진), 출동 결정(관제 요원), 자동 배치·알림 발송(백엔드), 화면(웹).

| 모델 | 파라미터 | 원본 정밀도 가중치 | 5080 16GB | L4 24GB |
|---|---|---|---|---|
| Qwen3-VL 4B | 4,437.8M | 약 8.9GB | 가중치는 들어감 | 가능 |
| Qwen3.5 4B | 4,659.9M | 약 9.3GB | 가중치는 들어감 | 가능 |
| Qwen3-VL 8B | 8,767.1M | 약 17.5GB | 안 들어감 | 가중치 외 약 6.5GB 남음 |
| Qwen3.5 9B | 9,653.1M | 약 19.3GB | 안 들어감 | 가중치 외 약 4.7GB 남음 |

(가중치 = 파라미터 × 2바이트. KV 캐시·비전 인코더·엔진(YOLO) 메모리 미포함. 모두 Apache-2.0)

환경: 팀 GPU 서버가 개발·실험·배포 기준이고 VLM은 5080 16GB를 쓴다(엔진은 12/14부터 4060 Ti, GPU 지정은 `experiments/README.md`). AWS gpu-server(L4 24GB)는 넘치는 작업과 8B급 예외. g4dn(T4 16GB)은 검토 후 제외. **GPU가 다르면 지연 측정값을 옮길 수 없으므로 모델 비교는 항상 같은 GPU에서.**

GPU 지정(12/15, 모든 실험 공통): 서버 GPU는 2장이다(5080 = 호스트 0번 VLM, 4060 Ti = 호스트 1번 엔진). VLM 서버는 `gpu=0`/UUID나 `CUDA_VISIBLE_DEVICES=0`으로 5080만 보게 띄우고 `all`은 쓰지 않는다(4060 Ti까지 잡아 엔진을 뺏음). 실행한 GPU는 `meta.json`·LOG에 적는다. 4060 Ti는 쓰지 않는 게 기본이다. split 등으로 쓸 일이 생기면 미리 팀과 정한 뒤, 러너 자동 연결이 아니라 서버를 직접 띄워 주소를 넘기는 수동 방식으로만 쓴다(엔진 사용과 겹치므로). E0-1·E1 등 앞으로 진행할 모든 실험에 적용.

**Plan A~D**:
- A: Qwen3-VL-4B 원본 정밀도 + vLLM(Docker), 원본 프레임 + bbox, 시간 표기 T1·T2, 재판단 끔, 유형별 호출, quick·clip은 큐 분리.
- B-1 입력·시간 표기 변경, B-2 같은 급 교체(Qwen3.5 4B thinking off, Qwen2.5-VL, Gemma 4), B-3 8B급을 원본 정밀도로 L4에서만. B-3도 실패하면 양자화 전략은 논의 후.
- C: VLM 역할 축소(clip을 상황설명·인상착의 중심으로, 오탐 표시는 쓰지 않거나 clip 대상을 쓰러짐으로 좁힘). 출동은 관제 요원이 결정.
- D: 외부 API(영상 외부 전송, 비식별화, 라이선스, 시연 안정성, 비용 확인 필수). A~C 모두 실패 시, 팀·멘토 합의 필수.

**서빙 구성(제안, 팀 합의 전)**: 두 컨테이너. `vlm-judge`(판정 API, quick·clip 큐 분리(quick 우선), 프레임 샘플링·크롭·시간 표기, 프롬프트 조립, JSON 검증·재시도, 오류 매핑)와 `vlm-model`(vLLM 또는 SGLang, OpenAI 호환 API, `vlm-judge`만 접근). 모델을 바꿔도 백엔드 계약이 유지되는 것이 이유.

**quick·clip 처리 분리 [큐 분리 채택, 2026-12-22]**: 12/05 추정은 한 줄 처리면 quick 대기 약 3.3초, 나누면 약 0.33초. E4-1 실측(5080 한 장, BF16, 카메라 4대 최악 조건, quick wall p50)은 한 줄 22.11초, 같은 서버에 동시 전송 0.42초, split(quick 4060 Ti + clip 5080) 1.46초. clip은 동시 전송 5.81~5.90초, split 5.89초(N=3초 제외). `vlm-model` 하나에 동시 전송(큐 분리)하고 4060 Ti는 엔진이 쓴다. 합격선 미정이라 합격 판정은 아니고, 엔진 동시 가동 영향은 E4-2에서 잰다(근거 `experiments/E4-1/LOG.md`).
- 기본안: 큐 분리. `vlm-model` 하나, 5080 16GB에서 원본 정밀도 유지. vLLM 우선순위 스케줄링·긴 입력 분할 설정 가능 여부는 확인 필요.
- 비교안: 모델 서빙 분리. quick 전용 `vlm-model`을 따로 띄움. 4B BF16을 두 번 올리면 가중치만 약 17.8GB라 16GB에 안 들어가므로 quick에 더 작은 모델 또는 예비 L4. 기본안이 목표에 못 미칠 때만.
- 12/09 회의록은 "서버를 분리하니 지연이 길지 않아 모든 이벤트에 적용"이라고 했으나 설계 기본안은 큐 분리다. E4-1 결과로 큐 분리를 채택했다(2026-12-22).

**예비 측정(12/05, Ollama 포트 분리)**: quick 포트 11434·컨텍스트 4096, clip 포트 11436·컨텍스트 16384(clip 입력 약 9,400토큰이라 4096에서는 400 오류), KEEP_ALIVE 30m. 서버 하나면 quick 약 3.3초로 밀렸고 분리하면 약 0.33초. quick 약 0.18~0.5초, clip 호출 3.05~3.64초, clip 시작점 기준(N=3초 포함) 6.05~6.64초 (Ollama `qwen3-vl:4b-instruct` 기본 양자화, RTX 5080, n=5~10). 같은 입력 반복이라 캐시 효과가 섞였을 수 있고 영상 1개라 확정값이 아니며, 원본 정밀도(BF16) 설계와 조건이 다르다. **최종 수치는 원본 정밀도 vLLM으로 다시 잰다(E4-1).**

**clip 지연 줄이는 방향(12/05)**: clip 호출 약 3.0~3.6초의 대부분이 출력 약 490토큰 생성(토큰당 약 6.5ms)이다. 후보는 `description`·`reasons`·`timeline.note` 단축. 필드를 바꾸면 명세와 앱 표시가 달라지므로 팀·멘토 합의 전에는 같은 영상으로 현행 스키마와 비교만 한다(지연, `dispatch_needed`·`is_false_positive` 일치 여부).

Docker 요건: 공식 이미지(vllm/vllm-openai), 태그 고정(latest 금지), 공식 저장소의 safetensors만(리비전·해시 고정, `trust_remote_code` 미사용), 다운로드 후 모델 컨테이너 외부 네트워크 차단, Docker Compose로 함께 기동. 호환·운영 확인: 5080(신형 아키텍처)에서 vLLM 이미지·CUDA 동작, 예비 L4에서 같은 이미지 동작, 엔진 2개(cam1·cam2) + VLM을 16GB 한 장에서 함께 돌릴 때 VRAM·처리량, 매일 18시 전원 차단 후 아침 콜드 스타트 시간.

---

## 8. 주변 인터페이스 (VLM이 받거나 쓰는 것)

### 8.1 MQTT (엔진 → 백엔드)

- 브로커 Mosquitto 2.x. 로컬 1883 익명, AWS는 터널 안 `10.8.0.1:8883`(자체 CA TLS + 장비별 계정 + 토픽 ACL). 엔진 1개 = 카메라 1대(`engine-cam1`, `engine-cam2`).
- 토픽: `cctv/{camera_id}/detections`(QoS 0), `/events`(QoS 1), `/status`(QoS 1, retain, 5초), `/config/roi`(backend→engine). 예약: `verdicts`, `event_status`. 브라우저는 MQTT에 직접 붙지 않고 API·SSE만.
- events start 메시지 필드(VLM 요청의 원천): `event_id`, `type`, `roi_id`, `track_id`, `entered_at`(ROI 진입 첫 프레임), `started_at`(판정 조건 만족 프레임), `ended_at`(end에서만), `ts`(메시지를 만든 프레임), `duration_ms`, `bbox`, `conf`, `rule`, `snapshot{ts, path}`, `frame_objects[]`, `seq`, `schema_version`("1.0").
- `snapshot`은 start에만 있고 end는 null. 엔진·VLM은 같은 서버라 로컬로 읽고 웹 표시용은 snapshot-uploader가 같은 경로로 S3에 올린다.
- start 유실: 처음 보는 `event_id`가 update·end로 와도 이벤트를 새로 만든다(이 경우 snapshot·frame_objects 없음). 엔진이 offline이면 백엔드가 진행 중 이벤트를 `engine_offline`으로 닫는다.
- 원칙: 문서가 계약이다, 이름·단위는 데이터 사전에 한 번만, 반대쪽 파트는 예시 메시지를 직접 발행(mock)해 개발한다.

### 8.2 DB (v0.7, 테이블 5개)

PostgreSQL 17(RDS 17.12, 로컬은 `postgres:17` 컨테이너, 12/10). `cameras`(ROI·엔진 상태·`is_ir`, cam1·cam2와 `roi-full`은 백엔드 시드 스크립트가 만들고 미등록 `camera_id`의 MQTT는 저장하지 않음), `detection_frames`(5일 보관(12/17, 기존 6시간), `recv_ts` 기준 삭제), `operators`, `dispatches`(출동 단위, 배치·발송·완료·인상착의 상태), `events`. VLM 결과 저장 위치 [확정 12/06]: quick = `events.quick_result`, clip = `events.clip_result`(이벤트별, 재판단을 켜면 시도별), 인상착의 = `events.appearance`, 근거 프레임 참조·대상 박스 = `events.vlm_input`(선별 값 없음), 우선순위 = `events.priority`(NORMAL·LOW, 바뀔 때마다 SSE).

### 8.3 API / SSE 중 VLM 관련

- 백엔드 API: `GET /events`(E-01, `quick_status`·`clip_status`·`priority`·`summary`), `GET /events/{event_id}`(E-02), `POST /dispatches`(D-01, `{"event_ids":[...]}`), `POST /events/reject`(D-02, 12/10: `{"event_ids":[...]}` 1개 이상, 한 트랜잭션으로 전부 처리하거나 전부 안 함, 출동 확정된 이벤트가 섞이면 409 `ALREADY_REVIEWED`), `PUT/DELETE /events/{event_id}/label`(L-01), `GET /labels`(L-02).
- E-01 항목에 `track_id`·`reviewed_at`·`dispatch_needed`(배회·쓰러짐의 마지막 성공 구간 판정의 출동 권고, 침입·이탈이거나 성공 결과가 없으면 null)·`operator_label`(PERSON·FALSE_POSITIVE, 미입력 null)이 들어간다(12/09). `include_total=true`면 `total_count`를 함께 준다(12/10). `label` 필터는 PERSON·FALSE_POSITIVE·none이고 같은 키 반복은 OR다. 값 이름은 API 설계서가 기준이다.
- 실시간 박스(S-02)에는 신뢰도(`conf`)를 보내지 않고, 이벤트 카드는 `track_id`가 같은 대상만 강조한다(이벤트가 끝나면 해제, 12/10).
- SSE(S-01): `event.created`, `event.updated`(상태·quick/clip 판정·우선순위·라벨·출동 상태), `event.reviewed`, `dispatch.sent`, `dispatch.appearance_updated`, `dispatch.completed`, `camera.status`, `ping`(30초).
- D-01: 새 확정 201, 같은 목록 재시도 200, 이미 다른 출동에 속한 이벤트가 섞이면 409 `ALREADY_DISPATCHED`. 출동 결정과 요원 자동 배치는 **VLM 결과에 의존하지 않는다**.
- 인상착의: 출동 확정 시 `events.appearance`가 없는 이벤트(침입·이탈)만 모아 출동당 한 번 호출, `appearance_status`=PENDING.
- 푸시는 `dispatch.sent`만, 앱은 열려 있는 동안 SSE로 갱신. 일정이 부족하면 SSE를 먼저, 푸시는 나중에.

---

## 9. 실험 계획 (VLM 설계·실험 계획 v0.9 8장)

핵심 질문: (1) 4B급 모델이 원본 정밀도로 요구사항을 만족하는가. (2) 시간 정보를 어떤 형태로 주면 시각·순서를 가장 정확히 맞추는가.

### 9.1 실험 목록

| 번호 | 실험 | 비교 변수 | 답하려는 질문 |
|---|---|---|---|
| E0 | 오탐 원인 분해 | 감지 단계 오류 vs 규칙 오류 vs VLM이 고칠 수 있는 오류 | VLM이 실제로 줄일 수 있는 오탐 비율 |
| E1 | 모델 비교 | Qwen3-VL 4B, Qwen3.5 4B(사고 끔), Qwen2.5-VL, Gemma 4 등(같은 GPU, 같은 입력) | 4B급이 합격선을 넘는가, 어느 모델이 나은가 |
| E2 | 입력 형태 | 원본+좌표 텍스트 / bbox 합성 / 크롭 / 전체+크롭, 프레임 수·간격 | 어떤 입력이 정확도를 올리는가 |
| E3 | **시간 정확도(핵심)** | 시간 표기 T0/T1/T2/T3 | 시각 오차·순서 정답률이 가장 좋은 표기 |
| E4 | 지연·동시 구동·큐 | 처리 분리 방식(큐 분리 / 모델 서빙 분리), 동시 요청(카메라 1·2·4대), 워스트 케이스(clip 중 quick 몰림), 엔진(YOLO26s) 동시 가동 | quick 대기(약 0.33초 추정)와 p95, VRAM이 한도 안인가, 분리 방식 |
| E5 | 서빙 설정 | 프레임 해상도, max-model-len, 프레임 수 | 품질과 지연의 균형점 |
| E6(조건부) | 정밀도 차이 | 원본 vs 낮춘 정밀도 | Plan B-3 이후에도 미달일 때만 |
| E7 | 구간 길이 | N = 3/5/10초, 시작점 상한 20/30/60초(재판단을 켤 때만 confidence 기준값·1회당 늘릴 길이) | 정확도와 판정 완료 시간의 균형점 |

(점수 선별 실험은 폐지됐고 구간·재판단 실험은 E8 → E7로 번호가 바뀌었다.)

**순서(제안)**: E4-1(기준선 모델로 VLM 단독 지연, 엔진 연동 없이 샘플 프레임만) → E0 → E1 → E3 → E7 → E2 → E5 → E4-2(통합). 즉시·구간 지연을 먼저 재야 처리 분리 방식을 정할 수 있고, 모델과 시간 표기를 먼저 정해야 나머지 조건이 고정된다.

### 9.2 합격선 틀 (값은 모두 [미정], 1차 결과를 보고 팀·멘토와 결정, 1/9)

| 구분 | 지표 |
|---|---|
| 정확도 | 오탐 제거율, VLM 미탐률(오탐 제거율보다 엄격하게 둘 것을 제안: 미탐은 곧 대응 지연) |
| 시간 | 시각 오차(초), 타임라인 순서 정답률 |
| 형식 | JSON 스키마 준수율, 재시도 후 준수율 |
| 지연 | 호출~응답 p50/p95. quick = start 수신~quick 응답, clip = started_at~clip 응답(N초 포함), appearance = 출동 확정~응답. 워스트 케이스와 카메라 대수(1·2·4대)별로 따로 |
| 자원 | 피크 VRAM, 동시 처리 수 (5080 16GB 안. 명세 원문은 엔진·YOLO와 함께라고 적었으나 12/14부터 엔진은 4060 Ti를 쓴다. 엔진 부하 하의 측정은 E4-2) |
| 품질 | summary·description 한국어 품질(사람 평가 루브릭) |
| 운영 | 콜드 스타트 시간, 실패율 |
| 쓰러짐 | 쓰러짐 검증 정확도 |
| 즉시 판정 | `is_person` 정확도 |
| 인상착의 | 출동 요원이 사람을 찾는 데 쓸 수 있는지(루브릭), 개인정보 기준 위반 **0건** |
| 효과 | VLM 적용 전후 우선 확인할 이벤트 수 |

지연 기준 GPU는 5080 제안(L4는 예비·8B 예외, 따로 표시) [미정].

### 9.3 평가 지표 정의

- 오탐 제거율 = (진짜 오탐 중 VLM이 `is_false_positive`=true로 판정한 수) / (전체 진짜 오탐 수)
- VLM 미탐률 = (진짜 대상 중 VLM이 `is_false_positive`=true로 판정한 수) / (전체 진짜 대상 수). 엔진이 놓쳐 이벤트가 없는 탐지 미탐은 여기서 보지 않는다.
- 시각 오차 = |모델이 말한 사건 시각 − 라벨 시각|(초), 중앙값과 최대값을 함께
- 순서 정답률 = `timeline` 사건 순서가 라벨과 일치한 사건 비율
- 스키마 준수율 = 재시도 없이 스키마를 통과한 호출 비율
- 지연 = 요청 수신~응답, p50·p95
- 쓰러짐 검증 정확도 = 쓰러짐 이벤트 중 clip의 `is_false_positive`가 라벨(실제 쓰러짐 / 앉기·숙이기·스스로 눕기 등)과 일치한 비율
- 우선 확인할 이벤트 수 = 전체 이벤트 수 − 우선순위 LOW 이벤트 수(quick 사람 아님 또는 clip 오탐 의심, clip 결과가 있으면 그 결과가 우선)
- 집계 단위는 이벤트(사건 묶음 폐지). 진짜인데 놓치는 것이 대응 지연으로 이어지므로 오탐 제거율만 올리는 방향으로 튜닝하지 않는다(제안).

### 9.4 데이터셋

이벤트 유형(침입·배회·이탈·쓰러짐) × 진짜/오탐 × 주간/야간(IR). 쓰러짐 오탐은 앉기·숙이기·스스로 눕기처럼 비슷한 자세로 구성. 출처는 공개 데이터셋과 실습실 테스트 카메라 영상(외부 촬영 없음, 데이터셋별 라이선스 확인 필요). 라벨은 이벤트 진위, 행동 시작·종료 시각(초 단위), 사건 순서. 테스트 카메라 이벤트의 진위는 관제 라벨(L-01·L-02)을 정답으로 쓰고, 입력이 선택이므로 라벨이 있는 대상만 평가한다(12/03). 시간 라벨이 E3의 정답이라 가장 공이 든다. 튜닝·프롬프트 조정용과 최종 평가용을 분리하고(카메라 또는 촬영 구간 단위) 평가용은 한 번만 쓴다. 라이선스 준수(재배포 금지), 외부 반출 금지, 시연 화면의 식별 가능한 얼굴은 블러. 각 칸 최소 개수 [미정]. 쓰러짐 데이터: 야간은 사용 중인 데이터셋에 클래스가 있고, 주간은 제공처에 메일 요청 중(12/08).

### 9.5 환경 원칙과 기록

모델·입력 비교는 항상 같은 GPU, 같은 영상·해상도·연산 정밀도. 실험마다 남길 항목: 모델 이름·리비전 해시, 정밀도, 서빙 이미지 태그·옵션, 프롬프트 버전, 입력 구성, 데이터셋 버전, GPU 종류, 지표 값, 호출 단위 로그 위치. 이 레포의 기록 방식은 `experiments/README.md`.

### 9.6 전환 기준

| 조건 | 조치 |
|---|---|
| Plan A가 합격선 통과 | 그대로 확정 |
| 미달, 원인이 입력·시간 표기(E2·E3에서 드러남) | Plan B-1 |
| 모델 한계 | B-2(같은 급 교체) → B-3(8B급, L4) |
| B까지 모두 미달 | Plan C(역할 축소) |
| C로도 미달 | Plan D 검토(팀·멘토 합의 필수) |

### 9.7 일정

- 명세(수행계획서 마일스톤 기준 제안): 12/12 서빙 환경 기본 동작 → 12/14~18 E4-1(12/19 3차 멘토링 브리핑에 사용, 분리 방식 결정) → 12/19 데이터셋 설계·라벨 기준 확정, E0·E1 시작 → 1/9 E1·E3·E7 결과로 모델·시간 표기·구간 길이 확정, 합격선 값 합의 → 1/23 E2·E5, 백엔드 통합 테스트, 5080에서 E4-2 → 1/28 최종 수치·성능 테스트 결과서 제출 → 2/2 발표회.
- **이 레포의 목표는 E0~E7을 12/31까지 마무리하는 것**으로 당겼다(합격선 합의 1/9와 AWS 통합 측정은 그대로). 상세는 README "남은 조정 사항과 12월 말 완료 계획".
- 중간 발표(12/23, 문서마다 12/19와 불일치) 시연과 3차 멘토링(12/19) 시연 범위에는 VLM 호출이 **들어가지 않는다**. 12/19 브리핑에는 E4-1(지연 측정) 결과가 들어간다. 장지웅 12/16 결석, 12/19 참석 미정(불참 시 윤수연이 대리 발표).

---

## 10. 통합 검증 (구현 후 인수 조건)

| 대상 | 시험과 기대 결과 |
|---|---|
| 요청 형식 | 필수 필드 누락, bbox 범위 밖, ts 역전은 400. 정상 요청은 응답 스키마를 통과 |
| 2차 판정 | 진짜·오탐 세트로 이벤트별 `is_false_positive`·`action`·`dispatch_needed` 확인, true면 `dispatch_needed`가 false. 쓰러짐은 실제 쓰러짐과 앉기·숙이기·눕기를 섞어 넣는다 |
| 상황 설명 | `summary`·`description` 한국어, `reasons`와 `timeline`이 시간순 |
| 시간 정합 | 프레임 ts와 응답 `timeline[].ts`를 대조해 오차 기록 |
| 재판단 | 기본(끔)에서는 `attempt`가 항상 1. 켜면 confidence가 낮거나 `needs_more_frames`인 이벤트를 `attempt` 2(reason=retry)로 재호출, 응답 `attempt`가 요청과 같음. quick·appearance는 재판단하지 않음 |
| 실패 처리 | 503·504에서 백엔드가 실패로 기록하고 이전 판정을 지우지 않음, VLM 실패와 무관하게 알림은 이벤트 생성 직후 감, 실패는 해당 단계 상태로만 남음 |
| 유형별 호출 | 모든 이벤트에 quick. clip은 배회·쓰러짐에만(침입·이탈에는 호출 안 됨). 배회·쓰러짐은 quick이 사람 아님이어도 clip 호출, clip 결과가 오면 우선순위 재계산 |
| 출동 시 인상착의 | 침입·이탈을 묶어 출동 확정하면 출동 알림이 먼저 가고, 인상착의가 없는 이벤트만 출동 1건당 한 번 요청되어 이벤트별로 저장된 뒤 앱에 갱신. 배회·쓰러짐은 clip의 인상착의를 쓰고 다시 요청하지 않음 |

---

## 11. 미정 항목 (임의로 정하지 않는다)

| 항목 | 상태 / 기한 |
|---|---|
| 프레임별 bbox 출처·시각 정합 | 명세는 "프레임 선택은 VLM, 프레임 시각별 bbox는 백엔드". VLM이 샘플링한 시각에 맞는 bbox를 누가 어떻게 주는지 불명확(백엔드가 구간 전체 검출을 촘촘히 보내고 VLM이 가장 가까운 걸 쓰는 안 등). 12/01 시간축 검증 결과에 따라 B안이면 달라짐 |
| quick·clip 처리 분리 방식 | 해결(2026-12-22): 큐 분리(5080 한 서버 동시 전송). 회의록 "서버 분리" 표현의 뜻은 팀 확인 필요 |
| quick 입력 | bbox보다 조금 넓게 자른 크롭으로 가는 안. 자르는 주체·여유 폭 미정 |
| clip 입력 | 영상 그대로 vs 프레임 추출(E2), 화질 |
| 인상착의 | 형식(자유 문장 / 항목별 구조)과 개인정보 범위(1/9), 야간(IR)은 실험 결과로 결정하는 안 |
| 관제 피드백 활용 | 애매한 것만 라벨받고 평가용 무작위 표본을 섞는 안. ROI와 판정 룰은 라벨로 실시간 변경하지 않는 원칙 |
| 12/09 회의 반영 대기 | 묶음 기준 시간(임시 30초, 설정값, 명세는 "추후 확정"), 메모 입력 전부 제거(오탐 종류 "기타" 선택 시 텍스트 입력만 유지, API L-01·DB `label_memo`는 아직 남아 있음), 쓰러짐 판정 bbox 비율 → 최종 발표에서 클래스 학습과 비교 |
| 크기·시간 한도 | 프레임 수 상한, 이미지 해상도, 요청 크기(413), 타임아웃(504). E5 결과로 근거를 만든 뒤 제안 |
| 엔드포인트와 포트 | `POST /vlm/judge`는 예시, 보안그룹 포함 |
| 이미지 전달 | quick snapshot을 base64 JPEG로 할지 경로로 할지. clip·appearance는 이미지를 안 보냄 |
| clip `summary` 길이, `frames[].frame_seq` 형식 | 미정 |
| 구간 N초·재판단 기준 | 제안: N 3초, 시작점 상한 30초, 재판단 끔(켤 때 최대 2회, +10초). 1/9(E7) |
| 합격선 값 | 오탐 제거율, 미탐률, 시각 오차, 지연. 1/9 |
| 평가용 데이터셋·라벨 기준·라이선스·비식별 | 12/19 |
| 지연 비교 기준 GPU | 5080 제안, L4는 예외. 미정 |
| rule/schedule이 null일 때 T2의 time zone | 미정(MQTT 규격서 기본값은 Asia/Seoul) |
| 엔진 2개 + VLM의 GPU 16GB 동시 구동 | 12/17 중간 배포 테스트 2차에서 확인 |
| 중간 발표 날짜 | 12/19 vs 12/23, 12/09 문서끼리 불일치 |
| 출동 요원 앱 인증, 푸시 서비스(FCM 등) | 미정 |

---

## 12. 이 레포(vlmlab) 대응

- `vlm/core.py`(구 `mock/qwen3mock_split.py`, `qwen3mock.py` 중복은 제거): 4~5장 계약의 호출 구조를 따른다. 유형별 호출, clip 평면 스키마(`reasons`는 string[]), `is_false_positive`=true면 `dispatch_needed`=false 후처리, clip 구간 `started_at − min(dwell+10, 30)초 ~ +N초`, appearance는 출동 1건당 1회. 재판단(`attempt`)은 구현하지 않는다(기본 끔).
- `vlm/bench.py`(구 `mock/qwen3mock_v2.py`): 영상 여러 개 일괄, `--vary-frames`, full/slim 스키마 비교.
- `vlm/contract.py`: 4.2~4.4 계약의 순수 함수(요청 검증 400, 오류 본문·HTTP 매핑, 응답 조립). 엔드포인트 이름·한도·timeout·이미지 형식·appearance 형식은 미정이라 넣지 않았다.
- `vlm/judge.py`: 요청 1건 → (HTTP 상태, 응답). quick·clip 연결, appearance는 형식 미정이라 미연결(`NotImplementedError`). 이미지·프레임 출처·timeout·max_tokens는 호출하는 쪽이 넘긴다.
- `experiments/E4-1/e4_1_latency.py`: E4-1 러너(serial·concurrent·split × 카메라 1·2·4대 워스트 케이스). `20261209_170845_run01`은(12/14에 레포에서 제거함(내용은 커밋 `2dab931`의 `results/E4/past/`에 있다)) 5080 서버 vLLM(BF16)으로 serial·concurrent를 예비 측정한 결과(primary test, 폴더 이름의 run01은 옛 이름)이고 split은 12/17에 실행했다(run09).
- `tests/`: 공통 코드 단위 테스트(네트워크·모델 없음).
- 서빙 환경 차이: 명세(architecture_definition_v2.0, cloud_plan)는 팀 GPU 서버를 Docker + NVIDIA Container Toolkit, 배포를 `docker compose`로 적었다. 12/09에 서버에서 확인한 런타임은 podman 5.7.0(GPU는 CDI `--device nvidia.com/gpu=all`, `--security-opt label=disable`)이었다. 12/14 4060 Ti 장착 뒤에는 `all`을 쓰지 않고 5080만 지정한다. 12/11에 서버에 Docker(rootless 29.10.1) 데몬을 띄워 같은 조건으로 재측정했고 이것이 정식 기준이다(`experiments/E4-1/results/`). podman 측정은 선행 측정이며 12/14에 레포에서 제거함(내용은 커밋 `2dab931`의 `results/E4/past/`에 있다). 두 런타임의 이미지가 같은 태그(`vllm/vllm-openai:v0.35.0`)인데 이미지 ID·레이어 해시가 달라서, 측정값 차이에는 런타임과 이미지 차이가 섞여 있고 둘을 가르지 못했다(`experiments/E4-1/LOG.md`). 서버를 Docker로 맞출지는 서버 담당자와 정할 일이고, 최종 배포는 Docker로 다시 확인해야 한다.
- `experiments/E0-1/e0_1_runner.py`(옛 `experiments/E0/e0_dryrun.py`, 구 `mock/e0_mock.py`. 옛 파일은 태그 `exp-E0-done`에 남음): E0-1 러너. 12/23 공개 데이터로 5080 실측을 했다(기록 `experiments/E0-1/LOG.md`). mock 값은 가짜이며 결과로 쓰지 않는다. 점수 선별 집계는 폐지되어 유형별 호출 대상 표로 바뀌었다.
- 알려진 한계(README "코드 조정"): 이벤트 시각 지정 옵션 없음(영상 끝쪽을 잘라 씀), 시작점 상한 30초 고정, 평가 지표 계산 없음, 메타데이터는 E4 러너가 일부만 기록(모델 리비전·정밀도·서빙 태그는 비워 둠), 부하 모드는 E4 러너에만 있고 VRAM 로깅·엔진 동시 가동 측정은 없음, 쓰러짐 영상으로 프롬프트 검증 안 함, E4-1 실서버(vLLM BF16) 측정은 run01~run12까지 함(장면 4개 반복, `experiments/E4-1/LOG.md`).
- 측정하지 않은 값은 문서·커밋에 쓰지 않는다. 위 7장 예비 측정값은 12/05 Ollama 기본 양자화 조건의 참고치다.

---

## 13. 최근 결정 요약 (12/05 멘토링 → 12/10)

사건 단위 폐지·이벤트 단위 복귀 · 점수 선별 폐지·유형별 호출 · 쓰러짐 추가 · clip이 quick과 무관하게 진행하고 clip 결과 우선 · 재판단 기본 끔, `new_target` 삭제 · quick·clip 처리 분리(방식은 E4-1에서) · 출동 요원 모바일 앱, 여러 이벤트 한 번에 출동, 출동 메모 삭제 · 프레임 출처 VLM 직접 Playback(12/07) · 인프라 수집/송출 MediaMTX 분리, RDS 단일 AZ + 백업 7일(12/08) · 탐지 모델 통합 v3 채택, ByteTrack(12/09) · 12/09 회의: 묶음 기준 임시 30초(브라우저 처리), 메모 제거, 쓰러짐은 bbox 비율 룰로 시작, 디자인 네이비, 시나리오 촬영 대신 상시 모니터링, 3차 멘토링(12/19) 시연에 VLM 미포함.


12/09~12/10 변동(팀 문서 갱신): 이탈 start 조건 확정, 엔진 침입 구현 반영(쿨다운·시간대 종료·시작 전 트랙 소실 규칙), 백엔드 구현 착수(PostgreSQL 17, UUID v4 TEXT 식별자, 시드 스크립트), D-02 일괄·원자 처리, 화면 설계서 v0.6 추가(관제 웹 6개 화면, 확인 필요/오탐 의심 그룹, 출동 권고 표시). VLM 입출력 명세 v0.8, VLM 설계·실험 계획 v0.9, 영상 스트림 v0.6, 사람 탐지 v0.9는 변경 없음을 12/10 업로드본과 대조해 확인했다.

---

## 14. 부록 A: 팀 베이스 레포(Final_Project develop) 기준 보완

출처는 `docs/base-repo-vlm-extract.md`(2026-12-09 수신 스냅샷)다. **12/09 명세와 다르면 명세가 맞다.** 아래는 낡지 않은 항목만 옮겼다.

### 14.1 VLM 담당(장지웅) 일정

| 날짜 | 작업 | 완료 기준 |
|---|---|---|
| 12/9 오후 ~ 12/12 | VLM 서빙 기본 동작(3.3). 즉시·구간 판정 처리 분리는 4.5에서 함께 확인 | vLLM 컨테이너, RTX 5080 동작 |
| 12/14 ~ 18 | VLM 지연 측정 1차(4.5): 단건 지연과 워스트 케이스 우선(12/16 결석) | 측정 기록, 윤수연 공유 |
| 12/15 | 윤수연이 배회·쓰러짐 후보 영상 목록(평가셋용)을 전달(3.8) | |
| 12/19 | 3차 멘토링(참석 미정). 브리핑에 지연 측정 1차 결과·오탐 점검·탐지 모델 결과 | 불참 시 윤수연 대리 발표 |
| 12/21 ~ 12/31 | VLM 평가셋(3.8): 후보 영상 라벨링 | |
| 12/28 ~ 1/8 | 모델 비교(4.1) = E0·E1 (WBS 12/10 원래 일정은 12/15~1/8, 팀 레포 일정이 12/28로 미룸) | |

- 평가셋과 E0·E1은 시연에서 VLM을 호출하지 않아 12/21 이후로 미뤘다. 브리핑용 지연 측정은 라벨 없는 영상과 기준선 모델(Qwen3-VL 4B) 하나로 충분하다.
- GPU 서버는 12/9~18에 VLM 서빙(3.3)·지연 측정(4.5)을 우선하고, 탐지 모델 학습은 윤수연 PC에서 한다. 서버는 매일 18시에 꺼진다.
- 시간이 부족하면 빼는 순서 5번째가 "지연 측정의 카메라 대수별 부하"다(단건·워스트 케이스는 유지). **빼지 않는 것: 12/19 브리핑(지연 1차 결과, 오탐 점검).**
- 12/22~31 이벤트 API 2차·구간 영상(12/24~), 출동 API(3.21)·VLM 연동(3.24)은 1월이다. 이 레포 일정(E0~E7 12/31 완료 목표)은 이보다 당겨 잡은 것이다.

### 14.2 API mock의 VLM 반영 필드 (팀 레포 mock 기준)

- `GET /events` 항목: `quick_status`(PENDING · PERSON · NOT_PERSON), `clip_status`(PENDING · null), `priority`(NORMAL · LOW), `summary`.
- 예: 쓰러짐 진행 중 = quick PENDING, clip PENDING / 배회 = quick NOT_PERSON, priority LOW, clip PENDING, summary "출입구 앞 입간판이 사람으로 탐지된 것으로 보임" / 침입 종료 = quick PERSON, clip null.
- SSE `event.updated`의 `priority` 변경(예: LOW)으로 VLM 결과 반영을 알린다. 웹은 LOW를 목록 뒤로 보낸다.
- 값 이름은 API 설계서 v0.7이 기준이다.

### 14.3 녹화·Playback 설정과 점검 (팀 레포 `infra/`)

- `mediamtx.yml`: `playback: yes`, `playbackAddress: :9996`, 모든 경로 `record: true`, `recordFormat: fmp4`, `recordPartDuration: 1s`, `recordSegmentDuration: 1h`, `recordDeleteAfter: 1d`(12/17 5일로 바꾸기로 결정, 팀 레포 이슈 #198). cam2는 카메라 직접 수신(pull), `webcam`은 녹화 끔.
- **`playback`은 기본값이 `no`다.** 설정에서 빠지면 9996이 열려 있어도 응답하지 않는다. `/list`가 빈 목록이면 녹화가 아직 안 쌓였거나 Playback이 꺼진 것이다.
- 녹화 구간 목록: `curl "http://localhost:9996/list?path=cam1"`.
- `infra/scripts/check_playback_lag.py`: `/list`를 반복 조회해 녹화 반영 지연을 재고 `/get`으로 최근 구간(`--back`, `--dur`)을 받아 길이를 확인한다. 예: `--host http://mediamtx:9996 --path cam1 --rounds 30 --interval 1`. 서버 시계가 NTP로 맞아 있어야 의미가 있고, 받은 영상은 `infra/scripts/out/`(커밋 제외)에 쌓인다.
- 팀 레포 `compose.yaml`은 mediamtx에서 `9996:9996`을 공개한다(로컬 개발 기준). AWS에서는 Playback을 인터넷에 열지 않고 WireGuard 터널 안에서만 쓴다(영상 스트림 명세서).

### 14.4 협업 규칙 중 VLM 관련 (팀 레포 `CONVENTION.md`)

- 커밋 범위 `vlm`(VLM 서버, 프롬프트, 입출력). 예: `[exp(vlm)] 사람 영역 크롭 판정 비교`. `exp`·`perf`는 변경 전후 수치 필수(성능 테스트 결과서에 그대로 사용).
- **VLM 입출력 인터페이스를 바꾸는 PR**은 사용하는 파트 담당자를 리뷰어로 넣고 팀장에게 공유하며, 구현 코드와 분리해 `[docs(interface)]` 커밋으로 올린다.
- 팀 레포의 실험 브랜치 예(`exp/31-vlm-person-crop`, 채택 시에만 머지)는 **이 레포의 규칙(실험당 `exp/E1`~`exp/E7` 하나, 나눈 실험은 단계마다 하나 예: `exp/E0-1`·`exp/E4-1`, 지우지 않고 태그)과 다르다.** 이 레포(개인 실험 레포)에서는 `CLAUDE.md`·`CONTRIBUTING.md`를 따른다.
- 릴리스: v0.1.0 기능 동결 12/16, main 태그 12/19 점검 전.

### 14.5 팀 레포에 아직 없는 것

`docs/interface/vlm_io_spec.md`·`mqtt_message_spec.md`·`api_spec.md`(README·CONVENTION이 가리키지만 없음), `vlm/` 코드(서빙, 프롬프트, 하네스), `Dockerfile`, `requirements.txt`, 실험 기록, `compose.yaml`의 vlm 서비스, `.env.example`의 VLM 변수. 팀 레포 `vlm/README.md`는 실행 방법·환경변수가 "작성 예정"인 한 단락뿐이다.

### 14.6 일부러 넣지 않은 낡은 항목 (12/09 명세와 충돌)

저신뢰 시 구간 확장 재판단을 실험 항목으로 둔 것(재판단은 기본 끔), 적용 범위(전체 / 애매한 이벤트)(점수 선별 폐지), 샘플 모델명 `yolo26s-person-v2`와 `min_conf` 0.11(v3, conf 0.10 채택), 서비스 표의 VLM "포트 추후 확정"과 목표 ②의 단일 호출 서술(quick·clip·appearance 3단계, 쓰러짐 반영 전).

---

## 15. 부록 B: 12/09 회의록 반영 점검

원문 회의록(`2026-12-09`)과 요약 문서(`decisions-1209`)는 이 점검 뒤에 레포에서 뺐다. 필요하면 git 이력(커밋 fcacf35 시점)에서 볼 수 있다. VLM과 관련된 항목은 모두 본문에 있고, 없던 것은 이번에 추가했다.

| 회의 내용 | 반영 위치 |
|---|---|
| 같은 카메라 이벤트 묶음은 브라우저 처리, 임시 30초(설정값) | 1장 4번, 11장, 13장 |
| 메모 입력 전부 제거, 오탐 종류 "기타"만 텍스트 입력 유지 | 11장, 13장 |
| 쓰러짐은 bbox 비율 룰로 시작, 최종 발표에서 클래스 학습과 비교 | 2장, 13장 |
| 쓰러짐 클래스 학습 결과는 **1/9 멘토링 전**에 정리해 멘토에게 보고 | 15.1(추가) |
| 쓰러짐 데이터: 주간은 제공처에 메일 요청, 야간은 클래스 있음 | 9.4 |
| 이벤트 유형 4개 확인, 사건 단위 폐지, 여러 이벤트 한 번에 출동 | 2장, 3장 |
| VLM 점수 선별 제외, 유형별 처리(침입·이탈 구간 판정 없음, 배회 항상 구간 판정, 쓰러짐 추가) | 3장 |
| 침입·이탈에 구간 판정이 없는 이유: 룰이 단순해 VLM으로 묘사할 의미가 작음 | 15.1(추가) |
| 즉시 판정은 모든 이벤트에, 결과는 SSE로 붙이고 우선순위에 사용, 구간 판정 결과가 우선 | 3장 |
| 출동 요원은 모바일 앱, 알림 먼저·인상착의는 나중에 SSE 갱신 | 1장, 3장 |
| 시나리오 촬영 대신 카메라 상시 켜 두고 오탐 모니터링 | 13장 |
| 인프라: MediaMTX 로컬화(수집/송출 분리), 연산은 로컬 GPU 우선, RDS 단일 AZ + 백업 7일 | 1장, 5장, 13장 |
| 비용: 엔진·MediaMTX를 모두 클라우드에 올리면 약 2배 | 15.1(추가) |
| bbox 실시간 전송은 SSE로 결정(단방향이라 충분) | 15.1(추가) |
| 12/10부터 중간 배포 테스트, 컨펌 후 설계대로 진행 | 15.1(추가) |
| 12/19 시연 범위, VLM 호출 미포함, 이탈 룰 12/21~ | 9.7 |
| 백엔드는 팀장이 21일까지 구현, 22일부터 인계 | 15.1(추가) |
| VLM 도입 근거(왜 관제에 VLM인가), 상용 솔루션 비교 | 15.1(추가) |
| 디자인 네이비 확정 | 13장 |

### 15.1 이번에 추가한 항목

- 쓰러짐 클래스 학습 결과는 1/9 멘토링 전에 정리해 보고한다.
- 침입·이탈에 구간 판정을 두지 않는 이유는 룰이 단순해 VLM으로 상황을 묘사할 의미가 작아서다(12/05 멘토링 보고, 12/09 확인).
- 엔진과 MediaMTX를 모두 클라우드에 올리면 비용이 약 2배라 연산은 로컬 GPU 서버를 우선한다.
- bbox 실시간 전송은 WebSocket·SSE 중 SSE로 결정했다(백엔드가 완성된 bbox를 보내기만 하면 되고 이벤트 전달에 이미 SSE를 쓴다).
- 12/10부터 중간 배포 테스트가 일정에 있다. 인프라 설계 변경은 멘토에게 글로 컨펌을 요청한 상태다.
- 백엔드 담당 팀원이 21일까지 시험이라 그 전까지 팀장이 백엔드 전체를 구현하고 22일부터 인계한다.
- 발표 시작에서 "관제에 VLM을 왜 쓰는가"를 먼저 짚는다. 고정 모델은 학습 데이터 밖(다른 장소)에서 과적합 경향이 있고 클래스 추가에 재학습 비용이 들지만, VLM은 학습하지 않은 상황도 맥락으로 어느 정도 판단하고 프롬프트만으로 새 시나리오를 적용할 수 있다. 상용 제품과의 비교도 권고받았다.

### 15.2 VLM과 무관해 넣지 않은 것

주야간 통합 모델 학습 현황(주간 약 5만 장 추가, 약 10 epoch), 카메라 랜선, 개인 사업자용 확장안(피플 카운팅·통계), 동의서·WBS 갱신 일정.
