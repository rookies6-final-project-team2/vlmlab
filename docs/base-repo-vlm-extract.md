# Final_Project-develop 에서 뺀 VLM 관련 사항

기준: `Final_Project-develop.zip` (develop 스냅샷, 2026-12-09 수신). 원문 표현을 줄이되 의미는 바꾸지 않았고, 12/09 명세와 어긋나는 곳은 ⚠로 표시했다. 괄호 안은 원본 파일 위치.

---

## 1. VLM 파트 자체 (`vlm/README.md`)

- 내용 전부가 아래 한 단락이다. 실행 방법, 환경변수, 의존성 설치는 "작성 예정"으로 비어 있다.
  - 역할: VLM 서버, 상황 설명·2차 판정(오탐 여부, 출동 필요 여부) 프롬프트, 고도화 실험 코드
  - 입출력 규격: `docs/interface/vlm_io_spec.md` (⚠ zip에 이 파일이 없음)
  - 실험 항목: 프레임 샘플링(균등 / 변화량), 전체 프레임 vs 사람 영역 크롭, 저신뢰 시 구간 확장 재판단, 적용 범위(전체 / 애매한 이벤트)
  - 모델·호스팅 방식: 추후 확정
  - 모델 가중치와 API 키는 Git에 올리지 않기
- ⚠ 오래된 부분: "저신뢰 시 구간 확장 재판단"(재판단은 기본 끔), "적용 범위(전체 / 애매한 이벤트)"(점수 선별 폐지, 유형별 호출로 대체). quick / clip / appearance 3단계 설명이 없다.

## 2. 역할·목표 (`README.md`)

| 위치 | 내용 |
|---|---|
| 팀 구성 | 장지웅: VLM(메인)·웹(서브), "VLM 서버, 프롬프트, 판정 실험". 서다영: 인프라 + VLM(서브) |
| 목표 ② | VLM 2차 판정: 이벤트 원본 프레임 + 탐지 결과로 상황 설명과 오탐 여부·출동 필요 여부 제공 → 관제 인력이 확인할 이벤트 감소 |
| 목표 ④ | 근거 있는 성능 비교: 구조 변경 전후 지연 시간, VLM 적용 전후 확인 이벤트 수 |
| 아키텍처 그림 | `[backend] ◀──▶ [vlm: 2차 판정]` (backend가 vlm을 호출하는 양방향 연결) |
| 서비스·포트 표 | `vlm` / 포트 추후 확정 / VLM 판정 / 예정 |
| 기술 스택 표 | VLM: 추후 확정(모델·호스팅 방식), 기준 위치 `vlm/` |
| 파트별 시작 | VLM: "모델·호스팅 방식 검토" |
| 설치 | model·vlm: Python 버전·GPU 드라이버·CUDA 추후 확정 |
| 완료 보고서 | 성능 테스트 결과서에 "VLM 판정 효과"와 지연 시간 개선 전후 비교 포함 |
| 멘토링 | 3회차(~12/19): VLM 선행 연구 / 4회차(~1/9): VLM 고도화 실험 |
| 비밀정보 | VLM API Key는 `.env`(로컬)·GitHub Secrets에만 |

- ⚠ 목표 ②와 서비스 표는 12/05 이후의 유형별 호출(quick·clip·appearance), 큐 분리, 쓰러짐 이벤트가 반영되어 있지 않다.

## 3. 일정·분담 (`docs/중간발표전일정계획.md`)

**장지웅 일정**

| 날짜 | 작업 | 완료 기준 |
|---|---|---|
| 12/8 | (결석) | |
| 12/9 오후 ~ 12 | VLM 서빙 기본 동작(3.3). 즉시·구간 판정 처리 분리는 4.5에서 함께 확인 | vLLM 컨테이너, RTX 5080 동작 |
| 12/14 ~ 18 | VLM 지연 측정 1차(4.5): 단건 지연과 워스트 케이스 우선 (12/16 결석) | 측정 기록, 결과 윤수연 공유 |
| 12/19 | 3차 멘토링 (참석 미정) | |
| 12/21 ~ | VLM 평가셋(3.8): 윤수연이 넘긴 후보 영상으로 라벨링, ~12/31 | |
| 12/28 ~ 1/8 | 모델 비교(4.1) = E0·E1 | |

- 일정 참고: 장지웅 12/8·16 결석, 12/9 오후부터 참여, 12/19 미정 → 12/19 불참 시 윤수연이 VLM 지연 측정 결과를 대리 발표 (12/18 대리 발표 준비)
- 부하: 1·2·3주차 모두 "중", 기다려야 하는 것 없음
- 12/12 1주차 마감 항목에 "VLM 서빙 기본 동작(3.3)" 포함
- 12/15: 윤수연이 배회·쓰러짐 후보 영상 목록(VLM 평가셋용)을 장지웅에게 전달(3.8)
- 12/18: VLM 지연 측정 1차(4.5) 결과 공유 → 시연 준비 완료
- 12/19: 3차 멘토링 브리핑에 VLM 지연 측정 1차 결과·오탐 점검·탐지 모델 결과. **중간 발표 시연에는 VLM 호출이 들어가지 않음**(VLM 호출 3.24, 구간 영상, 이벤트 상세, 출동은 12/21 이후)
- 12/22~31: 이벤트 API 2차, 구간 영상(3.17, 12/24~). 출동 API(3.21)·VLM 연동(3.24)은 1월

**파트 사이에 맞춰야 하는 것**

| 무엇을 | 누구끼리 | 기준 |
|---|---|---|
| GPU 서버 사용(VLM·학습) | 윤수연·장지웅·서다영 | 12/9~18은 VLM 서빙(3.3)·지연 측정(4.5) 우선, 탐지 모델 학습은 윤수연 PC에서. 서버는 매일 18시 전원 종료 |
| VLM 지연 측정 결과 | 장지웅·윤수연 | VLM 설계·실험 계획 v0.9 8장 |

**시간이 부족할 때 빼는 순서**: 5번째가 "VLM 지연 측정의 카메라 대수별 부하(단건 지연·워스트 케이스만 유지)". 빼지 않는 것: 12/19 브리핑(VLM 지연 1차 결과, 오탐 점검).

**시연 이후로 미룬 작업 중 VLM 관련**

| 작업 | 원래 일정 | 사유 | 시연 전에 먼저 | 본 작업 | 담당 |
|---|---|---|---|---|---|
| VLM 평가셋(3.8) | 12/1 ~ 12/18 | 시연에서 VLM 호출 안 함. 지연 측정은 라벨 없는 영상으로 가능 | 배회·쓰러짐 후보 영상 목록(12/15, 윤수연) | 12/21 ~ 12/31 | 장지웅 |
| 모델 비교 E0·E1(4.1) | 12/15 ~ 1/8 | 브리핑용 지연 측정은 기준선 모델(Qwen3-VL 4B) 하나로 충분 | - | 12/28 ~ 1/8 | 장지웅 |
| 구간 영상(3.17) | 12/15 ~ 12/26 (정성재) | 이벤트 상세(3.22)·VLM 구간 판정(3.24)용, 둘 다 12/21 이후 | 녹화본 시간축 검증(5.1, 12/14~16, 서다영) | 12/24 ~ | 강찬식 |

- 점검 일정 12/23 직후: 1월 일정 점검에서 "3.8 → 4.1이 연말 휴일과 겹침"

## 4. VLM이 입력으로 쓰는 인터페이스

**MQTT 이벤트 샘플** (`docs/interface/samples/event_*.json`, `rule_module.md`)
- 백엔드가 VLM 요청을 만들 때 쓰는 필드가 모두 있다: `event_id`, `type`(intrusion·loitering·fall), `roi_id`, `track_id`, `entered_at`, `started_at`, `ts`, `bbox`, `conf`, `rule`(판정에 실제로 쓴 값), `snapshot{ts, path}`, `frame_objects[]`(track_id·bbox·roi_ids)
- `snapshot`은 start 이벤트에만 있고 end는 null (quick 즉시 판정의 근거 프레임 1장)
- clip 구간 계산에 필요한 `entered_at`/`started_at`이 이벤트에 들어 있다.
- `rule_module.md`: 이탈(leaving)은 3.19(12/21~)에서 구현, 이번 모듈은 읽기만 하고 판정하지 않는다. 즉 이탈 이벤트는 아직 샘플·엔진에서 나오지 않는다.
- ⚠ 샘플 모델명 `yolo26s-person-v2`, `min_conf` 0.11 (노션 명세는 v3 채택·conf 0.10으로 12/09 보완)

**API mock** (`docs/interface/mock/api/`)
- `GET /events` 항목에 `quick_status`(PENDING·PERSON·NOT_PERSON), `clip_status`(PENDING·null), `priority`(NORMAL·LOW), `summary`
- 예: 쓰러짐(진행 중) → quick PENDING/clip PENDING, 배회 → quick NOT_PERSON·priority LOW·clip PENDING·summary "출입구 앞 입간판이 사람으로 탐지된 것으로 보임", 침입(종료) → quick PERSON·clip null
- SSE: `event.updated`의 `priority` 변경(예: LOW)으로 VLM 결과 반영을 알림
- 웹은 같은 카메라의 겹친 이벤트를 묶어 표시(묶음 기준 시간은 추후 확정). `LOW`는 목록 뒤로

## 5. 녹화·Playback (VLM이 clip·appearance 프레임을 읽는 곳)

- `compose.yaml`: mediamtx에서 `9996:9996` Playback API 공개. `infra/mediamtx/mediamtx.yml`이 `/mediamtx.yml`로 마운트됨
- `mediamtx.yml`: `playback: yes`, `playbackAddress: :9996`, 모든 경로 공통 녹화(`record: true`, `recordFormat: fmp4`, `recordPartDuration: 1s`, `recordSegmentDuration: 1h`, `recordDeleteAfter: 1d`), cam2는 카메라 직접 수신(pull), `webcam`은 녹화 끔
- `playback`은 기본값이 `no`라서 설정 파일에서 빠지면 9996이 열려 있어도 응답하지 않는다.
- `infra/README.md` 4-6: 녹화 구간 목록은 `curl "http://localhost:9996/list?path=cam1"`. 측정(11/29, 12/08 재확인) 결과 녹화 반영 지연 1초 이하, 녹화 중인 segment 조회 가능, segment 경계 이어 붙이기 정상. 빈 목록이면 녹화가 아직 안 쌓였거나 Playback 설정이 꺼진 것
- `infra/scripts/check_playback_lag.py`: `/list`를 반복 조회해 녹화 반영 지연을 재고 `/get`으로 최근 구간(`--back`, `--dur`)을 받아 길이를 확인한다. 예: `--host http://mediamtx:9996 --path cam1 --rounds 30 --interval 1`. 서버 시계가 NTP로 맞아 있어야 의미가 있다. 받은 영상은 `infra/scripts/out/`(커밋 제외)
- `web/README.md`: 녹화 구간 재생은 Playback API(:9996)를 쓴다.

## 6. 협업·컨벤션에서 VLM 관련 (`CONVENTION.md`, `.github/pull_request_template.md`)

- 커밋 범위 `vlm`(`vlm/`: VLM 서버, 프롬프트, 입출력). 예: `[exp(vlm)] 사람 영역 크롭 판정 비교`
- 브랜치 예: `exp/31-vlm-person-crop`(채택 시에만 머지). 실험 브랜치는 프레임 샘플링 방식, 사람 영역 크롭, VLM 적용 범위 등 비교 실험에 쓰고, 채택하지 않은 실험은 결과(수치·결론)를 이슈에 남긴 뒤 브랜치를 정리한다.
- `exp`·`perf` 커밋·PR에는 변경 전후 수치가 필수 (성능 테스트 결과서에 그대로 사용)
- VLM 입출력 인터페이스를 바꾸는 PR은 사용하는 파트 담당자를 리뷰어로 넣고 팀장에게 공유, 구현 코드와 분리해 `[docs(interface)]` 커밋으로 올린다.
- 릴리스: v0.1.0 기능 동결 12/16, main 태그 12/19 점검 전

## 7. 이 저장소에 없는 것

- `docs/interface/vlm_io_spec.md`, `mqtt_message_spec.md`, `api_spec.md`는 README·CONVENTION이 가리키지만 zip에 없다.
- `vlm/` 코드(서빙, 프롬프트, 하네스), `Dockerfile`, `requirements.txt`, 실험 기록도 아직 없다.
- `compose.yaml`에 `vlm` 서비스가 없고 `.env.example`에도 VLM 관련 변수가 없다.
