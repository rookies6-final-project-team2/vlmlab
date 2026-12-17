# E0 LOG (날짜순, 추가만)

## 2026-12-09 E0 드라이런 도구를 experiments/E0/로 이동  (실측 없음, results 폴더 없음)
- 변경: `vlm/e0.py`(구 `mock/e0_mock.py`)를 `experiments/E0/e0_dryrun.py`로 옮기고 이름을 바꿨다. 코드 로직은 그대로, 사용법 문자열과 문서 경로만 고쳤다. 이 도구는 `vlm/`을 import하지 않는다.
- 이유: E0 전용 도구라서 공용 `vlm/`이 아니라 실험 폴더에 둔다(experiments/README.md 규칙). E4와 같은 방식.
- 수치: 없음. `make`가 만드는 이벤트 CSV의 `mock_fields` 열 값은 가짜이며 E0 결과가 아니다.
- 확인: 샘플 폴더(`D:\gpu_test\Sample`, `New_Sample`)로 `make`→`analyze`를 임시 폴더에 실행해 동작만 확인했다(결과로 저장하지 않음).
- 다음: 실제 E0는 팀 라벨로 채운 같은 열 구성의 CSV(`e0_dryrun.py`의 `COLS`)를 `analyze`에 넣어 돌린다. 라벨 데이터와 오탐 원인 분류 기준은 아직 정해지지 않았다.

## 2026-12-15 E0-1 러너로 개조: e0_dryrun.py -> e0_1_runner.py  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: `exp/E0-1`(origin/main 에서 분기)에서 `experiments/E0/`를 `experiments/E0-1/`로 옮기고 `e0_dryrun.py`를 `e0_1_runner.py`로 고쳐 썼다. 가짜 엔진 지표·가짜 오탐 생성과 원인 분해 집계는 뺐다(E0-2 몫). 대신 `vlm.dataset`·`vlm.judge`로 이벤트마다 quick(전체)·clip(배회·쓰러짐만)을 불러 오탐 제거율·VLM 미탐률(명세 8.4)의 분자/분모를 집계한다. 입력은 Sample2 근거 bbox(라벨 bbox 입력 기준, 이상적 입력)이고 오탐 등은 `--extra-csv`로 받는다.
- 확인(`--mock`, 모델 호출만 가짜): 6건 중 4건은 영상 읽기·요청 조립·판정·집계·저장이 끝까지 돌았다. 2건(lo_e1281 c2, bl_e0272 c1)은 `frame_id/15`로 만든 시각이 영상 길이(약 30초)를 넘어 프레임을 못 읽어 판정 실패로 집계됐다. 15fps 추정이 장면·시점마다 맞지 않는다는 뜻이며 label_fps 는 여전히 미확정이다.
- 수치: 없음. mock 응답은 가짜라 결과로 쓰지 않는다. 오탐 제거율 분모는 0(진짜 오탐 라벨이 없다).
- 다음: label_fps 확정 또는 시점별 시각 기준 정하기, 오탐 라벨 영상 확보(`--extra-csv`), 쓰러짐 bbox 입력 방식 결정, 그 뒤 실서버 스모크.

## 2026-12-15 E0-1 집계를 유형별로 분리, meta 문구 보강  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 변경: 집계를 유형별 표로 바꿨다. 배회·쓰러짐은 8.4 그대로(clip `is_false_positive`, clip 결과 우선), 침입·이탈의 quick `is_person=false` 판정은 8.4가 직접 정의하지 않는 E0-1의 해석이라 기준을 표에 적고 한 비율로 합치지 않는다. 분모 0은 "산출 불가", 나머지는 분자/분모 개수만 적고 비율·합격선 판정은 하지 않는다. `meta.json`에 label_fps 미확정(시점별로 다를 수 있음, 반례 3건)과 판정 기준 해석, window_sec 임시 값 문구를 넣었다.
- 확인: `py_compile` 통과, `--mock` 재실행으로 표 형식 확인(진짜 6건: 침입 4·배회 2, 오탐 0건, 판정 실패 2건은 label_fps 반례).
- 수치: 없음. mock 값은 가짜다.
- 사용자 확인 대기: 침입 판정 해석, window_sec 임시 3, 튜닝/평가 분리, 반복 횟수, 정답 라벨 담당. 정해지기 전에는 실서버 실측을 시작하지 않는다.

## 2026-12-17 추측 디코딩 판정 필드 비교 준비: 러너 --repeat·--gpu·--serving-note, compare_runs.py 추가  (mock 배관 점검만, 실측 없음, results 폴더 없음)
- 배경: E4 run12에서 n-gram 추측 디코딩이 clip 지연을 줄였지만 출력이 같은지는 확인하지 못했다(clip 텍스트가 기준 서버끼리도 달라 원인 분리 불가, 판정 필드 미확인). 총괄 세션이 이 확인을 E0-1에 묶었다(사용자 결정 12/17).
- 변경: `e0_1_runner.py`에 `--repeat`(같은 입력 반복, 서버 비결정성 기준선용. 기본 1, 집계 표는 1회차만), `--gpu`·`--serving-note`(meta.json 기록, GPU 지정 규칙)를 넣고 summary.csv에 `rep`·`quick_confidence`·`clip_dispatch_needed`·`clip_needs_more_frames`·`clip_confidence`를 추가했다. `compare_runs.py`를 새로 추가했다: 두 실행의 summary.csv에서 같은 이벤트·회차의 판정 필드(`quick_is_person`, `clip_is_false_positive`, `clip_dispatch_needed`, `clip_needs_more_frames`, `vlm_says_fp`) 일치 개수와 confidence 차이를 내고, 각 실행 안의 반복 일치(기준선)를 같이 낸다. 입력 폴더는 읽기만 하고 결과는 새 폴더에 쓴다.
- 확인(`--mock`): `--repeat 2` 실행 둘을 비교해 표가 나오는 것과, 한쪽 summary.csv 한 칸을 바꾼 복사본으로 교차 불일치가 목록에 잡히는 것을 확인했다. mock 응답은 가짜라 일치 수치는 결과가 아니다. py_compile 통과.
- 서버 실행은 하지 않았다(GPU 점유, 사용자 승인 필요). 켠 서버와 끈 서버는 각각 5080(호스트 0번)만 지정해 사람이 띄워야 한다. 켜는 옵션은 E4 run12 항목의 `--speculative-config` 값을 그대로 쓰고 튜닝하지 않는다.
- 한계(실행 전에 알아야 함): 지금 입력에서 프레임을 읽을 수 있는 이벤트는 4건이고 clip 대상(배회)은 `lo_e1281` c1 하나뿐이라 clip 판정 필드 비교 표본이 사실상 1개다(`frame_id/15` 반례로 2건 제외, label_fps 미확정). 반복 횟수·튜닝/평가 분리는 미정.
- 다음: 사용자 승인과 서버 준비 후 켠/끈 서버에 같은 인자로 러너를 돌리고(`--repeat` 값은 사용자와 정함) `compare_runs.py`로 비교.
