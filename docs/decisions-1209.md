# 12/09 기준 확정 사항 (VLM 관련)

원문은 `docs/spec-1209/`(명세 8종)와 `docs/meeting/2026-12-09.md`(회의록)에 있다.
이 문서는 길찾기용 요약이고, **내용이 다르면 원문과 12/09 명세가 맞다.**
명세 자체가 "초안, 모르는 값은 미정" 상태이므로 아래 "열린 항목"은 확정이 아니다.

## 1. 이벤트와 관제 단위
- 이벤트 유형 4개: 침입(intrusion) · 배회(loitering) · 이탈(leaving) · 쓰러짐(fall). 사건(incident) 단위는 폐지, 이벤트 단위 관제.
- 같은 카메라에서 일정 시간 안에 겹친 이벤트는 **브라우저에서** 묶어 보여 준다 (백엔드에서 묶으면 이벤트 종료까지 지연). 묶음 기준은 임시 30초, 추후 확정.
- 여러 이벤트를 골라 한 번에 출동시킬 수 있다. 출동 요원은 백엔드가 자동 배치.
- 메모 입력 기능은 출동 여부와 무관하게 제거. 단 오탐 종류에서 "기타"를 고르면 텍스트 입력은 유지.
- 출동 요원 앱은 모바일 앱 방향 (푸시 + SSE).

## 2. VLM 호출 (유형별, 점수 선별 폐지)
| 단계 | 대상 | 입력 | 출력 |
|---|---|---|---|
| quick (즉시 판정) | **모든 이벤트** | 근거 프레임 1장 + 대상 bbox | `is_person`, `confidence`, `summary`(40자 이내) |
| clip (구간 판정) | **배회·쓰러짐만** | 이벤트 구간의 시간순 프레임 | `summary`, `description`, `action`, `is_false_positive`, `reasons`, `appearance`, `dispatch_needed`, `confidence`, `timeline[]`, `needs_more_frames` |
| appearance (인상착의) | **출동 확정된 침입·이탈만**, 출동 1건당 1회 | `dispatch_id` + `targets[]` | 이벤트별 `appearance` |

- 침입·이탈은 구간 판정 없음 (룰이 단순해 VLM으로 묘사할 의미가 작음). 배회는 ROI 안 행동 묘사, 쓰러짐은 실제로 쓰러졌는지 검증 (앉기·숙이기·스스로 눕기는 `is_false_positive=true`).
- 호출 대상은 이벤트 유형으로만 결정. 점수·임계값 선별은 폐지.
- 즉시 판정이 "사람 아님"이면 오탐 의심 표시 + 우선순위 낮춤(목록에는 남김). 배회·쓰러짐은 그래도 구간 판정을 진행하고 **구간 판정 결과가 즉시 판정을 덮어쓴다**.
- `is_false_positive=true` 이면 `dispatch_needed=false`. `dispatch_needed`는 추천일 뿐, 출동 결정은 관제 요원.
- clip 구간: `max(entered_at-10초, started_at-30초) ~ started_at+N초`, N 기본 3.
- 재판단(`attempt`)은 기본 끔(항상 1). `new_target` 삭제. 우선순위는 이벤트 단위(NORMAL/LOW).
- 알림은 VLM과 무관하게 이벤트 생성 직후 먼저 보내고, 결과는 SSE로 덧붙인다 (인상착의·상세는 나중에 갱신).
- 응답 지연 정의: quick = start 수신~응답, clip = started_at~응답 (구간 끝 N초 대기 포함), appearance = 출동 확정~응답.

## 3. 프레임과 좌표
- clip·appearance 프레임은 VLM 서버가 수집 MediaMTX Playback `/get`에서 직접 읽는다 (12/07). 백엔드는 `/list` 확인, `camera_id`, `clip{start_ts,end_ts}`, 프레임별 bbox를 보낸다.
- 명세 좌표는 0~1 정규화, Qwen3-VL bbox는 0~1000 상대 좌표라 변환(×1000)이 필요하다. (mock은 `bbox_1000()`으로 처리)

## 4. 모델·실험
- VLM 기준 모델: Qwen3-VL-4B-Instruct (BF16, 약 8.9GB). 비교: Qwen3.5-4B (thinking off). Plan A–D.
- 탐지 모델: yolo26s-person-v3 (imgsz 960, conf 0.10, 12/09 채택), ByteTrack.
- 쓰러짐: 중간 발표 전에는 bbox 비율 룰, 최종 발표에서 룰 vs 쓰러짐 클래스 학습 비교. 학습 결과는 1/9 멘토링 전 보고.
- 실험 순서: E4-1(12/14~18) → E0 → E1 → E3 → E7 → E2 → E5 → E4-2. E6은 조건부.
- 일정: 중간 발표 시연(12/19 3차 멘토링)에는 VLM 호출이 들어가지 않는다. 12/19 브리핑에는 VLM 지연 측정 1차 결과. 이탈 룰은 3.19(12/21~) 구현.

## 5. 인프라 (VLM이 영향받는 부분)
- 팀 GPU 서버(RTX 5080 16GB, 매일 18:00 전원 종료): 수집 MediaMTX(수신·녹화·Playback), 엔진, VLM, snapshot-uploader.
- app-server(t3.large): 송출 MediaMTX(웹 송출 전용), mosquitto, FastAPI 백엔드, 웹, WireGuard.
- RDS PostgreSQL 단일 AZ + 자동 백업 7일 (Multi-AZ는 문서에 "운영 시 적용 방안"으로만). bbox 실시간 전송은 SSE.
- quick/clip 처리 분리: 기본은 큐 분리(vlm-model 하나), 대안은 모델 서빙 분리.

## 6. 열린 항목 (확정 아님)
- 프레임 ts / bbox 해석 모호성.
- 회의록의 "서버 분리"와 큐 분리 기본안의 관계.
- 묶음 기준 시간(임시 30초), 메모 제거의 문서 반영(`label_memo`, L-01).
- 중간 발표 날짜: 12/19(3차 멘토링) vs 12/23, 12/09 문서끼리 불일치.
- 프레임 수 상한, 이미지 해상도, 요청 크기 한도(413), timeout(504), clip `summary` 길이, `appearance` 형식·개인정보 범위: 모두 미정.
- 장지웅 12/16 결석, 12/19 참석 미정 (불참 시 윤수연이 지연 측정 결과 대리 발표).
