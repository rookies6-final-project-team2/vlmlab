# Drive 명세 동기화 기준

팀 Drive의 명세가 바뀌면 읽어서 이 레포(`docs/spec/`, 필요하면 통합 명세)와 노션에 반영하기 위한 기준 표다. 마지막 확인 시각은 Drive `modifiedTime`(UTC)이다.

- 대상 폴더: 최종 프로젝트 (2조) `1MyZ_I7duTE_tIyirAmplYbbxTAvz7oXM` 아래 `0.최종산출물`(`1OQlWcZmFpf4VromJr-AWwzVhf0IMs3rz`), `1.기준 문서`(`1Co1BNpBcQvJIRTg75WWNkUS_qJsDOTmo`), `2.인터페이스 명세`(`1waRLHrpBIggsBA-JbcHu_HrbcSeWRrTE`).
- 제외: 각 폴더의 `이전 문서`, `수행계획서_1차멘토링 이전 작성본`, `양식·예시 파일`, `모델 가중치`.
- 읽는 법: Docs 형식은 Drive 커넥터 `read_file_content`로 전체 텍스트를 읽을 수 있다. **Sheets·xlsx(WBS, 요구사항 정의서, 데일리 스크럼)는 표 일부 샘플만 읽혀서** 전체 대조가 안 된다. 이 셋은 바뀐 것으로 보이면 사용자가 파일을 올려 준다.

## 대상 문서

| 폴더 | 문서 | Drive ID | 형식 | 레포 파일 | 노션 | 확인한 modifiedTime(UTC) |
|---|---|---|---|---|---|---|
| 0 | 0. 아키텍처 정의서 | `1guVDSWtsQaPWeAqFW_dbIKnoPONaW_XoUdYf20C0VSw` | Docs | architecture_definition_v2.0.md | 시스템 아키텍처 정의서 v2.0 | 2026-12-09T06:31:30Z |
| 0 | 1. 수행계획서 | `1u1LV_FRrW5V4mSgNH3tcnauk3X8L4CFsthiX-m09UKA` | Docs | project_plan.md (낡음, README 참고) | 수행계획서 | 2026-12-04T04:01:17Z |
| 0 | 2. 요구사항 정의서 | `1EkyOt7LT8hIE-CxYSQmA6gz--KIU0o_uNgutZdB02nU` | Sheets | requirements.md | (없음) | 2026-12-09T07:07:20Z |
| 0 | 3. WBS | `1gATiqTdisSpbtqyd02UaWWXWDA-uTAa429AdOD5_YvM` | Sheets | wbs.md | (없음) | 2026-12-10T08:01:20Z (17:09 업로드 xlsx와 대조해 반영) |
| 0 | 4. 인프라 구성도 | `1P1cGdHZhZtTfXJK_ipMmrkFQLasu6V8CH5sY3PGmMQo` | Docs | infra_diagram_v0.9.md | 인프라 구성도 v0.9 | 2026-12-16T21:53:54Z |
| 0 | 5. 클라우드 사용계획서 | `1mqyi0a5jOf5oapqj0tnsu1vJXfOpqo2n6zSxTVHUzw8` | Docs | cloud_plan.md | 클라우드 사용계획서 1.7 | 2026-12-16T21:34:09Z |
| 0 | 6. 데일리 스크럼 | `1Mwn0k_EDXnsyIMBDFQpbJqCAAEGiSYQS` | xlsx | daily_scrum.md | (없음) | 2026-12-10T04:21:56Z |
| 1 | [2조] MQTT 메시지 규격서 | `1IC5NPZc2t74nnrA2kH7XhERFyG2w68dWjfR_NBA9ugA` | Docs | mqtt_message_v0.9.md | MQTT 메시지 규격서 v0.9 | 2026-12-15T08:30:02Z |
| 1 | [2조] 시스템 구성도 | `1tJJgIXr75mCxp07mEADXG632T33a8BFJDld9gSB7jLM` | Docs | system_architecture_v0.9.md | 시스템 구성도 v0.9 | 2026-12-09T00:21:19Z |
| 2 | [2조] API 설계서 | `1ZdEd1qQpPxYBZ21JE0b4eYpRaWI70soh7Z_xQDmAwcM` | Docs | api_v0.7.md | API 설계서 v0.7 | 2026-12-16T07:54:09Z |
| 2 | [2조] 데이터베이스 설계서 | `1R-oqP8MymziAk1PY3bsvz74Sq7DC9USO8xCNoKDvta0` | Docs | database_v0.7.md | 데이터베이스 설계서 v0.7 | 2026-12-10T12:39:33Z |
| 2 | [2조] 화면 설계서 | `1PA7rgwm9jmhPEr4Z1inunO_M1QLhC3tVIq2MVhkxC6w` | Docs | screen_design_v0.6.md | (없음, 현황 요약서 본문 표) | 2026-12-15T05:18:42Z |
| 2 | [2조] 이벤트 판정 정의서 | `1xRv6bvW_SWjGZI0UA5veMNllE2_FP5BWSbw4TIAuEVE` | Docs | event_judgment_v0.9.md | 이벤트 판정 정의서 v0.9 | 2026-12-15T08:08:44Z |
| 2 | [2조] 사람 탐지 모델 인터페이스 명세서 | `15iCkwOWPSzUNGhUaBU33agtYaeqSYG3W_uebYV3EjIE` | Docs | person_detection_model_v0.9.md | 사람 탐지 모델 인터페이스 명세서 v0.9 | 2026-12-09T02:28:09Z |
| 2 | [2조] VLM 입출력 명세 | `1ryFzgtuLzSHOwIuyvoM5Wbt8eiM0atXDEka4NcbdD6U` | Docs | vlm_io_spec_v0.8.md | 본문 3~9장 | 2026-12-08T03:33:48Z |
| 2 | [2조] VLM 설계·실험 계획 | `191bo1dgdKylUpQgqNpDZjWoq6K_uujqgJbV1sdIR_uk` | Docs | vlm_design_experiment_plan_v0.9.md | 본문 3~9장 | 2026-12-07T15:34:46Z |
| 2 | [2조] 영상 스트림 명세서 | `1mht4MmZ9JLvXICusAZVH2d6wXccrpzx95QIUFG8Ea-8` | Docs | video_stream_v0.6.md | 영상 스트림 명세서 v0.6 | 2026-12-16T21:31:18Z |

레포 파일 내용이 위 시각의 Drive 문서와 같다는 것은 **12/10 업로드본과 단어 단위로 대조해 확인한 문서에만** 해당한다(API, DB, 판정 정의서, 화면 설계서, VLM 입출력, VLM 설계, 영상 스트림, 사람 탐지). 나머지는 시각을 기준 표시로만 적었고 내용 대조는 첫 동기화 때 한다.

2026-12-15 동기화: 인프라 구성도·API 설계서·이벤트 판정 정의서는 Drive 본문을 읽고 12/11~12/14 변경분만 사본에 반영했다(바뀐 곳을 골라 고친 것이라 단어 단위 전체 대조는 아니다). 같은 날 시각이 새로웠지만 읽지 못한 문서: 화면 설계서(12/14T00:52), MQTT 규격서·DB 설계서(12/10T12:39), 클라우드 사용계획서(12/10T20:39, 변경 이력 1.6까지 사본과 같음), WBS(Sheets, 12/14T06:25), 데일리 스크럼(xlsx, 12/15T01:18). Sheets·xlsx는 파일을 받아야 비교할 수 있다. 표에 없는 루트 문서 `261123_영상관제_데이터셋`(Sheets, 12/14T00:12)은 읽지 않았다. VLM 입출력 명세·VLM 설계·실험 계획은 시각이 그대로다.

2026-12-15 노션 반영: API 설계서 v0.7, 이벤트 판정 정의서 v0.9, 인프라 구성도 v0.9 노션 페이지에 위 12/11~12/14 변경분과 GPU 2장 구성(5080 VLM, 4060 Ti 엔진, 12/15 팀 서버 가이드 9-4 기준)을 같은 내용으로 반영했다. 노션 요약 판에 없는 항목(인프라 6장 #22·#23, AZ c 설명, 판정 정의서 TC별 상세 결과)과 현황 요약서·시스템 구성도·화면 설계서·MQTT·DB 페이지는 넣지 않았다. Drive 원문 인프라 구성도에는 GPU 2장 내용이 이미 있는 것으로 보이나 레포 사본(`infra_diagram_v0.9.md`)은 아직 5080 1장 기준이다(다음 동기화 때 반영).

2026-12-17 확인: 변동 문서 10개를 `modifiedTime`으로 찾아 API 설계서·이벤트 판정 정의서·영상 스트림 명세서·인프라 구성도·MQTT 규격서·클라우드 사용계획서(1.7) 본문을 읽었다. VLM에 닿는 변경만 반영했다: API 설계서 10.3의 보정한 `/get` 시각(12/16 결정, VLM 입출력 명세 반영 필요, 필드 이름 미정)을 `api_v0.7.md`와 통합 명세에, 판정 정의서 TC-21의 12/15 결과(60초 판)와 ROI 분리 안내를 `event_judgment_v0.9.md`에, 카메라 구성(cam1·cam2 가상, cam3·cam4 실물)·엔진 4대 15fps(VLM 없이 잰 값)·근거 프레임 보관을 통합 명세에 옮겼다. 이 문장 뒤의 2026-12-17 전체 동기화에서 나머지도 모두 고쳤다(아래). 읽지 못한 문서: WBS(12/16T23:59), 데일리 스크럼 xlsx(12/17T00:19), 데이터셋 시트(12/14T00:12). 노션 반영은 아래 전체 동기화 문단에 적었다.

2026-12-17 전체 동기화(사용자 요청: 달라진 부분을 빠짐없이 사본과 노션에 반영): 데이터베이스 설계서·화면 설계서(v0.7, 12/11 기준)·이벤트 판정 정의서·MQTT 규격서·영상 스트림 명세서·인프라 구성도·클라우드 사용계획서(1.7)·API 설계서 사본을 Drive 12/16~12/17 본문에 맞춰 바뀐 곳 전부 고쳤고 위 표의 시각을 갱신했다. 확인은 Drive 본문에서 뽑은 문구를 사본에서 찾는 방식이었고 기계적 전체 diff는 아니다(큰 문서는 빠진 곳이 남았을 수 있다). 노션은 DB·MQTT·영상 스트림·인프라·클라우드(제목을 1.7로 변경)·API·판정 정의서 페이지와 현황 요약서(화면 설계서 v0.7 포함)에 같은 변경분을 요약 수준으로 반영했다(노션 페이지는 원문 사본이 아니라 요약이다). 시스템 구성도·아키텍처 정의서·사람 탐지·VLM 문서는 Drive 시각이 그대로라 건드리지 않았다. WBS(Sheets)와 데일리 스크럼(xlsx)·데이터셋 시트는 읽지 못했다.

## 동기화 절차

1. 폴더 0·1·2의 하위 항목을 `parentId`로 조회해 `modifiedTime`을 위 표와 비교한다. 같으면 건너뛴다.
2. 바뀐 Docs는 전체 텍스트를 읽어 `docs/spec/`의 해당 파일과 단어 단위로 비교하고, 바뀐 문장을 정리해 보여준다. Sheets·xlsx는 사용자가 파일을 올려야 비교할 수 있다고 알린다.
3. 비교 결과를 12/10 명세 기준으로 검토한다(원문과 다른 표현, "미정" 값 확정처럼 쓴 곳 확인).
4. 검토를 통과한 것을 반영한다(2026-12-17 결정: `docs/spec/`의 해당 MD 파일은 VLM과 상관없는 부분까지 바뀐 곳 전부를 Drive 원문 그대로 고친다. 고른 일부만 옮기면 사본이 낡아진다): `docs/spec/` 파일과 README 갱신 기록, VLM 명세나 VLM에 직접 닿는 요소(이벤트 유형, VLM 호출·응답, 프레임 출처, 구간, 인프라 중 VLM 서버·Playback)가 바뀌었으면 `docs/CLAUDE_CODE_SPEC.md`, 해당 노션 페이지와 본문 요약서. 반영은 PR로 올린다.
5. 이 표의 시각을 갱신한다.
